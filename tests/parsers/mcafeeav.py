#!/usr/bin/env python3
"""Tests for the McAfee AV Log parser."""

import unittest

from plaso.lib import errors
from plaso.parsers import mcafeeav

from tests.parsers import test_lib


class McafeeAccessProtectionUnitTest(test_lib.ParserTestCase):
    """Tests for the McAfee AV Log parser."""

    # pylint: disable=protected-access

    def testCreateDateTime(self):
        """Tests the _CreateDateTime function."""
        parser = mcafeeav.McafeeAccessProtectionParser()

        date_time = parser._CreateDateTime("7/30/2013", "12:15:03 AM")
        self.assertEqual(date_time.CopyToDateTimeString(), "2013-07-30 00:15:03")

        date_time = parser._CreateDateTime("7/30/2013", "12:15:03 PM")
        self.assertEqual(date_time.CopyToDateTimeString(), "2013-07-30 12:15:03")

        date_time = parser._CreateDateTime("7/30/2013", "10:22:48 AM")
        self.assertEqual(date_time.CopyToDateTimeString(), "2013-07-30 10:22:48")

        date_time = parser._CreateDateTime("7/30/2013", "2:42:26 PM")
        self.assertEqual(date_time.CopyToDateTimeString(), "2013-07-30 14:42:26")

    def testParse(self):
        """Tests the Parse function."""
        parser = mcafeeav.McafeeAccessProtectionParser()
        storage_writer = self._ParseFile(["AccessProtectionLog.txt"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 14)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The first line starts with a UTF-8 byte order mark, which must be
        # removed for the date of the first row to be parsed.
        expected_event_values = {
            "data_type": "av:mcafee:accessprotectionlog",
            "offset": 0,
            "status": "Blocked by Access Protection rule",
            "username": "SOMEDOMAIN\\someUser",
            "written_time": "2013-09-27T14:42:26",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Test this entry:
        # 9/27/2013 2:42:26 PM  Blocked by Access Protection rule
        #   SOMEDOMAIN\someUser C:\Windows\System32\procexp64.exe C:\Program Files
        # (x86)\McAfee\Common Framework\UdaterUI.exe  Common Standard
        # Protection:Prevent termination of McAfee processes  Action blocked :
        # Terminate

        expected_event_values = {
            "action": "Action blocked : Terminate",
            "data_type": "av:mcafee:accessprotectionlog",
            "filename": "C:\\Windows\\System32\\procexp64.exe",
            "rule": (
                "Common Standard Protection:Prevent termination of McAfee processes"
            ),
            "status": "Blocked by Access Protection rule",
            "trigger_location": (
                "C:\\Program Files (x86)\\McAfee\\Common Framework\\Frame"
                "workService.exe"
            ),
            "username": "SOMEDOMAIN\\someUser",
            "written_time": "2013-09-27T14:42:39",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testCreateDateTimeErrors(self):
        """Tests _CreateDateTime error paths."""
        parser = mcafeeav.McafeeAccessProtectionParser()

        with self.assertRaises(errors.ParseError):
            parser._CreateDateTime("", "")

        with self.assertRaises(errors.ParseError):
            parser._CreateDateTime("bad-date", "10:22:48 AM")

        with self.assertRaises(errors.ParseError):
            parser._CreateDateTime("7/30/2013", "bad-time")

        with self.assertRaises(errors.ParseError):
            parser._CreateDateTime("7/30/2013", "10:22:48 XX")

        with self.assertRaises(errors.ParseError):
            parser._CreateDateTime("2/31/2013", "10:22:48 AM")

    def testParseRowAndVerifyRowErrors(self):
        """Tests ParseRow with invalid time and VerifyRow rejection cases."""
        parser = mcafeeav.McafeeAccessProtectionParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        bad_row = {
            "date": "bad-date",
            "time": "bad-time",
            "status": "Blocked by Access Protection rule ",
            "username": "user",
            "filename": "file.exe",
            "trigger_location": "loc.exe",
            "rule": "rule",
            "action": "blocked",
        }
        parser.ParseRow(parser_mediator, 0, bad_row)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertIsNone(event_data.written_time)

        # VerifyRow: wrong number of columns.
        self.assertFalse(parser.VerifyRow(parser_mediator, {"date": "7/30/2013"}))

        # VerifyRow: invalid date/time.
        self.assertFalse(parser.VerifyRow(parser_mediator, bad_row))

        # VerifyRow: valid date/time but unrecognized status.
        unknown_status_row = dict(bad_row)
        unknown_status_row["date"] = "7/30/2013"
        unknown_status_row["time"] = "10:22:48 AM"
        unknown_status_row["status"] = "Unrelated status message"
        self.assertFalse(parser.VerifyRow(parser_mediator, unknown_status_row))


if __name__ == "__main__":
    unittest.main()
