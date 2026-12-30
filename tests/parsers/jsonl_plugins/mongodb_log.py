#!/usr/bin/env python3
"""Tests for the JSON-L parser plugin for MongoDB log files."""

import json
import unittest

from plaso.parsers.jsonl_plugins import mongodb_log

from tests.parsers.jsonl_plugins import test_lib


class MongoDBLogJSONLPluginTest(test_lib.JSONLPluginTestCase):
    """Tests for the JSON-L parser plugin for MongoDB log files."""

    # pylint: disable=protected-access

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        plugin = mongodb_log.MongoDBLogJSONLPlugin()

        json_dict = {
            "t": {"$date": "2025-10-07T11:02:13.640+02:00"},
            "s": "I",
            "c": "NETWORK",
            "id": 22944,
            "ctx": "conn12",
            "msg": "Connection ended",
        }
        self.assertTrue(plugin.CheckRequiredFormat(json_dict))

        # Check that a record with an invalid date and time value does not match.
        json_dict = {
            "t": {"$date": "2025-10-07 11:02"},
            "s": "I",
            "c": "NETWORK",
            "id": 22944,
            "msg": "Connection ended",
        }
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        # Check that a record with the date and time value not stored in "$date"
        # does not match.
        json_dict = {
            "t": "2025-10-07T11:02:13.640+02:00",
            "s": "I",
            "c": "NETWORK",
            "id": 22944,
            "msg": "Connection ended",
        }
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        # Check that a record with a date and time value that is not a string does
        # not match.
        json_dict = {
            "t": {"$date": 1759741013640},
            "s": "I",
            "c": "NETWORK",
            "id": 22944,
            "msg": "Connection ended",
        }
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        # Check that a record with a component that is not a string does not match.
        json_dict = {
            "t": {"$date": "2025-10-07T11:02:13.640+02:00"},
            "s": "I",
            "c": 1,
            "id": 22944,
            "msg": "Connection ended",
        }
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        # Check that a record without a message does not match.
        json_dict = {
            "t": {"$date": "2025-10-07T11:02:13.640+02:00"},
            "s": "I",
            "c": "NETWORK",
            "id": 22944,
        }
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        # Check that a record without a message identifier does not match.
        json_dict = {
            "t": {"$date": "2025-10-07T11:02:13.640+02:00"},
            "s": "I",
            "c": "NETWORK",
            "msg": "Connection ended",
        }
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        # Check that a record with a message identifier that is a boolean does not
        # match.
        json_dict = {
            "t": {"$date": "2025-10-07T11:02:13.640+02:00"},
            "s": "I",
            "c": "NETWORK",
            "id": True,
            "msg": "Connection ended",
        }
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        # Check that a Docker container log record does not match.
        json_dict = {
            "log": "Connection ended\n",
            "stream": "stdout",
            "time": "2025-10-07T09:02:13.640000000Z",
        }
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        # Check that a Google Cloud log record does not match.
        json_dict = {
            "logName": "projects/example/logs/syslog",
            "severity": "INFO",
            "textPayload": "Connection ended",
            "timestamp": "2025-10-07T09:02:13.640Z",
        }
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

    def testProcess(self):
        """Tests the Process function."""
        plugin = mongodb_log.MongoDBLogJSONLPlugin()
        storage_writer = self._ParseJSONLFileWithPlugin(
            ["jsonl", "mongodb.jsonl"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 7)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # A record without attributes.
        expected_event_values = {
            "attributes": None,
            "component": "CONTROL",
            "context": "main",
            "data_type": "mongodb:log:entry",
            "message_body": "***** SERVER RESTARTED *****",
            "message_identifier": 20698,
            "recorded_time": "2025-10-06T09:15:02.104000+00:00",
            "severity": "I",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # A record with attributes that are not strings.
        expected_event_values = {
            "attributes": "port: 27017, ssl: off",
            "component": "NETWORK",
            "context": "listener",
            "data_type": "mongodb:log:entry",
            "message_body": "Waiting for connections",
            "message_identifier": 23016,
            "recorded_time": "2025-10-06T09:15:03.551000+00:00",
            "severity": "I",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # A record with nested attributes.
        expected_event_values = {
            "attributes": (
                "type: command, ns: inventory.items, "
                'command: {"find":"items","filter":{"sku":"A-100"}}, '
                "durationMillis: 214"
            ),
            "data_type": "mongodb:log:entry",
            "message_body": "Slow query",
            "severity": "W",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.CheckEventData(event_data, expected_event_values)

        # A record without a date and time and with attributes that are not a
        # dictionary.
        expected_event_values = {
            "attributes": None,
            "component": "CONTROL",
            "data_type": "mongodb:log:entry",
            "message_body": "Record without date",
            "recorded_time": None,
            "severity": "I",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 6)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithInvalidDateTime(self):
        """Tests the Process function with invalid date and time values."""
        plugin = mongodb_log.MongoDBLogJSONLPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "mongod.log",
            b'{"t":{"$date":"2025-10-06T09:15:02.104+00:00"},"s":"I","c":"CONTROL",'
            b'"id":1,"msg":"message 1"}\n'
            b'{"t":{"$date":1759741013640},"s":"I","c":"CONTROL","id":2,'
            b'"msg":"message 2"}\n'
            b'{"t":"2025-10-06T09:15:02.104+00:00","s":"I","c":"CONTROL","id":3,'
            b'"msg":"message 3"}\n'
            b'{"s":"I","c":"CONTROL","id":4,"msg":"message 4"}\n',
        )
        plugin.Process(parser_mediator, file_object=file_object)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

        event_data = list(storage_writer.GetAttributeContainers("event_data"))
        self.assertEqual(len(event_data), 4)

        self.assertIsNotNone(event_data[0].recorded_time)
        self.assertFalse(event_data[0]._corrupted)

        for index in (1, 2):
            self.assertIsNone(event_data[index].recorded_time)
            self.assertTrue(event_data[index]._corrupted)

        # A record without a date and time value is not considered corrupted.
        self.assertIsNone(event_data[3].recorded_time)
        self.assertFalse(event_data[3]._corrupted)

    def testProcessWithUnsupportedValueTypes(self):
        """Tests the Process function with values of an unsupported type."""
        plugin = mongodb_log.MongoDBLogJSONLPlugin()

        json_dict = {
            "t": {"$date": "2025-10-06T09:15:02.104+00:00"},
            "s": "I",
            "c": "CONTROL",
            "id": 1,
            "ctx": "main",
            "msg": "message",
        }
        expected_event_values = {
            "component": "CONTROL",
            "context": "main",
            "data_type": "mongodb:log:entry",
            "message_body": "message",
            "message_identifier": 1,
            "recorded_time": "2025-10-06T09:15:02.104000+00:00",
            "severity": "I",
        }

        for name, attribute_name, value in (
            ("c", "component", {"a": 1}),
            ("ctx", "context", {"a": 1}),
            ("id", "message_identifier", {"a": 1}),
            ("id", "message_identifier", True),
            ("msg", "message_body", {"a": 1}),
            ("s", "severity", {"a": 1}),
        ):
            with self.subTest(name=name, value=value):
                storage_writer = self._CreateStorageWriter()
                parser_mediator = self._CreateParserMediator(storage_writer)

                lines = [
                    json.dumps(record)
                    for record in (json_dict, {**json_dict, name: value}, json_dict)
                ]
                file_object = self._CreateFileObject(
                    "mongod.log", "\n".join(lines).encode("utf-8")
                )
                plugin.Process(parser_mediator, file_object=file_object)

                number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                    "extraction_warning"
                )
                self.assertEqual(number_of_warnings, 1)

                event_data = list(storage_writer.GetAttributeContainers("event_data"))
                self.assertEqual(len(event_data), 3)

                self.CheckEventData(
                    event_data[1], {**expected_event_values, attribute_name: None}
                )
                self.assertTrue(event_data[1]._corrupted)

                # Check that the record after it is still extracted.
                self.CheckEventData(event_data[2], expected_event_values)
                self.assertFalse(event_data[2]._corrupted)


if __name__ == "__main__":
    unittest.main()
