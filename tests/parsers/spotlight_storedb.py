#!/usr/bin/env python3
"""Tests for the Apple Spotlight store database parser."""

import contextlib
import io
import os
import struct
import types
import unittest

from dfvfs.helpers import fake_file_system_builder
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.path import fake_path_spec
from dtfabric import errors as dtfabric_errors

from plaso.lib import errors
from plaso.parsers import spotlight_storedb

from tests import test_lib as shared_test_lib
from tests.parsers import test_lib


@contextlib.contextmanager
def _OverrideAttribute(target, attribute_name, value):
    """Temporarily overrides an attribute on an object."""
    original_value = getattr(target, attribute_name)
    setattr(target, attribute_name, value)
    try:
        yield
    finally:
        setattr(target, attribute_name, original_value)


def _MakeConstantCallable(value):
    """Creates a callable that ignores its arguments and returns value."""

    def _Constant(*unused_args, **unused_kwargs):
        return value

    return _Constant


class _FailingDataTypeMap:
    """Data type map stub that raises dtfabric MappingError."""

    def MapByteStream(self, *unused_args, **unused_kwargs):
        """Raises MappingError."""
        raise dtfabric_errors.MappingError("error")


class SpotlightStreamsMapFilesTest(shared_test_lib.BaseTestCase):
    """Tests for Spotlight streams map helper file classes."""

    # pylint: disable=protected-access

    def testBaseSpotlightFileOpenCloseErrors(self):
        """Tests BaseSpotlightFile Open and Close error handling."""
        header_file = spotlight_storedb.SpotlightStreamsMapHeaderFile()
        with self.assertRaises(OSError):
            header_file.Close()

        header_data = b"\x00PataD\x00\x00" + struct.pack("<12I", *([0] * 12))
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/dbStr-1.map.header", header_data)
        file_entry = file_system_builder.file_system.GetFileEntryByPathSpec(
            fake_path_spec.FakePathSpec(location="/dbStr-1.map.header")
        )
        header_file.Open(file_entry)

        with self.assertRaises(OSError):
            header_file.Open(file_entry)

        header_file.Close()

    def testStreamsMapDataFileReadVariableSizeInteger(self):
        """Tests SpotlightStreamsMapDataFile._ReadVariableSizeInteger."""
        data_file = spotlight_storedb.SpotlightStreamsMapDataFile(0, [])

        self.assertEqual(data_file._ReadVariableSizeInteger(b"\x42"), (0x42, 1))
        self.assertEqual(data_file._ReadVariableSizeInteger(b"\x81\x23"), (0x0123, 2))
        self.assertEqual(
            data_file._ReadVariableSizeInteger(b"\xf8\x01\x02\x03\x04\x05"),
            (0x0102030405, 6),
        )

    def testStreamsMapOffsetsFileReadError(self):
        """Tests SpotlightStreamsMapOffsetsFile raises ParseError on mapping error."""
        offsets_file = spotlight_storedb.SpotlightStreamsMapOffsetsFile(16, 4)
        failing_map = _FailingDataTypeMap()
        with _OverrideAttribute(
            offsets_file, "_GetDataTypeMap", _MakeConstantCallable(failing_map)
        ):
            with self.assertRaises(errors.ParseError):
                offsets_file.ReadFileObject(io.BytesIO(b"\x00" * 16))


