#!/usr/bin/env python3
"""Tests for the NTFS metadata file parser."""

import io
import struct
import types
import unittest

import pyfsntfs

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

from plaso.lib import errors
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


class TestFailingFileObject(io.BytesIO):
    """File-like object that fails to read data past a specific offset."""

    def __init__(self, data, failure_offset, raise_error=True):
        """Initializes a failing file-like object.

        Args:
          data (bytes): data of the file-like object.
          failure_offset (int): offset past which data cannot be read.
          raise_error (Optional[bool]): True if reading past the failure offset
              should raise OSError, False if it should return less data.
        """
        super().__init__(data)
        self._failure_offset = failure_offset
        self._raise_error = raise_error
        self._size = len(data)

    # pylint: disable=invalid-name

    def get_size(self):
        """Retrieves the size of the file-like object.

        Returns:
          int: size of the file-like object.
        """
        return self._size

    def read(self, size=-1):
        """Reads data at the current offset.

        Args:
          size (Optional[int]): number of bytes to read, where -1 is all
              remaining data.

        Returns:
          bytes: data read.

        Raises:
          OSError: if data past the failure offset is read.
        """
        available_size = max(0, self._failure_offset - self.tell())
        if size < 0 or size > available_size:
            if self._raise_error:
                raise OSError("read error")

            size = available_size

        return super().read(size)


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

    def _CreateUSNRecordV3(self, usn_record_data):
        """Creates an USN_RECORD_V3 from an USN_RECORD_V2.

        Args:
          usn_record_data (bytes): USN_RECORD_V2 data.

        Returns:
          bytes: USN_RECORD_V3 data.
        """
        file_reference, parent_file_reference = struct.unpack(
            "<QQ", usn_record_data[8:24]
        )
        name_size, name_offset = struct.unpack("<HH", usn_record_data[56:60])
        name_data = usn_record_data[name_offset : name_offset + name_size]

        # The header of an USN_RECORD_V3 consists of: RecordLength, MajorVersion,
        # MinorVersion, FileReferenceNumber and ParentFileReferenceNumber as
        # FILE_ID_128, followed by Usn, TimeStamp, Reason, SourceInfo, SecurityId
        # and FileAttributes, which are the same as in an USN_RECORD_V2, and
        # FileNameLength and FileNameOffset.
        usn_record_size = 76 + name_size
        padding_size = -usn_record_size % 8
        return b"".join(
            [
                struct.pack("<IHH", usn_record_size + padding_size, 3, 0),
                file_reference.to_bytes(16, "little"),
                parent_file_reference.to_bytes(16, "little"),
                usn_record_data[24:56],
                struct.pack("<HH", name_size, 76),
                name_data,
                bytes(padding_size),
            ]
        )

    def _CreateUSNRecordV4(self, usn_record_data):
        """Creates an USN_RECORD_V4 from an USN_RECORD_V2.

        Args:
          usn_record_data (bytes): USN_RECORD_V2 data.

        Returns:
          bytes: USN_RECORD_V4 data.
        """
        file_reference, parent_file_reference, update_sequence_number = struct.unpack(
            "<QQQ", usn_record_data[8:32]
        )
        update_reason_flags, update_source_flags = struct.unpack(
            "<II", usn_record_data[40:48]
        )
        # The header of an USN_RECORD_V4 consists of: RecordLength, MajorVersion,
        # MinorVersion, FileReferenceNumber and ParentFileReferenceNumber as
        # FILE_ID_128, followed by Usn, Reason, SourceInfo, RemainingExtents,
        # NumberOfExtents and ExtentSize. An USN_RECORD_EXTENT consists of:
        # Offset and Length.
        return b"".join(
            [
                struct.pack("<IHH", 80, 4, 0),
                file_reference.to_bytes(16, "little"),
                parent_file_reference.to_bytes(16, "little"),
                struct.pack(
                    "<QIIIHH",
                    update_sequence_number,
                    update_reason_flags,
                    update_source_flags,
                    0,
                    1,
                    16,
                ),
                struct.pack("<qq", 0, 4096),
            ]
        )

    def _ReadTestFileData(self, path_segments):
        """Reads the data of a test file.

        Args:
          path_segments (list[str]): path segments inside the test data directory.

        Returns:
          bytes: data of the test file.
        """
        test_file_path = self._GetTestFilePath(path_segments)
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            return file_object.read()

    def _ReadUSNRecords(self, usn_records_data):
        """Reads the USN records from USN records data.

        Args:
          usn_records_data (bytes): data of consecutive USN records.

        Returns:
          list[bytes]: data of the individual USN records.
        """
        usn_records = []
        data_offset = 0
        while data_offset < len(usn_records_data):
            (usn_record_size,) = struct.unpack(
                "<I", usn_records_data[data_offset : data_offset + 4]
            )
            usn_records.append(
                usn_records_data[data_offset : data_offset + usn_record_size]
            )
            data_offset += usn_record_size

        return usn_records

    def testParseExportedDataStream(self):
        """Tests the Parse function on an exported $UsnJrnl:$J data stream."""
        parser = ntfs.NTFSUsnJrnlParser()
        storage_writer = self._ParseFile(["UsnJrnl.raw"], parser)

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
            "offset": 0,
            "parent_file_reference": 0x5000000000005,
            "update_reason_flags": 0x00000100,
            "update_time": "2015-11-30T21:15:27.2031250+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseExportedDataStreamWithSparseRanges(self):
        """Tests the Parse function on an exported data stream with sparse ranges."""
        parser = ntfs.NTFSUsnJrnlParser()

        usn_records_data = self._ReadTestFileData(["UsnJrnl.raw"])

        # A sparse range of an exported $UsnJrnl:$J data stream is stored as
        # a zero-byte filled range.
        test_data = b"".join(
            [bytes(0x22000), usn_records_data, bytes(0x1000 - len(usn_records_data))]
        )
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, {"offset": 0x22000})

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 18)
        self.CheckEventData(event_data, {"offset": 0x22680})

        # Test with an unsupported USN record after the supported USN records.
        unsupported_usn_record_data = b"".join(
            [b"\x40\x00\x00\x00\x05\x00\x00\x00", bytes(56)]
        )
        test_data = b"".join([usn_records_data, unsupported_usn_record_data])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

    def testParseExportedDataStreamWithReadError(self):
        """Tests the Parse function on a data stream that cannot be fully read."""
        parser = ntfs.NTFSUsnJrnlParser()

        usn_records_data = self._ReadTestFileData(["UsnJrnl.raw"])
        sparse_data = b"".join([usn_records_data, bytes(0x20000), usn_records_data])

        # Test with a failure within the 12th USN record and with a failure
        # within a sparse range.
        for test_data, failure_offset, expected_number_of_event_data in (
            (usn_records_data, 1000, 11),
            (sparse_data, len(usn_records_data) + 0x10000, 19),
        ):
            for raise_error in (False, True):
                file_object = TestFailingFileObject(
                    test_data, failure_offset, raise_error=raise_error
                )

                storage_writer = self._CreateStorageWriter()
                parser_mediator = self._CreateParserMediator(storage_writer)

                parser.Parse(parser_mediator, file_object)

                number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                    "event_data"
                )
                self.assertEqual(number_of_event_data, expected_number_of_event_data)

                number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                    "extraction_warning"
                )
                self.assertEqual(number_of_warnings, 1)

    def testParseExportedDataStreamWithMaximumRecordSize(self):
        """Tests the Parse function on an USN record of the maximum size."""
        parser = ntfs.NTFSUsnJrnlParser()

        usn_records_data = self._ReadTestFileData(["UsnJrnl.raw"])
        usn_record_data = self._ReadUSNRecords(usn_records_data)[0]

        test_data = b"".join(
            [
                struct.pack("<I", 4096),
                usn_record_data[4:],
                bytes(4096 - len(usn_record_data)),
                usn_records_data,
            ]
        )
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 20)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test with a record size that exceeds the maximum.
        test_data = b"".join([struct.pack("<I", 4104), test_data[4:]])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

    def testParseExportedDataStreamWithTruncatedRecord(self):
        """Tests the Parse function on a data stream that ends within a record."""
        parser = ntfs.NTFSUsnJrnlParser()

        usn_records_data = self._ReadTestFileData(["UsnJrnl.raw"])

        test_data = b"".join([usn_records_data, usn_records_data[:16]])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        # Test that parsing stops when the parser mediator signals abort.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator.SignalAbort()

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

    def testParseExportedDataStreamWithVersion3(self):
        """Tests the Parse function on a data stream with version 3 USN records."""
        parser = ntfs.NTFSUsnJrnlParser()

        usn_records_data = self._ReadTestFileData(["UsnJrnl.raw"])
        usn_records = self._ReadUSNRecords(usn_records_data)
        self.assertEqual(len(usn_records), 19)

        file_object = self._CreateFileObject("UsnJrnl.raw", usn_records_data)

        expected_storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(expected_storage_writer)

        parser.Parse(parser_mediator, file_object)

        test_data = b"".join(
            [self._CreateUSNRecordV3(usn_record) for usn_record in usn_records]
        )
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "fs:ntfs:usn_change",
            "file_attribute_flags": 0x00000020,
            "filename": "Nieuw - Tekstdocument.txt",
            "file_reference": 0x100000000001E,
            "offset": 0,
            "parent_file_reference": 0x5000000000005,
            "update_reason_flags": 0x00000100,
            "update_sequence_number": 0,
            "update_source_flags": 0,
            "update_time": "2015-11-30T21:15:27.2031250+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # The version 3 USN records are 16 bytes larger than the version 2
        # USN records they were created from.
        for index in range(19):
            expected_event_data = expected_storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            expected_event_values = expected_event_data.CopyToDict()
            expected_event_values["offset"] += index * 16
            expected_event_values["update_time"] = (
                expected_event_data.update_time.CopyToDateTimeStringISO8601()
            )
            del expected_event_values["_event_values_hash"]

            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)

        # Test with a name offset that is larger than the header size.
        usn_record_data = self._CreateUSNRecordV3(usn_records[0])
        test_data = b"".join(
            [
                b"\x88\x00\x00\x00",
                usn_record_data[4:74],
                b"\x50\x00",
                bytes(4),
                usn_record_data[76:],
                bytes(4),
            ]
        )
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, {"filename": "Nieuw - Tekstdocument.txt"})

        # Test with a file identifier that is not a 64-bit NTFS file reference.
        test_data = b"".join(
            [self._CreateUSNRecordV3(usn_record) for usn_record in usn_records]
        )
        test_data = b"".join([test_data[:16], b"\x01", test_data[17:]])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, {"file_reference": (1 << 64) | 0x100000000001E})

    def testParseExportedDataStreamWithMixedVersions(self):
        """Tests the Parse function on a data stream with mixed USN records."""
        parser = ntfs.NTFSUsnJrnlParser()

        usn_records_data = self._ReadTestFileData(["UsnJrnl.raw"])
        usn_records = self._ReadUSNRecords(usn_records_data)

        # Test with alternating version 2 and 3 USN records, where every
        # version 3 USN record is preceded by a version 4 USN record.
        mixed_usn_records = []
        for index, usn_record in enumerate(usn_records):
            if index % 2:
                mixed_usn_records.append(self._CreateUSNRecordV4(usn_record))
                usn_record = self._CreateUSNRecordV3(usn_record)

            mixed_usn_records.append(usn_record)

        file_object = self._CreateFileObject("UsnJrnl.raw", b"".join(mixed_usn_records))

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "filename": "Nieuw - Tekstdocument.txt",
            "file_reference": 0x100000000001E,
            "offset": len(usn_records[0]) + 80,
            "parent_file_reference": 0x5000000000005,
            "update_reason_flags": 0x80000100,
            "update_time": "2015-11-30T21:15:27.2187500+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Test with a version 4 USN record before the version 2 USN records.
        test_data = b"".join(
            [self._CreateUSNRecordV4(usn_records[0]), usn_records_data]
        )
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, {"offset": 80})

        # Test with an unsupported major version in between supported USN
        # records, after which parsing continues at the next journal block.
        usn_records_data_size = sum(len(usn_record) for usn_record in usn_records[:3])
        test_data = b"".join(
            [
                usn_records_data[:usn_records_data_size],
                b"\x40\x00\x00\x00\x05\x00\x00\x00",
                bytes(0x1000 - usn_records_data_size - 8),
                usn_records_data[usn_records_data_size:],
            ]
        )
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, {"offset": 0x1000})

    def testParseExportedDataStreamWithUnsupportedName(self):
        """Tests the Parse function on a name that is not valid UTF-16."""
        parser = ntfs.NTFSUsnJrnlParser()

        usn_records_data = self._ReadTestFileData(["UsnJrnl.raw"])

        # Replace the first character of the name with an unpaired surrogate.
        test_data = b"".join(
            [usn_records_data[:0x3C], b"\x00\xd8", usn_records_data[0x3E:]]
        )
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(
            event_data, {"filename": "\\x00\\xd8ieuw - Tekstdocument.txt"}
        )

    def testParseExportedDataStreamWithNearMisses(self):
        """Tests the Parse function on data that is not a $UsnJrnl:$J data stream."""
        parser = ntfs.NTFSUsnJrnlParser()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Test with a NTFS $MFT metadata file.
        test_data = self._ReadTestFileData(["MFT"])
        file_object = self._CreateFileObject("MFT", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Test with text data.
        test_data = b"".join([b"This is not an USN change journal.\n", bytes(64)])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        usn_records_data = self._ReadTestFileData(["UsnJrnl.raw"])

        # Test with an unsupported major version.
        test_data = b"".join([usn_records_data[:4], b"\x05\x00", usn_records_data[6:]])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Test with a version 3 USN record with a name offset that is too small.
        usn_records = self._ReadUSNRecords(usn_records_data)
        usn_record_data = self._CreateUSNRecordV3(usn_records[0])
        test_data = b"".join([usn_record_data[:74], b"\x3c\x00", usn_record_data[76:]])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Test with a name that exceeds the record.
        test_data = b"".join(
            [usn_records_data[:56], b"\x36\x00", usn_records_data[58:]]
        )
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Test with a version 4 USN record with extents that exceed the record.
        usn_record_data = self._CreateUSNRecordV4(usn_records[0])
        test_data = b"".join([usn_record_data[:60], b"\x02\x00", usn_record_data[62:]])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Test with a record size that is not a multiple of 8.
        test_data = b"".join([b"\x71\x00\x00\x00", usn_records_data[4:]])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Test with a record size that exceeds the data.
        test_data = usn_records_data[:100]
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Test with a zero record size and a non-zero major version.
        test_data = b"".join([bytes(8), b"\x00\x00\x00\x00\x02\x00\x00\x00", bytes(56)])
        file_object = self._CreateFileObject("UsnJrnl.raw", test_data)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Test with data too small to contain an USN record.
        file_object = self._CreateFileObject("UsnJrnl.raw", b"not ntfs")

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Test with data too small to contain a signature.
        file_object = self._CreateFileObject("UsnJrnl.raw", b"")

        parser.Parse(parser_mediator, file_object)

        # Test with zero-byte filled data only.
        file_object = self._CreateFileObject("UsnJrnl.raw", bytes(0x1000))

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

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
        test_data = b"".join([bytes(3), b"NTFS    ", bytes(501)])
        parser.ParseFileObject(
            parser_mediator, self._CreateFileObject("UsnJrnl", test_data)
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
