#!/usr/bin/env python3
"""Tests for the NTFS metadata file parser."""

import struct
import types
import unittest

import pyfsntfs

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

from plaso.parsers import ntfs

from tests.parsers import test_lib


class TestMFTEntry:
    """MFT entry for testing.

    Attributes:
      file_reference (int): NTFS file reference.
    """

    def __init__(self, file_reference):
        """Initializes an MFT entry for testing.

        Args:
          file_reference (int): NTFS file reference.
        """
        super().__init__()
        self.file_reference = file_reference


class TestMFTAttribute:
    """MFT attribute for testing.

    Attributes:
      attribute_type (int): attribute type.
      birth_droid_file_identifier (str): birth droid file identifier.
      droid_file_identifier (str): droid file identifier.
    """

    def __init__(
        self, attribute_type, droid_file_identifier, birth_droid_file_identifier
    ):
        """Initializes an MFT attribute for testing.

        Args:
          attribute_type (int): attribute type.
          droid_file_identifier (str): droid file identifier.
          birth_droid_file_identifier (str): birth droid file identifier.
        """
        super().__init__()
        self.attribute_type = attribute_type
        self.droid_file_identifier = droid_file_identifier
        self.birth_droid_file_identifier = birth_droid_file_identifier


class NTFSMFTParserTest(test_lib.ParserTestCase):
    """Tests for NTFS $MFT metadata file parser."""

    # pylint: disable=protected-access

    def testParseFile(self):
        """Tests the Parse function on a stand-alone $MFT file."""
        parser = ntfs.NTFSMFTParser()

        test_file_path = self._GetTestFilePath(["MFT"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )

        storage_writer = self._ParseFileByPathSpec(os_path_spec, parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 31642)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test path hints of a regular file.
        expected_event_values = {
            "access_time": "2007-06-30T12:58:50.2740544+00:00",
            "creation_time": "2007-06-30T12:58:50.2740544+00:00",
            "data_type": "fs:stat:ntfs",
            "entry_modification_time": "2007-06-30T12:58:50.2740544+00:00",
            "modification_time": "2007-06-30T12:58:50.2740544+00:00",
            "name": "SAM",
            "path_hints": ["\\WINDOWS\\system32\\config\\SAM"],
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 7204)
        self.CheckEventData(event_data, expected_event_values)

        # Test path hints of a deleted file.
        expected_path_hints = [
            (
                "\\Documents and Settings\\Donald Blake\\Local Settings\\"
                "Temporary Internet Files\\Content.IE5\\9EUWFPZ1\\CAJA1S19.js"
            )
        ]

        expected_event_values = {
            "access_time": "2009-01-14T03:38:58.5869993+00:00",
            "creation_time": "2009-01-14T03:38:58.5869993+00:00",
            "data_type": "fs:stat:ntfs",
            "entry_modification_time": "2009-01-14T03:38:58.5869993+00:00",
            "is_allocated": False,
            "modification_time": "2009-01-14T03:38:58.5869993+00:00",
            "name": "CAJA1S19.js",
            "path_hints": expected_path_hints,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 30173)
        self.CheckEventData(event_data, expected_event_values)

        # Testing path hint of orphaned file.
        expected_event_values = {
            "access_time": "2009-01-14T21:07:11.5721856+00:00",
            "creation_time": "2009-01-14T21:07:11.5721856+00:00",
            "data_type": "fs:stat:ntfs",
            "entry_modification_time": "2009-01-14T21:07:11.5721856+00:00",
            "is_allocated": False,
            "modification_time": "2009-01-14T21:07:11.5721856+00:00",
            "name": "menu.text.css",
            "path_hints": ["$Orphan\\session\\menu.text.css"],
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 31412)
        self.CheckEventData(event_data, expected_event_values)

        # Test distributed link tracking event data.
        expected_event_values = {
            "creation_time": "2007-06-30T12:58:40.5000041+00:00",
            "data_type": "windows:distributed_link_tracking:creation",
            "mac_address": "db:30:99:be:ae:3c",
            "origin": "$MFT: 462-1",
            "uuid": "9fe44b69-2709-11dc-a06b-db3099beae3c",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 920)
        self.CheckEventData(event_data, expected_event_values)

    def testParseObjectIDAttribute(self):
        """Tests the _ParseObjectIDAttribute function."""
        parser = ntfs.NTFSMFTParser()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        mft_entry = TestMFTEntry((1 << 48) | 462)
        mft_attribute = TestMFTAttribute(
            0x00000040,
            "9fe44b69-2709-11dc-a06b-db3099beae3c",
            "9fe44b71-2709-11dc-a06b-001122334455",
        )

        parser._ParseObjectIDAttribute(parser_mediator, mft_entry, mft_attribute)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "windows:distributed_link_tracking:creation",
            "mac_address": "db:30:99:be:ae:3c",
            "origin": "$MFT: 462-1",
            "uuid": "9fe44b69-2709-11dc-a06b-db3099beae3c",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "windows:distributed_link_tracking:creation",
            "mac_address": "00:11:22:33:44:55",
            "origin": "$MFT: 462-1",
            "uuid": "9fe44b71-2709-11dc-a06b-001122334455",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testParseImage(self):
        """Tests the Parse function on a storage media image."""
        parser = ntfs.NTFSMFTParser()

        test_file_path = self._GetTestFilePath(["vsstest.qcow2"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        qcow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=os_path_spec
        )
        tsk_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            inode=0,
            location="/$MFT",
            parent=qcow_path_spec,
        )

        storage_writer = self._ParseFileByPathSpec(tsk_path_spec, parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 71)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "access_time": "2013-12-03T06:30:41.8079077+00:00",
            "attribute_type": 0x00000030,
            "creation_time": "2013-12-03T06:30:41.8079077+00:00",
            "data_type": "fs:stat:ntfs",
            "entry_modification_time": "2013-12-03T06:30:41.8079077+00:00",
            "file_reference": 0x1000000000000,
            "is_allocated": True,
            "modification_time": "2013-12-03T06:30:41.8079077+00:00",
            "name": "$MFT",
            "parent_file_reference": 0x5000000000005,
            "path_hints": ["\\$MFT"],
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Note that the source file is a RAW (VMDK flat) image.
        test_file_path = self._GetTestFilePath(["multi_partition_image.vmdk"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        p2_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK_PARTITION,
            location="/p2",
            part_index=3,
            start_offset=0x00510000,
            parent=os_path_spec,
        )
        tsk_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            inode=0,
            location="/$MFT",
            parent=p2_path_spec,
        )

        storage_writer = self._ParseFileByPathSpec(tsk_path_spec, parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 46)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "access_time": "2015-05-15T01:00:26.8925979+00:00",
            "attribute_type": 0x00000030,
            "creation_time": "2015-05-15T01:00:26.8925979+00:00",
            "data_type": "fs:stat:ntfs",
            "entry_modification_time": "2015-05-15T01:00:26.8925979+00:00",
            "file_reference": 0x1000000000000,
            "is_allocated": True,
            "modification_time": "2015-05-15T01:00:26.8925979+00:00",
            "name": "$MFT",
            "parent_file_reference": 0x5000000000005,
            "path_hints": ["\\$MFT"],
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testMFTErrorHandling(self):
        """Tests error handling in NTFSMFTParser."""
        parser = ntfs.NTFSMFTParser()
        storage_writer = self._CreateStorageWriter()
        fake_mediator_entry = types.SimpleNamespace(path_spec=None, name="$MFT")
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=fake_mediator_entry
        )

        def _MakeOverflowRaiser(message):
            def _RaiseOverflow():
                raise OverflowError(message)

            return _RaiseOverflow

        def _MakeOSErrorRaiser(message):
            def _RaiseOSError(*unused_args):
                raise OSError(message)

            return _RaiseOSError

        # OverflowError on all four timestamps in _ParseFileStatAttribute.
        fake_entry = types.SimpleNamespace(
            file_reference=1,
            is_allocated=lambda: True,
            get_symbolic_link_target=lambda: None,
        )

        bad_time_attr = types.SimpleNamespace(
            attribute_type=parser._MFT_ATTRIBUTE_STANDARD_INFORMATION,
            get_access_time_as_integer=_MakeOverflowRaiser("acc"),
            get_creation_time_as_integer=_MakeOverflowRaiser("cre"),
            get_entry_modification_time_as_integer=_MakeOverflowRaiser("em"),
            get_modification_time_as_integer=_MakeOverflowRaiser("mod"),
        )

        parser._ParseFileStatAttribute(parser_mediator, fake_entry, bad_time_attr, [])

        # Invalid UUIDs in _ParseObjectIDAttribute.
        bad_obj_id = TestMFTAttribute(0x00000040, "invalid-uuid", "invalid-birth-uuid")
        parser._ParseObjectIDAttribute(parser_mediator, TestMFTEntry(1), bad_obj_id)

        # _ParseMFTEntry: OSError on get_attribute, empty path_hint -> "\\",
        # and OSError when parsing standard_information_attribute.
        fn_attr = types.SimpleNamespace(
            attribute_type=parser._MFT_ATTRIBUTE_FILE_NAME,
            file_attribute_flags=0,
            name="test",
            parent_file_reference=5,
            name_space=1,
            get_access_time_as_integer=lambda: 0,
            get_creation_time_as_integer=lambda: 0,
            get_entry_modification_time_as_integer=lambda: 0,
            get_modification_time_as_integer=lambda: 0,
        )

        si_attr = types.SimpleNamespace(
            attribute_type=parser._MFT_ATTRIBUTE_STANDARD_INFORMATION,
            get_access_time_as_integer=_MakeOSErrorRaiser("si error"),
        )

        attributes = [OSError("attr error"), fn_attr, si_attr]

        def _GetAttribute(index):
            result = attributes[index]
            if isinstance(result, Exception):
                raise result
            return result

        mft_entry = types.SimpleNamespace(
            file_reference=2,
            is_allocated=lambda: True,
            get_symbolic_link_target=lambda: None,
            number_of_attributes=3,
            get_attribute=_GetAttribute,
            get_path_hint=lambda unused_index: "",
        )

        parser._ParseMFTEntry(parser_mediator, mft_entry)

        # ParseFileObject when opening fails.
        parser.ParseFileObject(
            parser_mediator, self._CreateFileObject("MFT", b"not an mft")
        )

        # ParseFileObject when get_file_entry raises OSError.
        fake_mft_file = types.SimpleNamespace(
            open_file_object=lambda unused_file_object: None,
            number_of_file_entries=1,
            get_file_entry=_MakeOSErrorRaiser("bad entry"),
            close=lambda: None,
        )

        def _FakeMFTMetadataFile():
            return fake_mft_file

        original_mft_metadata_file = pyfsntfs.mft_metadata_file
        pyfsntfs.mft_metadata_file = _FakeMFTMetadataFile
        try:
            parser.ParseFileObject(parser_mediator, self._CreateFileObject("MFT", b""))
        finally:
            pyfsntfs.mft_metadata_file = original_mft_metadata_file

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 10)


