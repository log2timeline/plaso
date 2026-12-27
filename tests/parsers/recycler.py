#!/usr/bin/env python3
"""Tests for the Windows recycler parsers."""

import struct
import unittest

from dfvfs.helpers import fake_file_system_builder

from plaso.lib import errors
from plaso.parsers import recycler

from tests.parsers import test_lib


class WinRecycleBinParserTest(test_lib.ParserTestCase):
    """Tests for the Windows Recycle Bin parser."""

    def testParseVista(self):
        """Tests the Parse function on a Windows Vista RecycleBin file."""
        parser = recycler.WinRecycleBinParser()
        storage_writer = self._ParseFile(["recycler", "$II3DF3L.zip"], parser)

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
            "data_type": "windows:metadata:deleted_item",
            "deletion_time": "2012-03-12T20:49:58.6330000+00:00",
            "file_size": 724919,
            "original_filename": (
                "C:\\Users\\nfury\\Documents\\Alloy Research\\StarFury.zip"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWindows10(self):
        """Tests the Parse function on a Windows 10 RecycleBin file."""
        parser = recycler.WinRecycleBinParser()
        storage_writer = self._ParseFile(["recycler", "$I103S5F.jpg"], parser)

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
            "data_type": "windows:metadata:deleted_item",
            "deletion_time": "2016-06-29T21:37:45.6180000+00:00",
            "file_size": 222255,
            "original_filename": "C:\\Users\\random\\Downloads\\bunnies.jpg",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def _CreateFileEntryAndObject(self, filename, data):
        """Creates a fake file entry and file object.

        Args:
          filename (str): filename.
          data (bytes): file contents.

        Returns:
          tuple[dfvfs.FileEntry, dfvfs.FileIO]: file entry and file object.
        """
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(f"/{filename:s}", data)
        file_entry = file_system_builder.file_system.GetFileEntryByPath(
            f"/{filename:s}"
        )
        return file_entry, file_entry.GetFileObject()

    def testParseErrors(self):
        """Tests the Parse function with invalid and truncated $I files."""
        parser = recycler.WinRecycleBinParser()

        # Filename not starting with $I.
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = self._CreateFileEntryAndObject(
            "not_a_recycle_file", b"\x00" * 32
        )
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Truncated file header.
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = self._CreateFileEntryAndObject("$Ishort", b"\x00" * 8)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Unsupported format version.
        storage_writer = self._CreateStorageWriter()
        header = struct.pack("<QQQ", 99, 1024, 0)
        file_entry, file_object = self._CreateFileEntryAndObject("$Ibadver", header)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Truncated original filename produces a warning and corrupted event.
        storage_writer = self._CreateStorageWriter()
        header = struct.pack("<QQQI", 2, 1024, 0, 50)
        file_entry, file_object = self._CreateFileEntryAndObject("$Itrunc", header)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        parser.Parse(parser_mediator, file_object)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )


