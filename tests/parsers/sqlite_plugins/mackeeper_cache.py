#!/usr/bin/env python3
"""Tests for the MacKeeper Cache database plugin."""

import sqlite3
import unittest

from plaso.parsers.sqlite_plugins import mackeeper_cache

from tests.parsers.sqlite_plugins import test_lib


class MacKeeperCachePluginTest(test_lib.SQLitePluginTestCase):
    """Tests for the MacKeeper Cache database plugin."""

    def testProcess(self):
        """Tests the Process function on a MacKeeper Cache database file."""
        plugin = mackeeper_cache.MacKeeperCachePlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["sqlite", "mackeeper_cache.db"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 198)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "added_time": "2013-07-12T19:30:31+00:00",
            "data_type": "mackeeper:cache",
            "description": "Chat Outgoing Message",
            "record_identifier": 16059074,
            "room": "12828340738351e0593f987450z40787",
            "text": (
                "I have received your system scan report and I will start analyzing "
                "it right now."
            ),
            "url": (
                "http://support.kromtech.net/chat/listen/"
                "12828340738351e0593f987450z40787/?client-id=51e0593fa1a24468673655&"
                "callback=jQuery183013571173651143909_1373657420912&_=1373657423647"
            ),
            "user_sid": None,
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 41)
        self.CheckEventData(event_data, expected_event_values)

    def testParseReceiverDataEdgeCases(self):
        """Tests ParseReceiverData on non-UTF-8 bytes, non-str data, and bad time."""
        # pylint: disable=protected-access
        plugin = mackeeper_cache.MacKeeperCachePlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Exercise non-UTF-8 bytes, non-str data, invalid time string, and
        # unsupported time value type (float).
        query = (
            "SELECT d.entry_ID AS id, d.receiver_data AS data, r.request_key, "
            "r.time_stamp AS time_string FROM cfurl_cache_receiver_data d "
            "JOIN cfurl_cache_response r ON d.entry_ID = r.entry_ID"
        )
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        cursor = connection.cursor()
        try:
            for data_value, time_value in ((b"\xff\xfe", "not-a-time"), (12345, 1.5)):
                cursor.execute(
                    "SELECT 1 AS id, ? AS data, "
                    "'http://support.example/chat' AS request_key, "
                    "? AS time_string",
                    (data_value, time_value),
                )
                plugin.ParseReceiverData(parser_mediator, query, cursor.fetchone())
        finally:
            connection.close()

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 3
        )


if __name__ == "__main__":
    unittest.main()
