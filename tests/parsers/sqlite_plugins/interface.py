#!/usr/bin/env python3
"""Tests for the SQLite plugin interface."""

import sqlite3
import unittest

from dfdatetime import semantic_time as dfdatetime_semantic_time

from plaso.parsers import sqlite
from plaso.parsers.sqlite_plugins import interface

from tests.parsers.sqlite_plugins import test_lib


class _FakeRow:
    """Fake sqlite3.Row for testing helper methods."""

    # pylint: disable=invalid-name

    def __init__(self, values):
        """Initializes a fake row."""
        self._keys = list(values.keys())
        self._values = list(values.values())

    def keys(self):
        """Returns column names."""
        return self._keys

    def __getitem__(self, index):
        """Returns value by index."""
        return self._values[index]

    def __iter__(self):
        """Iterates over row values."""
        return iter(self._values)


class _BadStrValue:
    """Object whose __str__ raises UnicodeDecodeError."""

    def __str__(self):
        """Raises UnicodeDecodeError."""
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid")

    def __repr__(self):
        """Returns representation."""
        return "<BadStrValue>"


class _FakeDatabase:
    """Fake SQLiteDatabase for testing error and abort paths."""

    def __init__(self, query_error=None, rows=None):
        """Initializes a fake database."""
        self._rows = rows or []
        self._query_error = query_error

    def Query(self, query):
        """Returns rows or raises configured error."""
        _ = query
        if self._query_error:
            raise self._query_error
        return self._rows


class TestSQLitePlugin(interface.SQLitePlugin):
    """SQLite plugin for testing purposes."""

    NAME = "test"

    QUERIES = [("SELECT Field1, Field2, Field3 FROM MyTable", "ParseMyTableRow")]

    REQUIRED_STRUCTURE = {"MyTable": frozenset(["Field1"])}

    SCHEMAS = [
        {
            "MyTable": (
                'CREATE TABLE "MyTable" ( `Field1` TEXT, `Field2` INTEGER, '
                "`Field3` BLOB )"
            )
        }
    ]

    def __init__(self):
        """Initializes a SQLite plugin."""
        super().__init__()
        self.results = []

    # pylint: disable=unused-argument
    def ParseMyTableRow(self, parser_mediator, query, row, **unused_kwargs):
        """Parses a MyTable row.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          query (str): query that created the row.
          row (sqlite3.Row): row.
        """
        query_hash = hash(query)

        field1 = self._GetRowValue(query_hash, row, "Field1")
        field2 = self._GetRowValue(query_hash, row, "Field2")
        field3 = self._GetRowValue(query_hash, row, "Field3")

        self.results.append((field1, field2, field3))


class TestSQLitePluginWithFailingRow(TestSQLitePlugin):
    """SQLite plugin for testing purposes that fails to parse a specific row."""

    NAME = "test_with_failing_row"

    # pylint: disable=unused-argument
    def ParseMyTableRow(self, parser_mediator, query, row, **unused_kwargs):
        """Parses a MyTable row.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          query (str): query that created the row.
          row (sqlite3.Row): row.

        Raises:
          ValueError: if the row is the row that is expected to fail.
        """
        query_hash = hash(query)

        field2 = self._GetRowValue(query_hash, row, "Field2")
        if field2 == 3:
            raise ValueError("Unsupported row.")

        super().ParseMyTableRow(parser_mediator, query, row)


