#!/usr/bin/env python3
"""Tests for the SQLite database parser."""

import io
import os
import sqlite3
import stat
import sys
import tempfile
import unittest
from unittest import mock

from plaso.parsers import sqlite

# Register all plugins.
from plaso.parsers import sqlite_plugins  # pylint: disable=unused-import

from tests.parsers import test_lib


class SQLiteCacheTest(test_lib.ParserTestCase):
    """Tests for the SQLite cache."""

    def testCacheQueryResults(self):
        """Tests the CacheQueryResults function."""
        cache = sqlite.SQLiteCache()

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        cursor = connection.cursor()
        cursor.execute("CREATE TABLE test (key TEXT, val1 TEXT, val2 INTEGER)")

        # Empty result set.
        cursor.execute("SELECT key, val1, val2 FROM test")
        cache.CacheQueryResults(cursor, "empty_results", "key", ["val1", "val2"])
        self.assertFalse(hasattr(cache, "empty_results"))

        # Populated result set.
        cursor.execute("INSERT INTO test VALUES ('k1', 'a', 1), ('k2', 'b', 2)")
        cursor.execute("SELECT key, val1, val2 FROM test")
        cache.CacheQueryResults(cursor, "cached_results", "key", ["val1", "val2"])
        self.assertEqual(
            getattr(cache, "cached_results"), {"k1": ["a", 1], "k2": ["b", 2]}
        )

        connection.close()

    def testGetRowCache(self):
        """Tests the GetRowCache function."""
        cache = sqlite.SQLiteCache()

        row_cache = cache.GetRowCache("SELECT 1")
        self.assertEqual(row_cache, set())
        row_cache.add(123)
        self.assertIs(cache.GetRowCache("SELECT 1"), row_cache)


