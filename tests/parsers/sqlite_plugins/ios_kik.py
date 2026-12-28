#!/usr/bin/env python3
"""Tests for the iOS Kik messenger SQLite database plugin."""

import os
import sqlite3
import tempfile
import unittest

from plaso.parsers import sqlite
from plaso.parsers.sqlite_plugins import ios_kik

from tests.parsers.sqlite_plugins import test_lib


class IOSKikMessageTest(test_lib.SQLitePluginTestCase):
    """Tests for the iOS Kik messenger SQLite database plugin."""

    def testProcess(self):
        """Test the Process function."""
        plugin = ios_kik.IOSKikPlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["ios", "kik.sqlite"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 60)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "application_display_name": "Ken Doh",
            "data_type": "ios:kik:messaging",
            "message_body": "Hello",
            "message_status": 94,
            "message_type": 2,
            "received_time": "2015-06-29T12:26:11.584833+00:00",
            "username": "ken.doh",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessJoinsOnZPKAndPreservesOrphanMessages(self):
        """Tests that ZKIKMESSAGE joins on ZKIKUSER.Z_PK and keeps orphans."""
        plugin = ios_kik.IOSKikPlugin()
        with tempfile.TemporaryDirectory() as temp_directory:
            db_path = os.path.join(temp_directory, "kik.sqlite")
            connection = sqlite3.connect(db_path)
            try:
                connection.execute(
                    "CREATE TABLE ZKIKUSER ("
                    "Z_PK INTEGER PRIMARY KEY, ZEXTRA INTEGER, "
                    "ZUSERNAME VARCHAR, ZDISPLAYNAME VARCHAR)"
                )
                connection.execute(
                    "CREATE TABLE ZKIKMESSAGE ("
                    "Z_PK INTEGER PRIMARY KEY, ZRECEIVEDTIMESTAMP TIMESTAMP, "
                    "ZSTATE INTEGER, ZTYPE INTEGER, ZBODY VARCHAR, ZUSER INTEGER)"
                )
                # Z_PK=10 has ZEXTRA=99 so joining on ZEXTRA would fail to match.
                connection.execute(
                    "INSERT INTO ZKIKUSER VALUES (10, 99, 'alice', 'Alice')"
                )
                connection.execute(
                    "INSERT INTO ZKIKMESSAGE VALUES (1, 457273571.0, 94, 2, 'hi', 10)"
                )
                # Orphan message with unknown ZUSER=42 must still be preserved.
                connection.execute(
                    "INSERT INTO ZKIKMESSAGE VALUES "
                    "(2, 457273572.0, 94, 2, 'orphan', 42)"
                )
                connection.commit()
            finally:
                connection.close()

            database = sqlite.SQLiteDatabase("kik.sqlite")
            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)
            cache = sqlite.SQLiteCache()
            with open(db_path, "rb") as file_object:
                database.Open(file_object)
                try:
                    self.assertTrue(plugin.CheckRequiredTablesAndColumns(database))
                    plugin.Process(parser_mediator, cache=cache, database=database)
                finally:
                    database.Close()

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        event_0 = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_0.username, "alice")
        event_1 = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(event_1.message_body, "orphan")
        self.assertIsNone(event_1.username)


if __name__ == "__main__":
    unittest.main()
