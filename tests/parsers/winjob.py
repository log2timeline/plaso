#!/usr/bin/env python3
"""Tests for the Windows Scheduled Task job file parser."""

import types
import unittest

from plaso.lib import errors
from plaso.parsers import winjob

from tests.parsers import test_lib


class WinJobTest(test_lib.ParserTestCase):
    """Tests for the Windows Scheduled Task job file parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = winjob.WinJobParser()
        storage_writer = self._ParseFile(["wintask.job"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "application": (
                "C:\\Program Files (x86)\\Google\\Update\\GoogleUpdate.exe"
            ),
            "comment": (
                "Keeps your Google software up to date. If this task is disabled "
                "or stopped, your Google software will not be kept up to date, "
                "meaning security vulnerabilities that may arise cannot be fixed "
                "and features may not work. This task uninstalls itself when there "
                "is no Google software using it."
            ),
            "data_type": "windows:tasks:job",
            "parameters": "/ua /installsource scheduler",
            "last_run_time": "2013-08-24T12:42:00.112+00:00",
            "username": "Brian",
            "working_directory": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "application": (
                "C:\\Program Files (x86)\\Google\\Update\\GoogleUpdate.exe"
            ),
            "comment": (
                "Keeps your Google software up to date. If this task is disabled "
                "or stopped, your Google software will not be kept up to date, "
                "meaning security vulnerabilities that may arise cannot be fixed "
                "and features may not work. This task uninstalls itself when there "
                "is no Google software using it."
            ),
            "data_type": "windows:tasks:trigger",
            "end_time": None,
            "parameters": "/ua /installsource scheduler",
            "start_time": "2013-07-12T15:42:00",
            "trigger_type": 1,
            "username": "Brian",
            "working_directory": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testParseTimeHelpers(self):
        """Tests _ParseLastRunTime, _ParseTriggerEndTime, and _ParseTriggerStartTime."""
        # pylint: disable=protected-access
        parser = winjob.WinJobParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Empty last run time.
        empty_section = types.SimpleNamespace(
            last_run_time=types.SimpleNamespace(
                year=0,
                month=0,
                weekday=0,
                day_of_month=0,
                hours=0,
                minutes=0,
                seconds=0,
                milliseconds=0,
            )
        )
        date_time, corrupted = parser._ParseLastRunTime(parser_mediator, empty_section)
        self.assertIsNone(date_time)
        self.assertFalse(corrupted)

        # Invalid last run time.
        invalid_section = types.SimpleNamespace(
            last_run_time=types.SimpleNamespace(
                year=2020,
                month=99,
                weekday=0,
                day_of_month=1,
                hours=0,
                minutes=0,
                seconds=0,
                milliseconds=0,
            )
        )
        date_time, corrupted = parser._ParseLastRunTime(
            parser_mediator, invalid_section
        )
        self.assertIsNone(date_time)
        self.assertTrue(corrupted)

        # Valid trigger end time.
        valid_trigger = types.SimpleNamespace(
            end_date=types.SimpleNamespace(year=2020, month=5, day_of_month=15),
            start_date=types.SimpleNamespace(year=0, month=0, day_of_month=0),
            start_time=types.SimpleNamespace(hours=0, minutes=0),
        )
        end_time, corrupted = parser._ParseTriggerEndTime(
            parser_mediator, valid_trigger
        )
        self.assertEqual(end_time.CopyToDateTimeStringISO8601(), "2020-05-15T00:00:00")
        self.assertFalse(corrupted)

        # Empty trigger start time.
        start_time, corrupted = parser._ParseTriggerStartTime(
            parser_mediator, valid_trigger
        )
        self.assertIsNone(start_time)
        self.assertFalse(corrupted)

        # Invalid trigger end time and start time.
        invalid_trigger = types.SimpleNamespace(
            end_date=types.SimpleNamespace(year=2020, month=2, day_of_month=31),
            start_date=types.SimpleNamespace(year=2020, month=2, day_of_month=31),
            start_time=types.SimpleNamespace(hours=0, minutes=0),
        )
        end_time, corrupted = parser._ParseTriggerEndTime(
            parser_mediator, invalid_trigger
        )
        self.assertIsNone(end_time)
        self.assertTrue(corrupted)

        start_time, corrupted = parser._ParseTriggerStartTime(
            parser_mediator, invalid_trigger
        )
        self.assertIsNone(start_time)
        self.assertTrue(corrupted)

        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 3
        )

    def testParseFileObjectErrors(self):
        """Tests ParseFileObject error paths with invalid and truncated jobs."""
        parser = winjob.WinJobParser()

        test_file_path = self._GetTestFilePath(["wintask.job"])
        with open(test_file_path, "rb") as file_object:
            valid_data = file_object.read()

        # Truncated fixed-length section.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("short.job", b"\x00" * 10)
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Unsupported product version.
        bad_product = bytearray(valid_data)
        bad_product[0:2] = b"\x99\x99"
        file_object = self._CreateFileObject("badprod.job", bytes(bad_product))
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Unsupported format version.
        bad_format = bytearray(valid_data)
        bad_format[2:4] = b"\x02\x00"
        file_object = self._CreateFileObject("badfmt.job", bytes(bad_format))
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Truncated variable-length section.
        file_object = self._CreateFileObject("truncvar.job", valid_data[:68])
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Truncated trigger section produces job event and a warning.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("trunctrig.job", valid_data[:-10])
        parser.Parse(parser_mediator, file_object)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )


if __name__ == "__main__":
    unittest.main()
