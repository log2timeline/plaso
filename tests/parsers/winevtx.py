#!/usr/bin/env python3
"""Tests for the Windows XML EventLog (EVTX) parser."""

import io
import unittest

from plaso.parsers import winevtx

from tests.parsers import test_lib


class _FakeEvtxRecord:
    """Fake pyevtx record for testing error handling."""

    # pylint: disable=invalid-name

    def __init__(
        self,
        fail_creation_time=False,
        fail_event_identifier=False,
        fail_identifier=False,
        fail_qualifiers=False,
        fail_written_time=False,
    ):
        """Initializes a fake EVTX record."""
        super().__init__()
        self._fail_identifier = fail_identifier
        self._fail_event_identifier = fail_event_identifier
        self._fail_qualifiers = fail_qualifiers
        self._fail_creation_time = fail_creation_time
        self._fail_written_time = fail_written_time
        self.computer_name = "TESTHOST"
        self.event_level = 4
        self.event_version = 0
        self.offset = 4096
        self.provider_identifier = "{12345678-1234-1234-1234-1234567890AB}"
        self.source_name = "TestSource"
        self.strings = ["param1"]
        self.user_security_identifier = "S-1-5-18"
        self.xml_string = "<Event/>"

    @property
    def identifier(self):
        """int: record identifier."""
        if self._fail_identifier:
            raise OverflowError("identifier overflow")
        return 1

    @property
    def event_identifier(self):
        """int: event identifier."""
        if self._fail_event_identifier:
            raise OverflowError("event identifier overflow")
        return 100

    @property
    def event_identifier_qualifiers(self):
        """int: event identifier qualifiers."""
        if self._fail_qualifiers:
            raise OverflowError("qualifiers overflow")
        return 16384

    def get_creation_time_as_integer(self):
        """Retrieves the creation time as an integer."""
        if self._fail_creation_time:
            raise OverflowError("creation time overflow")
        return 130000000000000000

    def get_written_time_as_integer(self):
        """Retrieves the written time as an integer."""
        if self._fail_written_time:
            raise OverflowError("written time overflow")
        return 130000000000000000


class _FakeEvtxFile:
    """Fake pyevtx file for testing error handling and abort behavior."""

    # pylint: disable=invalid-name

    def __init__(self, records=None, recovered_records=None):
        """Initializes a fake EVTX file."""
        super().__init__()
        self._records = records or []
        self._recovered_records = recovered_records or []
        self.get_record_call_count = 0
        self.get_recovered_record_call_count = 0

    @property
    def number_of_records(self):
        """int: number of records."""
        return len(self._records)

    @property
    def number_of_recovered_records(self):
        """int: number of recovered records."""
        return len(self._recovered_records)

    def get_record(self, record_index):
        """Retrieves a specific record."""
        self.get_record_call_count += 1
        record = self._records[record_index]
        if isinstance(record, Exception):
            raise record
        return record

    def get_recovered_record(self, record_index):
        """Retrieves a specific recovered record."""
        self.get_recovered_record_call_count += 1
        record = self._recovered_records[record_index]
        if isinstance(record, Exception):
            raise record
        return record


