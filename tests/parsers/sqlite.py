#!/usr/bin/env python3
"""Tests for the SQLite database parser."""

import io
import os
import sqlite3
import stat
import sys
import tempfile
import unittest

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.containers import events
from plaso.parsers import sqlite

# Register all plugins.
from plaso.parsers import sqlite_plugins  # pylint: disable=unused-import

from tests.parsers import test_lib


class _TestFailingFileObject(io.BytesIO):
    """File-like object that raises OSError on read."""

    def __init__(self, error_message="read error"):
        """Initializes a failing file-like object."""
        super().__init__()
        self._error_message = error_message

    # pylint: disable=invalid-name
    def read(self, size=-1):
        """Raises OSError when reading."""
        del size
        raise OSError(self._error_message)


class _TestFileSystem:
    """Test file system stub."""

    def __init__(self, file_entry=None, type_indicator="OS"):
        """Initializes a test file system stub."""
        super().__init__()
        self._file_entry = file_entry
        self.type_indicator = type_indicator

    def GetFileEntryByPathSpec(self, unused_path_spec):
        """Retrieves the configured file entry."""
        return self._file_entry


class _TestFileEntry:
    """Test file entry stub."""

    def __init__(
        self, name="test.db", path_spec=None, file_object=None, file_system=None
    ):
        """Initializes a test file entry stub."""
        super().__init__()
        self._file_system = file_system
        self.file_object = file_object
        self.name = name
        self.path_spec = path_spec

    def GetFileObject(self):
        """Retrieves the configured file-like object."""
        return self.file_object

    def GetFileSystem(self):
        """Retrieves the configured file system."""
        return self._file_system


class _TestSQLitePlugin:
    """Test SQLite parser plugin stub."""

    NAME = "test_plugin"
    REQUIRES_SCHEMA_MATCH = True

    def __init__(self, schema_match=True, raise_error=None):
        """Initializes a test SQLite parser plugin stub."""
        super().__init__()
        self._raise_error = raise_error
        self._schema_match = schema_match

    def CheckRequiredTablesAndColumns(self, unused_database):
        """Checks required tables and columns."""
        return True

    def CheckSchema(self, unused_database):
        """Checks the database schema."""
        return self._schema_match

    def UpdateChainAndProcess(self, unused_parser_mediator, cache=None, database=None):
        """Processes the database or raises a configured error."""
        del cache, database
        if self._raise_error:
            raise self._raise_error


