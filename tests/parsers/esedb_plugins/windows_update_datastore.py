#!/usr/bin/env python3
"""Tests for the Windows Update datastore ESE database file."""

import struct
import types
import unittest
import uuid

import pyesedb

from plaso.lib import errors
from plaso.parsers.esedb_plugins import windows_update_datastore

from tests.parsers.esedb_plugins import test_lib


class TestESEDBRecord:
    """ESE database record for testing.

    Attributes:
      number_of_values (int): number of values.
    """

    # Note: that the following functions do not follow the style guide
    # because they are part of the pyesedb record interface.
    # pylint: disable=invalid-name

    def __init__(self, values):
        """Initializes an ESE database record for testing.

        Args:
          values (list[tuple[str, int, object]]): column name, column type and value,
              where a list represents a multi value and an exception is raised when
              the value is read.
        """
        super().__init__()
        self._values = values
        self.number_of_values = len(values)

    def _GetValue(self, value_entry):
        """Retrieves a specific value.

        Args:
          value_entry (int): value entry.

        Returns:
          object: value.
        """
        value = self._values[value_entry][2]
        if isinstance(value, Exception):
            raise value

        return value

    def get_column_name(self, value_entry):
        """Retrieves the column name of a specific value."""
        return self._values[value_entry][0]

    def get_column_type(self, value_entry):
        """Retrieves the column type of a specific value."""
        return self._values[value_entry][1]

    def get_value_data(self, value_entry):
        """Retrieves the data of a specific value."""
        return self._GetValue(value_entry)

    def get_value_data_as_integer(self, value_entry):
        """Retrieves a specific value as an integer."""
        return self._GetValue(value_entry)

    def get_value_data_as_string(self, value_entry):
        """Retrieves a specific value as a string."""
        return self._GetValue(value_entry)

    def is_long_value(self, unused_value_entry):
        """Determines if a specific value is a long value."""
        return False

    def is_multi_value(self, value_entry):
        """Determines if a specific value is a multi value."""
        return isinstance(self._values[value_entry][2], list)


