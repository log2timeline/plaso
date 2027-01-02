#!/usr/bin/env python3
"""Tests for the System Resource Usage Monitor (SRUM) ESE database file."""

import struct
import unittest

from plaso.lib import errors
from plaso.parsers import esedb
from plaso.parsers.esedb_plugins import srum

from tests.parsers.esedb_plugins import test_lib


class _FakeTable:
    """Fake ESEDB table for testing."""

    def __init__(self, name, records):
        """Initializes a fake ESEDB table."""
        self.name = name
        self.records = records


class _FakeDatabase:
    """Fake ESEDatabase for testing."""

    def __init__(self, tables=None):
        """Initializes a fake ESE database."""
        self._tables = tables or {}

    def GetTableByName(self, table_name):
        """Retrieves a table by name."""
        return self._tables.get(table_name)


class _TestSystemResourceUsageMonitorESEDBPlugin(
    srum.SystemResourceUsageMonitorESEDBPlugin
):
    """SRUM ESEDB plugin with injectable behavior for testing."""

    def __init__(self, record_results=None, read_structure_error=None):
        """Initializes a test SRUM ESEDB plugin."""
        super().__init__()
        self._read_structure_error = read_structure_error
        self._record_results = (
            iter(record_results) if record_results is not None else None
        )

    def _GetRecordValues(
        self, parser_mediator, table_name, record_index, record, value_mappings=None
    ):
        """Returns the next configured record value or delegates to super."""
        if self._record_results is not None:
            return next(self._record_results)
        return super()._GetRecordValues(
            parser_mediator,
            table_name,
            record_index,
            record,
            value_mappings=value_mappings,
        )

    def _ReadStructureFromByteStream(
        self, byte_stream, file_offset, data_type_map, context=None
    ):
        """Raises a configured error or delegates to super."""
        if self._read_structure_error is not None:
            raise self._read_structure_error
        return super()._ReadStructureFromByteStream(
            byte_stream, file_offset, data_type_map, context=context
        )