class SQLiteCacheTest(test_lib.ParserTestCase):
    """Tests for the SQLite cache."""

    def testCacheQueryResults(self):
        """Tests the CacheQueryResults function."""
        cache = sqlite.SQLiteCache()

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        cursor = connection.cursor()
        cursor.execute("CREATE TABLE test (key TEXT, val1 TEXT, val2 INTEGER)")

        # Empty result set caches an empty mapping so callers do not re-query.
        cursor.execute("SELECT key, val1, val2 FROM test")
        cache.CacheQueryResults(cursor, "empty_results", "key", ["val1", "val2"])
        self.assertEqual(cache.GetResults("empty_results"), {})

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

        cache.SetResults("lookup", {"a": 1})
        cache.ClearQueryResults()
        self.assertIsNone(cache.GetResults("lookup"))
        self.assertIs(cache.GetRowCache("SELECT 1"), row_cache)
        self.assertIn(123, cache.GetRowCache("SELECT 1"))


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

    def testOpenWithInvalidDatabaseRemovesTemporaryFiles(self):
        """Tests that Open removes the temporary files of an invalid database."""
        with tempfile.TemporaryDirectory() as temporary_directory:
            database = sqlite.SQLiteDatabase(
                "invalid.db", temporary_directory=temporary_directory
            )

            file_object = io.BytesIO(b"This is not a SQLite database." * 100)

            with self.assertRaises(sqlite3.DatabaseError):
                database.Open(file_object)

            self.assertEqual(os.listdir(temporary_directory), [])

            # Closing a database that failed to open should not raise.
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
        with self.assertRaises(sqlite3.DatabaseError):
            database.Open(
                io.BytesIO(b"not a sqlite database"),
                wal_file_object=io.BytesIO(b"wal data"),
            )
        self.assertEqual(database._temp_db_file_path, "")
        self.assertEqual(database._temp_wal_file_path, "")

        # OSError while copying the main database file.
        failing_file = _TestFailingFileObject("read error")
        with self.assertRaises(OSError):
            database.Open(failing_file)

        # OSError while copying the WAL file.
        failing_wal = _TestFailingFileObject("wal read error")
        try:
            with self.assertRaises(OSError):
                database.Open(io.BytesIO(b"db data"), wal_file_object=failing_wal)
        finally:
            database.Close()

    def testOpenWithConnectErrorRemovesTemporaryFiles(self):
        """Tests that Open removes the temporary files if connecting fails."""

        def _FailingConnect(unused_path):
            """Raises OperationalError to simulate a connection failure."""
            raise sqlite3.OperationalError("unable to open database file")

        with tempfile.TemporaryDirectory() as temporary_directory:
            database = sqlite.SQLiteDatabase(
                "test.db", temporary_directory=temporary_directory
            )

            original_connect = sqlite3.connect
            try:
                sqlite3.connect = _FailingConnect
                with self.assertRaises(sqlite3.OperationalError):
                    database.Open(
                        io.BytesIO(b"db data"), wal_file_object=io.BytesIO(b"wal data")
                    )
            finally:
                sqlite3.connect = original_connect

            self.assertEqual(os.listdir(temporary_directory), [])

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

        def _FailingRemove(unused_path):
            """Raises OSError to simulate a removal failure."""
            raise OSError("permission denied")

        original_remove = os.remove
        try:
            os.remove = _FailingRemove
            try:
                database.Close()
            finally:
                os.remove = original_remove

            self.assertEqual(database._temp_db_file_path, "")
            self.assertEqual(database._temp_wal_file_path, "")
        finally:
            if os.path.exists(temp_db_path):
                os.remove(temp_db_path)
            if os.path.exists(temp_wal_path):
                os.remove(temp_wal_path)

    def testOpenWithMissingVirtualTableModule(self):
        """Tests that a virtual table with an unknown module does not abort Open."""
        with tempfile.TemporaryDirectory() as temp_directory:
            db_path = os.path.join(temp_directory, "vtab.sqlite")
            connection = sqlite3.connect(db_path)
            try:
                connection.execute("CREATE TABLE regular (id INTEGER, name TEXT)")
                connection.execute("INSERT INTO regular VALUES (1, 'ok')")
                connection.execute("PRAGMA writable_schema = ON")
                connection.execute(
                    "INSERT INTO sqlite_master (type, name, tbl_name, rootpage, sql) "
                    "VALUES ('table', 'broken_vtab', 'broken_vtab', 0, "
                    "'CREATE VIRTUAL TABLE broken_vtab USING missing_vtab_mod(a)')"
                )
                connection.commit()
            finally:
                connection.close()

            database = sqlite.SQLiteDatabase("vtab.sqlite")
            try:
                with open(db_path, "rb") as file_object:
                    database.Open(file_object)

                self.assertIn("regular", database.tables)
                self.assertEqual(
                    set(database.columns_per_table["regular"]), {"id", "name"}
                )
                self.assertEqual(database.columns_per_table["broken_vtab"], [])
            finally:
                database.Close()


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
        no_path_spec_entry = _TestFileEntry(path_spec=None)
        database, wal_file_entry = parser._OpenDatabaseWithWAL(
            parser_mediator, no_path_spec_entry, io.BytesIO(b""), "test.db"
        )
        self.assertIsNone(database)
        self.assertIsNone(wal_file_entry)

        # Test when WAL file entry returns None for GetFileObject.
        test_wal_entry = _TestFileEntry(file_object=None)
        test_file_system = _TestFileSystem(file_entry=test_wal_entry)
        test_file_entry = _TestFileEntry(
            path_spec=file_entry.path_spec, file_system=test_file_system
        )
        database, wal_file_entry = parser._OpenDatabaseWithWAL(
            parser_mediator, test_file_entry, io.BytesIO(b""), "test.db"
        )
        self.assertIsNone(database)
        self.assertIsNone(wal_file_entry)

        # Test when opening the database with WAL fails with DatabaseError.
        test_wal_entry.file_object = io.BytesIO(b"bad wal")
        database, wal_file_entry = parser._OpenDatabaseWithWAL(
            parser_mediator, test_file_entry, io.BytesIO(b"bad db"), "test.db"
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

        mismatch_plugin = _TestSQLitePlugin(schema_match=False)
        parser._ParseFileEntryWithPlugin(
            parser_mediator, mismatch_plugin, None, "test.db", sqlite.SQLiteCache()
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        failing_plugin = _TestSQLitePlugin(
            schema_match=True, raise_error=RuntimeError("plugin failure")
        )
        parser._ParseFileEntryWithPlugin(
            parser_mediator, failing_plugin, None, "test.db", sqlite.SQLiteCache()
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
        invalid_file_entry = _TestFileEntry(
            name="invalid.db",
            path_spec=None,
            file_object=io.BytesIO(b"not a sqlite db"),
        )
        parser_mediator.SetFileEntry(invalid_file_entry)

        parser.ParseFileEntry(parser_mediator, invalid_file_entry)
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

    def testParseFileEntryRemovesTemporaryFiles(self):
        """Tests that ParseFileEntry removes its temporary files."""
        test_file_path = self._GetTestFilePath(["wal_database.db"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        event_data_stream = events.EventDataStream()
        event_data_stream.path_spec = file_entry.path_spec
        parser_mediator.ProduceEventDataStream(event_data_stream)

        parser = sqlite.SQLiteParser()

        with tempfile.TemporaryDirectory() as temporary_directory:
            parser_mediator.SetTemporaryDirectory(temporary_directory)
            parser.Parse(parser_mediator)

            self.assertEqual(os.listdir(temporary_directory), [])


if __name__ == "__main__":
    unittest.main()
