#!/usr/bin/env python3
"""Tests for the Windows boot status data (bootstat.dat) file parser."""

import struct
import unittest

from plaso.lib import errors
from plaso.parsers import windows_bootstat

from tests.parsers import test_lib


class WindowsBootStatusDataParserTest(test_lib.ParserTestCase):
    """Tests for the Windows boot status data (bootstat.dat) file parser."""

    # Offset of the first boot log entry relative to the start of the boot log.
    _BOOT_LOG_START_OFFSET = 20

    def _CheckParseBootLog(self, data, expected_identifiers, expected_warnings):
        """Checks the result of parsing a boot log.

        Args:
          data (bytes): data of the boot log.
          expected_identifiers (list[int]): expected last boot identifiers.
          expected_warnings (int): expected number of extraction warnings.
        """
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("bootstat.dat", data)

        parser = windows_bootstat.WindowsBootStatusDataParser()
        parser.Parse(parser_mediator, file_object)

        last_boot_identifiers = [
            event_data.last_boot_identifier
            for event_data in storage_writer.GetAttributeContainers("event_data")
        ]
        self.assertEqual(last_boot_identifiers, expected_identifiers)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, expected_warnings)

    def _CreateBootLog(
        self,
        segments,
        first_entry_offset,
        next_entry_offset,
        start_offset=_BOOT_LOG_START_OFFSET,
    ):
        """Creates a boot log, as stored in the EFI system partition.

        Args:
          segments (list[bytes]): data of the boot log after the header.
          first_entry_offset (int): offset of the first, oldest, entry.
          next_entry_offset (int): offset where the next entry will be written.
          start_offset (Optional[int]): offset of the start of the entries, as stored
              in the header.

        Returns:
          bytes: data of the boot log.
        """
        data = b"".join(segments)
        header = struct.pack(
            "<5I",
            4,
            start_offset,
            self._BOOT_LOG_START_OFFSET + len(data),
            next_entry_offset,
            first_entry_offset,
        )
        return header + data

    def _CreateBootLogEntry(self, last_boot_identifier):
        """Creates an initialized event boot log entry of the Windows boot loader.

        Args:
          last_boot_identifier (int): last boot identifier.

        Returns:
          bytes: data of the boot log entry, which has a size of 68 bytes.
        """
        event_data = struct.pack(
            "<8H3I", 2026, 11, 26, 11, 31, 16, 0, 4, 0, 0, last_boot_identifier
        )
        return self._CreateBootLogEntryHeader(40 + len(event_data)) + event_data

    def _CreateBootLogEntryHeader(self, entry_size):
        """Creates an initialized event boot log entry header.

        Args:
          entry_size (int): size of the boot log entry.

        Returns:
          bytes: data of the boot log entry header.
        """
        return struct.pack("<Q16s4I", 0, b"\x01" * 16, entry_size, 1, 3, 1)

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

    def testParse(self):
        """Tests the Parse function on a Windows directory bootstat.dat file."""
        parser = windows_bootstat.WindowsBootStatusDataParser()
        storage_writer = self._ParseFile(["bootstat.dat"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 11)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "application_identifier": "858812b2-dcdf-11f1-8d81-f9e2c889fcff",
            "application_type": 3,
            "boot_time": "2026-11-10T00:20:52",
            "data_type": "windows:bootstat:boot",
            "last_boot_identifier": 0,
            "level": 1,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_boot_values = [
            (7, "2026-11-26T11:31:16"),
            (8, "2026-11-26T11:37:37"),
            (9, "2026-11-26T12:04:51"),
            (10, "2026-11-26T12:14:36"),
        ]
        for event_data_index, (last_boot_identifier, boot_time) in enumerate(
            expected_boot_values, start=7
        ):
            expected_event_values = {
                "application_type": 3,
                "boot_time": boot_time,
                "data_type": "windows:bootstat:boot",
                "last_boot_identifier": last_boot_identifier,
            }

            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", event_data_index
            )
            self.CheckEventData(event_data, expected_event_values)

        self.assertTrue(event_data.boot_time.is_local_time)

    def testParseWithEFISystemPartitionFile(self):
        """Tests the Parse function on an EFI system partition bootstat.dat file."""
        parser = windows_bootstat.WindowsBootStatusDataParser()
        storage_writer = self._ParseFile(["bootstat_esp.dat"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 11)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "application_identifier": "9dea862c-5cdd-4e70-acc1-f32b344d4795",
            "application_type": 2,
            "boot_time": "2026-11-26T12:14:35",
            "data_type": "windows:bootstat:boot",
            "last_boot_identifier": None,
            "level": 1,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 10)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithEntryAfterNextEntryOffset(self):
        """Tests the Parse function on entries that exceed the next entry offset."""
        segments = [self._CreateBootLogEntry(1), self._CreateBootLogEntry(2)]

        # Test with a next entry offset inside the data of the second entry.
        data = self._CreateBootLog(segments, 20, 150)
        self._CheckParseBootLog(data, [1], 1)

        # Test with a next entry offset inside the header of the second entry.
        data = self._CreateBootLog(segments, 20, 100)
        self._CheckParseBootLog(data, [1], 1)

        # Test with a second entry that was overwritten.
        data = self._CreateBootLog(segments, 20, 88)
        self._CheckParseBootLog(data, [1], 0)

    def testParseWithEqualEntryOffsets(self):
        """Tests the Parse function on equal first and next entry offsets."""
        segments = [
            # The newest entry, which ends at offset 88.
            self._CreateBootLogEntry(3),
            # The oldest entries, which start at offset 88.
            self._CreateBootLogEntry(1),
            self._CreateBootLogEntry(2),
        ]

        # Test with a boot log that has wrapped around and is full.
        data = self._CreateBootLog(segments, 88, 88)
        self._CheckParseBootLog(data, [1, 2, 3], 0)

        # Test with an empty boot log.
        data = self._CreateBootLog([bytes(204)], 20, 20)
        self._CheckParseBootLog(data, [], 0)

        # Test with a boot log that is either cleared or full.
        data = self._CreateBootLog(segments, 20, 20)
        self._CheckParseBootLog(data, [], 1)

        # Test with a boot log that starts with an entry with an unsupported size.
        segments = [self._CreateBootLogEntryHeader(39), bytes(60)]
        data = self._CreateBootLog(segments, 20, 20)
        self._CheckParseBootLog(data, [], 1)

    def testParseWithFullBootLog(self):
        """Tests the Parse function on a full boot log that has not wrapped around."""
        segments = [self._CreateBootLogEntry(1), self._CreateBootLogEntry(2)]

        data = self._CreateBootLog(segments, 20, 156)
        self._CheckParseBootLog(data, [1, 2], 0)

    def testParseWithInvalidBootLogEntry(self):
        """Tests the Parse function on a file with an invalid boot log entry."""
        parser = windows_bootstat.WindowsBootStatusDataParser()

        data = bytearray(self._ReadTestFileData(["bootstat.dat"]))

        # Set the entry size of the first boot log entry to an invalid value.
        data[0x82C:0x830] = b"\xff\xff\xff\xff"

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject("bootstat.dat", bytes(data))
        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

    def testParseWithInvalidBootLogOffsets(self):
        """Tests the Parse function on boot log offsets that are out of range."""
        parser = windows_bootstat.WindowsBootStatusDataParser()

        # The boot log has a size of 156 bytes.
        segments = [self._CreateBootLogEntry(1), self._CreateBootLogEntry(2)]

        for start_offset, first_entry_offset, next_entry_offset in (
            (19, 20, 156),
            (156, 156, 156),
            (20, 19, 156),
            (20, 156, 156),
            (20, 20, 19),
            (20, 20, 157),
        ):
            data = self._CreateBootLog(
                segments,
                first_entry_offset,
                next_entry_offset,
                start_offset=start_offset,
            )
            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            file_object = self._CreateFileObject("bootstat.dat", data)

            with self.assertRaises(errors.WrongParser):
                parser.Parse(parser_mediator, file_object)

    def testParseWithInvalidBootTime(self):
        """Tests the Parse function on a file with an invalid boot time."""
        parser = windows_bootstat.WindowsBootStatusDataParser()

        data = bytearray(self._ReadTestFileData(["bootstat.dat"]))

        # Set the month of the boot time of the first boot log entry to 13.
        data[0x83E:0x840] = b"\x0d\x00"

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject("bootstat.dat", bytes(data))
        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 11)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, {"_corrupted": True, "boot_time": None})

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, {"_corrupted": False})

    def testParseWithShortInitializedEvent(self):
        """Tests the Parse function on an initialized event that is too small."""
        segments = [
            self._CreateBootLogEntryHeader(48),
            bytes(8),
            self._CreateBootLogEntry(2),
            bytes(64),
        ]
        data = self._CreateBootLog(segments, 20, 136)
        self._CheckParseBootLog(data, [2], 1)

    def testParseWithTruncatedFile(self):
        """Tests the Parse function on a truncated bootstat.dat file."""
        parser = windows_bootstat.WindowsBootStatusDataParser()

        data = self._ReadTestFileData(["bootstat.dat"])

        for data_size in (0x804, 0x8000, 0x10000, len(data) - 1):
            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            file_object = self._CreateFileObject("bootstat.dat", data[:data_size])

            with self.assertRaises(errors.WrongParser):
                parser.Parse(parser_mediator, file_object)

    def testParseWithUnsupportedFormat(self):
        """Tests the Parse function on files of an unsupported format."""
        parser = windows_bootstat.WindowsBootStatusDataParser()

        for path_segments in (["Document.doc"], ["image.vmdk"], ["rp.log"]):
            data = self._ReadTestFileData(path_segments)

            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            file_object = self._CreateFileObject("bootstat.dat", data)

            with self.assertRaises(errors.WrongParser):
                parser.Parse(parser_mediator, file_object)

    def testParseWithWrappedBootLog(self):
        """Tests the Parse function on a boot log that has wrapped around."""
        segments = [
            # The newest entry, which ends at offset 88.
            self._CreateBootLogEntry(3),
            # The remainder of an overwritten entry.
            b"\xff" * 32,
            # The oldest entries, which start at offset 120.
            self._CreateBootLogEntry(1),
            self._CreateBootLogEntry(2),
        ]

        for remainder, expected_warnings in (
            # The last entry ends at the end of the boot log.
            (b"", 0),
            # The remaining data is too small to contain an entry.
            (b"\xff" * 39, 0),
            # The remaining data contains an empty entry.
            (bytes(100), 0),
            # The remaining data contains an entry with an unsupported size.
            (self._CreateBootLogEntryHeader(39) + bytes(60), 1),
            (self._CreateBootLogEntryHeader(101) + bytes(60), 1),
        ):
            data = self._CreateBootLog(segments + [remainder], 120, 88)
            self._CheckParseBootLog(data, [1, 2, 3], expected_warnings)


if __name__ == "__main__":
    unittest.main()
