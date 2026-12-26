#!/usr/bin/env python3
"""Tests for the Windows 10 timeline SQLite database plugin."""

import sqlite3
import unittest

from plaso.parsers.sqlite_plugins import windows_timeline

from tests.parsers.sqlite_plugins import test_lib


class WindowsTimelinePluginTest(test_lib.SQLitePluginTestCase):
    """Tests for the Windows 10 timeline SQLite database plugin."""

    def testProcess(self):
        """Tests the Process function."""
        plugin = windows_timeline.WindowsTimelinePlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["windows", "ActivitiesCache.db"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 112)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "active_duration_seconds": 9,
            "data_type": "windows:timeline:user_engaged",
            "package_identifier": "c:\\python34\\python.exe",
            "reporting_app": "ShellActivityMonitor",
            "start_time": "2018-08-03T11:29:00+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "application_display_name": "OneDrive",
            "data_type": "windows:timeline:generic",
            "description": None,
            "package_identifier": "Microsoft.SkyDrive.Desktop",
            "start_time": "2018-07-25T12:04:48+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 80)
        self.CheckEventData(event_data, expected_event_values)

    def testParseGenericRowFallbackPackageIdentifier(self):
        """Tests that ParseGenericRow falls back across AppId platforms."""
        plugin = windows_timeline.WindowsTimelinePlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        query = "SELECT StartTime, Payload, AppId FROM Activity"
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        cursor = connection.cursor()
        cursor.execute(
            "SELECT ? AS StartTime, ? AS Payload, ? AS AppId",
            (
                1532520288,
                b'{"appDisplayName": "TestApp"}',
                '[{"application": "C:\\\\app.exe", "platform": "windows_win32"}]',
            ),
        )
        row = cursor.fetchone()
        connection.close()

        plugin.ParseGenericRow(parser_mediator, query, row)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.package_identifier, "C:\\app.exe")

    def testParseMalformedPayloadAndAppId(self):
        """Tests ParseGenericRow and ParseUserEngagedRow on malformed columns."""
        plugin = windows_timeline.WindowsTimelinePlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        generic_query = "SELECT StartTime, Payload, AppId FROM Activity"
        engaged_query = "SELECT StartTime, Payload, PackageName FROM Activity"

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        cursor = connection.cursor()
        try:
            # Generic rows: str Payload, non-dict JSON Payload, unsupported type,
            # invalid JSON Payload, non-list AppId, invalid JSON AppId.
            generic_cases = [
                (1532520288, '{"displayText": "StrApp"}', '["not-a-dict"]'),
                (1532520288, b"[1, 2]", '{"not": "list"}'),
                (1532520288, 12345, "{bad-json"),
                (1532520288, b"{bad-json", "[]"),
            ]
            for start_time, payload, app_id in generic_cases:
                cursor.execute(
                    "SELECT ? AS StartTime, ? AS Payload, ? AS AppId",
                    (start_time, payload, app_id),
                )
                plugin.ParseGenericRow(
                    parser_mediator, generic_query, cursor.fetchone()
                )

            # UserEngaged rows: str Payload with bad duration, non-dict JSON,
            # unsupported Payload type, invalid JSON Payload.
            engaged_cases = [
                (1532520288, '{"activeDurationSeconds": "bad"}', "pkg1"),
                (1532520288, b"[1, 2]", "pkg2"),
                (1532520288, 999, "pkg3"),
                (1532520288, b"\xff\xfe", "pkg4"),
            ]
            for start_time, payload, package_name in engaged_cases:
                cursor.execute(
                    "SELECT ? AS StartTime, ? AS Payload, ? AS PackageName",
                    (start_time, payload, package_name),
                )
                plugin.ParseUserEngagedRow(
                    parser_mediator, engaged_query, cursor.fetchone()
                )
        finally:
            connection.close()

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 8)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 6
        )


if __name__ == "__main__":
    unittest.main()
