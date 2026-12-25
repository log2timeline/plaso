#!/usr/bin/env python3
"""Tests for the ESE database plugin interface."""

import unittest
import uuid

import pyesedb

from plaso.lib import errors
from plaso.parsers import esedb
from plaso.parsers.esedb_plugins import interface

from tests.parsers.esedb_plugins import test_lib


class _FakeLongValue:
    """Fake pyesedb long value for testing."""

    def __init__(self, data=None, string_data=None):
        """Initializes a fake long value."""
        self._data = data
        self._string_data = string_data

    # pylint: disable=invalid-name
    def get_data(self):
        """Retrieves the raw data."""
        return self._data

    def get_data_as_string(self):
        """Retrieves the data as a string."""
        return self._string_data


class _FakeESEDBRecord:
    """Fake pyesedb record for testing."""

    # pylint: disable=invalid-name

    def __init__(self, columns):
        """Initializes a fake ESEDB record.

        Args:
          columns (list[dict[str, object]]): column specifications.
        """
        self._columns = columns
        self.number_of_values = len(columns)

    def get_column_name(self, value_entry):
        """Retrieves the column name."""
        return self._columns[value_entry]["name"]

    def get_column_type(self, value_entry):
        """Retrieves the column type."""
        return self._columns[value_entry]["type"]

    def is_long_value(self, value_entry):
        """Determines if the value is a long value."""
        return self._columns[value_entry].get("long_value") is not None

    def is_multi_value(self, value_entry):
        """Determines if the value is a multi value."""
        return self._columns[value_entry].get("multi_value", False)

    def get_value_data(self, value_entry):
        """Retrieves the raw value data."""
        return self._columns[value_entry].get("value")

    def get_value_data_as_boolean(self, value_entry):
        """Retrieves the value as a boolean."""
        return self._columns[value_entry].get("value")

    def get_value_data_as_floating_point(self, value_entry):
        """Retrieves the value as a floating-point number."""
        return self._columns[value_entry].get("value")

    def get_value_data_as_integer(self, value_entry):
        """Retrieves the value as an integer."""
        return self._columns[value_entry].get("value")

    def get_value_data_as_long_value(self, value_entry):
        """Retrieves the value as a long value."""
        return self._columns[value_entry].get("long_value")

    def get_value_data_as_string(self, value_entry):
        """Retrieves the value as a string."""
        return self._columns[value_entry].get("value")


class _FakeESEDatabase:
    """Fake ESEDatabase for testing."""

    def __init__(self, tables):
        """Initializes a fake ESE database."""
        self._tables = tables
        self.tables = set(tables.keys())

    def GetTableByName(self, table_name):
        """Retrieves a table by name."""
        return self._tables.get(table_name)


class _TestESEDBPlugin(interface.ESEDBPlugin):
    """Test ESEDB plugin."""

    NAME = "test_esedb"

    REQUIRED_TABLES = {
        "EmptyCallbackTable": "",
        "MissingCallbackTable": "NonExistentCallback",
        "MissingTable": "ParseTable",
        "PresentTable": "ParseTable",
    }

    OPTIONAL_TABLES = {"MissingOptionalTable": "ParseTable"}

    def __init__(self):
        """Initializes a test ESEDB plugin."""
        super().__init__()
        self.parsed_tables = []

    def FailingCallback(self, value):
        """Callback that always raises an error."""
        raise RuntimeError(f"failed on {value!r}")

    def ParseTable(self, parser_mediator, table=None, **unused_kwargs):
        """Records the parsed table."""
        _ = parser_mediator
        self.parsed_tables.append(table)


class _FakeEncodableBytes:
    """Fake object exposing a legacy encode('hex') method."""

    # pylint: disable=invalid-name

    def __init__(self, hex_value):
        """Initializes a fake encodable bytes object."""
        self._hex_value = hex_value

    def encode(self, encoding):
        """Encodes the value."""
        if encoding == "hex":
            return self._hex_value
        raise LookupError(encoding)


