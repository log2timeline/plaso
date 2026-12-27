#!/usr/bin/env python3
"""Tests for the Windows Defender History parser."""

import io
import struct
import unittest

from plaso.lib import errors
from plaso.parsers import windefender_history

from tests.parsers import test_lib


class WinDefenderHistoryUnitTest(test_lib.ParserTestCase):
    """Tests for the Windows Defender History parser."""

    def testWebFileDetection(self):
        """Tests parsing a webfile Detection History file."""
        parser = windefender_history.WinDefenderHistoryParser()
        storage_writer = self._ParseFile(
            ["windefender_history", "FC380697-A68D-4C94-B67F-9B6449039463"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "additional_filenames": None,
            "category": 27,
            "container_filenames": None,
            "data_type": "av:defender:detection_history",
            "filename": "C:\\Users\\testuser\\Downloads\\PotentiallyUnwanted.exe",
            "host_and_user": "FRYPTOP\\testuser",
            "initial_detection_time": "2022-07-22T05:32:27.6558959+00:00",
            "last_threat_status_change_time": "2022-07-22T05:32:28.5123912+00:00",
            "process": "C:\\Windows\\explorer.exe",
            "recorded_time": "2022-07-22T05:32:27.8302783+00:00",
            "remediation_account": None,
            "remediation_time": None,
            "severity": 1,
            "sha256": (
                "d6f6c6b9fde37694e12b12009ad11ab9ec8dd0f193e7319c523933bdad8a50ad"
            ),
            "threat_identifier": 224688,
            "threat_name": "PUA:Win32/EICAR_Test_File",
            "threat_status": 1,
            "web_filenames": [
                (
                    "C:\\Users\\testuser\\Downloads\\PotentiallyUnwanted.exe|"
                    "http://amtso.eicar.org/PotentiallyUnwanted.exe|"
                    "pid:19588,ProcessStart:133029415464710822"
                )
            ],
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testContainerDetection(self):
        """Tests parsing a containerfile Detection History file."""
        parser = windefender_history.WinDefenderHistoryParser()
        storage_writer = self._ParseFile(
            ["windefender_history", "6AFE33A0-19BA-4FFF-892F-B700539D7D63"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "additional_filenames": None,
            "category": 42,
            "container_filenames": ["C:\\Users\\testuser\\Downloads\\eicar_com.zip"],
            "data_type": "av:defender:detection_history",
            "filename": "C:\\Users\\testuser\\Downloads\\eicar_com.zip->eicar.com",
            "host_and_user": "FRYPTOP\\testuser",
            "initial_detection_time": "2022-07-22T05:36:18.9293722+00:00",
            "last_threat_status_change_time": "2022-07-22T05:37:02.7574371+00:00",
            "process": "Unknown",
            "recorded_time": "2022-07-22T05:36:18.9094421+00:00",
            "remediation_account": "NT AUTHORITY\\SYSTEM",
            "remediation_time": "2022-07-22T05:37:02.7574371+00:00",
            "severity": 5,
            "sha256": (
                "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f"
            ),
            "threat_identifier": 2147519003,
            "threat_name": "Virus:DOS/EICAR_Test_File",
            "threat_status": 103,
            "web_filenames": [
                (
                    "C:\\Users\\testuser\\Downloads\\eicar_com.zip|"
                    "https://secure.eicar.org/eicar_com.zip|"
                    "pid:20580,ProcessStart:133029417782902463"
                )
            ],
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testQuarantinedFileDetection(self):
        """Tests parsing a Detection History file of a quarantined file."""
        parser = windefender_history.WinDefenderHistoryParser()
        storage_writer = self._ParseFile(
            ["windefender_history", "7C66C39C-49DD-42D7-9822-4039C98CC246"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "additional_filenames": None,
            "category": 42,
            "container_filenames": None,
            "data_type": "av:defender:detection_history",
            "filename": "C:\\wmilab\\eicar\\eicar1.com",
            "host_and_user": "plaso\\batman",
            "initial_detection_time": "2026-10-10T16:52:13.2022359+00:00",
            "last_threat_status_change_time": "2026-10-10T16:54:08.6242655+00:00",
            "process": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
            "recorded_time": "2026-10-10T16:52:13.1718776+00:00",
            "remediation_account": "NT AUTHORITY\\SYSTEM",
            "remediation_time": "2026-10-10T16:54:08.6242655+00:00",
            "severity": 5,
            "sha256": (
                "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f"
            ),
            "threat_identifier": 2147519003,
            "threat_name": "Virus:DOS/EICAR_Test_File",
            "threat_status": 3,
            "web_filenames": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseFileObjectErrors(self):
        """Tests ParseFileObject on truncated, invalid, and bad tracking data."""
        parser = windefender_history.WinDefenderHistoryParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        class _SizedBytesIO(io.BytesIO):
            """BytesIO stub exposing dfVFS get_size()."""

            # pylint: disable=invalid-name
            def get_size(self):
                """Returns buffer length."""
                return len(self.getvalue())

        # Truncated value at offset 0 raises WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, _SizedBytesIO(b"\x01\x02"))

        # Valid uint32 value (type 0x05, aligned to 8 bytes) + trailing truncation.
        uint_entry = struct.pack("<IIII", 4, 0x05, 42, 0)
        parser.ParseFileObject(parser_mediator, _SizedBytesIO(uint_entry + b"\x01\x02"))
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Two signature values + 5th value in set 2 with non-bytes and bad bytes.
        sig_bytes = "Magic.Version:1.2\x00".encode("utf-16-le")
        sig_pad = b"\x00" * ((8 - (len(sig_bytes) % 8)) % 8)
        sig_entry = struct.pack("<II", len(sig_bytes), 0x15) + sig_bytes + sig_pad
        # Binary data (type 0x28) containing values_data_size=1 with truncated header.
        bad_blob = struct.pack("<II", 4, 0x28) + struct.pack("<II", 1, 0)
        stream_non_bytes = sig_entry + sig_entry + (uint_entry * 5)
        stream_bad_bytes = sig_entry + sig_entry + (uint_entry * 4) + bad_blob
        parser.ParseFileObject(parser_mediator, _SizedBytesIO(stream_non_bytes))
        parser.ParseFileObject(parser_mediator, _SizedBytesIO(stream_bad_bytes))
        self.assertGreaterEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 3
        )


if __name__ == "__main__":
    unittest.main()
