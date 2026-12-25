#!/usr/bin/env python3
"""Tests for fseventsd file parser."""

import struct
import unittest

from dfvfs.helpers import fake_file_system_builder
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.lib import errors
from plaso.parsers import fseventsd

from tests.parsers import test_lib


class FSEventsdParserTest(test_lib.ParserTestCase):
    """Tests for the fseventsd parser."""

    def testParseV1(self):
        """Tests the Parse function on a version 1 file."""
        parser = fseventsd.FseventsdParser()

        path = self._GetTestFilePath(["fsevents", "fsevents-0000000002d89b58"])
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=path
        )

        gzip_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_GZIP, parent=os_path_spec
        )

        storage_writer = self._ParseFileByPathSpec(gzip_path_spec, parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 12)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The date and time are derived from the file entry.
        os_file_entry = path_spec_resolver.Resolver.OpenFileEntry(os_path_spec)
        date_time_string = os_file_entry.modification_time.CopyToDateTimeStringISO8601()

        expected_event_values = {
            "data_type": "macos:fseventsd:record",
            "event_identifier": 47747061,
            "file_entry_modification_time": date_time_string,
            "flags": 0x01000080,
            "path": ".Spotlight-V100/Store-V1",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

    def testParseV2(self):
        """Tests the Parse function on a version 2 file."""
        parser = fseventsd.FseventsdParser()

        path = self._GetTestFilePath(["fsevents", "fsevents-00000000001a0b79"])
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=path
        )

        gzip_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_GZIP, parent=os_path_spec
        )

        storage_writer = self._ParseFileByPathSpec(gzip_path_spec, parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 6)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The date and time are derived from the file entry.
        os_file_entry = path_spec_resolver.Resolver.OpenFileEntry(os_path_spec)
        date_time_string = os_file_entry.modification_time.CopyToDateTimeStringISO8601()

        expected_event_values = {
            "data_type": "macos:fseventsd:record",
            "event_identifier": 1706838,
            "file_entry_modification_time": date_time_string,
            "flags": 0x01000008,
            "path": "Hi, Sierra",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testParseMultiPageAndErrors(self):
        """Tests multi-page parsing, missing parent entry, and error paths."""
        parser = fseventsd.FseventsdParser()

        record1 = b"dir/file1\x00" + struct.pack("<QI", 1, 0x00000001)
        page1 = b"1SLD" + b"\x00\x00\x00\x00" + struct.pack("<I", 12 + len(record1))
        page1 += record1

        record2 = b"dir/file2\x00" + struct.pack("<QI", 2, 0x00000002)
        page2 = b"1SLD" + b"\x00\x00\x00\x00" + struct.pack("<I", 12 + len(record2))
        page2 += record2

        def _MakeFileEntryAndObject(name, data):
            builder = fake_file_system_builder.FakeFileSystemBuilder()
            builder.AddFile(f"/{name:s}", data)
            entry = builder.file_system.GetFileEntryByPath(f"/{name:s}")
            return entry, entry.GetFileObject()

        # Truncated first page header raises WrongParser.
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = _MakeFileEntryAndObject("fsevents_bad", b"BAD")
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        def _OpenFileEntryReturnsNone(unused_path_spec):
            """Returns None to simulate a missing parent file entry."""
            return None

        has_own_open_file_entry = (
            "OpenFileEntry" in path_spec_resolver.Resolver.__dict__
        )
        original_open_file_entry = path_spec_resolver.Resolver.__dict__.get(
            "OpenFileEntry"
        )
        path_spec_resolver.Resolver.OpenFileEntry = staticmethod(
            _OpenFileEntryReturnsNone
        )
        try:
            # Two valid DLS v1 pages with parent entry resolving to None.
            storage_writer = self._CreateStorageWriter()
            file_entry, file_object = _MakeFileEntryAndObject(
                "fsevents_multi", page1 + page2
            )
            parser_mediator = self._CreateParserMediator(
                storage_writer, file_entry=file_entry
            )
            parser.Parse(parser_mediator, file_object)

            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("event_data"), 2
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
            )
            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
            self.assertEqual(event_data.path, "dir/file2")
            self.assertIsNone(event_data.file_entry_modification_time)

            # Truncated second page header produces a warning.
            storage_writer = self._CreateStorageWriter()
            file_entry, file_object = _MakeFileEntryAndObject(
                "fsevents_trunc_page2", page1 + b"1SLD"
            )
            parser_mediator = self._CreateParserMediator(
                storage_writer, file_entry=file_entry
            )
            parser.Parse(parser_mediator, file_object)

            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("event_data"), 1
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
            )

            # Truncated record inside a page produces a warning.
            bad_page = b"1SLD" + b"\x00\x00\x00\x00" + struct.pack("<I", 100) + b"abc"
            storage_writer = self._CreateStorageWriter()
            file_entry, file_object = _MakeFileEntryAndObject(
                "fsevents_trunc_rec", bad_page
            )
            parser_mediator = self._CreateParserMediator(
                storage_writer, file_entry=file_entry
            )
            parser.Parse(parser_mediator, file_object)

            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("event_data"), 0
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
            )
        finally:
            if has_own_open_file_entry:
                path_spec_resolver.Resolver.OpenFileEntry = original_open_file_entry
            else:
                delattr(path_spec_resolver.Resolver, "OpenFileEntry")


if __name__ == "__main__":
    unittest.main()
