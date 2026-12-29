#!/usr/bin/env python3
"""Tests for Java Cache IDX file parser."""

import struct
import unittest

from plaso.lib import errors
from plaso.parsers import java_idx

from tests.parsers import test_lib


class _TestJavaIDXParser(java_idx.JavaIDXParser):
    """Test Java IDX parser that allows an unsupported format version."""

    _SUPPORTED_FORMAT_VERSIONS = (602, 603, 604, 605, 999)


class IDXTest(test_lib.ParserTestCase):
    """Tests for Java Cache IDX file parser."""

    def testParse602(self):
        """Tests the Parse function on a version 602 IDX file."""
        parser = java_idx.JavaIDXParser()
        storage_writer = self._ParseFile(["java_602.idx"], parser)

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
            "data_type": "java:download:idx",
            "downloaded_time": "2010-05-05T03:52:31+00:00",
            "modification_time": "2010-05-05T01:34:19.720+00:00",
            "idx_version": 602,
            "url": "http://www.gxxxxx.com/a/java/xxz.jar",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParse605(self):
        """Tests the Parse function on a version 605 IDX file."""
        parser = java_idx.JavaIDXParser()
        storage_writer = self._ParseFile(["java.idx"], parser)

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
            "data_type": "java:download:idx",
            "downloaded_time": "2013-01-13T16:22:01+00:00",
            "modification_time": "2001-07-26T05:00:00.000+00:00",
            "idx_version": 605,
            "ip_address": "10.7.119.10",
            "url": (
                "http://xxxxc146d3.gxhjxxwsf.xx:82/forum/dare.php?"
                "hsh=6&key=b30xxxx1c597xxxx15d593d3f0xxx1ab"
            ),
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParse603AndErrorPaths(self):
        """Tests version 603 parsing, expiration time, and error handling."""
        parser = java_idx.JavaIDXParser()

        # Truncated file header raises WrongParser.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("short.idx", b"\x00\x00")
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Unsupported format version raises WrongParser.
        file_object = self._CreateFileObject(
            "badver.idx", struct.pack(">BBI", 0, 0, 999)
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Version 603 with truncated section 1 raises WrongParser.
        header_603 = struct.pack(">BBI", 0, 0, 603)
        file_object = self._CreateFileObject("trunc_s1.idx", header_603 + b"\x00" * 5)
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Valid 603 header + section 1 (44 bytes) padded to offset 128.
        section1_603 = struct.pack(
            ">HBIQQQBIII",
            0,
            0,
            100,
            1273023259720,
            1273029999000,
            0,
            0,
            0,
            0,
            0,
        )
        prefix_603 = header_603 + section1_603
        prefix_603 += b"\x00" * (128 - len(prefix_603))

        # Truncated section 2 raises WrongParser.
        file_object = self._CreateFileObject("trunc_s2.idx", prefix_603 + b"\x00\x05ab")
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Empty URL in section 2 raises WrongParser.
        empty_url_s2 = struct.pack(">HHHHI", 0, 0, 0, 0, 0)
        file_object = self._CreateFileObject("empty_url.idx", prefix_603 + empty_url_s2)
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Valid 603 with expiration_time and invalid RFC1123 date header.
        url = b"http://example.com/app.jar"
        ip_addr = b"192.0.2.1"
        section2_603 = (
            struct.pack(">H", 0)
            + struct.pack(">H", len(url))
            + url
            + struct.pack(">H", 0)
            + struct.pack(">H", len(ip_addr))
            + ip_addr
            + struct.pack(">I", 1)
        )
        bad_date_header = (
            struct.pack(">H", 4) + b"date" + struct.pack(">H", 11) + b"not-a-date!"
        )
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject(
            "bad_date.idx", prefix_603 + section2_603 + bad_date_header
        )
        parser.ParseFileObject(parser_mediator, file_object)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.idx_version, 603)
        self.assertIsNotNone(event_data.expiration_time)

        # Truncated HTTP header emits warning and leaves downloaded_time as None.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject(
            "trunc_hdr.idx", prefix_603 + section2_603 + b"\x00\x05ab"
        )
        parser.ParseFileObject(parser_mediator, file_object)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertIsNone(event_data.downloaded_time)

        # Defensive else branches for unexpected format version.
        test_parser = _TestJavaIDXParser()
        file_object = self._CreateFileObject(
            "defensive.idx", struct.pack(">BBI", 0, 0, 999)
        )
        with self.assertRaises((errors.WrongParser, AttributeError)):
            test_parser.ParseFileObject(parser_mediator, file_object)


if __name__ == "__main__":
    unittest.main()
