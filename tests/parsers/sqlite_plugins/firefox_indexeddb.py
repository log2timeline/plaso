#!/usr/bin/env python3
"""Tests for the Mozilla Firefox IndexedDB database plugin."""

import sqlite3
import struct
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import sqlite
from plaso.parsers.sqlite_plugins import firefox_indexeddb

from tests.parsers.sqlite_plugins import test_lib


@unittest.skipIf(
    firefox_indexeddb.dfindexeddb_gecko is None, "missing dfindexeddb support"
)
class FirefoxIndexedDBPluginTest(test_lib.SQLitePluginTestCase):
    """Tests for the Mozilla Firefox IndexedDB database plugin."""

    def _CreateEncodedValue(self, *pairs):
        """Creates an encoded value.

        Args:
          pairs (tuple[int, int]): tag and data of the structured clone data after
              the header.

        Returns:
          str: hexadecimal representation of the encoded value.
        """
        value_data = b"".join(
            [struct.pack("<II", data, tag) for tag, data in ((0xFFF10000, 0), *pairs)]
        )
        # Snappy data that consists of the uncompressed size and a single literal.
        value_data_size = len(value_data)
        return (bytes([value_data_size, (value_data_size - 1) << 2]) + value_data).hex()

    def _ParseRecordRow(self, encoded_key, encoded_value):
        """Parses a row of a record.

        Args:
          encoded_key (str): hexadecimal representation of the encoded key.
          encoded_value (int|str): identifier of an external file or
              the hexadecimal representation of the encoded value.

        Returns:
          FakeStorageWriter: storage writer.
        """
        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()

        storage_writer = self._CreateStorageWriter()

        parser_mediator = parsers_mediator.ParserMediator()
        parser_mediator.SetStorageWriter(storage_writer)

        if isinstance(encoded_value, str):
            encoded_value = f"X'{encoded_value:s}'"

        query = (
            f"SELECT 'testdb' AS database_name, 'http://127.0.0.1' AS origin, "
            f"'notes' AS object_store_name, X'{encoded_key:s}' AS key, "
            f"{encoded_value!s} AS data"
        )

        database = sqlite3.connect(":memory:")
        try:
            database.row_factory = sqlite3.Row
            row = database.execute(query).fetchone()

            plugin.ParseRecordRow(parser_mediator, query, row)
        finally:
            database.close()

        return storage_writer

    def testCheckRequiredTablesAndColumns(self):
        """Tests the CheckRequiredTablesAndColumns function."""
        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()

        _, database = self._OpenDatabaseFile(["firefox", "indexeddb.sqlite"])
        try:
            result = plugin.CheckRequiredTablesAndColumns(database)
            self.assertTrue(result)

            result = plugin.CheckSchema(database)
            self.assertTrue(result)
        finally:
            database.Close()

        for path_segments in (
            ["chrome", "History"],
            ["firefox", "firefox_10_cookies.sqlite"],
            ["firefox", "places.sqlite"],
            ["safari", "History.db"],
        ):
            _, database = self._OpenDatabaseFile(path_segments)
            try:
                result = plugin.CheckRequiredTablesAndColumns(database)
                self.assertFalse(result)
            finally:
                database.Close()

    def testParseRecordRowWithExternalValue(self):
        """Tests the ParseRecordRow function with a value in an external file."""
        for encoded_value in (0, 0x100000001):
            storage_writer = self._ParseRecordRow("306c33", encoded_value)

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 1)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            expected_event_values = {
                "data_type": "firefox:indexeddb:record",
                "is_external_value": True,
                "javascript_dates": None,
                "key": '"k2"',
                "value": None,
            }

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, expected_event_values)

    def testParseRecordRowWithNumbers(self):
        """Tests the ParseRecordRow function with number values."""
        for pairs, expected_value in (
            # 32-bit integers.
            ([(0xFFFF0003, 0)], "0"),
            ([(0xFFFF0003, 0x7FFFFFFF)], "2147483647"),
            ([(0xFFFF0003, 0x80000000)], "-2147483648"),
            ([(0xFFFF0003, 0xFFFFFFFF)], "-1"),
            # The object: {"x": -1}
            (
                [
                    (0xFFFF0008, 0),
                    (0xFFFF0004, 0x80000001),
                    (0, 0x78),
                    (0xFFFF0003, 0xFFFFFFFF),
                    (0xFFFF0013, 0),
                ],
                '{"x": -1}',
            ),
            # The floating-point values 4294967295 and -1.5
            ([(0x41EFFFFF, 0xFFE00000)], "4294967295"),
            ([(0xBFF80000, 0)], "-1.5"),
            # BigInt values, of which the most significant bit of the data is the sign.
            ([(0xFFFF001D, 0)], "0"),
            ([(0xFFFF001D, 1), (0, 0xFFFFFFFF)], "4294967295"),
            ([(0xFFFF001D, 0x80000001), (0, 5)], "-5"),
            (
                [(0xFFFF001D, 0x80000001), (0xFFFFFFFF, 0xFFFFFFFF)],
                "-18446744073709551615",
            ),
            (
                [(0xFFFF001D, 0x80000002), (0, 0), (0, 1)],
                "-18446744073709551616",
            ),
            # BigInt objects.
            ([(0xFFFF001E, 1), (0, 5)], "5"),
            ([(0xFFFF001E, 0x80000001), (0, 5)], "-5"),
        ):
            encoded_value = self._CreateEncodedValue(*pairs)
            storage_writer = self._ParseRecordRow("306c33", encoded_value)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, {"value": expected_value})

    def testParseRecordRowWithInvalidKey(self):
        """Tests the ParseRecordRow function with a key that cannot be decoded."""
        test_file_path = self._GetTestFilePath(["firefox", "indexeddb.sqlite"])
        self._SkipIfPathNotExists(test_file_path)

        # Use the value of the record that contains a JavaScript Date.
        database = sqlite3.connect(test_file_path)
        try:
            query = "SELECT hex(data) FROM object_data ORDER BY key"
            (encoded_value,) = database.execute(query).fetchone()
        finally:
            database.close()

        # The string key "\u00e9", which is stored as 2 bytes, and a value that cannot
        # be decoded.
        for value, expected_date_times, expected_value, expected_warnings in (
            (
                encoded_value,
                ["2026-11-26T10:00:00.000000+00:00"],
                '{"id": 1, "title": "hello", "created": 2026-11-26T10:00:00.000Z}',
                1,
            ),
            ("00", None, None, 2),
        ):
            storage_writer = self._ParseRecordRow("30806a", value)

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 1)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, expected_warnings)

            expected_event_values = {
                "data_type": "firefox:indexeddb:record",
                "database_name": "testdb",
                "javascript_dates": expected_date_times,
                "key": "0x30806a",
                "object_store_name": "notes",
                "origin": "http://127.0.0.1",
                "value": expected_value,
            }

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, expected_event_values)

    def testParseRecordRowWithInvalidValue(self):
        """Tests the ParseRecordRow function with a value that cannot be decoded."""
        storage_writer = self._ParseRecordRow("306c33", "00")

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        expected_event_values = {
            "data_type": "firefox:indexeddb:record",
            "database_name": "testdb",
            "javascript_dates": None,
            "key": '"k2"',
            "object_store_name": "notes",
            "origin": "http://127.0.0.1",
            "value": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testPluginRegistration(self):
        """Tests that the plugin is registered with the SQLite parser."""
        plugin_names = sqlite.SQLiteParser.GetPluginNames()
        self.assertIn("firefox_indexeddb", plugin_names)

    def testProcess(self):
        """Tests the Process function on a Firefox IndexedDB database."""
        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["firefox", "indexeddb.sqlite"], plugin
        )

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
            "data_type": "firefox:indexeddb:record",
            "database_name": "testdb",
            "is_external_value": False,
            "javascript_dates": ["2026-11-26T10:00:00.000000+00:00"],
            "key": "1",
            "object_store_name": "notes",
            "origin": "http://127.0.0.1:34591",
            "value": (
                '{"id": 1, "title": "hello", "created": 2026-11-26T10:00:00.000Z}'
            ),
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "firefox:indexeddb:record",
            "database_name": "testdb",
            "is_external_value": False,
            "javascript_dates": None,
            "key": '"k2"',
            "object_store_name": "notes",
            "origin": "http://127.0.0.1:34591",
            "value": (
                '{"id": "k2", "title": "world", "blob": Blob(index: 0, size: 3, '
                'type: "text/plain")}'
            ),
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