class SystemResourceUsageMonitorESEDBPluginTest(test_lib.ESEDBPluginTestCase):
    """Tests for the System Resource Usage Monitor (SRUM) ESE database plugin."""

    # pylint: disable=protected-access

    def testProcess(self):
        """Tests the Process function."""
        plugin = srum.SystemResourceUsageMonitorESEDBPlugin()
        storage_writer = self._ParseESEDBFileWithPlugin(["SRUDB.dat"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 18318)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test an entry with data type windows:srum:application_usage
        expected_event_values = {
            "application": "Memory Compression",
            "data_type": "windows:srum:application_usage",
            "identifier": 22167,
            "recorded_time": "2017-11-05T11:32:00.000000+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1913)
        self.CheckEventData(event_data, expected_event_values)

        # Test an entry with data type windows:srum:network_connectivity
        expected_event_values = {
            "application": 1,
            "data_type": "windows:srum:network_connectivity",
            "identifier": 501,
            "last_connected_time": "2017-11-05T10:30:48.1679714+00:00",
            "recorded_time": "2017-11-05T13:33:00.000000+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 18062)
        self.CheckEventData(event_data, expected_event_values)

        # Test an entry with data type windows:srum:push_notification
        expected_event_values = {
            "application": (
                "Microsoft.Office.OneNote_17.7668.58071.0_x64__8wekyb3d8bbwe"
            ),
            "data_type": "windows:srum:push_notification",
            "identifier": 1,
            "network_type": 0,
            "notification_type": 1,
            "payload_size": 2196,
            "recorded_time": "2017-07-30T10:46:00.000000+00:00",
            "user_identifier": "S-1-5-21-1670443002-3598886608-1280426916-1001",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1840)
        self.CheckEventData(event_data, expected_event_values)

        # Test an entry with data type windows:srum:network_usage
        expected_event_values = {
            "application": "DiagTrack",
            "bytes_sent": 2076,
            "data_type": "windows:srum:network_usage",
            "identifier": 3495,
            "interface_luid": 1689399632855040,
            "recorded_time": "2017-11-05T11:32:00.000000+00:00",
            "user_identifier": "S-1-5-18",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testHelperAndErrorPaths(self):
        """Tests conversion helpers, missing arguments, and abort handling."""
        plugin = srum.SystemResourceUsageMonitorESEDBPlugin()

        # _ConvertValueBinaryDataToFloatingPointValue edge cases.
        self.assertIsNone(plugin._ConvertValueBinaryDataToFloatingPointValue(None))
        self.assertAlmostEqual(
            plugin._ConvertValueBinaryDataToFloatingPointValue(struct.pack("<f", 2.5)),
            2.5,
        )
        with self.assertRaises(errors.ParseError):
            plugin._ConvertValueBinaryDataToFloatingPointValue(b"\x01\x02")

        failing_plugin = _TestSystemResourceUsageMonitorESEDBPlugin(
            read_structure_error=ValueError("bad float")
        )
        with self.assertRaises(errors.ParseError):
            failing_plugin._ConvertValueBinaryDataToFloatingPointValue(
                struct.pack("<d", 1.0)
            )

        # _GetOLEAutomationDateRecordValue with missing timestamp.
        self.assertIsNone(plugin._GetOLEAutomationDateRecordValue({}, "TimeStamp"))

        # _GetIdentifierMappings when SruDbIdMapTable is missing.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        cache = esedb.ESEDBCache()
        mappings = plugin._GetIdentifierMappings(
            parser_mediator, cache, _FakeDatabase()
        )
        self.assertEqual(mappings, {})
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # _ParseGUIDTable missing arguments and abort.
        fake_db = _FakeDatabase()
        fake_table = _FakeTable("guid", [object()])
        with self.assertRaises(ValueError):
            plugin._ParseGUIDTable(
                parser_mediator,
                None,
                fake_db,
                fake_table,
                {},
                srum.SRUMApplicationResourceUsageEventData,
            )
        with self.assertRaises(ValueError):
            plugin._ParseGUIDTable(
                parser_mediator,
                cache,
                None,
                fake_table,
                {},
                srum.SRUMApplicationResourceUsageEventData,
            )
        with self.assertRaises(ValueError):
            plugin._ParseGUIDTable(
                parser_mediator,
                cache,
                fake_db,
                None,
                {},
                srum.SRUMApplicationResourceUsageEventData,
            )

        parser_mediator.SignalAbort()
        plugin._ParseGUIDTable(
            parser_mediator,
            cache,
            fake_db,
            fake_table,
            {},
            srum.SRUMApplicationResourceUsageEventData,
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

    def testParseIdentifierMappingsErrors(self):
        """Tests _ParseIdentifierMappingRecord and _ParseIdentifierMappingsTable."""
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        records_values = [
            ({"IdIndex": None, "IdType": 0, "IdBlob": b"a\x00"}, False),
            ({"IdIndex": 1, "IdType": 99, "IdBlob": b"a\x00"}, False),
            ({"IdIndex": 2, "IdType": 0, "IdBlob": None}, False),
            ({"IdIndex": 3, "IdType": 3, "IdBlob": b"\x00"}, False),
            ({"IdIndex": 4, "IdType": 0, "IdBlob": b"\xff"}, False),
            ({"IdIndex": 5, "IdType": 0, "IdBlob": "app".encode("utf-16le")}, False),
            ({"IdIndex": 5, "IdType": 0, "IdBlob": "dup".encode("utf-16le")}, False),
        ]
        plugin = _TestSystemResourceUsageMonitorESEDBPlugin(
            record_results=records_values
        )
        table = _FakeTable("SruDbIdMapTable", [object()] * len(records_values))
        mappings = plugin._ParseIdentifierMappingsTable(parser_mediator, table)

        self.assertEqual(mappings, {5: "app"})
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 6
        )

        # Test abort in _ParseIdentifierMappingsTable.
        parser_mediator.SignalAbort()
        mappings = plugin._ParseIdentifierMappingsTable(parser_mediator, table)
        self.assertEqual(mappings, {})


if __name__ == "__main__":
    unittest.main()
