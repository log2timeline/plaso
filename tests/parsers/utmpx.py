#!/usr/bin/env python3
"""Tests for UTMPX file parser."""

import unittest

from plaso.lib import errors
from plaso.parsers import utmpx

from tests.parsers import test_lib


class UtmpxParserTest(test_lib.ParserTestCase):
    """Tests for utmpx file parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = utmpx.UtmpxParser()
        storage_writer = self._ParseFile(["utmpx_mac"], parser)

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

        expected_event_values = {
            "data_type": "macos:utmpx:entry",
            "hostname": "localhost",
            "login_type": 7,
            "pid": 67,
            "terminal": "console",
            "terminal_identifier": 65583,
            "username": "moxilo",
            "written_time": "2013-11-13T17:52:41.736713+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testParseFileObjectWithUnsupportedLoginType(self):
        """Tests the ParseFileObject function with an unsupported login type."""
        parser = utmpx.UtmpxParser()

        test_file_path = self._GetTestFilePath(["utmpx_mac"])
        with open(test_file_path, "rb") as file_object:
            file_data = bytearray(file_object.read())

        # Set the login type of the second entry, at offset 2 * 628 + 296, to 99.
        file_data[1552:1554] = b"\x63\x00"

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject("utmpx_mac", bytes(file_data))

        parser.ParseFileObject(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        offsets = [
            event_data.offset
            for event_data in storage_writer.GetAttributeContainers("event_data")
        ]
        self.assertEqual(offsets, [628, 1884, 2512, 3140, 3768])

    def testParseFileObjectWithTruncatedEntry(self):
        """Tests the ParseFileObject function with a truncated last entry."""
        parser = utmpx.UtmpxParser()

        test_file_path = self._GetTestFilePath(["utmpx_mac"])
        with open(test_file_path, "rb") as file_object:
            file_data = file_object.read()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject("utmpx_mac", file_data[:-100])

        parser.ParseFileObject(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        offsets = [
            event_data.offset
            for event_data in storage_writer.GetAttributeContainers("event_data")
        ]
        self.assertEqual(offsets, [628, 1256, 1884, 2512, 3140])

    def testParseEdgeCasesAndErrors(self):
        """Tests header errors, decode warnings, system boot terminal, and abort."""
        parser = utmpx.UtmpxParser()

        test_file_path = self._GetTestFilePath(["utmpx_mac"])
        with open(test_file_path, "rb") as file_object:
            valid_data = file_object.read()

        # Truncated file header raises WrongParser.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("utmpx_short", b"\x00" * 16)
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Unsupported header username raises WrongParser.
        bad_user = bytearray(valid_data)
        bad_user[0:5] = b"wrong"
        file_object = self._CreateFileObject("utmpx_bad_user", bytes(bad_user))
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Unsupported header login_type raises WrongParser.
        bad_type = bytearray(valid_data)
        bad_type[296:298] = b"\x07\x00"
        file_object = self._CreateFileObject("utmpx_bad_type", bytes(bad_type))
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Invalid UTF-8 in username, terminal, hostname + "~" terminal -> system boot.
        corrupt_strings = bytearray(valid_data)
        # Entry 1 at offset 628: username (+0), terminal (+260), hostname (+308).
        corrupt_strings[628] = 0x81
        corrupt_strings[628 + 260] = 0x81
        corrupt_strings[628 + 308] = 0x81
        # Entry 2 at offset 1256: terminal = "~".
        corrupt_strings[1256 + 260 : 1256 + 262] = b"~\x00"

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("utmpx_strings", bytes(corrupt_strings))
        parser.ParseFileObject(parser_mediator, file_object)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 6)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 3
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(event_data.terminal, "system boot")

        # Abort stops entry loop immediately.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator.SignalAbort()
        file_object = self._CreateFileObject("utmpx_mac", valid_data)
        parser.ParseFileObject(parser_mediator, file_object)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)


if __name__ == "__main__":
    unittest.main()
