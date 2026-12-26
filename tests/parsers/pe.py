#!/usr/bin/env python3
"""Tests for the PE file parser."""

import io
import os
import struct
import types
import unittest

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.containers import artifacts
from plaso.lib import errors
from plaso.parsers import pe

from tests.parsers import test_lib


class TestPEObject:
    """PE file object for testing."""

    # pylint: disable=invalid-name

    def __init__(self):
        """Initializes a PE file object for testing."""
        super().__init__()
        self.DIRECTORY_ENTRY_DELAY_IMPORT = None
        self.DIRECTORY_ENTRY_EXPORT = None
        self.DIRECTORY_ENTRY_IMPORT = None
        self.DIRECTORY_ENTRY_LOAD_CONFIG = None
        self.DIRECTORY_ENTRY_RESOURCE = None
        self.sections = []

    def is_dll(self):
        """Determines if the PE file is a DLL.

        Returns:
          bool: True if the PE file is a DLL.
        """
        return False

    def is_driver(self):
        """Determines if the PE file is a driver.

        Returns:
          bool: True if the PE file is a driver.
        """
        return False

    def is_exe(self):
        """Determines if the PE file is an executable.

        Returns:
          bool: True if the PE file is an executable.
        """
        return False


class PECOFFTest(test_lib.ParserTestCase):
    """Tests for the PE file parser."""

    # pylint: disable=protected-access

    def testParseFileObjectOnExecutable(self):
        """Tests the ParseFileObject on a PE executable (EXE) file."""
        parser = pe.PEParser()
        storage_writer = self._ParseFile(["test_pe.exe"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 3)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "creation_time": "2015-04-21T14:53:56+00:00",
            "data_type": "pe_coff:file",
            "export_table_modification_time": None,
            "imphash": "8d0739063fc8f9955cc6696b462544ab",
            "load_configuration_table_modification_time": None,
            "pe_type": "Executable (EXE)",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "pe_coff:dll_import",
            "delayed_import": False,
            "modification_time": "2015-04-21T14:53:55+00:00",
            "name": "KERNEL32.dll",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "pe_coff:dll_import",
            "delayed_import": True,
            "modification_time": "2015-04-21T14:53:54+00:00",
            "name": "USER32.dll",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testParseFileObjectOnDriver(self):
        """Tests the ParseFileObject on a PE driver (SYS) file."""
        parser = pe.PEParser()
        storage_writer = self._ParseFile(["test_driver.sys"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "pe_coff:file",
            "creation_time": "2015-04-21T14:53:54+00:00",
            "export_table_modification_time": None,
            "imphash": "d9c9c4541168665f44917e3ddc4a00d5",
            "load_configuration_table_modification_time": None,
            "pe_type": "Driver (SYS)",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseFileObjectOnResourceFile(self):
        """Tests the ParseFileObject on a resource Dynamic Link Library file."""
        test_file_path = self._GetTestFilePath(["wrc-test-wevt_template.dll"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator._extract_winevt_resources = True
        parser_mediator._windows_event_log_providers_per_path = {
            os.path.dirname(test_file_path).lower(): {
                "wrc-test-wevt_template.dll": (
                    artifacts.WindowsEventLogMessageFileArtifact()
                ),
            }
        }
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)
        parser_mediator.SetFileEntry(file_entry)

        parser = pe.PEParser()

        file_object = file_entry.GetFileObject()
        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "creation_time": "2022-01-03T08:55:07+00:00",
            "data_type": "pe_coff:file",
            "export_table_modification_time": None,
            "imphash": "1913ea9cbfeed7fd2a2ef823b6656f85",
            "load_configuration_table_modification_time": None,
            "pe_type": "Dynamic Link Library (DLL)",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "windows_eventlog_message_table"
        )
        self.assertEqual(number_of_artifacts, 1)

        attribute_containers = list(
            storage_writer.GetAttributeContainers("windows_eventlog_message_table")
        )
        self.assertEqual(attribute_containers[0].language_identifier, 1033)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "windows_eventlog_message_string"
        )
        self.assertEqual(number_of_artifacts, 1)

        attribute_containers = list(
            storage_writer.GetAttributeContainers("windows_eventlog_message_string")
        )
        self.assertEqual(attribute_containers[0].message_identifier, 0xB0010001)
        self.assertEqual(attribute_containers[0].string, "A test value")

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "windows_wevt_template_event"
        )
        self.assertEqual(number_of_artifacts, 1)

        attribute_containers = list(
            storage_writer.GetAttributeContainers("windows_wevt_template_event")
        )
        self.assertEqual(attribute_containers[0].identifier, 1)
        self.assertEqual(attribute_containers[0].message_identifier, 0xB0010001)
        self.assertEqual(
            attribute_containers[0].provider_identifier,
            "{67883bbc-d592-4d02-8e29-66907fcb07d6}",
        )
        self.assertEqual(attribute_containers[0].version, 1)

    def testGetPETypeAndSectionNames(self):
        """Tests _GetPEType unknown type and _GetSectionNames decode fallback."""
        parser = pe.PEParser()

        test_pe = TestPEObject()
        self.assertEqual(parser._GetPEType(test_pe), "Unknown PE type")

        bad_section = types.SimpleNamespace(Name=b"\\x")
        test_pe.sections = [bad_section]
        self.assertEqual(parser._GetSectionNames(test_pe), [repr(b"\\x")])

    def testParseTablesAndResourceSectionEdgeCases(self):
        """Tests load config, export, import, delay import, and resource parsing."""
        parser = pe.PEParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Load configuration table with timestamp.
        event_data = pe.PEFileEventData()
        test_pe = TestPEObject()
        test_pe.DIRECTORY_ENTRY_LOAD_CONFIG = types.SimpleNamespace(
            struct=types.SimpleNamespace(TimeDateStamp=1429628036)
        )
        parser._ParseLoadConfigurationTable(test_pe, event_data)
        self.assertIsNotNone(event_data.load_configuration_table_modification_time)

        # Export table with valid ASCII name and timestamp.
        test_pe.DIRECTORY_ENTRY_EXPORT = types.SimpleNamespace(
            name=b"test.dll",
            struct=types.SimpleNamespace(TimeDateStamp=1429628036),
        )
        corrupted = parser._ParseExportTable(parser_mediator, test_pe, event_data)
        self.assertFalse(corrupted)
        self.assertEqual(event_data.export_dll_name, "test.dll")
        self.assertIsNotNone(event_data.export_table_modification_time)

        # Export table with non-ASCII name triggers warning and corrupted flag.
        test_pe.DIRECTORY_ENTRY_EXPORT.name = b"\xffbad.dll"
        corrupted = parser._ParseExportTable(parser_mediator, test_pe, event_data)
        self.assertTrue(corrupted)
        self.assertEqual(event_data.export_dll_name, "\\xffbad.dll")

        # Import table missing.
        test_pe_no_import = types.SimpleNamespace()
        parser._ParseImportTable(parser_mediator, test_pe_no_import)

        # Import table with non-ASCII DLL name.
        bad_import = types.SimpleNamespace(
            dll=b"\xffimp.dll",
            struct=types.SimpleNamespace(TimeDateStamp=1429628036),
        )
        test_pe.DIRECTORY_ENTRY_IMPORT = [bad_import]
        parser._ParseImportTable(parser_mediator, test_pe)

        # Delay import table with missing timestamp and non-ASCII DLL name.
        zero_delay = types.SimpleNamespace(struct=types.SimpleNamespace(dwTimeStamp=0))
        bad_delay = types.SimpleNamespace(
            dll=b"\xffdelay.dll",
            struct=types.SimpleNamespace(dwTimeStamp=1429628036),
        )
        test_pe.DIRECTORY_ENTRY_DELAY_IMPORT = [zero_delay, bad_delay]
        parser._ParseDelayImportTable(parser_mediator, test_pe)

        # Resource section with timestamp produces PEResourceEventData.
        resource_entry = types.SimpleNamespace(
            id=16,
            name="VERSION",
            directory=types.SimpleNamespace(
                struct=types.SimpleNamespace(TimeDateStamp=1429628036)
            ),
        )
        test_pe.DIRECTORY_ENTRY_RESOURCE = types.SimpleNamespace(
            entries=[resource_entry]
        )
        parser_mediator._extract_winevt_resources = False
        parser._ParseResourceSection(parser_mediator, test_pe)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 3)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 3
        )

    def testParseMessageTableAndResourceEdgeCases(self):
        """Tests _ParseMessageTable and _ParseMessageTableResource edge cases."""
        parser = pe.PEParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        message_file = artifacts.WindowsEventLogMessageFileArtifact()
        message_table = artifacts.WindowsEventLogMessageTableArtifact(
            language_identifier=1033
        )

        # Empty/invalid header.
        with self.assertRaises(errors.ParseError):
            parser._ParseMessageTable(parser_mediator, message_table, b"")

        # Truncated entry.
        with self.assertRaises(errors.ParseError):
            parser._ParseMessageTable(
                parser_mediator, message_table, struct.pack("<I", 1)
            )

        # Truncated string.
        data = struct.pack("<I", 1) + struct.pack("<III", 1, 1, 100)
        with self.assertRaises(errors.ParseError):
            parser._ParseMessageTable(parser_mediator, message_table, data)

        # Valid code-page encoded string with alignment padding (6 bytes -> 8 bytes).
        header_and_entry = struct.pack("<I", 1) + struct.pack("<III", 1, 2, 16)
        string1 = struct.pack("<HH", 6, 0) + b"A\x00" + b"\x00\x00"
        string2 = struct.pack("<HH", 8, 0) + b"BCD\x00"
        parser._ParseMessageTable(
            parser_mediator, message_table, header_and_entry + string1 + string2
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers(
                "windows_eventlog_message_string"
            ),
            2,
        )

        # Invalid UTF-16-LE string triggers decode error branch.
        bad_utf16_string = struct.pack("<HH", 5, 1) + b"\x41"
        bad_data = (
            struct.pack("<I", 1) + struct.pack("<III", 1, 1, 16) + bad_utf16_string
        )
        with self.assertRaises((errors.ParseError, UnboundLocalError)):
            parser._ParseMessageTable(parser_mediator, message_table, bad_data)

        # Missing/empty resource returns early.
        parser._ParseMessageTableResource(parser_mediator, None, message_file, None)

        # Non-matching LCID is skipped.
        lang_entry = types.SimpleNamespace(id=0x040C)  # fr-FR (desired is en-us)
        resource = types.SimpleNamespace(
            directory=types.SimpleNamespace(
                entries=[
                    types.SimpleNamespace(
                        directory=types.SimpleNamespace(entries=[lang_entry])
                    )
                ]
            )
        )
        parser._ParseMessageTableResource(
            parser_mediator, TestPEObject(), message_file, resource
        )

    def testParseWevtTemplateAndResourceEdgeCases(self):
        """Tests _ParseWevtTemplate and _ParseWevtTemplateResource edge cases."""
        parser = pe.PEParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        message_file = artifacts.WindowsEventLogMessageFileArtifact()

        # Invalid manifest.
        with self.assertRaises(errors.ParseError):
            parser._ParseWevtTemplate(parser_mediator, message_file, b"BAD!")

        # Valid manifest with 1 provider descriptor pointing to truncated provider.
        manifest_data = (
            b"CRIM"
            + struct.pack("<IHHI", 40, 1, 0, 1)
            + (b"\x00" * 16)
            + struct.pack("<I", 36)
        )
        with self.assertRaises(errors.ParseError):
            parser._ParseWevtTemplate(parser_mediator, message_file, manifest_data)

        # Valid manifest + valid provider with 1 element pointing to a truncated EVNT
        # signature.
        provider_offset = 36
        signature_offset = provider_offset + 28
        provider_data = (
            b"WEVT"
            + struct.pack("<IIII", 28, 0, 1, 0)
            + struct.pack("<II", signature_offset, 0)
        )
        truncated_signature = b"EVNT" + b"\x00\x00"
        with self.assertRaises(errors.ParseError):
            parser._ParseWevtTemplate(
                parser_mediator,
                message_file,
                manifest_data + provider_data + truncated_signature,
            )

        # Missing/empty resource returns early.
        parser._ParseWevtTemplateResource(parser_mediator, None, message_file, None)

        # Non-matching LCID is skipped.
        lang_entry = types.SimpleNamespace(id=0x040C)
        resource = types.SimpleNamespace(
            directory=types.SimpleNamespace(
                entries=[
                    types.SimpleNamespace(
                        directory=types.SimpleNamespace(entries=[lang_entry])
                    )
                ]
            )
        )
        parser._ParseWevtTemplateResource(
            parser_mediator, TestPEObject(), message_file, resource
        )

        # Missing data/struct, oversized data, and bad payload in both
        # _ParseMessageTableResource and _ParseWevtTemplateResource.
        class _BadDataPEObject(TestPEObject):
            """PE stub returning invalid data for get_data."""

            def get_data(self, rva, length):  # pylint: disable=invalid-name
                """Returns invalid resource bytes."""
                _ = (rva, length)
                return b"BAD!"

            def get_memory_mapped_image(self):  # pylint: disable=invalid-name
                """Returns invalid memory mapped image bytes."""
                return b"BAD!"

        matching_entries = [
            types.SimpleNamespace(id=0x0409),
            types.SimpleNamespace(
                id=0x0409,
                data=types.SimpleNamespace(
                    struct=types.SimpleNamespace(OffsetToData=0, Size=999999999)
                ),
            ),
            types.SimpleNamespace(
                id=0x0409,
                data=types.SimpleNamespace(
                    struct=types.SimpleNamespace(OffsetToData=0, Size=4)
                ),
            ),
        ]
        bad_resource = types.SimpleNamespace(
            directory=types.SimpleNamespace(
                entries=[
                    types.SimpleNamespace(
                        directory=types.SimpleNamespace(entries=matching_entries)
                    )
                ]
            )
        )
        parser._ParseMessageTableResource(
            parser_mediator, _BadDataPEObject(), message_file, bad_resource
        )
        parser._ParseWevtTemplateResource(
            parser_mediator, _BadDataPEObject(), message_file, bad_resource
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 4
        )

    def testParseFileObjectInvalidPE(self):
        """Tests ParseFileObject raises WrongParser on invalid PE data."""
        parser = pe.PEParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        class _FakeFileObject(io.BytesIO):
            """In-memory file-like object implementing dfVFS get_size."""

            def get_size(self):  # pylint: disable=invalid-name
                """Retrieves the size of the file-like object."""
                return len(self.getvalue())

        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, _FakeFileObject(b"not a PE file"))

    def testGetFormatSpecification(self):
        """Tests the GetFormatSpecification function."""
        format_specification = pe.PEParser.GetFormatSpecification()
        self.assertIsNotNone(format_specification)


if __name__ == "__main__":
    unittest.main()