class NTFSUsnJrnlParser(test_lib.ParserTestCase):
    """Tests for NTFS $UsnJrnl metadata file parser."""

    def testParseImage(self):
        """Tests the Parse function on a storage media image."""
        parser = ntfs.NTFSUsnJrnlParser()

        test_file_path = self._GetTestFilePath(["usnjrnl.qcow2"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        qcow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=os_path_spec
        )
        volume_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK_PARTITION,
            location="/p1",
            part_index=2,
            start_offset=0x00007E00,
            parent=qcow_path_spec,
        )

        # To be able to ignore the sparse data ranges the UsnJrnl parser
        # requires to read directly from the volume.
        storage_writer = self._ParseFileByPathSpec(volume_path_spec, parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "fs:ntfs:usn_change",
            "filename": "Nieuw - Tekstdocument.txt",
            "file_reference": 0x100000000001E,
            "parent_file_reference": 0x5000000000005,
            "update_reason_flags": 0x00000100,
            "update_time": "2015-11-30T21:15:27.2031250+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testUsnJrnlErrorHandling(self):
        """Tests error handling in NTFSUsnJrnlParser."""
        parser = ntfs.NTFSUsnJrnlParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # pylint: disable=protected-access
        self.assertIsNone(parser._GetDateTime(0))

        # Empty journal handle returns immediately.
        parser._ParseUSNChangeJournal(parser_mediator, None)

        # Truncated USN record and unsupported V3 record produce warnings and
        # continue to subsequent valid V2 records.
        usn_v3_record = struct.pack("<IHH", 76, 3, 0) + b"\x00" * 68
        usn_record_data = (
            struct.pack(
                "<IHHQQQQIIIIHH",
                62,
                2,
                0,
                1,
                5,
                10,
                0,
                0x100,
                0,
                0,
                0x20,
                2,
                60,
            )
            + b"\x00\xd8"
        )
        usn_records = iter([b"short", usn_v3_record, usn_record_data, b""])
        offsets = iter([5, 81, 143])
        mixed_journal = types.SimpleNamespace(
            read_usn_record=lambda: next(usn_records),
            get_offset=lambda: next(offsets),
        )
        parser._ParseUSNChangeJournal(parser_mediator, mixed_journal)

        # ParseFileObject with invalid volume produces warning.
        parser.ParseFileObject(
            parser_mediator, self._CreateFileObject("UsnJrnl", b"not ntfs")
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        # Offset must point to the start of the 62-byte record (143 - 62 = 81).
        self.assertEqual(event_data.offset, 81)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 4)


if __name__ == "__main__":
    unittest.main()
