#!/usr/bin/env python3
"""Tests for the .customDestinations-ms file parser."""

import contextlib
import struct
import types
import unittest

from dfvfs.helpers import fake_file_system_builder
from dfvfs.lib import errors as dfvfs_errors
from dfvfs.resolver import resolver

from plaso.lib import errors
from plaso.parsers import custom_destinations

from tests.parsers import test_lib


@contextlib.contextmanager
def _OverrideAttribute(target, attribute_name, value):
    """Temporarily overrides an attribute on an object, class, or module."""
    target_dict = getattr(target, "__dict__", None)
    if target_dict is not None:
        has_own_attribute = attribute_name in target_dict
        original_value = target_dict[attribute_name] if has_own_attribute else None
    else:
        has_own_attribute = True
        original_value = getattr(target, attribute_name)

    setattr(target, attribute_name, value)
    try:
        yield
    finally:
        if has_own_attribute:
            setattr(target, attribute_name, original_value)
        else:
            delattr(target, attribute_name)


class _TestCustomDestinationsParser(custom_destinations.CustomDestinationsParser):
    """Custom destinations parser with injectable structure reading."""

    def __init__(self, read_structure_callback=None):
        """Initializes a test custom destinations parser."""
        super().__init__()
        self._read_structure_callback = read_structure_callback

    def _ReadStructureFromFileObject(self, file_object, file_offset, data_type_map):
        """Delegates structure reading to a callback when configured."""
        if self._read_structure_callback is not None:
            return self._read_structure_callback(
                super()._ReadStructureFromFileObject,
                file_object,
                file_offset,
                data_type_map,
            )
        return super()._ReadStructureFromFileObject(
            file_object, file_offset, data_type_map
        )


