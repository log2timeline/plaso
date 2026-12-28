#!/usr/bin/env python3
"""Tests for the Trend Micro AV Log parser."""

import unittest

from plaso.lib import errors
from plaso.parsers import trendmicroav

from tests.parsers import test_lib


class _TestOfficeScanVirusDetectionParser(trendmicroav.OfficeScanVirusDetectionParser):
    """Test virus detection parser whose _ConvertToTimestamp returns None."""

    # pylint: disable=unused-argument
    def _ConvertToTimestamp(self, date, time):
        """Returns None to exercise missing-timestamp verification handling."""
        return None


class _TestOfficeScanWebReputationParser(trendmicroav.OfficeScanWebReputationParser):
    """Test web reputation parser whose _ConvertToTimestamp returns None."""

    # pylint: disable=unused-argument
    def _ConvertToTimestamp(self, date, time):
        """Returns None to exercise missing-timestamp verification handling."""
        return None


class TrendMicroUnitTest(test_lib.ParserTestCase):
    """Tests for the Trend Micro AV Log parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = trendmicroav.OfficeScanVirusDetectionParser()
        storage_writer = self._ParseFile(["pccnt35.log"], parser)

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
            "action": 10,
            "data_type": "av:trendmicro:scan",
            "filename": "eicar.com_.gstmp",
            "path": "C:\\temp\\",
            "scan_type": 1,
            "threat": "Eicar_test_1",
            "written_time": "2018-01-30T14:45:32+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # The third and last log entry has been edited to match the older,
        # documented format for log lines (without a POSIX timestamp).
        expected_event_values = {
            "action": 10,
            "data_type": "av:trendmicro:scan",
            "filename": "eicar.com_.gstmp",
            "path": "C:\\temp\\",
            "scan_type": 1,
            "threat": "Eicar_test_1",
            "written_time": "2018-01-30T14:46:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testWebReputationParse(self):
        """Tests the Parse function."""
        parser = trendmicroav.OfficeScanWebReputationParser()
        storage_writer = self._ParseFile(["OfcUrlf.log"], parser)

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
            "application_name": "C:\\Users\\user\\Downloads\\wget.exe",
            "block_mode": 1,
            "credibility_rating": 1,
            "credibility_score": 49,
            "data_type": "av:trendmicro:webrep",
            "group_code": "4E",
            "group_name": "Malware Accomplice",
            "policy_identifier": 1,
            "threshold": 0,
            "url": "http://www.eicar.org/download/eicar.com",
            "written_time": "2018-01-23T13:17:02+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testBaseParserValidationAndErrors(self):
        """Tests _CreateDictReader, _ConvertToTimestamp, and _ParseDateTimeValue."""
        # pylint: disable=protected-access
        parser = trendmicroav.OfficeScanVirusDetectionParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Too many columns in _CreateDictReader.
        too_many_columns = "<;>".join(["v"] * 15) + "\n"
        with self.assertRaises(errors.WrongParser):
            list(parser._CreateDictReader([too_many_columns]))

        # Invalid date and time strings in _ConvertToTimestamp.
        with self.assertRaises(ValueError):
            parser._ConvertToTimestamp("2018", "1200")
        with self.assertRaises(ValueError):
            parser._ConvertToTimestamp("20180130", "12")
        with self.assertRaises(ValueError):
            parser._ConvertToTimestamp("201801XX", "1200")
        with self.assertRaises(ValueError):
            parser._ConvertToTimestamp("20180130", "12XX")

        # Invalid POSIX timestamp and invalid local date/time in _ParseDateTimeValue.
        date_time, corrupted = parser._ParseDateTimeValue(
            parser_mediator, {"timestamp": "not_an_int"}
        )
        self.assertIsNone(date_time)
        self.assertTrue(corrupted)

        date_time, corrupted = parser._ParseDateTimeValue(
            parser_mediator, {"date": "bad", "time": "bad"}
        )
        self.assertIsNone(date_time)
        self.assertTrue(corrupted)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

    def testVirusDetectionParseRowAndVerifyRowErrors(self):
        """Tests error handling in OfficeScanVirusDetectionParser."""
        parser = trendmicroav.OfficeScanVirusDetectionParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Invalid action and scan_type in ParseRow.
        row = {
            "date": "20180130",
            "time": "1445",
            "threat": "Eicar",
            "action": "bad",
            "scan_type": "bad",
            "path": "C:\\",
            "filename": "a.exe",
        }
        parser.ParseRow(parser_mediator, 0, row)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

        # VerifyRow error branches.
        self.assertFalse(parser.VerifyRow(parser_mediator, {"date": "20180130"}))

        invalid_date_row = dict(row, date="bad", action="10", unused1="0")
        self.assertFalse(parser.VerifyRow(parser_mediator, invalid_date_row))

        valid_date_bad_action = dict(row, unused1="0")
        self.assertFalse(parser.VerifyRow(parser_mediator, valid_date_bad_action))

        valid_row = dict(valid_date_bad_action, action="10")
        null_timestamp_parser = _TestOfficeScanVirusDetectionParser()
        self.assertFalse(null_timestamp_parser.VerifyRow(parser_mediator, valid_row))

    def testWebReputationParseRowAndVerifyRowErrors(self):
        """Tests error handling in OfficeScanWebReputationParser."""
        parser = trendmicroav.OfficeScanWebReputationParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        row = {
            "date": "20180123",
            "time": "1317",
            "block_mode": "bad",
            "url": "http://example.com",
            "group_code": "4E",
            "group_name": "Test",
            "credibility_rating": "1",
            "policy_identifier": "1",
            "application_name": "app.exe",
            "credibility_score": "50",
            "ip": "127.0.0.1",
            "threshold": "0",
        }
        parser.ParseRow(parser_mediator, 0, row)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        # VerifyRow error branches.
        self.assertFalse(parser.VerifyRow(parser_mediator, {"date": "20180123"}))

        invalid_date_row = dict(row, date="bad", block_mode="1")
        self.assertFalse(parser.VerifyRow(parser_mediator, invalid_date_row))

        self.assertFalse(parser.VerifyRow(parser_mediator, row))

        valid_row = dict(row, block_mode="1")
        null_timestamp_parser = _TestOfficeScanWebReputationParser()
        self.assertFalse(null_timestamp_parser.VerifyRow(parser_mediator, valid_row))


if __name__ == "__main__":
    unittest.main()
