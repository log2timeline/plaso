#!/usr/bin/env python3
"""Tests for the Ivanti Connect Secure (.vc0) log parser."""

import unittest

from plaso.lib import errors
from plaso.parsers import ivanti_vc0

from tests.parsers import test_lib


class _TestFileEntry:
    """Test file entry."""

    def __init__(self, name):
        """Initializes a test file entry.

        Args:
          name (str): file entry name.
        """
        super().__init__()
        self.name = name


class IvantiVC0ParserTest(test_lib.ParserTestCase):
    """Tests for the Ivanti Connect Secure (.vc0) log parser."""

    # pylint: disable=protected-access

    def testFileEntryFilter(self):
        """Tests the file entry filter."""
        file_entry_filter = ivanti_vc0.VC0FileEntryFilter()

        for filename in (
            "test.access.vc0",
            "test.admin.vc0",
            "test.diagnosticlog.vc0",
            "test.events.vc0",
            "test.events.vc0.old",
            "test.policytrace.vc0",
            "test.sensorslog.vc0",
            "TEST.EVENTS.VC0",
        ):
            file_entry = _TestFileEntry(filename)
            self.assertTrue(file_entry_filter.Match(file_entry))

        for filename in (
            "events.vc0",
            "log.vc0",
            "log.events.txt",
            "log.events.vc0.tmp",
            "random.bin",
        ):
            file_entry = _TestFileEntry(filename)
            self.assertFalse(file_entry_filter.Match(file_entry))

        self.assertFalse(file_entry_filter.Match(None))

    def testGetLogType(self):
        """Tests the _GetLogType function."""
        parser = ivanti_vc0.IvantiVC0Parser()

        filenames = ["test.access.vc0", "test.access.vc0.old"]
        for filename in filenames:
            log_type = parser._GetLogType(filename)
            self.assertEqual(log_type, "access")

        filenames = ["test.admin.vc0", "test.admin.vc0.old"]
        for filename in filenames:
            log_type = parser._GetLogType(filename)
            self.assertEqual(log_type, "admin")

        filenames = ["test.diagnosticlog.vc0", "test.diagnosticlog.vc0.old"]
        for filename in filenames:
            log_type = parser._GetLogType(filename)
            self.assertEqual(log_type, "diagnosticlog")

        filenames = ["test.events.vc0", "test.events.vc0.old"]
        for filename in filenames:
            log_type = parser._GetLogType(filename)
            self.assertEqual(log_type, "events")

        filenames = ["test.policytrace.vc0", "test.policytrace.vc0.old"]
        for filename in filenames:
            log_type = parser._GetLogType(filename)
            self.assertEqual(log_type, "policytrace")

        filenames = ["test.sensorslog.vc0", "test.sensorslog.vc0.old"]
        for filename in filenames:
            log_type = parser._GetLogType(filename)
            self.assertEqual(log_type, "sensorslog")

        filenames = ["bogus.vc0", "bogus.vc0.old"]
        for filename in filenames:
            log_type = parser._GetLogType(filename)
            self.assertIsNone(log_type)

    def testParseWithLogAccess(self):
        """Tests the Parse function with a log.access.vc0 file."""
        parser = ivanti_vc0.IvantiVC0Parser()
        storage_writer = self._ParseFile(["ivanti_vc0", "log.access.vc0"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 10)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "authentication_realm": "Root",
            "data_type": "ivanti:connect_secure:vc0:record",
            "hostname": "ics-access.example.com",
            "line_number": 17,
            "log_type": "access",
            "message_code": "NWC23508",
            "message_body": (
                "User login succeeded | web | vpn.example.com | 198.51.100.21 | Pulse "
                "Secure Client | Windows | session-1 | context-users | ... (5 more "
                "fields)"
            ),
            "record_identifier": "65c4a660.00000011",
            "recorded_time": "2024-02-08T10:01:04+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithLogAdmin(self):
        """Tests the Parse function with a log.admin.vc0 file."""
        parser = ivanti_vc0.IvantiVC0Parser()
        storage_writer = self._ParseFile(["ivanti_vc0", "log.admin.vc0"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 10)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "authentication_realm": "Root",
            "data_type": "ivanti:connect_secure:vc0:record",
            "hostname": "ics-admin.example.com",
            "line_number": 33,
            "log_type": "admin",
            "message_code": "ADM23535",
            "message_body": (
                "Administrator login succeeded | admin-ui | configuration | object-1 | "
                "saved | complete"
            ),
            "record_identifier": "65c4a670.00000021",
            "recorded_time": "2024-02-08T10:01:20+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithLogEvents(self):
        """Tests the Parse function with a log.events.vc0 file."""
        parser = ivanti_vc0.IvantiVC0Parser()
        storage_writer = self._ParseFile(["ivanti_vc0", "log.events.vc0"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 9)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        # invalid VC0 timestamp in record: !badtime.00000003
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "authentication_realm": "Root",
            "data_type": "ivanti:connect_secure:vc0:record",
            "hostname": "ics.example.com",
            "line_number": 1,
            "log_type": "events",
            "message_code": "SYS10306",
            "message_body": "Active Directory configuration server | complete",
            "record_identifier": "65c4a650.00000001",
            "recorded_time": "2024-02-08T10:00:48+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithLogPolicyTrace(self):
        """Tests the Parse function with an empty log.policytrace.vc0 file."""
        parser = ivanti_vc0.IvantiVC0Parser()
        storage_writer = self._ParseFile(["ivanti_vc0", "log.policytrace.vc0"], parser)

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

    def testParseWithLogSensorsLog(self):
        """Tests the Parse function with a log.sensorslog.vc0 file."""
        parser = ivanti_vc0.IvantiVC0Parser()
        storage_writer = self._ParseFile(["ivanti_vc0", "log.sensorslog.vc0"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 10)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "authentication_realm": "Root",
            "data_type": "ivanti:connect_secure:vc0:record",
            "hostname": "ics-sensor.example.com",
            "line_number": 65,
            "log_type": "sensorslog",
            "message_code": "IDP24672",
            "message_body": "Sensor update completed | integrity | healthy",
            "record_identifier": "65c4a690.00000041",
            "recorded_time": "2024-02-08T10:01:52+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithUnsupportedFile(self):
        """Tests the Parse function with an unsupported file."""
        parser = ivanti_vc0.IvantiVC0Parser()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject("log.events.vc0", b"\x00" * 8192)

        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

    def testParseWithInvalidUtf8(self):
        """Tests the Parse function with invalid UTF-8."""
        parser = ivanti_vc0.IvantiVC0Parser()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        data = b"".join(
            [
                b"\x05\x00\x00\x00\x01\x00\x00\x00",
                b"\x00" * 8184,
                b"65c4a64f.00000001\tics.example.com\tSYS12345\tvc0\t",
                b"Root\t203.0.113.10\tjdoe\tUser login \xff succeeded",
            ]
        )
        file_object = self._CreateFileObject("log.events.vc0", data)

        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "authentication_realm": "Root",
            "data_type": "ivanti:connect_secure:vc0:record",
            "hostname": "ics.example.com",
            "line_number": 1,
            "log_type": None,
            "message_code": "SYS12345",
            "message_body": "User login \\xff succeeded",
            "record_identifier": "65c4a64f.00000001",
            "recorded_time": "2024-02-08T10:00:47+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseEdgeCasesAndErrors(self):
        """Tests header size, record validation errors, and abort handling."""
        parser = ivanti_vc0.IvantiVC0Parser()

        # File smaller than header size raises WrongParser.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("log.events.vc0", b"\x05" * 16)
        with self.assertRaises(errors.WrongParser):
            parser.Parse(parser_mediator, file_object)

        # Build a valid header followed by records covering all edge cases.
        header = b"\x05\x00\x00\x00\x01\x00\x00\x00" + b"\x00" * 8184
        records = [
            # Fewer than 3 fields -> warning.
            b"only_one\ttwo",
            # Missing '.' in record identifier -> warning.
            b"nodot\thost\tSYS12345",
            # Missing timestamp -> warning.
            b".00000001\thost\tSYS12345",
            # Missing line number -> warning.
            b"65c4a64f.\thost\tSYS12345",
            # Non-hex line number -> warning.
            b"65c4a64f.nothex\thost\tSYS12345",
            # Valid record with message code in fields[3] and empty body values.
            b"65c4a64f.00000002\thost\tnotcode\tSYS12345\tRoot\t203.0.113.10\tjdoe",
            # Valid record with no message code anywhere -> warning + corrupted.
            b"65c4a64f.00000003\thost\tnocode\tnocode2\tRoot\t203.0.113.10\tjdoe\tmsg",
        ]
        data = header + b"\x05".join(records)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("log.events.vc0", data)
        parser.Parse(parser_mediator, file_object)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 6
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.message_code, "SYS12345")
        self.assertIsNone(event_data.message_body)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertIsNone(event_data.message_code)
        self.assertEqual(event_data.message_body, "msg")

        # Abort stops parsing before processing records.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator.SignalAbort()
        file_object = self._CreateFileObject("log.events.vc0", data)
        parser.Parse(parser_mediator, file_object)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)


if __name__ == "__main__":
    unittest.main()
