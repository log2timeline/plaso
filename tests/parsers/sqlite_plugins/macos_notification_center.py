#!/usr/bin/env python3
"""Tests for the MacOS Notification Center plugin."""

import plistlib
import sqlite3
import unittest

from plaso.parsers.sqlite_plugins import macos_notification_center

from tests.parsers.sqlite_plugins import test_lib


class MacOSNotificationCenterTest(test_lib.SQLitePluginTestCase):
    """Tests for the MacOS Notification Center plugin."""

    def testProcess(self):
        """Tests the Process function."""
        plugin = macos_notification_center.MacOSNotificationCenterPlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["mac_notificationcenter.db"], plugin
        )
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
            "bundle_name": "com.google.santagui",
            "creation_time": "2018-05-02T10:59:18.930155+00:00",
            "data_type": "macos:notification_center:entry",
            "message_body": "KeePassXC can now be run",
            "presented": 1,
            "title": "Santa",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseNotificationcenterRowCorruptPlist(self):
        """Tests malformed XML plist (ExpatError) and non-dict req mark corrupted."""
        plugin = macos_notification_center.MacOSNotificationCenterPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        query = "SELECT dataBlob, bundle_name, timestamp, presented FROM record"

        non_dict_req = plistlib.dumps({"req": "not-a-dict"})
        malformed_xml = b"<?xml version='1.0'?><plist><dict>"

        with sqlite3.connect(":memory:") as connection:
            connection.row_factory = sqlite3.Row
            for blob in (non_dict_req, malformed_xml):
                row = connection.execute(
                    "SELECT ? AS dataBlob, 'com.test' AS bundle_name, "
                    "546951558.0 AS timestamp, 1 AS presented",
                    (blob,),
                ).fetchone()
                plugin.ParseNotificationcenterRow(parser_mediator, query, row)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        for index in range(2):
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.assertTrue(getattr(event_data, "_corrupted"))


if __name__ == "__main__":
    unittest.main()
