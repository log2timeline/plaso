#!/usr/bin/env python3
"""Tests for the Windows 10 push notification SQLite database plugin."""

import sqlite3
import unittest

from plaso.parsers.sqlite_plugins import windows_push_notification

from tests.parsers.sqlite_plugins import test_lib


class WindowsPushNotificationPluginTest(test_lib.SQLitePluginTestCase):
    """Tests for the Windows 10 push notification SQLite database plugin."""

    def testProcess(self):
        """Tests the Process function."""
        plugin = windows_push_notification.WindowsPushNotificationPlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["windows", "wpndatabase.db"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 74)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "creation_time": "2020-12-11T19:09:13+00:00",
            "data_type": "windows:push_notification:notification_handler",
            "handler_type": "app:system",
            "identifier": "FamilySafety_Settings",
            "modification_time": "2020-12-11T19:09:13+00:00",
            "service_identifier": "windows.familysafety_cw5n1h2txyewy",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "arrival_time": "2020-12-11T19:11:35.9025799+00:00",
            "boot_time": "2020-12-11T19:08:54.1636157+00:00",
            "data_type": "windows:push_notification:notification",
            "expiration_time": "2020-12-11T19:12:35.9025799+00:00",
            "handler_identifier": (
                "windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows."
                "immersivecontrolpanel"
            ),
            "notification_type": "toast",
            "payload": (
                "<toast activationType='protocol' "
                "launch='ms-settings:connecteddevices'><visual><binding "
                "template='ToastGeneric'><text id='1'>Setting up a device"
                "</text><text id='2'>We're setting up 'PCI Device'.</text>"
                "</binding></visual></toast>"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 68)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessCorrupted(self):
        """Tests that valid notifications are not flagged as corrupted."""
        plugin = windows_push_notification.WindowsPushNotificationPlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["windows", "wpndatabase.db"], plugin
        )

        number_of_notifications = 0
        for event_data in storage_writer.GetAttributeContainers("event_data"):
            if event_data.data_type == "windows:push_notification:notification":
                number_of_notifications += 1
                self.assertFalse(getattr(event_data, "_corrupted"))

        self.assertGreater(number_of_notifications, 0)

    def testParseNotificationRowInvalidPayloadAndType(self):
        """Tests ParseNotificationRow with non-string PayloadType and bad UTF-8."""
        plugin = windows_push_notification.WindowsPushNotificationPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        query = (
            "SELECT Type, Payload, PayloadType, ArrivalTime, ExpiryTime, "
            "BootId, PrimaryId, HandlerId FROM Notification"
        )

        with sqlite3.connect(":memory:") as connection:
            connection.row_factory = sqlite3.Row
            for payload_type, payload in ((123, b""), ("xml", b"bad\xff\xfepayload")):
                row = connection.execute(
                    "SELECT 'toast' AS Type, ? AS Payload, ? AS PayloadType, "
                    "0 AS ArrivalTime, 0 AS ExpiryTime, 0 AS BootId, "
                    "'app' AS PrimaryId, 1 AS HandlerId",
                    (payload, payload_type),
                ).fetchone()
                plugin.ParseNotificationRow(parser_mediator, query, row)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )


if __name__ == "__main__":
    unittest.main()
