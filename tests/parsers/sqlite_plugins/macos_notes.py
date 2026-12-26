#!/usr/bin/env python3
"""Tests for MacOS notes plugin."""

import os
import sqlite3
import unittest

from plaso.parsers import sqlite
from plaso.parsers.sqlite_plugins import macos_notes

from tests import test_lib as shared_test_lib
from tests.parsers.sqlite_plugins import test_lib


class MacOSNotesTest(test_lib.SQLitePluginTestCase):
    """Tests for MacOS notes database plugin."""

    def testProcess(self):
        """Test the Process function on a Mac Notes file."""
        plugin_object = macos_notes.MacOSNotesPlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["macos", "NotesV7.storedata"], plugin_object
        )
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
            "creation_time": "2014-02-11T02:38:27.097813+00:00",
            "data_type": "macos:notes:entry",
            "modification_time": "2015-07-31T19:05:46.372972+00:00",
            "text": (
                "building 4th brandy gibs microsoft office body soul and peace "
                "example.com 3015555555: plumbing and heating claim#123456 Small "
                "business "
            ),
            "title": "building 4th brandy gibs",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessJoinsOnZBodyForeignKey(self):
        """Tests that notes join ZNOTEBODY.Z_PK to ZNOTE.ZBODY, not ZNOTE.Z_PK."""
        plugin_object = macos_notes.MacOSNotesPlugin()

        with shared_test_lib.TempDirectory() as temp_directory:
            db_path = os.path.join(temp_directory, "NotesV7.storedata")
            connection = sqlite3.connect(db_path)
            try:
                connection.execute(
                    "CREATE TABLE ZNOTE (Z_PK INTEGER PRIMARY KEY, ZBODY INTEGER, "
                    "ZDATECREATED TIMESTAMP, ZDATEEDITED TIMESTAMP, ZTITLE VARCHAR)"
                )
                connection.execute(
                    "CREATE TABLE ZNOTEBODY (Z_PK INTEGER PRIMARY KEY, "
                    "ZHTMLSTRING VARCHAR)"
                )
                connection.execute(
                    "INSERT INTO ZNOTE (Z_PK, ZBODY, ZDATECREATED, ZDATEEDITED, "
                    "ZTITLE) VALUES (2, 5, 413779107.0, 460062346.0, 'Note A')"
                )
                connection.execute(
                    "INSERT INTO ZNOTEBODY (Z_PK, ZHTMLSTRING) "
                    "VALUES (5, '<p>Body A</p>')"
                )
                connection.commit()
            finally:
                connection.close()

            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)
            database = sqlite.SQLiteDatabase("NotesV7.storedata")
            with open(db_path, "rb") as file_object:
                database.Open(file_object)
                try:
                    self.assertTrue(
                        plugin_object.CheckRequiredTablesAndColumns(database)
                    )
                    plugin_object.UpdateChainAndProcess(
                        parser_mediator,
                        cache=sqlite.SQLiteCache(),
                        database=database,
                    )
                finally:
                    database.Close()

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.title, "Note A")
        self.assertEqual(event_data.text, "Body A")


if __name__ == "__main__":
    unittest.main()
