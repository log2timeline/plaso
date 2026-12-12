#!/usr/bin/env python3
"""Tests for the selinux log file text parser plugin."""

import io
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import selinux

from tests.parsers.text_plugins import test_lib


class TestSELinuxTextPlugin(selinux.SELinuxTextPlugin):
    """SELinux log file text parser plugin for testing.

    Attributes:
      encoded_string_value_names (list[str]): names of the fields retrieved with
          _GetEncodedStringValue.
    """

    def __init__(self):
        """Initializes a SELinux log file text parser plugin for testing."""
        super().__init__()
        self.encoded_string_value_names = []

    def _GetEncodedStringValue(self, parser_mediator, values, name):
        """Retrieves the value of a field that auditd can store hex-encoded.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          values (dict[str, str]): value per field name.
          name (str): field name.

        Returns:
          tuple[str, bool]: value, or None if the field has no usable value, and
              value to indicate the value was corrupted.
        """
        self.encoded_string_value_names.append(name)
        return super()._GetEncodedStringValue(parser_mediator, values, name)


class SELinuxTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for the selinux log file text parser plugin."""

    # pylint: disable=protected-access

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        plugin = selinux.SELinuxTextPlugin()
        parser_mediator = parsers_mediator.ParserMediator()

        file_object = io.BytesIO(
            b"type=LOGIN msg=audit(1337845201.174:94983): pid=25443 uid=0 "
            b"old auid=4294967295 new auid=0 old ses=4294967295 new ses=1165\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertTrue(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check non-matching format.
        file_object = io.BytesIO(
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in image.dd.\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

    def _FindEventDataByTypeAndSerial(self, storage_writer, audit_type, serial):
        """Returns the first event data with the given audit type and serial."""
        for event_data in storage_writer.GetAttributeContainers("event_data"):
            if event_data.audit_type == audit_type and (
                event_data.audit_serial == serial
            ):
                return event_data
        self.fail(f"no {audit_type:s} event with serial {serial:d}")

    def testProcess(self):
        """Tests the Process function."""
        plugin = selinux.SELinuxTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["selinux.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 7)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test case: normal entry.
        expected_event_values = {
            "audit_serial": 94983,
            "audit_type": "LOGIN",
            "data_type": "selinux:line",
            "message_body": (
                "pid=25443 uid=0 old auid=4294967295 new auid=0 old ses=4294967295 "
                "new ses=1165"
            ),
            "last_written_time": "2012-05-24T07:40:01.174+00:00",
            "pid": "25443",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Test case: short date.
        expected_event_values = {
            "audit_type": "SHORTDATE",
            "data_type": "selinux:line",
            "message_body": "check rounding",
            "last_written_time": "2012-05-24T07:40:01.000+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Test case: no message.
        expected_event_values = {
            "audit_type": "NOMSG",
            "data_type": "selinux:line",
            "last_written_time": "2012-05-24T07:40:22.174+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        # Test case: under score.
        expected_event_values = {
            "audit_type": "UNDER_SCORE",
            "data_type": "selinux:line",
            "message_body": (
                "pid=25444 uid=0 old auid=4294967295 new auid=54321 old "
                "ses=4294967295 new ses=1166"
            ),
            "last_written_time": "2012-05-24T07:47:46.174+00:00",
            "pid": "25444",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

        # Test case: SYSCALL record - Tier 1 structured fields.
        expected_event_values = {
            "audit_login_identifier": "0",
            "audit_serial": 101,
            "audit_session_identifier": "1",
            "audit_type": "SYSCALL",
            "data_type": "selinux:line",
            "executable": "/bin/ls",
            "exit_code": 0,
            "group_identifier": "0",
            "parent_process_identifier": "2671",
            "pid": "2714",
            "process_name": "ls",
            "security_context": "system_u:object_r:unlabeled_t:s0",
            "success": True,
            "system_call": "197",
            "user_identifier": "0",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 6)
        self.CheckEventData(event_data, expected_event_values)

        # AVC (serial 101): a record from a kernel that predates the permissive
        # field, where the file is identified by the path field.
        expected_event_values = {
            "access_granted": False,
            "access_permissions": ["getattr"],
            "audit_type": "AVC",
            "file_path": "/usr/lib/locale/locale-archive",
            "permissive_mode": None,
            "pid": "2714",
            "process_name": "ls",
            "security_context": "system_u:object_r:unlabeled_t:s0",
            "target_object_class": "file",
            "target_security_context": "system_u:object_r:locale_t:s0",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "AVC", 101)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessEnriched(self):
        """Tests the Process function on an ENRICHED (0x1d-suffixed) audit log."""
        plugin = selinux.SELinuxTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["audit_enriched.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 34)

        # A SYSCALL execve record (serial 485): the raw "syscall=59" is surfaced as
        # the ENRICHED "SYSCALL=execve" name, and the 0x1d suffix is split off.
        expected_event_values = {
            "audit_login_identifier": "0",
            "audit_serial": 485,
            "audit_session_identifier": "8",
            "audit_type": "SYSCALL",
            "data_type": "selinux:line",
            "executable": "/usr/bin/id",
            "exit_code": 0,
            "group_identifier": "0",
            "parent_process_identifier": "2176",
            "pid": "2219",
            "process_name": "id",
            "security_context": (
                "unconfined_u:unconfined_r:unconfined_t:s0-s0:c0.c1023"
            ),
            "success": True,
            "system_call": "execve",
            "user_identifier": "0",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 11)
        self.CheckEventData(event_data, expected_event_values)

        # The ENRICHED suffix (after the 0x1d separator) is not retained.
        self.assertNotIn("\x1d", event_data.message_body)

        # LOGIN (serial 447): the result of a login record is stored at the top
        # level of the message body instead of in a nested msg field, and is
        # stored as a number instead of "success" or "failed".
        expected_event_values = {
            "audit_type": "LOGIN",
            "operation_result": True,
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "LOGIN", 447)
        self.CheckEventData(event_data, expected_event_values)

        # SYSCALL (serial 485): ENRICHED ARCH resolves the architecture name.
        expected_event_values = {
            "audit_type": "SYSCALL",
            "architecture": "x86_64",
            "system_call": "execve",
            "audit_rule_keys": ["specimen_exec"],
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "SYSCALL", 485)
        self.CheckEventData(event_data, expected_event_values)

        # SERVICE_START (serial 260): the executable and the process name of a
        # service record are stored in the nested msg field instead of at the top
        # level of the message body.
        expected_event_values = {
            "audit_type": "SERVICE_START",
            "executable": "/usr/lib/systemd/systemd",
            "process_name": "systemd",
            "operation_result": True,
        }
        event_data = self._FindEventDataByTypeAndSerial(
            storage_writer, "SERVICE_START", 260
        )
        self.CheckEventData(event_data, expected_event_values)

        # SYSCALL (serial 371): an audit rule with multiple keys stores the keys
        # in a single hex-encoded field, separated by AUDIT_KEY_SEPARATOR.
        expected_event_values = {
            "audit_type": "SYSCALL",
            "audit_rule_keys": ["alpha", "beta"],
            "file_mode": None,
            "operation_result": None,
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "SYSCALL", 371)
        self.CheckEventData(event_data, expected_event_values)

        # PATH (serial 371): the file mode is stored as an integer.
        expected_event_values = {
            "audit_type": "PATH",
            "file_mode": 0o100664,
            "file_path": "/tmp/keytest",
            "owner_user_identifier": "1000",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "PATH", 371)
        self.CheckEventData(event_data, expected_event_values)

        # EXECVE (serial 487): hex-encoded final argument decoded, space-joined.
        expected_event_values = {
            "audit_type": "EXECVE",
            "process_arguments": "/bin/sh -c grep -c . /etc/hostname",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "EXECVE", 487)
        self.CheckEventData(event_data, expected_event_values)

        # USER_AUTH (serial 441): a failed remote pubkey auth from addr. The
        # audit login and session identifiers are unset on this record.
        expected_event_values = {
            "audit_type": "USER_AUTH",
            "audit_login_identifier": None,
            "audit_session_identifier": None,
            "operation": "pubkey",
            "operation_result": False,
            "remote_address": "172.23.112.1",
        }
        event_data = self._FindEventDataByTypeAndSerial(
            storage_writer, "USER_AUTH", 441
        )
        self.CheckEventData(event_data, expected_event_values)

        # USER_CMD (serial 423): a command without a space is a quoted literal.
        expected_event_values = {
            "audit_type": "USER_CMD",
            "command": "true",
            "executable": "/usr/bin/sudo",
            "working_directory": "/root",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "USER_CMD", 423)
        self.CheckEventData(event_data, expected_event_values)

        # USER_ACCT (serial 444): a remote auth event with a resolved hostname,
        # address and terminal (exercises remote_hostname with a real value).
        expected_event_values = {
            "audit_type": "USER_ACCT",
            "account": "root",
            "operation": "PAM:accounting",
            "remote_address": "172.23.112.1",
            "remote_hostname": "172.23.112.1",
            "operation_result": True,
            "terminal": "ssh",
        }
        event_data = self._FindEventDataByTypeAndSerial(
            storage_writer, "USER_ACCT", 444
        )
        self.CheckEventData(event_data, expected_event_values)

    def testProcessAudit(self):
        """Tests the Process function on a RAW auditd audit.log."""
        plugin = selinux.SELinuxTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["audit.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 35)

        # EXECVE with a hex-encoded argument (serial 505): a0="/bin/cat" is
        # literal, a1 is hex-encoded and decoded byte-preserving, space-joined.
        expected_event_values = {
            "audit_serial": 505,
            "audit_type": "EXECVE",
            "process_arguments": "/bin/cat /tmp/my report.txt",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "EXECVE", 505)
        self.CheckEventData(event_data, expected_event_values)

        # PROCTITLE hex blob (serial 522): NUL separators rendered as spaces.
        expected_event_values = {
            "audit_type": "PROCTITLE",
            "process_title": "/usr/sbin/unix_chkpwd specimenuser chkexpiry",
        }
        event_data = self._FindEventDataByTypeAndSerial(
            storage_writer, "PROCTITLE", 522
        )
        self.CheckEventData(event_data, expected_event_values)

        # PATH file_path (serial 522, item 0): a quoted name is literal.
        expected_event_values = {
            "audit_type": "PATH",
            "file_path": "/etc/shadow",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "PATH", 522)
        self.CheckEventData(event_data, expected_event_values)

        # SYSCALL (serial 500): raw arch retained (RAW log, no ENRICHED suffix),
        # audit rule key surfaced, key=(null) would map to None.
        expected_event_values = {
            "audit_type": "SYSCALL",
            "architecture": "c000003e",
            "audit_rule_keys": ["specimen_exec"],
            "system_call": "59",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "SYSCALL", 500)
        self.CheckEventData(event_data, expected_event_values)

        # CWD (serial 500): working directory.
        expected_event_values = {
            "audit_type": "CWD",
            "working_directory": "/home/ubuntu",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "CWD", 500)
        self.CheckEventData(event_data, expected_event_values)

        # PATH file metadata (serial 522, item 0 = /etc/shadow).
        expected_event_values = {
            "audit_type": "PATH",
            "file_mode": 0o100640,
            "owner_user_identifier": "0",
            "owner_group_identifier": "42",
            "name_type": "NORMAL",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "PATH", 522)
        self.CheckEventData(event_data, expected_event_values)

        # USER_AUTH (serial 520): nested msg='…' fields. terminal/addr/hostname
        # are the "?" sentinel here and map to None. The executable of a user
        # record is stored in the nested msg field instead of at the top level.
        expected_event_values = {
            "audit_type": "USER_AUTH",
            "account": "specimenuser",
            "executable": "/usr/bin/su",
            "operation": "PAM:authentication",
            "operation_result": True,
            "terminal": None,
            "remote_address": None,
        }
        event_data = self._FindEventDataByTypeAndSerial(
            storage_writer, "USER_AUTH", 520
        )
        self.CheckEventData(event_data, expected_event_values)

        # USER_CMD (serial 527): sudo hex-encodes a command that contains a space.
        expected_event_values = {
            "audit_type": "USER_CMD",
            "command": "auditctl -l",
            "executable": "/usr/bin/sudo",
            "terminal": "pts/0",
            "working_directory": "/home/ubuntu",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "USER_CMD", 527)
        self.CheckEventData(event_data, expected_event_values)

        # DEL_USER (serial 508): a failed operation.
        expected_event_values = {
            "audit_type": "DEL_USER",
            "account": "specimenuser",
            "operation_result": False,
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "DEL_USER", 508)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessAccessVectorCache(self):
        """Tests the Process function on SELinux AVC records."""
        plugin = selinux.SELinuxTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["audit_avc.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 6)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # A denied file access (serial 767) in enforcing mode, where the file is
        # identified by the name field.
        expected_event_values = {
            "access_granted": False,
            "access_permissions": ["write"],
            "audit_type": "AVC",
            "file_path": ".rpm.lock",
            "permissive_mode": False,
            "process_name": "rpm",
            "pid": "2197",
            "security_context": "system_u:system_r:setroubleshootd_t:s0",
            "target_object_class": "file",
            "target_security_context": "system_u:object_r:rpm_var_lib_t:s0",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "AVC", 767)
        self.CheckEventData(event_data, expected_event_values)

        # A denial in permissive mode (serial 833), where the access was allowed
        # even though the policy denied it.
        expected_event_values = {
            "access_granted": False,
            "access_permissions": ["siginh"],
            "audit_type": "AVC",
            "permissive_mode": True,
            "process_name": "bash",
            "target_object_class": "process",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "AVC", 833)
        self.CheckEventData(event_data, expected_event_values)

        # A denial (serial 476) where the file is identified by the path field.
        expected_event_values = {
            "access_permissions": ["entrypoint"],
            "audit_type": "AVC",
            "file_path": "/usr/bin/cat",
            "target_object_class": "file",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "AVC", 476)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessCorrupted(self):
        """Tests the Process function on records with corrupted values."""
        plugin = selinux.SELinuxTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["audit_corrupted.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 6)

        # Each record has a single corrupted value.
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 5)

        # PROCTITLE (serial 900): an odd number of hex digits is not validly
        # hex-encoded, hence the value is preserved as is.
        expected_event_values = {
            "audit_type": "PROCTITLE",
            "process_title": "2F62696E2F6361F",
        }
        event_data = self._FindEventDataByTypeAndSerial(
            storage_writer, "PROCTITLE", 900
        )
        self.CheckEventData(event_data, expected_event_values)

        # EXECVE (serial 901): bytes that are not valid UTF-8 are preserved as
        # escaped byte values.
        expected_event_values = {
            "audit_type": "EXECVE",
            "process_arguments": "/bin/cat \\xff\\xfe",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "EXECVE", 901)
        self.CheckEventData(event_data, expected_event_values)

        # PATH (serial 902): an invalid file mode is not stored.
        expected_event_values = {
            "audit_type": "PATH",
            "file_mode": None,
            "file_path": "/etc/shadow",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "PATH", 902)
        self.CheckEventData(event_data, expected_event_values)

        # EXECVE (serial 903): an invalid number of arguments is not stored.
        expected_event_values = {
            "audit_type": "EXECVE",
            "process_arguments": None,
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "EXECVE", 903)
        self.CheckEventData(event_data, expected_event_values)

        # AVC (serial 905): a record that starts with an access vector decision
        # that cannot be parsed is not stored as one, and does not raise.
        expected_event_values = {
            "access_granted": None,
            "access_permissions": None,
            "audit_type": "AVC",
        }
        event_data = self._FindEventDataByTypeAndSerial(storage_writer, "AVC", 905)
        self.CheckEventData(event_data, expected_event_values)

        # USER_AUTH (serial 904): a result value that is not supported is not
        # stored, where the remaining values of the record still are.
        expected_event_values = {
            "audit_type": "USER_AUTH",
            "account": "root",
            "operation": "PAM:authentication",
            "operation_result": None,
        }
        event_data = self._FindEventDataByTypeAndSerial(
            storage_writer, "USER_AUTH", 904
        )
        self.CheckEventData(event_data, expected_event_values)

    def testGetArgumentsWithLargeArgumentCount(self):
        """Tests the _GetArguments function with a large argument count.

        An EXECVE record stores its argument count (argc) separately from the
        individual argument fields (a0 .. aN). This test builds a record whose
        argc is far larger than the number of argument fields actually present
        and verifies that only the argument fields present in the record are
        read and that the command line is still assembled correctly.
        """
        plugin = TestSELinuxTextPlugin()
        parser_mediator = parsers_mediator.ParserMediator()

        values = plugin._GetValues('argc=1000000 a0="/bin/sh" a1="-c"')

        arguments, corrupted = plugin._GetArguments(parser_mediator, values)

        self.assertEqual(arguments, "/bin/sh -c")
        self.assertFalse(corrupted)

        # The number of argument field lookups must be bounded by the number of
        # fields actually present in the record, not by the (much larger) argc
        # value.
        self.assertLessEqual(len(plugin.encoded_string_value_names), len(values))


if __name__ == "__main__":
    unittest.main()