class SQLiteDatabaseTest(test_lib.ParserTestCase):
    """Tests for the SQLite database."""

    # pylint: disable=protected-access

    # TODO: add tests for tables property

    def testCopyFileObjectToTemporaryFile(self):
        """Tests the _CopyFileObjectToTemporaryFile function."""
        database = sqlite.SQLiteDatabase("test.db")

        # Use data larger than the read buffer to test multiple reads.
        test_data = bytes(range(256)) * 300
        self.assertGreater(len(test_data), database._READ_BUFFER_SIZE)

        file_object = io.BytesIO(test_data)

        # The copy should start at the beginning of the file-like object.
        file_object.seek(1024, os.SEEK_SET)

        temporary_file = io.BytesIO()
        database._CopyFileObjectToTemporaryFile(file_object, temporary_file)
        self.assertEqual(temporary_file.getvalue(), test_data)

        file_object = io.BytesIO(b"")
        temporary_file = io.BytesIO()
        database._CopyFileObjectToTemporaryFile(file_object, temporary_file)
        self.assertEqual(temporary_file.getvalue(), b"")

    # TODO: add tests for Open and Close

    def testOpenClose(self):
        """Tests the Open and Close functions."""
        database_file_path = self._GetTestFilePath(["android", "contacts2.db"])
        self._SkipIfPathNotExists(database_file_path)

        database = sqlite.SQLiteDatabase("contacts2.db")
        with open(database_file_path, "rb") as database_file_object:
            database.Open(database_file_object)
            database.Close()

    def testOpenCloseOnDatabaseWithDotInTableName(self):
        """Tests Open and Close on a database with a dot in a table name."""
        database_file_path = self._GetTestFilePath(["data.db"])
        self._SkipIfPathNotExists(database_file_path)

        database = sqlite.SQLiteDatabase("data.db")
        with open(database_file_path, "rb") as database_file_object:
            database.Open(database_file_object)
            database.Close()

    def testOpenCloseOnDatabaseWithDoubleQuoteInTableName(self):
        """Tests Open and Close on a database with a double quote in a table name."""
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_file_path = os.path.join(temporary_directory, "events.db")

            connection = sqlite3.connect(database_file_path)
            connection.execute('CREATE TABLE "events""log" (field1 INTEGER)')
            connection.commit()
            connection.close()

            with open(database_file_path, "rb") as file_object:
                database_file_object = io.BytesIO(file_object.read())

        database = sqlite.SQLiteDatabase("events.db")
        database.Open(database_file_object)

        try:
            self.assertIn('events"log', database.tables)
            self.assertEqual(database.columns_per_table['events"log'], ["field1"])
        finally:
            database.Close()

    def testQueryOnDatabaseWithWAL(self):
        """Tests the Query function on a database with a WAL file."""
        database_file_path = self._GetTestFilePath(["wal_database.db"])
        self._SkipIfPathNotExists(database_file_path)

        database_wal_file_path = self._GetTestFilePath(["wal_database.db-wal"])
        self._SkipIfPathNotExists(database_wal_file_path)

        database = sqlite.SQLiteDatabase("wal_database.db")
        with open(database_file_path, "rb") as database_file_object:
            with open(database_wal_file_path, "rb") as wal_file_object:
                database.Open(database_file_object, wal_file_object=wal_file_object)

        row_results = []
        for row in database.Query("SELECT * FROM MyTable"):
            row_results.append((row["Field1"], row["Field2"], row["Field3"]))

        expected_results = [
            ("Committed Text 1", 1, None),
            ("Committed Text 2", 2, None),
            ("Modified Committed Text 3", 4, None),
            ("Committed Text 4", 5, None),
            ("Committed Text 5", 7, None),
            ("Committed Text 6", 8, None),
            ("Committed Text 7", 9, None),
            ("Unhashable Row 1", 10, b"Binary Text!\x01\x02\x03"),
            ("Unhashable Row 2", 11, b"More Binary Text!\x01\x02\x03"),
            ("New Text 1", 12, None),
            ("New Text 2", 13, None),
        ]
        self.assertEqual(expected_results, row_results)

    @unittest.skipIf(
        sys.platform.startswith("win"),
        "POSIX file mode bits are not meaningful on Windows.",
    )
    def testOpenWithWALRestrictsTemporaryFileMode(self):
        """Tests that the temporary WAL copy is created with mode 0600."""
        database_file_path = self._GetTestFilePath(["wal_database.db"])
        self._SkipIfPathNotExists(database_file_path)

        database_wal_file_path = self._GetTestFilePath(["wal_database.db-wal"])
        self._SkipIfPathNotExists(database_wal_file_path)

        database = sqlite.SQLiteDatabase("wal_database.db")

        # Force a permissive umask so the assertion exercises the explicit mode
        # instead of whatever the environment happens to mask off.
        original_umask = os.umask(0o022)
        try:
            with open(database_file_path, "rb") as database_file_object:
                with open(database_wal_file_path, "rb") as wal_file_object:
                    database.Open(database_file_object, wal_file_object=wal_file_object)

            # pylint: disable=protected-access
            temporary_wal_file_path = database._temp_wal_file_path
            # pylint: enable=protected-access
            mode = stat.S_IMODE(os.stat(temporary_wal_file_path).st_mode)
            self.assertEqual(0o600, mode)
        finally:
            os.umask(original_umask)
            database.Close()

    def testQueryOnDatabaseWithoutWAL(self):
        """Tests the Query function on a database without a WAL file."""
        database_file_path = self._GetTestFilePath(["wal_database.db"])
        self._SkipIfPathNotExists(database_file_path)

        database = sqlite.SQLiteDatabase("wal_database.db")
        with open(database_file_path, "rb") as database_file_object:
            database.Open(database_file_object)

        row_results = []
        for row in database.Query("SELECT * FROM MyTable"):
            row_results.append((row["Field1"], row["Field2"], row["Field3"]))

        expected_results = [
            ("Committed Text 1", 1, None),
            ("Committed Text 2", 2, None),
            ("Deleted Text 1", 3, None),
            ("Committed Text 3", 4, None),
            ("Committed Text 4", 5, None),
            ("Deleted Text 2", 6, None),
            ("Committed Text 5", 7, None),
            ("Committed Text 6", 8, None),
            ("Committed Text 7", 9, None),
            ("Unhashable Row 1", 10, b"Binary Text!\x01\x02\x03"),
        ]
        self.assertEqual(expected_results, row_results)

    def testOpenErrors(self):
        """Tests the Open function error handling."""
        database = sqlite.SQLiteDatabase("test.db")

        with self.assertRaises(ValueError):
            database.Open(None)

        # Invalid SQLite database file without WAL.
        with self.assertRaises(sqlite3.DatabaseError):
            database.Open(io.BytesIO(b"not a sqlite database"))
        self.assertEqual(database._temp_db_file_path, "")

        # Invalid SQLite database file with WAL cleans up both temporary files.
        mock_connection = mock.MagicMock()
        mock_connection.cursor.return_value.execute.side_effect = sqlite3.DatabaseError(
            "corrupt database"
        )
        with mock.patch("sqlite3.connect", return_value=mock_connection):
            with self.assertRaises(sqlite3.DatabaseError):
                database.Open(
                    io.BytesIO(b"not a sqlite database"),
                    wal_file_object=io.BytesIO(b"wal data"),
                )
        self.assertEqual(database._temp_db_file_path, "")
        self.assertEqual(database._temp_wal_file_path, "")

        # OSError while copying the main database file.
        failing_file = mock.MagicMock()
        failing_file.read.side_effect = OSError("read error")
        with self.assertRaises(OSError):
            database.Open(failing_file)

        # OSError while copying the WAL file.
        failing_wal = mock.MagicMock()
        failing_wal.read.side_effect = OSError("wal read error")
        try:
            with self.assertRaises(OSError):
                database.Open(io.BytesIO(b"db data"), wal_file_object=failing_wal)
        finally:
            database.Close()

    def testCloseRemoveErrors(self):
        """Tests the Close function when removing temporary files fails."""
        database_file_path = self._GetTestFilePath(["wal_database.db"])
        self._SkipIfPathNotExists(database_file_path)

        database_wal_file_path = self._GetTestFilePath(["wal_database.db-wal"])
        self._SkipIfPathNotExists(database_wal_file_path)

        database = sqlite.SQLiteDatabase("wal_database.db")
        with open(database_file_path, "rb") as database_file_object:
            with open(database_wal_file_path, "rb") as wal_file_object:
                database.Open(database_file_object, wal_file_object=wal_file_object)

        temp_db_path = database._temp_db_file_path
        temp_wal_path = database._temp_wal_file_path

        try:
            with (
                mock.patch("os.path.exists", return_value=True),
                mock.patch("os.remove", side_effect=OSError("permission denied")),
            ):
                database.Close()

            self.assertEqual(database._temp_db_file_path, "")
            self.assertEqual(database._temp_wal_file_path, "")
        finally:
            if os.path.exists(temp_db_path):
                os.remove(temp_db_path)
            if os.path.exists(temp_wal_path):
                os.remove(temp_wal_path)