class WinRecyclerInfo2ParserTest(test_lib.ParserTestCase):
    """Tests for the Windows Recycler INFO2 parser."""

    def testParse(self):
        """Tests the Parse function on a Windows Recycler INFO2 file."""
        parser = recycler.WinRecyclerInfo2Parser()
        storage_writer = self._ParseFile(["recycler", "INFO2"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "windows:metadata:deleted_item",
            "deletion_time": "2004-08-25T16:18:25.2370000+00:00",
            "drive_number": 2,
            "original_filename": (
                "C:\\Documents and Settings\\Mr. Evil\\Desktop\\lalsetup250.exe"
            ),
            "record_index": 1,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def _CreateFileEntryAndObject(self, filename, data):
        """Creates a fake file entry and file object.

        Args:
          filename (str): filename.
          data (bytes): file contents.

        Returns:
          tuple[dfvfs.FileEntry, dfvfs.FileIO]: file entry and file object.
        """
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(f"/{filename:s}", data)
        file_entry = file_system_builder.file_system.GetFileEntryByPath(
            f"/{filename:s}"
        )
        return file_entry, file_entry.GetFileObject()

    def testParseEdgeCasesAndErrors(self):
        """Tests INFO2 edge cases, short filename, and error handling."""
        # pylint: disable=protected-access
        parser = recycler.WinRecyclerInfo2Parser()

        # Filename not starting with INFO2 raises WrongParser.
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = self._CreateFileEntryAndObject("OTHER", b"\x00" * 20)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Truncated INFO2 file header raises WrongParser.
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = self._CreateFileEntryAndObject("INFO2", b"\x00" * 4)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Unsupported format signature (unknown1 != 5).
        storage_writer = self._CreateStorageWriter()
        header = struct.pack("<IIIII", 9, 0, 0, 280, 0)
        file_entry, file_object = self._CreateFileEntryAndObject("INFO2", header)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        parser.Parse(parser_mediator, file_object)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Unsupported file entry size.
        storage_writer = self._CreateStorageWriter()
        header = struct.pack("<IIIII", 5, 0, 0, 100, 0)
        file_entry, file_object = self._CreateFileEntryAndObject("INFO2", header)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        parser.Parse(parser_mediator, file_object)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # ParseError on one INFO2 record continues to the next record.
        storage_writer = self._CreateStorageWriter()
        header = struct.pack("<IIIII", 5, 2, 0, 280, 0)
        rec1 = (
            b"C:\\first.txt\x00"
            + b"\x00" * (260 - 13)
            + struct.pack("<IIQI", 1, 2, 0, 10)
        )
        rec2 = (
            b"C:\\second.txt\x00"
            + b"\x00" * (260 - 14)
            + struct.pack("<IIQI", 2, 2, 0, 20)
        )
        file_entry, file_object = self._CreateFileEntryAndObject(
            "INFO2", header + rec1 + rec2
        )
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        call_count = [0]
        original_parse_record = parser._ParseInfo2Record

        def _FailFirstRecord(mediator, fobj, offset, size):
            call_count[0] += 1
            if call_count[0] == 1:
                raise errors.ParseError("corrupt first record")
            return original_parse_record(mediator, fobj, offset, size)

        setattr(parser, "_ParseInfo2Record", _FailFirstRecord)
        try:
            parser.Parse(parser_mediator, file_object)
        finally:
            setattr(parser, "_ParseInfo2Record", original_parse_record)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # 800-byte record with invalid UTF-8 ASCII name and distinct Unicode name.
        storage_writer = self._CreateStorageWriter()
        header = struct.pack("<IIIII", 5, 1, 0, 800, 0)
        ascii_name = b"C:\\SHORT\x81~1.TXT" + b"\x00" * (260 - 15)
        entry_meta = struct.pack("<IIQI", 1, 2, 0, 512)
        unicode_name = "C:\\LongFileName.txt\x00".encode("utf-16-le")
        unicode_field = unicode_name + b"\x00" * (520 - len(unicode_name))
        file_entry, file_object = self._CreateFileEntryAndObject(
            "INFO2", header + ascii_name + entry_meta + unicode_field
        )
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        parser.Parse(parser_mediator, file_object)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.original_filename, "C:\\LongFileName.txt")
        self.assertEqual(event_data.short_filename, "C:\\SHORT\\x81~1.TXT")

        # Direct _ParseInfo2Record error paths (truncated base and unicode parts).
        # pylint: disable=protected-access
        file_object = self._CreateFileObject("INFO2", b"\x00" * 10)
        with self.assertRaises(errors.ParseError):
            parser._ParseInfo2Record(parser_mediator, file_object, 0, 10)

        file_object = self._CreateFileObject("INFO2", b"\x00" * 300)
        with self.assertRaises(errors.ParseError):
            parser._ParseInfo2Record(parser_mediator, file_object, 0, 300)


if __name__ == "__main__":
    unittest.main()