class SpotlightStoreDatabaseParserTest(test_lib.ParserTestCase):
    """Tests for the Apple Spotlight store database parser."""

    # pylint: disable=protected-access

    def testReadMapPagesWithZeroPageSize(self):
        """Tests the _ReadMapPages function stops on a zero map page size.

        A map page header with a page_size of 0 does not advance the map offset, which
        previously caused _ReadMapPages to loop without terminating.
        """
        # Map page header: signature "1mbd", page_size=0, number_of_map_values=0
        # and two unused uint32 values.
        map_page_data = b"1mbd" + struct.pack("<4I", 0, 0, 0, 0)

        file_object = io.BytesIO(map_page_data)

        parser = spotlight_storedb.SpotlightStoreDatabaseParser()
        parser._map_values = []

        with self.assertRaises(errors.ParseError):
            parser._ReadMapPages(file_object, 0, len(map_page_data))

    def testReadPropertyPagesWithSelfReferencingBlock(self):
        """Tests the _ReadPropertyPages function stops on a self-referencing block.

        A property page whose next block number refers back to the same page previously
        caused _ReadPropertyPages to loop without terminating.
        """
        # Property page header at block 1 (offset 0x1000): signature "2pbd",
        # page_size=32, used_page_size=0, property_table_type=0x41 and an unused
        # uncompressed_page_size, followed by a property values header whose
        # next_block_number refers back to block 1.
        property_page_data = b"2pbd" + struct.pack("<4I", 32, 0, 0x00000041, 0)
        property_page_data += struct.pack("<IQ", 1, 0)

        file_object = io.BytesIO(b"\x00" * 0x1000 + property_page_data)

        parser = spotlight_storedb.SpotlightStoreDatabaseParser()

        with self.assertRaises(errors.ParseError):
            parser._ReadPropertyPages(file_object, 1, {})

    def testParse(self):
        """Tests the Parse function."""
        test_file_path = os.path.join(
            shared_test_lib.TEST_DATA_PATH, "spotlight.10.13.dmg"
        )
        test_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        test_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_MODI, parent=test_path_spec
        )
        test_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_GPT, location="/p1", parent=test_path_spec
        )
        test_file_path = (
            "/.Spotlight-V100/Store-V2/D980C3E8-1007-4F67-9911-9143A0B3427A/"
            ".store.db"
        )
        test_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_HFS,
            location=test_file_path,
            parent=test_path_spec,
        )
        parser = spotlight_storedb.SpotlightStoreDatabaseParser()
        storage_writer = self._ParseFileByPathSpec(test_path_spec, parser)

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
            "added_time": "2023-06-22T18:34:06.000000+00:00",
            "attribute_change_time": None,
            "content_creation_time": "2023-06-22T18:34:06.000000+00:00",
            "content_modification_time": "2023-06-22T18:34:06.000000+00:00",
            "content_type": "public.data",
            "creation_time": "2023-06-22T18:34:06.000000+00:00",
            "data_type": "spotlight:metadata_item",
            "downloaded_time": None,
            "file_system_identifier": 20,
            "filename": "LICENSE",
            "kind": "Unknown document",
            "modification_time": "2023-06-22T18:34:06.000000+00:00",
            "parent_file_system_identifier": 2,
            "purchase_time": None,
            "snapshot_times": None,
            "update_time": "2023-06-22T18:34:08.287881+00:00",
            "used_times": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithLZ4CompressedPage(self):
        """Tests the Parse function on a file with a LZ4 compressed page."""
        parser = spotlight_storedb.SpotlightStoreDatabaseParser()
        storage_writer = self._ParseFile(["859631-store.db"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1848)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "added_time": None,
            "attribute_change_time": None,
            "content_creation_time": None,
            "content_modification_time": None,
            "content_type": None,
            "creation_time": None,
            "data_type": "spotlight:metadata_item",
            "downloaded_time": None,
            "file_system_identifier": None,
            "filename": None,
            "kind": None,
            "modification_time": None,
            "purchase_time": None,
            "snapshot_times": None,
            "update_time": "2019-09-17T09:22:07.536585+00:00",
            "used_times": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithStreamsMap(self):
        """Tests the Parse function on a database that uses a streams map."""
        test_file_path = os.path.join(
            shared_test_lib.TEST_DATA_PATH, "spotlight.12.dmg"
        )
        test_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        test_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_MODI, parent=test_path_spec
        )
        test_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_GPT, location="/p1", parent=test_path_spec
        )
        test_file_path = (
            "/.Spotlight-V100/Store-V2/B8A60235-5AE9-4A1A-9004-3F40B6FF4C28/"
            ".store.db"
        )
        test_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_HFS,
            location=test_file_path,
            parent=test_path_spec,
        )
        parser = spotlight_storedb.SpotlightStoreDatabaseParser()
        storage_writer = self._ParseFileByPathSpec(test_path_spec, parser)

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
            "added_time": "2023-06-20T05:10:24.000000+00:00",
            "attribute_change_time": None,
            "content_creation_time": "2023-06-20T05:10:24.000000+00:00",
            "content_modification_time": "2023-06-20T05:10:24.000000+00:00",
            "content_type": "public.data",
            "creation_time": "2023-06-20T05:10:24.000000+00:00",
            "data_type": "spotlight:metadata_item",
            "downloaded_time": None,
            "file_system_identifier": 18,
            "filename": "LICENSE",
            "kind": "Document",
            "modification_time": "2023-06-20T05:10:24.000000+00:00",
            "parent_file_system_identifier": 2,
            "purchase_time": None,
            "snapshot_times": None,
            "update_time": "2023-06-21T03:42:12.717812+00:00",
            "used_times": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testDecompressLZ4EdgeCases(self):
        """Tests _DecompressLZ4Block and _DecompressLZ4PageData edge cases."""
        parser = spotlight_storedb.SpotlightStoreDatabaseParser()

        # MappingError when reading LZ4 block header.
        failing_map = _FailingDataTypeMap()
        with _OverrideAttribute(
            parser, "_GetDataTypeMap", _MakeConstantCallable(failing_map)
        ):
            with self.assertRaises(errors.ParseError):
                parser._DecompressLZ4Block(0, b"bv4", None)

        # Uncompressed bv4- block.
        uncompressed_block = b"bv4-" + struct.pack("<I", 4) + b"TEST"
        data, bytes_read = parser._DecompressLZ4Block(0, uncompressed_block, None)
        self.assertEqual(data, b"TEST")
        self.assertEqual(bytes_read, 12)

        # Unsupported LZ4 block signature.
        with self.assertRaises(errors.ParseError):
            parser._DecompressLZ4Block(0, b"XXXX" + b"\x00" * 8, None)

        # Missing bv4$ end-of-page marker.
        with self.assertRaises(errors.ParseError):
            parser._DecompressLZ4PageData(uncompressed_block, 0)

    def testMetadataItemAndAttributeHelpers(self):
        """Tests metadata item snapshot/sequence values and attribute value readers."""
        parser = spotlight_storedb.SpotlightStoreDatabaseParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Sequence value in _GetDateTimeMetadataItemValue and snapshot times.
        metadata_item = spotlight_storedb.SpotlightStoreMetadataItem()
        metadata_item.identifier = 2
        metadata_item.parent_identifier = 1
        for key, value in (
            ("_kTimeMachineOldestSnapshot", [100.0]),
            ("_kTimeMachineNewestSnapshot", 200.0),
        ):
            attr = spotlight_storedb.SpotlightStoreMetadataAttribute()
            attr.key = key
            attr.value = value
            metadata_item.attributes[key] = attr

        parser._ParseMetadataItem(parser_mediator, metadata_item)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(len(event_data.snapshot_times), 2)

        # _ReadMetadataAttribute with None, byte (0x08), float32 (0x09), unknown (0x01).
        self.assertEqual(parser._ReadMetadataAttribute(None, b""), (None, 0))

        byte_type = types.SimpleNamespace(
            value_type=0x08, property_type=0x00, key_name="b1"
        )
        attr, size = parser._ReadMetadataAttribute(byte_type, b"\x2a")
        self.assertEqual(attr.value, 0x2A)
        self.assertEqual(size, 1)

        byte_arr_type = types.SimpleNamespace(
            value_type=0x08, property_type=0x02, key_name="b2"
        )
        attr, size = parser._ReadMetadataAttribute(byte_arr_type, b"\x02\x01\x02")
        self.assertEqual(list(attr.value), [1, 2])
        self.assertEqual(size, 3)

        failing_map = _FailingDataTypeMap()
        with _OverrideAttribute(
            parser, "_GetDataTypeMap", _MakeConstantCallable(failing_map)
        ):
            with self.assertRaises(errors.ParseError):
                parser._ReadMetadataAttributeByteValue(0x02, b"\x02\x01\x02")

            with self.assertRaises(errors.ParseError):
                parser._ReadMetadataAttributeFloat32Value(0x00, b"\x00" * 4)

            with self.assertRaises(errors.ParseError):
                parser._ReadMetadataAttributeFloat64Value(0x00, b"\x00" * 8)

            with self.assertRaises(errors.ParseError):
                parser._ReadMetadataAttributeStringValue(0x00, b"\x04abc\x00")

        f32_type = types.SimpleNamespace(
            value_type=0x09, property_type=0x00, key_name="f1"
        )
        attr, size = parser._ReadMetadataAttribute(f32_type, struct.pack("<f", 1.5))
        self.assertAlmostEqual(attr.value, 1.5)
        self.assertEqual(size, 4)

        f32_arr_type = types.SimpleNamespace(
            value_type=0x09, property_type=0x02, key_name="f2"
        )
        attr, size = parser._ReadMetadataAttribute(
            f32_arr_type, b"\x04" + struct.pack("<f", 2.5)
        )
        self.assertEqual(len(attr.value), 1)
        self.assertEqual(size, 5)

        unknown_type = types.SimpleNamespace(
            value_type=0x01, property_type=0x00, key_name="u1"
        )
        attr, size = parser._ReadMetadataAttribute(unknown_type, b"\x00")
        self.assertIsNone(attr.value)
        self.assertEqual(size, 0)

        # _ReadMetadataAttributeVariableSizeIntegerValue array branch.
        values, size = parser._ReadMetadataAttributeVariableSizeIntegerValue(
            0x02, b"\x02\x05\x06"
        )
        self.assertEqual(values, [2, 5])
        self.assertEqual(size, 3)

    def testPageAndStreamsMapErrorHandling(self):
        """Tests error handling in record, index, property, and streams map readers."""
        parser = spotlight_storedb.SpotlightStoreDatabaseParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        failing_map = _FailingDataTypeMap()
        return_failing_map = _MakeConstantCallable(failing_map)

        # _ReadRecordHeader mapping error.
        with _OverrideAttribute(parser, "_GetDataTypeMap", return_failing_map):
            with self.assertRaises(errors.ParseError):
                parser._ReadRecordHeader(b"\x01\x02\x03\x04", 0)

        # _ParseRecord catches ParseError from _ReadMetadataAttribute and warns.
        parser._metadata_types = {
            1: types.SimpleNamespace(
                value_type=0x08, property_type=0x02, key_name="bad"
            )
        }
        record_body = bytes([2, 0, 1, 1, 1, 1, 2, 0x01, 0x02])
        record_data = struct.pack("<I", 4 + len(record_body)) + record_body

        def _FailingReadMetadataAttribute(*unused_args, **unused_kwargs):
            raise errors.ParseError("bad attr")

        with _OverrideAttribute(
            parser, "_ReadMetadataAttribute", _FailingReadMetadataAttribute
        ):
            parser._ParseRecord(parser_mediator, record_data, 0)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # _ReadIndexPageValues: mapping errors on property_value81 and index_values.
        page_header = types.SimpleNamespace(used_page_size=40, property_table_type=0x81)
        with _OverrideAttribute(parser, "_GetDataTypeMap", return_failing_map):
            with self.assertRaises(errors.ParseError):
                parser._ReadIndexPageValues(page_header, b"\x00" * 20, {})

        real_val81_map = parser._GetDataTypeMap("spotlight_store_db_property_value81")
        data_type_maps = iter([real_val81_map, failing_map])

        def _NextDataTypeMap(unused_name):
            return next(data_type_maps)

        with _OverrideAttribute(parser, "_GetDataTypeMap", _NextDataTypeMap):
            index_page_data = (
                b"\x00" * 12 + struct.pack("<I", 1) + b"\x04\x00\x00\x00\x00"
            )
            with self.assertRaises(errors.ParseError):
                parser._ReadIndexPageValues(page_header, index_page_data, {})

        # _ReadIndexStreamsMap mapping error.
        with _OverrideAttribute(
            parser,
            "_ReadStreamsMap",
            _MakeConstantCallable([b"", b"\x00\x04\x01\x02\x03\x04"]),
        ):
            with _OverrideAttribute(parser, "_GetDataTypeMap", return_failing_map):
                with self.assertRaises(errors.ParseError):
                    parser._ReadIndexStreamsMap(None, 4, {})

        # _ReadMetadataAttributePageValues: unknown table type & mapping error.
        other_header = types.SimpleNamespace(
            used_page_size=32, property_table_type=0x99
        )
        parser._ReadMetadataAttributePageValues(other_header, b"\x00" * 32, {})

        bad_attr_header = types.SimpleNamespace(
            used_page_size=40, property_table_type=0x11
        )
        with _OverrideAttribute(parser, "_GetDataTypeMap", return_failing_map):
            with self.assertRaises(errors.ParseError):
                parser._ReadMetadataAttributePageValues(
                    bad_attr_header, b"\x00" * 20, {}
                )

        # _ReadMetadataAttributeStreamsMap: unknown map number, remnant skip, map error.
        with _OverrideAttribute(
            parser, "_ReadStreamsMap", _MakeConstantCallable([b""])
        ):
            parser._ReadMetadataAttributeStreamsMap(None, 3, {})

        with _OverrideAttribute(
            parser, "_ReadStreamsMap", _MakeConstantCallable([b"", b"\x05\x01"])
        ):
            parser._ReadMetadataAttributeStreamsMap(None, 1, {})

        with _OverrideAttribute(
            parser, "_ReadStreamsMap", _MakeConstantCallable([b"", b"\x02\x01\x02"])
        ):
            with _OverrideAttribute(parser, "_GetDataTypeMap", return_failing_map):
                with self.assertRaises(errors.ParseError):
                    parser._ReadMetadataAttributeStreamsMap(None, 1, {})

        # _ReadPropertyPage unsupported property_table_type.
        bad_prop_page = b"2pbd" + struct.pack("<4I", 32, 0, 0x00000099, 0)
        with self.assertRaises(errors.ParseError):
            parser._ReadPropertyPage(io.BytesIO(bad_prop_page), 0, {})

        # _ReadRecordPage unsupported property_table_type and unsupported compression.
        with self.assertRaises(errors.ParseError):
            parser._ReadRecordPage(io.BytesIO(bad_prop_page), 0)

        bad_comp_page = (
            b"2pbd" + struct.pack("<4I", 24, 0, 0x00000009, 100) + b"\x00" * 4
        )
        with self.assertRaises(errors.ParseError):
            parser._ReadRecordPage(io.BytesIO(bad_comp_page), 0)

    def testParseFileEntryErrors(self):
        """Tests ParseFileEntry error paths (WrongParser and extraction warnings)."""
        parser = spotlight_storedb.SpotlightStoreDatabaseParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()

        # Invalid file header raises WrongParser.
        file_system_builder.AddFile("/invalid.db", b"invalid header")
        invalid_entry = file_system_builder.file_system.GetFileEntryByPathSpec(
            fake_path_spec.FakePathSpec(location="/invalid.db")
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileEntry(parser_mediator, invalid_entry)

        # Valid file header with invalid map page produces extraction warning.
        header = (
            b"8tsd"
            + struct.pack(
                "<17I",
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0x1000,
                32,
                0x1000,
                1,
                1,
                1,
                1,
                1,
                0,
            )
            + (b"\x00" * 512)
        )
        bad_map = b"1mbd" + struct.pack("<4I", 0, 0, 0, 0)
        db_bytes = header.ljust(0x1000, b"\x00") + bad_map
        file_system_builder.AddFile("/bad_map.db", db_bytes)
        bad_map_entry = file_system_builder.file_system.GetFileEntryByPathSpec(
            fake_path_spec.FakePathSpec(location="/bad_map.db")
        )
        parser.ParseFileEntry(parser_mediator, bad_map_entry)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Valid header + valid map page pointing to invalid record page at block 2.
        header2 = (
            b"8tsd"
            + struct.pack(
                "<17I",
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0x1000,
                36,
                0x1000,
                3,
                3,
                3,
                3,
                3,
                0,
            )
            + (b"\x00" * 512)
        )
        good_map = (
            b"1mbd" + struct.pack("<4I", 36, 1, 0, 0) + struct.pack("<QII", 0, 2, 0)
        )
        bad_record_page = b"2pbd" + struct.pack("<4I", 32, 0, 0x00000099, 0)
        empty_prop_page = (
            b"2pbd"
            + struct.pack("<4I", 32, 0, 0x00000041, 0)
            + struct.pack("<IQ", 0, 0)
        )
        db_bytes2 = (
            header2.ljust(0x1000, b"\x00")
            + good_map.ljust(0x1000, b"\x00")
            + bad_record_page.ljust(0x1000, b"\x00")
            + empty_prop_page
        )
        file_system_builder.AddFile("/bad_record.db", db_bytes2)
        bad_record_entry = file_system_builder.file_system.GetFileEntryByPathSpec(
            fake_path_spec.FakePathSpec(location="/bad_record.db")
        )
        parser.ParseFileEntry(parser_mediator, bad_record_entry)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )

    def testGetFormatSpecification(self):
        """Tests the GetFormatSpecification function."""
        format_specification = (
            spotlight_storedb.SpotlightStoreDatabaseParser.GetFormatSpecification()
        )
        self.assertIsNotNone(format_specification)


if __name__ == "__main__":
    unittest.main()
