#!/usr/bin/env python3
"""Tests for the Windows EventLog (EVT) parser."""

import io
import unittest

from plaso.parsers import winevt

from tests.parsers import test_lib


class _FakeEvtRecord:
    """Fake pyevt record for testing error handling."""

    # pylint: disable=invalid-name

    def __init__(
        self,
        fail_creation_time=False,
        fail_event_identifier=False,
        fail_identifier=False,
        fail_written_time=False,
    ):
        """Initializes a fake EVT record."""
        super().__init__()
        self._fail_identifier = fail_identifier
        self._fail_event_identifier = fail_event_identifier
        self._fail_creation_time = fail_creation_time
        self._fail_written_time = fail_written_time
        self.computer_name = "TESTHOST"
        self.event_category = 1
        self.event_type = 4
        self.offset = 1024
        self.source_name = "TestSource"
        self.strings = ["str1"]
        self.user_security_identifier = "S-1-5-18"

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
        return 0x80000001

    def get_creation_time_as_integer(self):
        """Retrieves the creation time as an integer."""
        if self._fail_creation_time:
            raise OverflowError("creation time overflow")
        return 1311748907

    def get_written_time_as_integer(self):
        """Retrieves the written time as an integer."""
        if self._fail_written_time:
            raise OverflowError("written time overflow")
        return 1311748907


class _FakeEvtFile:
    """Fake pyevt file for testing error handling and abort behavior."""

    # pylint: disable=invalid-name

    def __init__(self, records=None, recovered_records=None):
        """Initializes a fake EVT file."""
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


class WinEvtParserTest(test_lib.ParserTestCase):
    """Tests for the Windows EventLog (EVT) parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = winevt.WinEvtParser()
        storage_writer = self._ParseFile(["SysEvent.Evt"], parser)

        # Windows Event Log (EVT) information:
        # 	Version                     : 1.1
        # 	Number of records           : 6063
        # 	Number of recovered records : 438
        # 	Log type                    : System

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 6501)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Event number      : 1392
        # Creation time     : Jul 27, 2011 06:41:47 UTC
        # Written time      : Jul 27, 2011 06:41:47 UTC
        # Event type        : Warning event (2)
        # Computer name     : WKS-WINXP32BIT
        # Source name       : LSASRV
        # Event category    : 3
        # Event identifier  : 0x8000a001 (2147524609)
        # Number of strings : 2
        # String: 1         : cifs/CONTROLLER
        # String: 2         : "The system detected a possible attempt to compromise
        #                     security. Please ensure that you can contact the
        #                     server that authenticated you.\r\n (0xc0000388)"

        expected_event_values = {
            "creation_time": "2011-07-27T06:41:47+00:00",
            "data_type": "windows:evt:record",
            "event_category": 3,
            "event_identifier": 40961,
            "event_type": 2,
            "hostname": "WKS-WINXP32BIT",
            "record_number": 1392,
            "severity": 2,
            "source_name": "LSASRV",
            "strings": [
                "cifs/CONTROLLER",
                (
                    '"The system detected a possible attempt to compromise security. '
                    "Please ensure that you can contact the server that authenticated "
                    'you.\r\n (0xc0000388)"'
                ),
            ],
            "written_time": "2011-07-27T06:41:47+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseRecordErrors(self):
        """Tests the _ParseRecord function with overflow errors."""
        parser = winevt.WinEvtParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        fake_record = _FakeEvtRecord(
            fail_identifier=True,
            fail_event_identifier=True,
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
        self.assertEqual(number_of_warnings, 4)

    def testParseRecordsErrorsAndAbort(self):
        """Tests the _ParseRecords function with errors and abort."""
        parser = winevt.WinEvtParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        fake_evt_file = _FakeEvtFile(
            records=[OSError("bad record")],
            recovered_records=[OSError("bad recovered")],
        )

        # pylint: disable=protected-access
        parser._ParseRecords(parser_mediator, fake_evt_file)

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
        fake_evt_file.get_record_call_count = 0
        fake_evt_file.get_recovered_record_call_count = 0
        parser._ParseRecords(parser_mediator, fake_evt_file)
        self.assertEqual(fake_evt_file.get_record_call_count, 0)
        self.assertEqual(fake_evt_file.get_recovered_record_call_count, 0)

    def testParseFileObjectOpenError(self):
        """Tests the ParseFileObject function when opening fails."""
        parser = winevt.WinEvtParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        parser.ParseFileObject(parser_mediator, io.BytesIO(b"not an evt file"))

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)


if __name__ == "__main__":
    unittest.main()