class WindowsUpdateDatastoreESEDBPluginTest(test_lib.ESEDBPluginTestCase):
    """Tests for the Windows Update datastore ESE database plugin."""

    # pylint: disable=protected-access

    _COLUMN_TYPE_BINARY_DATA = pyesedb.column_types.LARGE_BINARY_DATA
    _COLUMN_TYPE_DATE_TIME = pyesedb.column_types.DATE_TIME
    _COLUMN_TYPE_GUID = pyesedb.column_types.GUID
    _COLUMN_TYPE_INTEGER = pyesedb.column_types.INTEGER_32BIT_SIGNED
    _COLUMN_TYPE_TEXT = pyesedb.column_types.LARGE_TEXT

    def _GetOLEAutomationDateInteger(self, timestamp):
        """Retrieves an OLE automation date as stored in a date and time column.

        Args:
          timestamp (float): OLE automation date.

        Returns:
          int: signed 64-bit integer that contains the floating-point value.
        """
        return struct.unpack("<q", struct.pack("<d", timestamp))[0]

    def _ParseTable(self, table_name, records):
        """Parses records of a table.

        Args:
          table_name (str): name of the table.
          records (list[list[tuple[str, int, object]]]): column name, column type and
              value per record.

        Returns:
          tuple[list[EventData], list[str]]: event data and messages of
              the extraction warnings.
        """
        plugin = windows_update_datastore.WindowsUpdateDatastoreESEDBPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        table = types.SimpleNamespace(
            name=table_name, records=[TestESEDBRecord(values) for values in records]
        )
        callback = getattr(plugin, plugin.REQUIRED_TABLES[table_name])
        callback(parser_mediator, database=object(), table=table)

        event_data = list(storage_writer.GetAttributeContainers("event_data"))
        messages = [
            warning.message
            for warning in storage_writer.GetAttributeContainers("extraction_warning")
        ]
        return event_data, messages

    def testGetOLEAutomationDateRecordValue(self):
        """Tests the _GetOLEAutomationDateRecordValue function."""
        plugin = windows_update_datastore.WindowsUpdateDatastoreESEDBPlugin()

        value = self._GetOLEAutomationDateInteger(46342.0375)
        date_time = plugin._GetOLEAutomationDateRecordValue({"Date": value}, "Date")
        self.assertEqual(date_time.timestamp, 46342.0375)

        # Test with a negative OLE automation date.
        value = self._GetOLEAutomationDateInteger(-1.25)
        date_time = plugin._GetOLEAutomationDateRecordValue({"Date": value}, "Date")
        self.assertEqual(date_time.timestamp, -1.25)

        # Test with values that are not set or not an integer.
        for value in (None, 0, True, "text", b"\x00\x01"):
            date_time = plugin._GetOLEAutomationDateRecordValue({"Date": value}, "Date")
            self.assertIsNone(date_time)

        # Test with unsupported OLE automation dates.
        for timestamp in (
            -657435.0,
            2958466.0,
            1e200,
            float("inf"),
            float("-inf"),
            float("nan"),
        ):
            value = self._GetOLEAutomationDateInteger(timestamp)
            with self.assertRaises(errors.ParseError):
                plugin._GetOLEAutomationDateRecordValue({"Date": value}, "Date")

    def testGetUnsignedIntegerRecordValue(self):
        """Tests the _GetUnsignedIntegerRecordValue function."""
        plugin = windows_update_datastore.WindowsUpdateDatastoreESEDBPlugin()

        result = plugin._GetUnsignedIntegerRecordValue(
            {"Result": -2145124332}, "Result"
        )
        self.assertEqual(result, 0x80240014)

        result = plugin._GetUnsignedIntegerRecordValue({"Result": 0}, "Result")
        self.assertEqual(result, 0)

        for value in (None, True, "text", b"\x00\x01"):
            result = plugin._GetUnsignedIntegerRecordValue({"Result": value}, "Result")
            self.assertIsNone(result)

    def testParseFilesTable(self):
        """Tests the ParseFilesTable function."""
        event_data, messages = self._ParseTable(
            "tbFiles",
            [
                # A record with a value that cannot be read.
                [
                    ("IdFileLocal", self._COLUMN_TYPE_INTEGER, 1),
                    ("Digest", self._COLUMN_TYPE_BINARY_DATA, OSError("damaged page")),
                    ("Name", self._COLUMN_TYPE_TEXT, "update.cab"),
                ],
                # A record with an invalid modification date and time.
                [
                    ("IdFileLocal", self._COLUMN_TYPE_INTEGER, 2),
                    ("Modified", self._COLUMN_TYPE_BINARY_DATA, b"\x01\x02"),
                ],
                # A record with a modification date and time that is not set and with
                # a multi value.
                [
                    ("IdFileLocal", self._COLUMN_TYPE_INTEGER, 3),
                    ("Modified", self._COLUMN_TYPE_BINARY_DATA, b"\xff" * 8),
                    ("Name", self._COLUMN_TYPE_TEXT, ["update1.cab", "update2.cab"]),
                ],
            ],
        )
        self.assertEqual(len(event_data), 3)
        self.assertEqual(len(messages), 2)
        self.assertIn("unable to parse value: Digest in record: 0", messages[0])
        self.assertIn("unable to parse value: Modified in record: 1", messages[1])

        expected_event_values = {
            "_corrupted": True,
            "data_type": "windows:update_datastore:file",
            "digest": None,
            "identifier": 1,
            "name": "update.cab",
        }
        self.CheckEventData(event_data[0], expected_event_values)

        expected_event_values = {
            "_corrupted": True,
            "data_type": "windows:update_datastore:file",
            "identifier": 2,
            "modification_time": None,
        }
        self.CheckEventData(event_data[1], expected_event_values)

        expected_event_values = {
            "_corrupted": False,
            "data_type": "windows:update_datastore:file",
            "identifier": 3,
            "modification_time": None,
            "name": None,
        }
        self.CheckEventData(event_data[2], expected_event_values)

    def testParseHistoryTable(self):
        """Tests the ParseHistoryTable function."""
        event_data, messages = self._ParseTable(
            "tbHistory",
            [
                # A record with an invalid date and time.
                [
                    ("IdEvent", self._COLUMN_TYPE_INTEGER, 1),
                    (
                        "Date",
                        self._COLUMN_TYPE_DATE_TIME,
                        self._GetOLEAutomationDateInteger(1e200),
                    ),
                    ("Title", self._COLUMN_TYPE_TEXT, "Update"),
                ],
                # A record with a date and time that is not set.
                [
                    ("IdEvent", self._COLUMN_TYPE_INTEGER, 2),
                    ("Date", self._COLUMN_TYPE_DATE_TIME, 0),
                ],
                # A record with an invalid GUID.
                [
                    ("IdEvent", self._COLUMN_TYPE_INTEGER, 3),
                    ("Classification", self._COLUMN_TYPE_GUID, b"\x01\x02"),
                ],
            ],
        )
        self.assertEqual(len(event_data), 3)
        self.assertEqual(len(messages), 2)
        self.assertIn("unable to parse value: Date in record: 0", messages[0])
        self.assertIn("unable to parse value: Classification in record: 2", messages[1])

        expected_event_values = {
            "_corrupted": True,
            "data_type": "windows:update_datastore:history",
            "identifier": 1,
            "recorded_time": None,
            "title": "Update",
        }
        self.CheckEventData(event_data[0], expected_event_values)

        expected_event_values = {
            "_corrupted": False,
            "data_type": "windows:update_datastore:history",
            "identifier": 2,
            "recorded_time": None,
        }
        self.CheckEventData(event_data[1], expected_event_values)

        expected_event_values = {
            "_corrupted": True,
            "classification": None,
            "data_type": "windows:update_datastore:history",
            "identifier": 3,
        }
        self.CheckEventData(event_data[2], expected_event_values)

    def testParseUpdatesTable(self):
        """Tests the ParseUpdatesTable function."""
        server_identifier = uuid.UUID("f63faf79-b4aa-4d54-a4fc-a361fa63eb4a")
        update_identifier = uuid.UUID("ab772742-e2ae-46a3-bc45-8e36b6592729")

        event_data, messages = self._ParseTable(
            "tbUpdates",
            [
                [
                    ("IdLocal", self._COLUMN_TYPE_INTEGER, 413),
                    ("KBArticleIds", self._COLUMN_TYPE_TEXT, "5127690"),
                    (
                        "MoreInfoUrl",
                        self._COLUMN_TYPE_TEXT,
                        "https://support.microsoft.com/help/5127690",
                    ),
                    ("MsrcSeverity", self._COLUMN_TYPE_TEXT, "Critical"),
                    ("ProductName", self._COLUMN_TYPE_TEXT, "Windows"),
                    ("RevisionNumber", self._COLUMN_TYPE_INTEGER, 501),
                    (
                        "ServerRef",
                        self._COLUMN_TYPE_BINARY_DATA,
                        server_identifier.bytes_le,
                    ),
                    (
                        "SupportUrl",
                        self._COLUMN_TYPE_TEXT,
                        "https://support.microsoft.com",
                    ),
                    (
                        "UpdateId",
                        self._COLUMN_TYPE_BINARY_DATA,
                        update_identifier.bytes_le,
                    ),
                    ("UpdateType", self._COLUMN_TYPE_INTEGER, 2),
                ],
                # A record with a GUID that is too small and a string that cannot be
                # read.
                [
                    ("IdLocal", self._COLUMN_TYPE_INTEGER, 414),
                    ("ServerRef", self._COLUMN_TYPE_BINARY_DATA, b"\x01\x02"),
                    ("KBArticleIds", self._COLUMN_TYPE_TEXT, OSError("damaged page")),
                ],
            ],
        )
        self.assertEqual(len(event_data), 2)
        self.assertEqual(len(messages), 1)

        expected_event_values = {
            "_corrupted": False,
            "data_type": "windows:update_datastore:update",
            "identifier": 413,
            "kb_article_identifiers": "5127690",
            "more_information_url": "https://support.microsoft.com/help/5127690",
            "msrc_severity": "Critical",
            "product_name": "Windows",
            "revision_number": 501,
            "server_identifier": "{f63faf79-b4aa-4d54-a4fc-a361fa63eb4a}",
            "support_url": "https://support.microsoft.com",
            "update_identifier": "{ab772742-e2ae-46a3-bc45-8e36b6592729}",
            "update_type": 2,
        }
        self.CheckEventData(event_data[0], expected_event_values)

        expected_event_values = {
            "_corrupted": True,
            "data_type": "windows:update_datastore:update",
            "identifier": 414,
            "kb_article_identifiers": None,
            "server_identifier": None,
        }
        self.CheckEventData(event_data[1], expected_event_values)

    def testProcess(self):
        """Tests the Process function."""
        plugin = windows_update_datastore.WindowsUpdateDatastoreESEDBPlugin()
        storage_writer = self._ParseESEDBFileWithPlugin(
            ["windows_update_datastore.edb"], plugin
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

        # Test tbFiles table event data.
        expected_event_values = {
            "data_type": "windows:update_datastore:file",
            "digest": "0da81c5bc3ca1c425f383eb8b713d4949f11a9c6",
            "digest_algorithm": "SHA1",
            "file_size": 96721052,
            "identifier": 3,
            "modification_time": "2026-10-10T01:03:43.3067203+00:00",
            "name": "Windows11.0-KB5127690-x64-NDP481.cab",
            "server_identifier": "{f63faf79-b4aa-4d54-a4fc-a361fa63eb4a}",
            "strong_digest": (
                "df471a4afb67951bb63997096995e87c91bbf1c8167424b90569af8401c283a0"
            ),
            "strong_digest_algorithm": "SHA256",
            "url": "http://www.windowsupdate.com/Windows11.0-KB5127690-x64-NDP481.cab",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Test tbHistory table event data.
        expected_event_values = {
            "categories": "Windows",
            "classification": "{0fa1201d-4330-4fa8-8ae9-b877473b6441}",
            "client_identifier": "wusa",
            "data_type": "windows:update_datastore:history",
            "description": "Fix for KB5127690",
            "identifier": 1,
            "mapped_result_code": 0x80242014,
            "more_information_url": "http://support.microsoft.com/?kbid=5127690",
            "recorded_time": "2026-11-16T00:54:00.000000+00:00",
            "revision_number": 501,
            "server_identifier": "{f63faf79-b4aa-4d54-a4fc-a361fa63eb4a}",
            "server_selection": 4,
            "status": 1,
            "support_url": "http://support.microsoft.com",
            "title": "Update for Windows (KB5127690)",
            "unmapped_result_code": 0,
            "update_identifier": "{f4c6c5be-4c30-4957-b9b6-b0e8de5f80e8}",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Test tbUpdates table event data.
        expected_event_values = {
            "data_type": "windows:update_datastore:update",
            "identifier": 413,
            "kb_article_identifiers": None,
            "more_information_url": None,
            "msrc_severity": None,
            "product_name": None,
            "revision_number": 501,
            "server_identifier": None,
            "support_url": None,
            "update_identifier": "{ab772742-e2ae-46a3-bc45-8e36b6592729}",
            "update_type": 2,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