class ESEDBPluginInterfaceTest(test_lib.ESEDBPluginTestCase):
    """Tests for the ESEDB plugin interface."""

    # pylint: disable=protected-access

    def testConvertValueBinaryDataHelpers(self):
        """Tests the binary data conversion helper methods."""
        plugin = interface.ESEDBPlugin()

        self.assertEqual(plugin._ConvertValueBinaryDataToStringAscii(b"hello"), "hello")
        self.assertIsNone(plugin._ConvertValueBinaryDataToStringAscii(None))
        self.assertIsNone(plugin._ConvertValueBinaryDataToStringAscii(b""))

        self.assertEqual(
            plugin._ConvertValueBinaryDataToStringBase16(
                _FakeEncodableBytes("deadbeef")
            ),
            "deadbeef",
        )
        self.assertIsNone(plugin._ConvertValueBinaryDataToStringBase16(None))

        self.assertEqual(
            plugin._ConvertValueBinaryDataToUBInt64(
                b"\x00\x00\x00\x00\x00\x00\x00\x2a"
            ),
            42,
        )
        self.assertIsNone(plugin._ConvertValueBinaryDataToUBInt64(None))
        with self.assertRaises(errors.ParseError):
            plugin._ConvertValueBinaryDataToUBInt64(b"\x01")

        self.assertEqual(
            plugin._ConvertValueBinaryDataToULInt64(
                b"\x2a\x00\x00\x00\x00\x00\x00\x00"
            ),
            42,
        )
        self.assertIsNone(plugin._ConvertValueBinaryDataToULInt64(None))
        with self.assertRaises(errors.ParseError):
            plugin._ConvertValueBinaryDataToULInt64(b"\x01")

    def testGetRecordValue(self):
        """Tests the _GetRecordValue function across column types and errors."""
        plugin = interface.ESEDBPlugin()
        sample_uuid = uuid.UUID("12345678-1234-5678-1234-567812345678")

        record = _FakeESEDBRecord(
            [
                {
                    "name": "multi",
                    "type": pyesedb.column_types.TEXT,
                    "multi_value": True,
                },
                {"name": "null_col", "type": pyesedb.column_types.NULL},
                {
                    "name": "bool_col",
                    "type": pyesedb.column_types.BOOLEAN,
                    "value": True,
                },
                {
                    "name": "long_bool",
                    "type": pyesedb.column_types.BOOLEAN,
                    "long_value": _FakeLongValue(),
                },
                {
                    "name": "long_int",
                    "type": pyesedb.column_types.INTEGER_32BIT_SIGNED,
                    "long_value": _FakeLongValue(),
                },
                {
                    "name": "guid_col",
                    "type": pyesedb.column_types.GUID,
                    "value": sample_uuid.bytes_le,
                },
                {
                    "name": "guid_none",
                    "type": pyesedb.column_types.GUID,
                    "value": None,
                },
                {
                    "name": "long_guid",
                    "type": pyesedb.column_types.GUID,
                    "long_value": _FakeLongValue(),
                },
                {
                    "name": "float_col",
                    "type": pyesedb.column_types.FLOAT_32BIT,
                    "value": 3.5,
                },
                {
                    "name": "long_float",
                    "type": pyesedb.column_types.DOUBLE_64BIT,
                    "long_value": _FakeLongValue(),
                },
                {
                    "name": "long_str",
                    "type": pyesedb.column_types.LARGE_TEXT,
                    "long_value": _FakeLongValue(string_data="long text"),
                },
                {
                    "name": "long_bin",
                    "type": pyesedb.column_types.LARGE_BINARY_DATA,
                    "long_value": _FakeLongValue(data=b"\x01\x02"),
                },
            ]
        )

        with self.assertRaises(ValueError):
            plugin._GetRecordValue(record, 0)

        self.assertIsNone(plugin._GetRecordValue(record, 1))
        self.assertTrue(plugin._GetRecordValue(record, 2))

        with self.assertRaises(ValueError):
            plugin._GetRecordValue(record, 3)

        with self.assertRaises(ValueError):
            plugin._GetRecordValue(record, 4)

        self.assertEqual(plugin._GetRecordValue(record, 5), sample_uuid)
        self.assertIsNone(plugin._GetRecordValue(record, 6))

        with self.assertRaises(ValueError):
            plugin._GetRecordValue(record, 7)

        self.assertEqual(plugin._GetRecordValue(record, 8), 3.5)

        with self.assertRaises(ValueError):
            plugin._GetRecordValue(record, 9)

        self.assertEqual(plugin._GetRecordValue(record, 10), "long text")
        self.assertEqual(plugin._GetRecordValue(record, 11), b"\x01\x02")

    def testGetRecordValues(self):
        """Tests the _GetRecordValues function edge cases."""
        plugin = _TestESEDBPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        record = _FakeESEDBRecord(
            [
                {
                    "name": "dup",
                    "type": pyesedb.column_types.TEXT,
                    "value": "first",
                },
                {
                    "name": "dup",
                    "type": pyesedb.column_types.TEXT,
                    "value": "second",
                },
                {
                    "name": "missing_cb",
                    "type": pyesedb.column_types.TEXT,
                    "value": "ok",
                },
                {
                    "name": "fail_cb",
                    "type": pyesedb.column_types.BINARY_DATA,
                    "value": b"bad",
                },
                {
                    "name": "multi",
                    "type": pyesedb.column_types.TEXT,
                    "multi_value": True,
                },
            ]
        )

        value_mappings = {
            "missing_cb": "DoesNotExist",
            "fail_cb": "FailingCallback",
        }
        record_values, corrupted = plugin._GetRecordValues(
            parser_mediator, "TestTable", 0, record, value_mappings=value_mappings
        )
        self.assertFalse(corrupted)
        self.assertEqual(record_values["dup"], "first")
        self.assertEqual(record_values["missing_cb"], "ok")
        self.assertIsNone(record_values["fail_cb"])
        self.assertIsNone(record_values["multi"])

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 3)

        # Test abort stops processing record values.
        parser_mediator.SignalAbort()
        record_values, _ = plugin._GetRecordValues(
            parser_mediator, "TestTable", 1, record
        )
        self.assertEqual(record_values, {})

    def testParseESEDatabaseAndProcess(self):
        """Tests _ParseESEDatabase, CheckRequiredTables, and Process."""
        base_plugin = interface.ESEDBPlugin()
        fake_db = _FakeESEDatabase({"PresentTable": "table_obj"})
        self.assertFalse(base_plugin.CheckRequiredTables(fake_db))

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        with self.assertRaises(ValueError):
            base_plugin._ParseESEDatabase(parser_mediator, database=None)

        with self.assertRaises(ValueError):
            base_plugin.Process(parser_mediator, database=None)

        plugin = _TestESEDBPlugin()
        cache = esedb.ESEDBCache()
        plugin.Process(parser_mediator, cache=cache, database=fake_db)
        self.assertEqual(plugin.parsed_tables, ["table_obj"])

        # Test abort during _ParseESEDatabase.
        plugin.parsed_tables = []
        parser_mediator.SignalAbort()
        plugin._ParseESEDatabase(parser_mediator, cache=cache, database=fake_db)
        self.assertEqual(plugin.parsed_tables, [])


if __name__ == "__main__":
    unittest.main()