class SQLiteParserTest(test_lib.ParserTestCase):
    """Tests for the SQLite database parser."""

    # pylint: disable=protected-access

    def testOpenDatabaseWithWAL(self):
        """Tests the _OpenDatabaseWithWAL function."""
        parser = sqlite.SQLiteParser()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        test_file_path = self._GetTestFilePath(["wal_database.db-wal"])
        self._SkipIfPathNotExists(test_file_path)

        file_entry = self._GetTestFileEntry(["wal_database.db"])
        file_object = file_entry.GetFileObject()

        database, wal_file_entry = parser._OpenDatabaseWithWAL(
            parser_mediator, file_entry, file_object, "wal_database.db"
        )
        self.assertIsNotNone(database)
        self.assertIsNotNone(wal_file_entry)

        try:
            self.assertEqual(wal_file_entry.name, "wal_database.db-wal")

            row_results = [
                row["Field1"] for row in database.Query("SELECT Field1 FROM MyTable")
            ]
            self.assertIn("New Text 1", row_results)
            self.assertIn("Modified Committed Text 3", row_results)
            self.assertNotIn("Deleted Text 1", row_results)

        finally:
            database.Close()

        # Test with a database without a WAL file.
        file_entry = self._GetTestFileEntry(["android", "contacts2.db"])
        file_object = file_entry.GetFileObject()

        database, wal_file_entry = parser._OpenDatabaseWithWAL(
            parser_mediator, file_entry, file_object, "contacts2.db"
        )
        self.assertIsNone(database)
        self.assertIsNone(wal_file_entry)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test with a file entry that has no path_spec.
        mock_file_entry = mock.MagicMock()
        mock_file_entry.path_spec = None
        database, wal_file_entry = parser._OpenDatabaseWithWAL(
            parser_mediator, mock_file_entry, io.BytesIO(b""), "test.db"
        )
        self.assertIsNone(database)
        self.assertIsNone(wal_file_entry)

        # Test when WAL file entry returns None for GetFileObject.
        mock_wal_entry = mock.MagicMock()
        mock_wal_entry.GetFileObject.return_value = None
        mock_file_system = mock.MagicMock()
        mock_file_system.type_indicator = "OS"
        mock_file_system.GetFileEntryByPathSpec.return_value = mock_wal_entry
        mock_file_entry = mock.MagicMock()
        mock_file_entry.path_spec = file_entry.path_spec
        mock_file_entry.GetFileSystem.return_value = mock_file_system
        database, wal_file_entry = parser._OpenDatabaseWithWAL(
            parser_mediator, mock_file_entry, io.BytesIO(b""), "test.db"
        )
        self.assertIsNone(database)
        self.assertIsNone(wal_file_entry)

        # Test when opening the database with WAL fails with DatabaseError.
        mock_wal_entry.GetFileObject.return_value = io.BytesIO(b"bad wal")
        database, wal_file_entry = parser._OpenDatabaseWithWAL(
            parser_mediator, mock_file_entry, io.BytesIO(b"bad db"), "test.db"
        )
        self.assertIsNone(database)
        self.assertIsNone(wal_file_entry)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testParseFileEntryWithPluginErrors(self):
        """Tests _ParseFileEntryWithPlugin schema mismatch and exception handling."""
        parser = sqlite.SQLiteParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        mock_plugin = mock.MagicMock()
        mock_plugin.NAME = "test_plugin"
        mock_plugin.REQUIRES_SCHEMA_MATCH = True
        mock_plugin.CheckRequiredTablesAndColumns.return_value = True
        mock_plugin.CheckSchema.return_value = False

        parser._ParseFileEntryWithPlugin(
            parser_mediator, mock_plugin, None, "test.db", sqlite.SQLiteCache()
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        mock_plugin.CheckSchema.return_value = True
        mock_plugin.UpdateChainAndProcess.side_effect = RuntimeError("plugin failure")
        parser._ParseFileEntryWithPlugin(
            parser_mediator, mock_plugin, None, "test.db", sqlite.SQLiteCache()
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )

    def testParseFileEntryErrorsAndWAL(self):
        """Tests ParseFileEntry on invalid database and database with WAL."""
        parser = sqlite.SQLiteParser()

        # Invalid SQLite file produces an extraction warning.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        mock_file_entry = mock.MagicMock()
        mock_file_entry.name = "invalid.db"
        mock_file_entry.path_spec = None
        mock_file_entry.GetFileObject.return_value = io.BytesIO(b"not a sqlite db")
        parser_mediator.SetFileEntry(mock_file_entry)

        parser.ParseFileEntry(parser_mediator, mock_file_entry)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Database with WAL exercises the WAL parsing path in ParseFileEntry.
        storage_writer = self._ParseFile(["wal_database.db"], parser)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )

    def testEnablePlugins(self):
        """Tests the EnablePlugins function."""
        parser = sqlite.SQLiteParser()

        number_of_plugins = len(parser._plugin_classes)

        parser.EnablePlugins([])
        self.assertEqual(len(parser._plugins_per_name), 0)

        parser.EnablePlugins(parser.ALL_PLUGINS)
        self.assertEqual(len(parser._plugins_per_name), number_of_plugins)

        parser.EnablePlugins(["chrome_27_history"])
        self.assertEqual(len(parser._plugins_per_name), 1)

    def testGetFormatSpecification(self):
        """Tests the GetFormatSpecification function."""
        format_specification = sqlite.SQLiteParser.GetFormatSpecification()
        self.assertIsNotNone(format_specification)

    def testParseFileEntry(self):
        """Tests the ParseFileEntry function."""
        parser = sqlite.SQLiteParser()
        storage_writer = self._ParseFile(["android", "contacts2.db"], parser)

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

    def testParseFileEntryOnDatabaseWithDotInTableName(self):
        """Tests ParseFileEntry on a database with a dot in a table name."""
        parser = sqlite.SQLiteParser()
        storage_writer = self._ParseFile(["data.db"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)


if __name__ == "__main__":
    unittest.main()