class CustomDestinationsParserTest(test_lib.ParserTestCase):
    """Tests for the .customDestinations-ms file parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = custom_destinations.CustomDestinationsParser()
        # typos:disable
        storage_writer = self._ParseFile(
            ["customDestinations-ms", "5afe4de1b92fc382.customDestinations-ms"], parser
        )
        # typos:enable
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 45)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test shortcut event data.
        expected_event_values = {
            "access_time": "2009-07-13T23:55:56.2481035+00:00",
            "command_line_arguments": (
                "{DE3895CB-077B-4C38-B6E3-F3DE1E0D84FC} %systemroot%\\\\"
                "system32\\\\control.exe /name Microsoft.Display"
            ),
            "creation_time": "2009-07-13T23:55:56.2481035+00:00",
            "data_type": "windows:lnk:link",
            "description": "@%systemroot%\\\\system32\\\\oobefldr.dll,-1262",
            "drive_serial_number": 0x885029E6,
            "drive_type": 3,
            "env_var_location": "%SystemRoot%\\\\system32\\\\GettingStarted.exe",
            "file_attribute_flags": 0x00000020,
            "file_size": 11776,
            "icon_location": "%systemroot%\\\\system32\\\\display.dll",
            "link_target": (
                "<My Computer> C:\\\\Windows\\\\System32\\\\GettingStarted.exe"
            ),
            "local_path": "C:\\\\Windows\\\\System32\\\\GettingStarted.exe",
            "modification_time": "2009-07-14T01:39:11.3880000+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 43)
        self.CheckEventData(event_data, expected_event_values)

        # Test distributed link tracking event data.
        expected_event_values = {
            "creation_time": "2009-07-14T05:08:04.1036207+00:00",
            "data_type": "windows:distributed_link_tracking:creation",
            "mac_address": "00:1d:09:fa:5a:1c",
            # typos:ignore
            "origin": "5afe4de1b92fc382.customDestinations-ms # 0x00000024",
            "uuid": "4f6fe1af-7034-11de-b675-001d09fa5a1c",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        # Test shell item event data.
        expected_event_values = {
            "access_time": "2015-08-24T10:46:16+00:00",
            "creation_time": "2009-07-14T03:20:12+00:00",
            "data_type": "windows:shell_item:file_entry",
            "file_reference": "2305-1",
            "long_name": "System32",
            "modification_time": "2015-08-24T10:46:16+00:00",
            "name": "System32",
            # typos:ignore
            "origin": "5afe4de1b92fc382.customDestinations-ms",
            "shell_item_path": "<My Computer> C:\\\\Windows\\\\System32",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 41)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithEmpty(self):
        """Tests the Parse function with an empty jump list."""
        parser = custom_destinations.CustomDestinationsParser()
        storage_writer = self._ParseFile(
            ["customDestinations-ms", "c98dce577f884ef8.customDestinations-ms"], parser
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseWithComplex(self):
        """Tests the Parse function with a complex jump list."""
        parser = custom_destinations.CustomDestinationsParser()
        storage_writer = self._ParseFile(
            ["customDestinations-ms", "368d807282ccde9d.customDestinations-ms"], parser
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 9)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "access_time": "2024-01-16T06:12:42+00:00",
            "creation_time": "2023-07-12T18:11:20+00:00",
            "data_type": "windows:shell_item:file_entry",
            "file_reference": "407354-78",
            "long_name": "test",
            "modification_time": "2023-07-14T04:04:02+00:00",
            "name": "test",
            "origin": "368d807282ccde9d.customDestinations-ms",
            "shell_item_path": "<My Computer> C:\\\\test",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "access_time": "2024-01-16T06:12:41.2400523+00:00",
            "command_line_arguments": "My Arguments",
            "creation_time": "2023-07-12T18:11:18.2749654+00:00",
            "data_type": "windows:lnk:link",
            "description": None,
            "drive_serial_number": 0x2CA3D1AE,
            "drive_type": 3,
            "env_var_location": None,
            "file_attribute_flags": 0x00000010,
            "file_size": 4096,
            "icon_location": "My Icon",
            "link_target": "<My Computer> C:\\\\test",
            "local_path": "C:\\\\test",
            "modification_time": "2023-07-14T04:04:00.3349887+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "creation_time": "2023-07-12T18:06:36.6282931+00:00",
            "data_type": "windows:distributed_link_tracking:creation",
            "mac_address": "52:54:00:ee:b6:05",
            "origin": "368d807282ccde9d.customDestinations-ms # 0x00000040",
            "uuid": "d78dbcb3-20de-11ee-a2f8-525400eeb605",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testParseEdgeCasesAndErrors(self):
        """Tests error handling in file header, category header, LNK, and footer."""
        # pylint: disable=protected-access
        parser = custom_destinations.CustomDestinationsParser()

        def _MakeFileEntryAndObject(name, data):
            builder = fake_file_system_builder.FakeFileSystemBuilder()
            builder.AddFile(f"/{name:s}", data)
            entry = builder.file_system.GetFileEntryByPath(f"/{name:s}")
            return entry, entry.GetFileObject()

        # Truncated file header raises WrongParser.
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = _MakeFileEntryAndObject("short", b"\x00" * 4)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Invalid category header raises WrongParser.
        bad_cat = struct.pack("<IIII", 2, 1, 0, 5)
        file_entry, file_object = _MakeFileEntryAndObject("bad_cat", bad_cat)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # _ParseCategoryHeader rejects category_type > 2 directly.
        def _ReturnInvalidCategoryHeader(
            unused_original_read,
            unused_file_obj,
            unused_offset,
            unused_data_type_map,
        ):
            return types.SimpleNamespace(category_type=5), 4

        test_parser = _TestCustomDestinationsParser(
            read_structure_callback=_ReturnInvalidCategoryHeader
        )
        with self.assertRaises(errors.ParseError):
            test_parser._ParseCategoryHeader(file_object, 0)

        # Category claiming 1 entry with < 16 bytes remaining breaks to footer.
        short_remaining = struct.pack("<IIIII", 2, 1, 0, 2, 1) + b"\xab\xfb\xbf\xba"
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = _MakeFileEntryAndObject("short_rem", short_remaining)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        parser.ParseFileObject(parser_mediator, file_object)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )

        # Unsupported entry GUID emits a warning and breaks.
        unsupported_entry = (
            struct.pack("<IIIII", 2, 1, 0, 2, 1) + b"\x11" * 16 + b"\xab\xfb\xbf\xba"
        )
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = _MakeFileEntryAndObject(
            "unsup_entry", unsupported_entry
        )
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        parser.ParseFileObject(parser_mediator, file_object)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # ParseError reading entry header emits a warning and breaks.
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = _MakeFileEntryAndObject(
            "bad_entry_hdr", unsupported_entry
        )
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        def _ReadSideEffect(original_read, file_obj, offset, data_type_map):
            if data_type_map.name == "custom_entry_header":
                raise errors.ParseError("bad entry header")
            return original_read(file_obj, offset, data_type_map)

        test_parser = _TestCustomDestinationsParser(
            read_structure_callback=_ReadSideEffect
        )
        test_parser.ParseFileObject(parser_mediator, file_object)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Missing category footer raises WrongParser.
        missing_footer = struct.pack("<IIIII", 2, 1, 0, 2, 0)
        file_entry, file_object = _MakeFileEntryAndObject("no_footer", missing_footer)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # _ParseLNKFile handles BackEndError when opening LNK range.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        def _FailOpenFileObject(unused_path_spec, **unused_kwargs):
            raise dfvfs_errors.BackEndError("cannot open")

        with _OverrideAttribute(
            resolver.Resolver,
            "OpenFileObject",
            staticmethod(_FailOpenFileObject),
        ):
            result = parser._ParseLNKFile(parser_mediator, file_entry, 4, 16)
        self.assertEqual(result, 0)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )


if __name__ == "__main__":
    unittest.main()
