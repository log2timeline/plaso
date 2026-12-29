#!/usr/bin/env python3
"""Tests the for WinCC log file parser."""

import unittest

from plaso.lib import errors
from plaso.parsers import wincc

from tests.parsers import test_lib


class SIMATICTest(test_lib.ParserTestCase):
    """Tests for the SIMATIC S7 logs parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = wincc.SIMATICLogParser()
        storage_writer = self._ParseFile(["wincc_simatic_s7_proto_suite.log"], parser)
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 284)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "wincc:simatic_s7:entry",
            "creation_time": "2019-05-27T10:05:43+00:00",
            "message_body": "419 INFO     | LogFileCount  : 3",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testParseErrors(self):
        """Tests error handling in SIMATICLogParser."""
        parser = wincc.SIMATICLogParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Wrong second line.
        bad_second = (
            b"2019-05-27 10:05:43,405 INFO     Log starting ...\r\n"
            b"2019-05-27 10:05:43,405 INFO     bad second line\r\n"
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("simatic.log", bad_second)
            )

        # Wrong third line.
        bad_third = (
            b"2019-05-27 10:05:43,405 INFO     Log starting ...\r\n"
            b"2019-05-27 10:05:43,405 INFO     | LogFileName   : C:\\test\r\n"
            b"2019-05-27 10:05:43,419 INFO     bad third line\r\n"
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("simatic.log", bad_third)
            )

        # Invalid timestamp on line 3 and non-ASCII bytes on line 4.
        bad_time_and_encoding = (
            b"2019-05-27 10:05:43,405 INFO     Log starting ...\r\n"
            b"2019-05-27 10:05:43,405 INFO     | LogFileName   : C:\\test\r\n"
            b"2019-05-27 10:05:43,419 INFO     | LogFileCount  : 3\r\n"
            b"not-a-timestamp,420 INFO     entry\r\n"
            b"\xff\xfe,bad encoding\r\n"
        )
        parser.ParseFileObject(
            parser_mediator,
            self._CreateFileObject("simatic.log", bad_time_and_encoding),
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)


class WinCCSyslogTest(test_lib.ParserTestCase):
    """Tests for the Wincc sys logs parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = wincc.WinCCSysLogParser()
        storage_writer = self._ParseFile(["wincc_sys.log"], parser)
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 768)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "wincc:sys_log:entry",
            "creation_time": "2019-05-27T10:10:04.712",
            "event_number": 1012301,
            "log_hostname": "BMS001",
            "log_identifier": 2303,
            "message_body": (
                "[(null) 224]failed to insert into MSARCLONG with "
                "0x80004005(#0 '2019-05-27 08:10:03.602') MSG_STATE_COME"
            ),
            "source_device": "CCWriteArchiveServer",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testParseErrors(self):
        """Tests error handling in WinCCSysLogParser."""
        parser = wincc.WinCCSysLogParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        base_values = [
            "2303",
            "27.05.2019",
            "10:10:04:712",
            "1012301",
            "0",
            "0",
            "BMS001",
            "Dev",
            "msg",
            "MSG_STATE_COME",
        ]

        # pylint: disable=protected-access
        # Too few values on non-first line produces warning.
        parser._ParseValues(parser_mediator, 1, base_values[:9], False)

        # Non-integer log_identifier: first_line=True raises, False warns.
        bad_id = list(base_values)
        bad_id[0] = "not_int"
        with self.assertRaises(errors.WrongParser):
            parser._ParseValues(parser_mediator, 0, bad_id, True)
        parser._ParseValues(parser_mediator, 1, bad_id, False)

        # Invalid date/time: first_line=True raises, False warns.
        bad_time = list(base_values)
        bad_time[1] = "invalid"
        with self.assertRaises(errors.WrongParser):
            parser._ParseValues(parser_mediator, 0, bad_time, True)
        parser._ParseValues(parser_mediator, 1, bad_time, False)

        # Invalid event_number: first_line=True raises, False warns.
        bad_event_num = list(base_values)
        bad_event_num[3] = "not_int"
        with self.assertRaises(errors.WrongParser):
            parser._ParseValues(parser_mediator, 0, bad_event_num, True)
        parser._ParseValues(parser_mediator, 1, bad_event_num, False)

        # Unsupported hostname (too long and disallowed character).
        long_host = list(base_values)
        long_host[6] = "A" * 20
        with self.assertRaises(errors.WrongParser):
            parser._ParseValues(parser_mediator, 0, long_host, True)

        bad_char_host = list(base_values)
        bad_char_host[6] = "BAD\\HOST"
        with self.assertRaises(errors.WrongParser):
            parser._ParseValues(parser_mediator, 0, bad_char_host, True)

        # UnicodeDecodeError on second line in ParseFileObject.
        valid_line = (",".join(base_values) + "\r\n").encode("utf-16-le")
        bad_second_line = b"\x00\xd8\r\x00\n\x00"
        parser.ParseFileObject(
            parser_mediator,
            self._CreateFileObject("wincc_sys.log", valid_line + bad_second_line),
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 5)

        # Blank line between valid records must not drop later entries.
        blank_storage_writer = self._CreateStorageWriter()
        blank_mediator = self._CreateParserMediator(blank_storage_writer)
        blank_line = "\r\n".encode("utf-16-le")
        parser.ParseFileObject(
            blank_mediator,
            self._CreateFileObject(
                "wincc_sys.log", valid_line + blank_line + valid_line
            ),
        )
        self.assertEqual(
            blank_storage_writer.GetNumberOfAttributeContainers("event_data"), 2
        )

        # File with only blank lines or end-of-log markers raises WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                blank_mediator,
                self._CreateFileObject("blank.log", blank_line + blank_line),
            )

        end_marker = "======> next.log\r\n".encode("utf-16-le")
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                blank_mediator,
                self._CreateFileObject("marker_only.log", end_marker),
            )

        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                blank_mediator,
                self._CreateFileObject(
                    "marker_then_bad.log", end_marker + bad_second_line
                ),
            )


if __name__ == "__main__":
    unittest.main()
