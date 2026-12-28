#!/usr/bin/env python3
"""Tests for Basic Security Module (BSM) file parser."""

import types
import unittest

from plaso.lib import errors
from plaso.parsers import bsm

from tests.parsers import test_lib


class MacOSBSMParserTest(test_lib.ParserTestCase):
    """Tests for Basic Security Module (BSM) file parser."""

    def testParse(self):
        """Tests the Parse function on a MacOS BSM file."""
        parser = bsm.BSMParser()
        storage_writer = self._ParseFile(["apple.bsm"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 54)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "bsm:entry",
            "event_type": 45029,
            "extra_tokens": [
                {"AUT_TEXT": {"text": "launchctl::Audit recovery"}},
                {"AUT_PATH": {"path": "/var/audit/20131104171720.crash_recovery"}},
                {
                    "AUT_RETURN32": {
                        "call_status": 0,
                        "error": "Success",
                        "token_status": 0,
                    }
                },
            ],
            "return_value": (
                "{'error': 'Success', 'token_status': 0, 'call_status': 0}"
            ),
            "written_time": "2013-11-04T18:36:20.000381+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)


class OpenBSMParserTest(test_lib.ParserTestCase):
    """Tests for Basic Security Module (BSM) file parser."""

    def testParse(self):
        """Tests the Parse function on a "generic" BSM file."""
        parser = bsm.BSMParser()
        storage_writer = self._ParseFile(["openbsm.bsm"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 50)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "bsm:entry",
            "event_type": 0,
            "extra_tokens": [
                {
                    "AUT_ARG32": {
                        "is": 2882400000,
                        "num_arg": 3,
                        "string": "test_arg32_token",
                    }
                }
            ],
            "return_value": None,
            "written_time": "2008-12-28T15:12:18.000131+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def _ParseData(self, data):
        """Parses BSM data.

        Args:
          data (bytes): BSM data.

        Returns:
          FakeStorageWriter: storage writer.
        """
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("openbsm.bsm", data)

        parser = bsm.BSMParser()
        parser.ParseFileObject(parser_mediator, file_object)

        return storage_writer

    def testParseFileObjectWithCorruptedRecord(self):
        """Tests the ParseFileObject function with a corrupted event record."""
        test_file_path = self._GetTestFilePath(["openbsm.bsm"])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            test_data = bytearray(file_object.read())

        # The second event record starts at offset 0x32 with a 18 byte header
        # token and its first token after the header token is at offset 0x44.
        self.assertEqual(test_data[0x32], 0x14)
        self.assertEqual(test_data[0x44], 0x21)

        expected_event_values = {
            "data_type": "bsm:entry",
            "event_type": 0,
            "offset": 0x59,
            "record_length": 41,
        }

        # Test with an unsupported token type in the second event record.
        corrupted_data = bytearray(test_data)
        corrupted_data[0x44] = 0xFF

        storage_writer = self._ParseData(bytes(corrupted_data))

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 49)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        warning = storage_writer.GetAttributeContainerByIndex("extraction_warning", 0)
        self.assertEqual(
            warning.message,
            "unable to parse event record at offset: 0x00000032 with error: "
            "Unsupported token type: 0xff",
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Test with an unsupported header token type in the second event record.
        corrupted_data = bytearray(test_data)
        corrupted_data[0x32] = 0x00

        storage_writer = self._ParseData(bytes(corrupted_data))

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 49)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Test with an unsupported header token type in the first event record.
        corrupted_data = bytearray(test_data)
        corrupted_data[0] = 0x00

        with self.assertRaises(errors.WrongParser):
            self._ParseData(bytes(corrupted_data))

        # Test trailer record_size mismatch in _ParseRecord.
        parser = bsm.BSMParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        mismatch_record = bytearray(test_data[:0x32])
        mismatch_record[-1] ^= 0x01
        # pylint: disable=protected-access
        with self.assertRaises(errors.ParseError):
            parser._ParseRecord(
                parser_mediator,
                self._CreateFileObject("mismatch.bsm", bytes(mismatch_record)),
            )

        # Test _GetNextRecordOffset edge cases:
        # 1) next_record_offset == file_size -> returns file_size.
        first_record = bytes(test_data[:0x32])
        offset = parser._GetNextRecordOffset(
            self._CreateFileObject("first.bsm", first_record), 0, len(first_record)
        )
        self.assertEqual(offset, len(first_record))

        # 2) record_size == 0 -> next_record_offset <= record_offset -> None.
        zero_size_record = bytearray(first_record)
        zero_size_record[1:5] = b"\x00\x00\x00\x00"
        offset = parser._GetNextRecordOffset(
            self._CreateFileObject("zero.bsm", bytes(zero_size_record)),
            0,
            len(zero_size_record),
        )
        self.assertIsNone(offset)

        # 3) Truncated token triggers ParseError -> returns None.
        offset = parser._GetNextRecordOffset(
            self._CreateFileObject("trunc.bsm", b"\x14"), 0, 1
        )
        self.assertIsNone(offset)

        # 4) Next record starts with non-header token -> returns None.
        bad_next = first_record + b"\x00"
        offset = parser._GetNextRecordOffset(
            self._CreateFileObject("bad_next.bsm", bad_next), 0, len(bad_next)
        )
        self.assertIsNone(offset)

    def testFormatTokenHelpers(self):
        """Tests BSM token formatting helper methods."""
        parser = bsm.BSMParser()

        # pylint: disable=protected-access
        attr_token = types.SimpleNamespace(
            file_mode=0o644,
            user_identifier=0,
            group_identifier=0,
            file_system_identifier=1,
            file_identifier=2,
            device=3,
        )
        self.assertEqual(parser._FormatAttrToken(attr_token)["node_id"], 2)

        data_token = types.SimpleNamespace(data_format=1, data=[0x0A, 0xFF])
        self.assertEqual(parser._FormatDataToken(data_token)["data"], "0aff")

        in_addr_ex_v4 = types.SimpleNamespace(net_type=4, ip_address=[127, 0, 0, 1])
        formatted_in_addr_ex_v4 = parser._FormatInAddrExToken(in_addr_ex_v4)
        self.assertEqual(formatted_in_addr_ex_v4["protocols"], "PUP")
        self.assertEqual(formatted_in_addr_ex_v4["address"], "127.0.0.1")

        in_addr_ex_v6 = types.SimpleNamespace(net_type=16, ip_address=[0] * 15 + [1])
        self.assertTrue(
            parser._FormatInAddrExToken(in_addr_ex_v6)["address"].endswith("0001")
        )

        in_addr_ex_unknown = types.SimpleNamespace(net_type=99, ip_address=[0] * 4)
        self.assertIsNone(parser._FormatInAddrExToken(in_addr_ex_unknown)["address"])

        ipc_perm_token = types.SimpleNamespace(
            user_identifier=1,
            group_identifier=2,
            creator_user_identifier=3,
            creator_group_identifier=4,
            access_mode=0o600,
        )
        self.assertEqual(parser._FormatIPCPermToken(ipc_perm_token)["user_id"], 1)

        groups_token = types.SimpleNamespace(number_of_groups=2, groups=[0, 20])
        self.assertEqual(parser._FormatGroupsToken(groups_token)["groups"], "0, 20")

        exec_args_token = types.SimpleNamespace(
            number_of_strings=2, strings=["/bin/ls", "-la"]
        )
        self.assertEqual(
            parser._FormatExecArgsToken(exec_args_token)["strings"], "/bin/ls, -la"
        )

        socket_ex_v6 = types.SimpleNamespace(
            socket_domain=30,
            net_type=16,
            local_ip_address=[0] * 15 + [1],
            remote_ip_address=[0] * 15 + [2],
            local_port=1234,
            remote_port=443,
        )
        formatted_socket_ex = parser._FormatSocketExToken(socket_ex_v6)
        self.assertTrue(formatted_socket_ex["from"].endswith("0001"))
        self.assertTrue(formatted_socket_ex["to"].endswith("0002"))

        socket_ex_v4 = types.SimpleNamespace(
            socket_domain=2,
            net_type=4,
            local_ip_address=[10, 0, 0, 1],
            remote_ip_address=[10, 0, 0, 2],
            local_port=1234,
            remote_port=443,
        )
        formatted_socket_ex_v4 = parser._FormatSocketExToken(socket_ex_v4)
        self.assertEqual(formatted_socket_ex_v4["from"], "10.0.0.1")
        self.assertEqual(formatted_socket_ex_v4["to"], "10.0.0.2")

        socket_ex_unknown = types.SimpleNamespace(
            socket_domain=2,
            net_type=99,
            local_ip_address=[],
            remote_ip_address=[],
            local_port=0,
            remote_port=0,
        )
        self.assertIsNone(parser._FormatSocketExToken(socket_ex_unknown))

        sockinet32 = types.SimpleNamespace(
            socket_family=2, local_port=80, local_ip_address=[10, 0, 0, 1]
        )
        self.assertEqual(
            parser._FormatSocketInet32Token(sockinet32)["address"], "10.0.0.1"
        )

        sockinet128 = types.SimpleNamespace(
            socket_family=26, local_port=443, local_ip_address=[0] * 15 + [1]
        )
        self.assertTrue(
            parser._FormatSocketInet128Token(sockinet128)["address"].endswith("0001")
        )

        sockunix = types.SimpleNamespace(socket_family=1, socket_path="/tmp/sock")
        self.assertEqual(parser._FormatSocketUnixToken(sockunix)["path"], "/tmp/sock")

        subject_ex = types.SimpleNamespace(
            net_type=99,
            ip_address=[],
            audit_user_identifier=0,
            effective_user_identifier=0,
            effective_group_identifier=0,
            real_user_identifier=0,
            real_group_identifier=0,
            process_identifier=1,
            session_identifier=1,
            terminal_port=0,
        )
        self.assertEqual(
            parser._FormatSubjectExOrProcessExToken(subject_ex)["terminal_ip"],
            "unknown",
        )

        self.assertEqual(parser._FormatTokenData(0xFF, None), {})


if __name__ == "__main__":
    unittest.main()