class SQLiteInterfaceTest(test_lib.SQLitePluginTestCase):
    """Tests for the SQLite plugin interface."""

    def testProcessWithWAL(self):
        """Tests the Process function on a database with WAL file."""
        plugin = TestSQLitePlugin()
        self._ParseDatabaseFileWithPlugin(
            ["wal_database.db"], plugin, wal_path_segments=["wal_database.db-wal"]
        )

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

        self.assertEqual(plugin.results, expected_results)

    def testProcessWithoutWAL(self):
        """Tests the Process function on a database without WAL file."""
        plugin = TestSQLitePlugin()
        self._ParseDatabaseFileWithPlugin(["wal_database.db"], plugin)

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

        self.assertEqual(plugin.results, expected_results)

    def testProcessWithFailingRow(self):
        """Tests the Process function on a database with a row that fails."""
        plugin = TestSQLitePluginWithFailingRow()
        storage_writer = self._ParseDatabaseFileWithPlugin(["wal_database.db"], plugin)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        expected_results = [
            ("Committed Text 1", 1, None),
            ("Committed Text 2", 2, None),
            ("Committed Text 3", 4, None),
            ("Committed Text 4", 5, None),
            ("Deleted Text 2", 6, None),
            ("Committed Text 5", 7, None),
            ("Committed Text 6", 8, None),
            ("Committed Text 7", 9, None),
            ("Unhashable Row 1", 10, b"Binary Text!\x01\x02\x03"),
        ]

        self.assertEqual(plugin.results, expected_results)

    def testCheckSchema(self):
        """Tests the CheckSchema function."""
        plugin = TestSQLitePlugin()

        # Test matching schema.
        _, database = self._OpenDatabaseFile(["wal_database.db"])

        schema_match = plugin.CheckSchema(database)
        self.assertTrue(schema_match)

        # Test schema change with WAL.
        _, database = self._OpenDatabaseFile(
            ["wal_database.db"], wal_path_segments=["wal_database.db-wal"]
        )
        schema_match = plugin.CheckSchema(database)
        self.assertFalse(schema_match)

        # Add schema change from WAL file and test again.
        plugin.SCHEMAS.append(
            {
                "MyTable": (
                    'CREATE TABLE "MyTable" ( `Field1` TEXT, `Field2` INTEGER, '
                    "`Field3` BLOB , NewField TEXT)"
                ),
                "NewTable": (
                    "CREATE TABLE NewTable(NewTableField1 TEXT, NewTableField2 TEXT)"
                ),
            }
        )
        schema_match = plugin.CheckSchema(database)
        self.assertTrue(schema_match)

        # Test without original schema.
        del plugin.SCHEMAS[0]

        schema_match = plugin.CheckSchema(database)
        self.assertTrue(schema_match)

    def testDateTimeAndHashHelpers(self):
        """Tests row datetime conversion helpers and _HashRow."""
        plugin = TestSQLitePlugin()
        row = _FakeRow(
            {
                "dt_empty": "",
                "dt_valid": "2020-01-02 03:04:05",
                "cocoa_none": None,
                "cocoa_valid": 600000000,
                "ft_none": None,
                "ft_zero": 0,
                "ft_valid": 132224366450000000,
                "java_none": None,
                "java_zero": 0,
                "java_valid": 1577934245000,
                "us_none": None,
                "us_zero": 0,
                "us_valid": 1577934245000000,
                "ms_none": None,
                "ms_zero": 0,
                "ms_valid": 1577934245000,
            }
        )
        query_hash = hash("SELECT * FROM helper_test")

        self.assertIsNone(
            plugin._GetDateTimeStringRowValue(  # pylint: disable=protected-access
                query_hash, row, "dt_empty"
            )
        )
        dt_val = plugin._GetDateTimeStringRowValue(  # pylint: disable=protected-access
            query_hash, row, "dt_valid"
        )
        self.assertEqual(
            dt_val.CopyToDateTimeStringISO8601(), "2020-01-02T03:04:05+00:00"
        )

        self.assertIsNone(
            plugin._GetCocoaTimeRowValue(  # pylint: disable=protected-access
                query_hash, row, "cocoa_none"
            )
        )
        self.assertIsNotNone(
            plugin._GetCocoaTimeRowValue(  # pylint: disable=protected-access
                query_hash, row, "cocoa_valid"
            )
        )

        self.assertIsNone(
            plugin._GeFiletimeRowValue(  # pylint: disable=protected-access
                query_hash, row, "ft_none"
            )
        )
        self.assertIsInstance(
            plugin._GeFiletimeRowValue(  # pylint: disable=protected-access
                query_hash, row, "ft_zero"
            ),
            dfdatetime_semantic_time.NotSet,
        )
        self.assertIsNotNone(
            plugin._GeFiletimeRowValue(  # pylint: disable=protected-access
                query_hash, row, "ft_valid"
            )
        )

        self.assertIsNone(
            plugin._GetJavaTimeRowValue(  # pylint: disable=protected-access
                query_hash, row, "java_none"
            )
        )
        self.assertIsInstance(
            plugin._GetJavaTimeRowValue(  # pylint: disable=protected-access
                query_hash, row, "java_zero"
            ),
            dfdatetime_semantic_time.NotSet,
        )
        self.assertIsNotNone(
            plugin._GetJavaTimeRowValue(  # pylint: disable=protected-access
                query_hash, row, "java_valid"
            )
        )

        self.assertIsNone(
            plugin._GetPosixTimeInMicrosecondsRowValue(  # pylint: disable=protected-access
                query_hash, row, "us_none"
            )
        )
        self.assertIsInstance(
            plugin._GetPosixTimeInMicrosecondsRowValue(  # pylint: disable=protected-access
                query_hash, row, "us_zero"
            ),
            dfdatetime_semantic_time.NotSet,
        )
        self.assertIsNotNone(
            plugin._GetPosixTimeInMicrosecondsRowValue(  # pylint: disable=protected-access
                query_hash, row, "us_valid"
            )
        )
        self.assertIsNone(
            plugin._GetPosixTimeInMillisecondsRowValue(  # pylint: disable=protected-access
                query_hash, row, "ms_none"
            )
        )
        self.assertIsInstance(
            plugin._GetPosixTimeInMillisecondsRowValue(  # pylint: disable=protected-access
                query_hash, row, "ms_zero"
            ),
            dfdatetime_semantic_time.NotSet,
        )
        self.assertIsNotNone(
            plugin._GetPosixTimeInMillisecondsRowValue(  # pylint: disable=protected-access
                query_hash, row, "ms_valid"
            )
        )

        # _HashRow distinguishes column boundaries, types, and unhashable values.
        self.assertNotEqual(
            plugin._HashRow(["a b", "c"]),  # pylint: disable=protected-access
            plugin._HashRow(["a", "b c"]),  # pylint: disable=protected-access
        )
        self.assertNotEqual(
            plugin._HashRow([None]),  # pylint: disable=protected-access
            plugin._HashRow(["None"]),  # pylint: disable=protected-access
        )
        self.assertNotEqual(
            plugin._HashRow([1]),  # pylint: disable=protected-access
            plugin._HashRow(["1"]),  # pylint: disable=protected-access
        )
        unhashable_row_hash = plugin._HashRow(  # pylint: disable=protected-access
            [bytearray(b"abc"), "ok"]
        )
        self.assertEqual(
            unhashable_row_hash,
            hash(((bytearray, repr(bytearray(b"abc"))), (str, "ok"))),
        )

    def testErrorAndAbortPaths(self):
        """Tests error handling, missing callbacks, and abort in SQLitePlugin."""
        base_plugin = interface.SQLitePlugin()
        self.assertFalse(base_plugin.CheckRequiredTablesAndColumns(_FakeDatabase()))

        # CheckRequiredTablesAndColumns missing table and missing column.
        plugin = TestSQLitePlugin()
        missing_table_db = type("DB", (), {"tables": set(), "columns_per_table": {}})()
        self.assertFalse(plugin.CheckRequiredTablesAndColumns(missing_table_db))

        missing_col_db = type(
            "DB", (), {"tables": {"MyTable"}, "columns_per_table": {"MyTable": set()}}
        )()
        self.assertFalse(plugin.CheckRequiredTablesAndColumns(missing_col_db))

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        cache = sqlite.SQLiteCache()

        # Duplicate row is skipped via row_cache.
        seen_rows = []
        dup_db = _FakeDatabase(rows=[["dup"], ["dup"]])
        plugin._ParseSQLiteDatabase(  # pylint: disable=protected-access
            parser_mediator,
            dup_db,
            "SELECT dup",
            lambda mediator, query, row, **kw: seen_rows.append(row),
            cache,
        )
        self.assertEqual(len(seen_rows), 1)

        with self.assertRaises(ValueError):
            base_plugin.Process(parser_mediator, cache=None, database=_FakeDatabase())
        with self.assertRaises(ValueError):
            base_plugin.Process(parser_mediator, cache=cache, database=None)

        # Query raising sqlite3.DatabaseError produces a warning.
        plugin = TestSQLitePlugin()
        failing_db = _FakeDatabase(query_error=sqlite3.DatabaseError("corrupt"))
        plugin._ParseSQLiteDatabase(  # pylint: disable=protected-access
            parser_mediator, failing_db, "SELECT 1", plugin.ParseMyTableRow, cache
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Callback raising an exception produces a warning.
        def _FailingCallback(*args, **kwargs):
            _ = (args, kwargs)
            raise RuntimeError("boom")

        row_db = _FakeDatabase(rows=[["val1"]])
        plugin._ParseSQLiteDatabase(  # pylint: disable=protected-access
            parser_mediator, row_db, "SELECT 2", _FailingCallback, cache
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )

        # Abort in _ParseSQLiteDatabase stops row iteration.
        parser_mediator.SignalAbort()
        plugin._ParseSQLiteDatabase(  # pylint: disable=protected-access
            parser_mediator, row_db, "SELECT 3", _FailingCallback, cache
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )

        # Process with abort and with missing callback method.
        class _MissingCallbackPlugin(interface.SQLitePlugin):
            NAME = "missing_cb"
            QUERIES = [("SELECT 1", "DoesNotExist")]

        missing_plugin = _MissingCallbackPlugin()
        missing_plugin.Process(parser_mediator, cache=cache, database=row_db)

        fresh_mediator = self._CreateParserMediator(storage_writer)
        missing_plugin.Process(fresh_mediator, cache=cache, database=row_db)


if __name__ == "__main__":
    unittest.main()