class WinEvtxParserTest(test_lib.ParserTestCase):
    """Tests for the Windows XML EventLog (EVTX) parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = winevtx.WinEvtxParser()
        storage_writer = self._ParseFile(["evtx", "System.evtx"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5009)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_xml_string = (
            '<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/'
            'event">\n'
            "  <System>\n"
            '    <Provider Name="Service Control Manager" '
            'Guid="{555908d1-a6d7-4695-8e1e-26931d2012f4}" '
            'EventSourceName="Service Control Manager"/>\n'
            '    <EventID Qualifiers="16384">7036</EventID>\n'
            "    <Version>0</Version>\n"
            "    <Level>4</Level>\n"
            "    <Task>0</Task>\n"
            "    <Opcode>0</Opcode>\n"
            "    <Keywords>0x8080000000000000</Keywords>\n"
            '    <TimeCreated SystemTime="2010-11-21T03:55:59.626427100Z"/>\n'
            "    <EventRecordID>1</EventRecordID>\n"
            "    <Correlation/>\n"
            '    <Execution ProcessID="492" ThreadID="1188"/>\n'
            "    <Channel>System</Channel>\n"
            "    <Computer>37L4247F27-26</Computer>\n"
            "    <Security/>\n"
            "  </System>\n"
            "  <EventData>\n"
            '    <Data Name="param1">Windows Event Log</Data>\n'
            '    <Data Name="param2">stopped</Data>\n'
            "    <Binary>6500760065006E0074006C006F0067002F0031000000</Binary>\n"
            "  </EventData>\n"
            "</Event>\n"
        )

        expected_event_values = {
            "creation_time": "2010-11-21T03:55:59.6264271+00:00",
            "data_type": "windows:evtx:record",
            "event_identifier": 7036,
            "event_level": 4,
            "event_version": 0,
            "hostname": "37L4247F27-26",
            "message_identifier": 1073748860,
            "provider_identifier": "{555908d1-a6d7-4695-8e1e-26931d2012f4}",
            "record_number": 1,
            "source_name": "Service Control Manager",
            "strings": [
                "Windows Event Log",
                "stopped",
                "6500760065006E0074006C006F0067002F0031000000",
            ],
            "written_time": "2010-11-21T03:55:59.6264271+00:00",
            "xml_string": expected_xml_string,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseTruncated(self):
        """Tests the Parse function on a truncated file."""
        parser = winevtx.WinEvtxParser()
        # Be aware of System2.evtx file, it was manually shortened so it probably
        # contains invalid log at the end.
        storage_writer = self._ParseFile(["evtx", "System2.evtx"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 194)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "windows:evtx:record",
            "creation_time": "2015-08-09T09:15:48.4341250+00:00",
            "event_identifier": 4624,
            "message_identifier": 4624,
            "record_number": 179,
            "written_time": "2015-08-09T09:15:48.4341250+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 178)
        self.CheckEventData(event_data, expected_event_values)

    def testParseRecordErrors(self):
        """Tests the _ParseRecord function with overflow errors."""
        parser = winevtx.WinEvtxParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        fake_record = _FakeEvtxRecord(
            fail_identifier=True,
            fail_event_identifier=True,
            fail_qualifiers=True,
            fail_creation_time=True,
            fail_written_time=True,
        )
        # pylint: disable=protected-access
        parser._ParseRecord(parser_mediator, 0, fake_record)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 5)

    def testParseRecordsErrorsAndAbort(self):
        """Tests _ParseRecords with errors, recovered records, and abort."""
        parser = winevtx.WinEvtxParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        fake_record = _FakeEvtxRecord()
        fake_evtx_file = _FakeEvtxFile(
            records=[OSError("bad record"), fake_record],
            recovered_records=[fake_record, OSError("bad recovered record")],
        )

        # pylint: disable=protected-access
        parser._ParseRecords(parser_mediator, fake_evtx_file)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_recovery_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_recovery_warnings, 1)

        # Test abort during both loops.
        parser_mediator.SignalAbort()
        fake_evtx_file.get_record_call_count = 0
        fake_evtx_file.get_recovered_record_call_count = 0
        parser._ParseRecords(parser_mediator, fake_evtx_file)
        self.assertEqual(fake_evtx_file.get_record_call_count, 0)
        self.assertEqual(fake_evtx_file.get_recovered_record_call_count, 0)

    def testParseFileObjectOpenError(self):
        """Tests the ParseFileObject function when opening fails."""
        parser = winevtx.WinEvtxParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = io.BytesIO(b"not an evtx file")
        parser.ParseFileObject(parser_mediator, file_object)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)


if __name__ == "__main__":
    unittest.main()
