#!/usr/bin/env python3
"""Tests for the PostgreSQL application log file text parser plugin."""

import io
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import postgresql

from tests.parsers.text_plugins import test_lib


class PostgreSQLTextPluginTest(test_lib.TextPluginTestCase):
    """The PostgreSQL application log file text parser plugin."""

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        plugin = postgresql.PostgreSQLTextPlugin()
        parser_mediator = parsers_mediator.ParserMediator()

        file_object = io.BytesIO(
            b"2022-04-12 00:16:05.526 UTC [7755] LOG:  starting PostgreSQL "
            b"12.9 (Ubuntu 12.9-0ubuntu0.20.04.1) on x86_64-pc-linux-gnu, "
            b"compiled by gcc (Ubuntu 9.3.0-17ubuntu1~20.04) 9.3.0, 64-bit\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertTrue(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check non-matching format.
        file_object = io.BytesIO(
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in image.dd.\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

    def testProcess(self):
        """Tests the Process function."""
        plugin = postgresql.PostgreSQLTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["postgresql.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 20)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test a regular log entry.
        expected_event_values = {
            "data_type": "postgresql:application_log:entry",
            "message_body": (
                "starting PostgreSQL 12.9 (Ubuntu 12.9-0ubuntu0.20.04.1) "
                "on x86_64-pc-linux-gnu, compiled by gcc "
                "(Ubuntu 9.3.0-17ubuntu1~20.04) 9.3.0, 64-bit"
            ),
            "pid": "7755",
            "recorded_time": "2022-04-12T00:16:05.526+00:00",
            "severity": "LOG",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Test a log entry containing username and database.
        expected_event_values = {
            "data_type": "postgresql:application_log:entry",
            "message_body": 'password authentication failed for user "postgres"',
            "pid": "9158",
            "recorded_time": "2022-04-12T00:24:24.741+00:00",
            "severity": "FATAL",
            "username": "postgres@postgres",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 15)
        self.CheckEventData(event_data, expected_event_values)

        # Check a multi-line log entry.
        expected_event_values = {
            "data_type": "postgresql:application_log:entry",
            "message_body": (
                'User "postgres" has no password assigned.\n        '
                "Connection matched pg_hba.conf line 96: "
                '"host    all             all             '
                '127.0.0.1/32            md5"'
            ),
            "pid": "9158",
            "recorded_time": "2022-04-12T00:24:24.741+00:00",
            "severity": "DETAIL",
            "username": "postgres@postgres",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 16)
        self.CheckEventData(event_data, expected_event_values)

        # Check a log entry with a time zone.
        expected_event_values = {
            "data_type": "postgresql:application_log:entry",
            "message_body": (
                "could not receive data from client: Connection reset by peer"
            ),
            "pid": "203851-1",
            "recorded_time": "2022-07-15T23:04:27+10:00",
            "severity": "LOG",
            "username": "user@databasename",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 19)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessTimeZoneOffsets(self):
        """Tests fixed PostgreSQL timezone abbreviations and unknown fallback."""
        plugin = postgresql.PostgreSQLTextPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        data = (
            b"2022-01-15 12:00:00 AEDT [100] LOG:  sydney summer\n"
            b"2022-01-15 12:00:00 PST [101] LOG:  pacific standard\n"
            b"2022-07-15 12:00:00 EEST [102] LOG:  eastern european summer\n"
            b"2022-07-15 12:00:00 PKST [103] LOG:  pakistan summer\n"
            b"2022-07-15 12:00:00 XYZT [104] LOG:  unknown zone\n"
        )
        plugin.Process(parser_mediator, file_object=io.BytesIO(data))

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 5)
        expected_times = [
            "2022-01-15T12:00:00+11:00",
            "2022-01-15T12:00:00-08:00",
            "2022-07-15T12:00:00+03:00",
            "2022-07-15T12:00:00+06:00",
            "2022-07-15T12:00:00",
        ]
        for index, expected_time in enumerate(expected_times):
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.assertEqual(
                event_data.recorded_time.CopyToDateTimeStringISO8601(), expected_time
            )
        unknown_event = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.assertTrue(unknown_event.recorded_time.is_local_time)
        self.assertEqual(unknown_event.recorded_time.time_zone_hint, "XYZT")


if __name__ == "__main__":
    unittest.main()
