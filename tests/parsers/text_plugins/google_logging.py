#!/usr/bin/env python3
"""Tests for Google log text parser plugin."""

import io
import unittest

from dfvfs.helpers import fake_file_system_builder
import pyparsing

from plaso.lib import errors
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import google_logging

from tests.parsers.text_plugins import test_lib


class _FailingGrammar:
    """Fake pyparsing grammar that always raises ParseException."""

    # pylint: disable=invalid-name

    def __init__(self, message):
        """Initializes a failing grammar."""
        self._message = message

    def parse_string(self, unused_string):
        """Raises pyparsing.ParseException."""
        raise pyparsing.ParseException("bad", 0, self._message)

    def scan_string(self, unused_string, **unused_kwargs):
        """Raises pyparsing.ParseException."""
        raise pyparsing.ParseException("bad", 0, self._message)


class _FailingHeaderGrammarPlugin(google_logging.GoogleLogTextPlugin):
    """Google log text plugin whose header grammar raises ParseException."""

    _HEADER_GRAMMAR = _FailingGrammar("parse failed")


class _FailingHeaderDateTimePlugin(google_logging.GoogleLogTextPlugin):
    """Google log text plugin whose header date time grammar fails."""

    _HEADER_DATE_TIME = _FailingGrammar("bad date")


class GooglelogParserTest(test_lib.TextPluginTestCase):
    """Tests for the Google logging text parser plugin."""

    # pylint: disable=protected-access

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat method."""
        plugin = google_logging.GoogleLogTextPlugin()

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"Log file created at: 2019/07/18 06:07:40\n"
            b"Running on machine: plasotest1\n"
        )
        file_system_builder.AddFile("/file.txt", data)
        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertTrue(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check non-matching format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in image.dd.\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

    def testProcess(self):
        """Tests the Process function."""
        plugin = google_logging.GoogleLogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["googlelog_test.INFO"], plugin)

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

        # Test a single-line log entry.
        expected_event_values = {
            "data_type": "googlelog:log",
            "filename": "logging_functional_test_helper.py",
            "line_number": "65",
            "message_body": "This line is log level 0",
            "last_written_time": "0000-12-31T23:59:59.000002",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Test a multi-line log entry.
        expected_event_values = {
            "data_type": "googlelog:log",
            "filename": "logging_functional_test_helper.py",
            "line_number": "70",
            "message_body": "Interesting Stuff\n    that spans two lines",
            "last_written_time": "0000-12-31T23:59:59.000003",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testParseHeaderErrors(self):
        """Tests _ParseHeader error paths."""
        plugin = google_logging.GoogleLogTextPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # No matching header (StopIteration -> No match found).
        text_reader = text_parser.EncodedTextReader(io.BytesIO(b"not a header\n"))
        text_reader.ReadLines()
        with self.assertRaises(errors.ParseError):
            plugin._ParseHeader(parser_mediator, text_reader)

        # pyparsing.ParseException during scan_string.
        failing_header_plugin = _FailingHeaderGrammarPlugin()
        with self.assertRaises(errors.ParseError):
            failing_header_plugin._ParseHeader(parser_mediator, text_reader)

        # Invalid date time in header (_HEADER_DATE_TIME fails).
        valid_header = (
            b"Log file created at: 2019/07/18 06:07:40\n"
            b"Running on machine: host1\n"
            b"Log line format: [IWEF]mmdd hh:mm:ss.uuuuuu threadid file:line] msg\n"
        )
        text_reader = text_parser.EncodedTextReader(io.BytesIO(valid_header))
        text_reader.ReadLines()
        failing_date_plugin = _FailingHeaderDateTimePlugin()
        with self.assertRaises(errors.ParseError):
            failing_date_plugin._ParseHeader(parser_mediator, text_reader)

        # Invalid month/year in header (_SetMonthAndYear raises ValueError).
        bad_month_header = (
            b"Log file created at: 2019/99/18 06:07:40\n"
            b"Running on machine: host1\n"
            b"Log line format: [IWEF]mmdd hh:mm:ss.uuuuuu threadid file:line] msg\n"
        )
        text_reader = text_parser.EncodedTextReader(io.BytesIO(bad_month_header))
        text_reader.ReadLines()
        with self.assertRaises(errors.ParseError):
            plugin._ParseHeader(parser_mediator, text_reader)

        # Unsupported log line format.
        bad_format_header = (
            b"Log file created at: 2019/07/18 06:07:40\n"
            b"Running on machine: host1\n"
            b"Log line format: UNSUPPORTED\n"
        )
        text_reader = text_parser.EncodedTextReader(io.BytesIO(bad_format_header))
        text_reader.ReadLines()
        with self.assertRaises(errors.ParseError):
            plugin._ParseHeader(parser_mediator, text_reader)

    def testParseTimeElementsError(self):
        """Tests _ParseTimeElements with invalid time elements."""
        plugin = google_logging.GoogleLogTextPlugin()

        with self.assertRaises(errors.ParseError):
            plugin._ParseTimeElements([13, 32, 25, 61, 61, 0])

    def testCheckRequiredFormatInvalidDateTime(self):
        """Tests CheckRequiredFormat with invalid header date times."""
        plugin = google_logging.GoogleLogTextPlugin()
        parser_mediator = self._CreateParserMediator(None)

        # Invalid calendar values in header date time.
        data = (
            b"Log file created at: 2019/99/99 06:07:40\n"
            b"Running on machine: plasotest1\n"
        )
        text_reader = text_parser.EncodedTextReader(io.BytesIO(data))
        text_reader.ReadLines()
        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # ParseException from _HEADER_DATE_TIME.
        data = (
            b"Log file created at: 2019/07/18 06:07:40\n"
            b"Running on machine: plasotest1\n"
        )
        text_reader = text_parser.EncodedTextReader(io.BytesIO(data))
        text_reader.ReadLines()
        failing_date_plugin = _FailingHeaderDateTimePlugin()
        self.assertFalse(
            failing_date_plugin.CheckRequiredFormat(parser_mediator, text_reader)
        )


if __name__ == "__main__":
    unittest.main()
