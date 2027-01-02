#!/usr/bin/env python3
"""Tests for the syslog text parser plugin."""

import time
import unittest

from dfvfs.helpers import fake_file_system_builder
import pyparsing

from plaso.lib import errors
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import syslog

from tests.parsers.text_plugins import test_lib


class _FakeGrammar:
    """Fake pyparsing grammar for testing error and edge paths."""

    # pylint: disable=invalid-name

    def __init__(self, result=None, exception=None):
        """Initializes a fake pyparsing grammar."""
        self._exception = exception
        self._result = result

    def parse_string(self, unused_string):
        """Returns the configured result or raises the configured exception."""
        if self._exception is not None:
            raise self._exception
        return self._result


class SyslogTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for the syslog text parser plugin."""

    # pylint: disable=protected-access

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        plugin = syslog.SyslogTextPlugin()

        # Check ChromeOS syslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"2016-10-25T12:37:23.297265-07:00 INFO periodic_scheduler[13707]: "
            b"cleanup_logs: job completed\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertTrue(result)

        # Check rsyslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"2020-05-31T00:00:45.738158+00:00 localhost systemd[1]: Reloaded "
            b"System Logging Service.\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertTrue(result)

        # Check protocol 23 rsyslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"<30>1 2021-03-06T04:07:38.265422+00:00 hostname systemd 1 - -  "
            b"Started Regular background program processing daemon.\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertTrue(result)

        # Check traditional syslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(
            "/file.txt",
            (
                b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
                b"content in \xc3\xadmynd.dd.\n"
            ),
        )

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertFalse(result)

        # Check traditional rsyslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(
            "/file.txt",
            (
                b"Jan 22 07:54:32 myhostname.myhost.com Job `cron.daily' "
                b"terminated\n"
            ),
        )

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertFalse(result)

        # Check syslogkd rsyslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(
            "/file.txt",
            (
                b"Mar  6 04:07:28 hostname systemd[1]: Started Regular background "
                b"program processing daemon.\n"
            ),
        )

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertFalse(result)

        # Check non-syslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(
            "/file.txt",
            (
                b"gpgv: Signature made Wed Oct 22 17:40:30 2014 UTC using DSA key ID "
                b"437D05B5\n"
            ),
        )

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertFalse(result)

    def testProcessChromeOS(self):
        """Tests the Process function with a ChromeOS syslog file."""
        plugin = syslog.SyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_chromeos"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 8)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "syslog:line",
            "last_written_time": "2016-10-25T12:37:23.297265-07:00",
            "message_body": "cleanup_logs: job completed",
            "pid": 13707,
            "reporter": "periodic_scheduler",
            "severity": "INFO",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessCronDebian(self):
        """Tests the Process function with Debian cron daemon and crontab messages."""
        plugin = syslog.SyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_cron_debian.log"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 15)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_data_types = [
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:task_run",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:task_run",
            "syslog:cron:entry",
        ]
        for index, expected_data_type in enumerate(expected_data_types):
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.assertEqual(event_data.data_type, expected_data_type, index)

        # cron[1615]: (CRON) INFO (pidfile fd = 3)
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "pidfile fd = 3",
            "event_type": "INFO",
            "last_written_time": "2026-10-10T11:45:20.510482+00:00",
            "reporter": "cron",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # CRON[1682]: (svc-backup) CMD (/usr/local/bin/agent --daemon)
        expected_event_values = {
            "command": "/usr/local/bin/agent --daemon",
            "data_type": "syslog:cron:task_run",
            "last_written_time": "2026-10-10T11:45:20.972191+00:00",
            "reporter": "CRON",
            "username": "svc-backup",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        # crontab[2436]: (ubuntu) REPLACE (ubuntu)
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "ubuntu",
            "event_type": "REPLACE",
            "reporter": "crontab",
            "username": "ubuntu",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

        # cron[1615]: (ubuntu) RELOAD (crontabs/ubuntu)
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "crontabs/ubuntu",
            "event_type": "RELOAD",
            "reporter": "cron",
            "username": "ubuntu",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 8)
        self.CheckEventData(event_data, expected_event_values)

        # cron[2478]: (*system*plaso-capture) RELOAD (/etc/cron.d/plaso-capture)
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "/etc/cron.d/plaso-capture",
            "event_type": "RELOAD",
            "username": "*system*plaso-capture",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 14)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessRsyslog(self):
        """Tests the Process function with a rsyslog file."""
        plugin = syslog.SyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_rsyslog"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "syslog:line",
            "hostname": "localhost",
            "last_written_time": "2020-05-31T00:00:45.698463+00:00",
            "reporter": "rsyslogd",
            "severity": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessRsyslogLongProcessIdentifier(self):
        """Tests the Process function with 5, 6 and 7 digit process identifiers."""
        plugin = syslog.SyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_rsyslog_long_pid"], plugin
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

        for index, (pid, port) in enumerate(
            ((12345, "50022"), (123456, "50023"), (1234567, "50024"))
        ):
            expected_event_values = {
                "data_type": "syslog:ssh:login",
                "ip_address": "192.0.2.10",
                "pid": pid,
                "port": port,
                "reporter": "sshd",
                "username": "alice",
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)

    def testProcessRsyslogProtocol23(self):
        """Tests the Process function with a protocol 23 rsyslog file."""
        plugin = syslog.SyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_rsyslog_SyslogProtocol23Format"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 9)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "syslog:line",
            "facility": "user-level message",
            "hostname": "hostname",
            "last_written_time": "2021-03-06T04:07:38.251122+00:00",
            "message_identifier": "123",
            "reporter": "log_tag",
            "severity": "DEBUG",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessRsyslogProtocol23LongProcessIdentifier(self):
        """Tests the Process function with 5, 6 and 7 digit process identifiers."""
        plugin = syslog.SyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_rsyslog_SyslogProtocol23Format_long_pid"], plugin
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

        for index, (pid, port) in enumerate(
            ((12345, "50022"), (123456, "50023"), (1234567, "50024"))
        ):
            expected_event_values = {
                "data_type": "syslog:ssh:login",
                "ip_address": "192.0.2.10",
                "message_identifier": "-",
                "pid": pid,
                "port": port,
                "reporter": "sshd",
                "username": "alice",
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)

    def testProcessSshdConnectionEnd(self):
        """Tests the Process function with sshd connection end messages."""
        plugin = syslog.SyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_sshd_connection_end.log"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 23)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_data_types = [
            "syslog:ssh:closed_connection",
            "syslog:ssh:received_disconnect",
            "syslog:ssh:closed_connection",
            "syslog:line",
            "syslog:ssh:closed_connection",
            "syslog:ssh:closed_connection",
            "syslog:ssh:closed_connection",
            "syslog:ssh:closed_connection",
            "syslog:ssh:invalid_user",
            "syslog:ssh:closed_connection",
            "syslog:ssh:login",
            "syslog:ssh:received_disconnect",
            "syslog:ssh:closed_connection",
            "syslog:ssh:invalid_user",
            "syslog:ssh:failed_connection",
            "syslog:ssh:received_disconnect",
            "syslog:ssh:closed_connection",
            "syslog:ssh:failed_connection",
            "syslog:ssh:received_disconnect",
            "syslog:ssh:closed_connection",
            "syslog:ssh:closed_connection",
            "syslog:ssh:closed_connection",
            "syslog:ssh:closed_connection",
        ]
        for index, expected_data_type in enumerate(expected_data_types):
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.assertEqual(event_data.data_type, expected_data_type, index)

        # Connection closed by authenticating user svc-backup 192.168.1.92 port
        # 38204 [preauth]
        expected_event_values = {
            "data_type": "syslog:ssh:closed_connection",
            "ip_address": "192.168.1.92",
            "is_authenticated": False,
            "is_invalid_user": False,
            "last_written_time": "2026-07-28T18:57:09.958129+00:00",
            "port": "38204",
            "reporter": "sshd-session",
            "username": "svc-backup",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Received disconnect from 192.168.137.1 port 63234:11: disconnected by user
        expected_event_values = {
            "data_type": "syslog:ssh:received_disconnect",
            "disconnect_reason": "disconnected by user",
            "disconnect_reason_code": 11,
            "ip_address": "192.168.137.1",
            "last_written_time": "2026-07-26T13:03:24.719663+00:00",
            "port": "63234",
            "reporter": "sshd-session",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Disconnected from user ubuntu 192.168.137.1 port 63234
        expected_event_values = {
            "data_type": "syslog:ssh:closed_connection",
            "ip_address": "192.168.137.1",
            "is_authenticated": True,
            "is_invalid_user": False,
            "port": "63234",
            "username": "ubuntu",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        # Connection reset by 192.168.248.1 port 60274
        expected_event_values = {
            "data_type": "syslog:ssh:closed_connection",
            "ip_address": "192.168.248.1",
            "is_authenticated": None,
            "is_invalid_user": None,
            "port": "60274",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        # Timeout, client not responding from user ubuntu 192.168.248.1 port 55307
        expected_event_values = {
            "data_type": "syslog:ssh:closed_connection",
            "ip_address": "192.168.248.1",
            "is_authenticated": True,
            "port": "55307",
            "username": "ubuntu",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 6)
        self.CheckEventData(event_data, expected_event_values)

        # Timeout before authentication for connection from 192.168.248.1 to
        # 192.168.248.128, pid = 2903
        expected_event_values = {
            "data_type": "syslog:ssh:closed_connection",
            "ip_address": "192.168.248.1",
            "is_authenticated": None,
            "port": None,
            "reporter": "sshd",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 7)
        self.CheckEventData(event_data, expected_event_values)

        # Invalid user john doe from 192.168.248.1 port 54928
        expected_event_values = {
            "data_type": "syslog:ssh:invalid_user",
            "ip_address": "192.168.248.1",
            "last_written_time": "2026-10-08T00:19:26.539626+00:00",
            "port": "54928",
            "username": "john doe",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 8)
        self.CheckEventData(event_data, expected_event_values)

        # Connection closed by invalid user john doe 192.168.248.1 port 54928
        # [preauth]
        expected_event_values = {
            "data_type": "syslog:ssh:closed_connection",
            "ip_address": "192.168.248.1",
            "is_authenticated": False,
            "is_invalid_user": True,
            "port": "54928",
            "username": "john doe",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 9)
        self.CheckEventData(event_data, expected_event_values)

        # Accepted publickey for ubuntu from fe80::621:e520:10d6:6621%ens36 port
        # 54931 ssh2: ED25519 SHA256:a79QfkCiaM8pEpw/wmP0Qfkl3ttsHxPlSKgqilMv9K8
        expected_event_values = {
            "authentication_method": "publickey",
            "data_type": "syslog:ssh:login",
            "fingerprint": "ED25519 SHA256:a79QfkCiaM8pEpw/wmP0Qfkl3ttsHxPlSKgqilMv9K8",
            "ip_address": "fe80::621:e520:10d6:6621%ens36",
            "port": "54931",
            "username": "ubuntu",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 10)
        self.CheckEventData(event_data, expected_event_values)

        # error: Received disconnect from 192.168.248.1 port 54936:14: No more
        # authentication methods available [preauth]
        expected_event_values = {
            "data_type": "syslog:ssh:received_disconnect",
            "disconnect_reason": "No more authentication methods available",
            "disconnect_reason_code": 14,
            "ip_address": "192.168.248.1",
            "port": "54936",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 15)
        self.CheckEventData(event_data, expected_event_values)

        # Disconnected from invalid user nosuchuser 192.168.248.1 port 54936
        # [preauth]
        expected_event_values = {
            "data_type": "syslog:ssh:closed_connection",
            "is_authenticated": False,
            "is_invalid_user": True,
            "port": "54936",
            "username": "nosuchuser",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 16)
        self.CheckEventData(event_data, expected_event_values)

        # Read error from remote host 192.168.248.1 port 54939: Connection reset
        # by peer
        expected_event_values = {
            "data_type": "syslog:ssh:closed_connection",
            "ip_address": "192.168.248.1",
            "is_authenticated": None,
            "port": "54939",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 20)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessSudo(self):
        """Tests the Process function with a sudo syslog file."""
        plugin = syslog.SyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_sudo.log"], plugin
        )
        # The file has 29 records, of which the last two are one command that sudo
        # split into a command record and a "(command continued)" record.
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 28)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # A pam_unix session record.
        expected_event_values = {
            "data_type": "syslog:line",
            "last_written_time": "2026-07-26T13:03:25.681173+00:00",
            "reporter": "sudo",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # A sudo-rs command record, which has no TTY= field and two spaces after
        # the user name.
        expected_event_values = {
            "account": "root",
            "command_line": "/usr/sbin/auditctl -D",
            "data_type": "syslog:sudo:command",
            "group_name": None,
            "last_written_time": "2026-07-26T13:03:25.682007+00:00",
            "reporter": "sudo",
            "terminal": None,
            "username": "ubuntu",
            "working_directory": "/home/ubuntu",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # A command line with a trailing space, as sudo-rs writes it without
        # arguments.
        expected_event_values = {
            "command_line": "/usr/bin/true ",
            "data_type": "syslog:sudo:command",
            "last_written_time": "2026-07-28T12:10:50.432238+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 9)
        self.CheckEventData(event_data, expected_event_values)

        # A command line with escaped double quotes, stored as logged.
        expected_event_values = {
            "command_line": (
                '/usr/bin/python3 -c import json;d=json.load(open(\\"/var/lib/snapd/'
                'state.json\\"));print(sorted(d.keys()));print(json.dumps(d,indent=1)'
                "[:1800])"
            ),
            "data_type": "syslog:sudo:command",
            "last_written_time": "2026-07-28T12:12:44.009943+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 13)
        self.CheckEventData(event_data, expected_event_values)

        # A command record with a TTY= field.
        expected_event_values = {
            "account": "root",
            "command_line": "/usr/bin/id -un",
            "data_type": "syslog:sudo:command",
            "last_written_time": "2026-07-28T22:17:25.893483+00:00",
            "terminal": "pts/0",
            "username": "svc-backup",
            "working_directory": "/home/svc-backup",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 17)
        self.CheckEventData(event_data, expected_event_values)

        # A denied command record, which carries a reason before the fields, is
        # not a command record.
        expected_event_values = {
            "data_type": "syslog:line",
            "last_written_time": "2026-07-28T22:17:31.279993+00:00",
            "message_body": (
                "john.doe : user NOT in sudoers ; TTY=pts/0 ; PWD=/home/john.doe ; "
                "USER=root ; COMMAND=/usr/bin/id"
            ),
            "reporter": "sudo",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 18)
        self.CheckEventData(event_data, expected_event_values)

        # A command record where sudo padded the user name to 8 characters.
        expected_event_values = {
            "command_line": "/usr/bin/id -un",
            "data_type": "syslog:sudo:command",
            "last_written_time": "2026-07-29T10:36:29.167005+00:00",
            "username": "ubuntu",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 21)
        self.CheckEventData(event_data, expected_event_values)

        # A command line with a quoted argument containing an escaped single quote
        # and an escaped backslash, stored as logged.
        expected_event_values = {
            "command_line": "/bin/echo 'it\\'s a \\\\ test'",
            "data_type": "syslog:sudo:command",
            "last_written_time": "2026-07-29T10:36:29.308488+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 26)
        self.CheckEventData(event_data, expected_event_values)

        # A command that sudo split into two records, joined into one event that
        # carries the date and time of the first record.
        expected_event_values = {
            "data_type": "syslog:sudo:command",
            "last_written_time": "2026-07-29T10:36:29.418533+00:00",
            "username": "ubuntu",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 27)
        self.CheckEventData(event_data, expected_event_values)

        arguments = event_data.command_line.split(" ")
        self.assertEqual(len(arguments), 201)
        self.assertEqual(arguments[0], "/bin/echo")
        self.assertEqual(arguments[1], "arg0000")
        self.assertEqual(arguments[112], "arg0111")
        self.assertEqual(arguments[113], "arg0112")
        self.assertEqual(arguments[200], "arg0199")

    def testSyslogCommentEventData(self):
        """Tests SyslogCommentEventData initialization."""
        event_data = syslog.SyslogCommentEventData()
        self.assertEqual(event_data.data_type, "syslog:comment")
        self.assertIsNone(event_data.last_written_time)
        self.assertIsNone(event_data.message_body)

    def testHelperErrorPaths(self):
        """Tests message body parser error and edge paths."""
        plugin = syslog.SyslogTextPlugin()

        # _ParseCronMessageBody ParseException, missing key, and unknown key.
        self.assertIsNone(plugin._ParseCronMessageBody("not a cron message"))

        test_plugin = syslog.SyslogTextPlugin()
        setattr(
            test_plugin,
            "_CRON_MESSAGE",
            _FakeGrammar(result=pyparsing.ParseResults([])),
        )
        self.assertIsNone(test_plugin._ParseCronMessageBody("anything"))

        unknown_result = pyparsing.ParseResults([{}])
        unknown_result["unknown"] = {}
        setattr(test_plugin, "_CRON_MESSAGE", _FakeGrammar(result=unknown_result))
        self.assertIsNone(test_plugin._ParseCronMessageBody("anything"))

        # _ParseRunPartsMessageBody ParseException.
        self.assertIsNone(plugin._ParseRunPartsMessageBody("not a run-parts message"))

        # _ParseSshdMessageBody missing key and unknown key.
        setattr(
            test_plugin,
            "_SSHD_MESSAGE",
            _FakeGrammar(result=pyparsing.ParseResults([])),
        )
        self.assertIsNone(test_plugin._ParseSshdMessageBody("anything"))

        setattr(test_plugin, "_SSHD_MESSAGE", _FakeGrammar(result=unknown_result))
        self.assertIsNone(test_plugin._ParseSshdMessageBody("anything"))

        # _ParseSudoContinuedCommand username mismatch returns False.
        event_data = syslog.SyslogSudoCommandEventData()
        event_data.username = "alice"
        event_data.command_line = "/bin/echo a"
        plugin._sudo_command_event_data = event_data
        self.assertFalse(
            plugin._ParseSudoContinuedCommand("bob : (command continued) b")
        )
        plugin._sudo_command_event_data = None

        # _ParseTimeElements 9-element tuple and invalid tuple.
        date_time = plugin._ParseTimeElements([2020, 5, 31, 0, 0, 45, 0, "+", 2])
        self.assertEqual(
            date_time.CopyToDateTimeStringISO8601(),
            "2020-05-31T00:00:45.000000+02:00",
        )
        with self.assertRaises(errors.ParseError):
            plugin._ParseTimeElements([2020, 99, 99, 0, 0, 0, 0, "+", 0, 0])

        # CheckRequiredFormat invalid date time returns False.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(
            "/file.txt",
            b"2020-99-99T00:00:45.738158+00:00 localhost systemd[1]: msg\n",
        )
        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")
        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)
        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()
        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

    def testProcessAnacronAndRunParts(self):
        """Tests SyslogTextPlugin with anacron and run-parts reporters."""
        plugin = syslog.SyslogTextPlugin()
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"2020-05-31T00:00:45.000000+00:00 localhost anacron[100]: "
            b"Job `cron.daily' started\n"
            b"2020-05-31T00:00:46.000000+00:00 localhost run-parts[101]: "
            b"(/etc/cron.daily) starting apt-compat\n"
        )
        file_system_builder.AddFile("/file.txt", data)
        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        file_object = file_entry.GetFileObject()
        plugin.UpdateChainAndProcess(parser_mediator, file_object=file_object)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.data_type, "syslog:anacron:job_start")
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(event_data.data_type, "syslog:run_parts:script_start")


class TraditionalSyslogTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for the traditional syslog text parser plugin."""

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        plugin = syslog.TraditionalSyslogTextPlugin()

        # Check traditional syslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in \xc3\xadmynd.dd.\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertTrue(result)

        # Check syslogkd rsyslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"Mar  6 04:07:28 hostname systemd[1]: Started Regular background "
            b"program processing daemon.\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertTrue(result)

        # Check traditional rsyslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"Jan 22 07:54:32 myhostname.myhost.com Job `cron.daily' " b"terminated\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertTrue(result)

        # Check ChromeOS syslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"2016-10-25T12:37:23.297265-07:00 INFO periodic_scheduler[13707]: "
            b"cleanup_logs: job completed\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertFalse(result)

        # Check rsyslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"2020-05-31T00:00:45.738158+00:00 localhost systemd[1]: Reloaded "
            b"System Logging Service.\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertFalse(result)

        # Check protocol 23 rsyslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"<30>1 2021-03-06T04:07:38.265422+00:00 hostname systemd 1 - -  "
            b"Started Regular background program processing daemon.\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertFalse(result)

        # Check non-syslog format.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = (
            b"gpgv: Signature made Wed Oct 22 17:40:30 2014 UTC using DSA key ID "
            b"437D05B5\n"
        )
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertFalse(result)

        # Check traditional syslog format with an invalid date.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        data = b"Feb 30 07:52:33 myhostname.myhost.com client[30840]: INFO\n"
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        result = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertFalse(result)

    def testProcess(self):
        """Tests the Process function."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["syslog", "syslog"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 16)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "syslog:line",
            "facility": None,
            "hostname": "myhostname.myhost.com",
            "last_written_time": "0000-01-22T07:52:33",
            "message_body": "INFO No new content in ímynd.dd.",
            "pid": 30840,
            "reporter": "client",
            "severity": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Check if year is incremented.
        expected_event_values = {
            "data_type": "syslog:line",
            "facility": None,
            "last_written_time": "0001-03-23T23:01:18",
            "message_body": "This syslog message has a fractional value for seconds.",
            "reporter": "somrandomexe",
            "severity": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 9)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessCron(self):
        """Tests the Process function with a cron syslog file."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_cron.log"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 9)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "command": "sleep $(( 1 * 60 )); touch /tmp/afile.txt",
            "data_type": "syslog:cron:task_run",
            "last_written_time": "0000-03-11T19:26:39",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessCrond(self):
        """Tests the Process function with a cronie cron log file."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_crond.log"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 42)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The daemon writes its own messages under the lower case reporter name.
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "1.7.2",
            "event_type": "STARTUP",
            "last_written_time": "0000-07-07T20:56:16",
            "message_body": "(CRON) STARTUP (1.7.2)",
            "pid": 1276,
            "reporter": "crond",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "command": "run-parts /etc/cron.hourly",
            "data_type": "syslog:cron:task_run",
            "last_written_time": "0000-07-07T21:01:00",
            "pid": 1396,
            "reporter": "CROND",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "syslog:run_parts:script_start",
            "directory": "/etc/cron.hourly",
            "last_written_time": "0000-07-07T21:01:00",
            "message_body": "(/etc/cron.hourly) starting 0anacron",
            "reporter": "run-parts",
            "script_name": "0anacron",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "command": "run-parts /etc/cron.hourly",
            "data_type": "syslog:cron:task_end",
            "last_written_time": "0000-07-07T21:01:00",
            "pid": 1395,
            "reporter": "CROND",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 12)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessCronie(self):
        """Tests the Process function with cronie, crontab, run-parts and anacron."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_cronie.log"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 33)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_data_types = [
            "syslog:cron:entry",
            "syslog:line",
            "syslog:line",
            "syslog:line",
            "syslog:anacron:job_start",
            "syslog:anacron:job_end",
            "syslog:line",
            "syslog:line",
            "syslog:line",
            "syslog:line",
            "syslog:line",
            "syslog:anacron:job_start",
            "syslog:run_parts:script_start",
            "syslog:run_parts:script_end",
            "syslog:anacron:job_end",
            "syslog:line",
            "syslog:line",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
            "syslog:cron:entry",
        ]
        for index, expected_data_type in enumerate(expected_data_types):
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.assertEqual(event_data.data_type, expected_data_type, index)

        # crontab[1578]: (root) REPLACE (root)
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "root",
            "event_type": "REPLACE",
            "last_written_time": "0000-10-10T06:44:29",
            "reporter": "crontab",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # anacron[1588]: Job `plaso-fail' started
        expected_event_values = {
            "data_type": "syslog:anacron:job_start",
            "job_identifier": "plaso-fail",
            "last_written_time": "0000-10-10T06:44:39",
            "reporter": "anacron",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        # anacron[1588]: Job `plaso-fail' terminated (exit status: 3) (produced output)
        expected_event_values = {
            "data_type": "syslog:anacron:job_end",
            "exit_status": 3,
            "job_identifier": "plaso-fail",
            "reporter": "anacron",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.CheckEventData(event_data, expected_event_values)

        # run-parts[1601]: (/etc/cron.daily) starting zz-plaso-fail
        expected_event_values = {
            "data_type": "syslog:run_parts:script_start",
            "directory": "/etc/cron.daily",
            "last_written_time": "0000-10-10T06:44:42",
            "reporter": "run-parts",
            "script_name": "zz-plaso-fail",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 12)
        self.CheckEventData(event_data, expected_event_values)

        # run-parts[1605]: (/etc/cron.daily) finished zz-plaso-fail
        expected_event_values = {
            "data_type": "syslog:run_parts:script_end",
            "directory": "/etc/cron.daily",
            "script_name": "zz-plaso-fail",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 13)
        self.CheckEventData(event_data, expected_event_values)

        # anacron[1595]: Job `cron.daily' terminated (produced output)
        expected_event_values = {
            "data_type": "syslog:anacron:job_end",
            "exit_status": 0,
            "job_identifier": "cron.daily",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 14)
        self.CheckEventData(event_data, expected_event_values)

        # crond[1608]: (CRON) STARTUP (1.7.2)
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "1.7.2",
            "event_type": "STARTUP",
            "reporter": "crond",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 18)
        self.CheckEventData(event_data, expected_event_values)

        # crond[1608]: (*system*) RELOAD (/etc/cron.d/0hourly)
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "/etc/cron.d/0hourly",
            "event_type": "RELOAD",
            "username": "*system*",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 25)
        self.CheckEventData(event_data, expected_event_values)

        # crontab[1781]: (root) BEGIN EDIT (root)
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "root",
            "event_type": "BEGIN EDIT",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 28)
        self.CheckEventData(event_data, expected_event_values)

        # crond[1608]: (root) RELOAD (/var/spool/cron/root)
        expected_event_values = {
            "data_type": "syslog:cron:entry",
            "detail": "/var/spool/cron/root",
            "event_type": "RELOAD",
            "last_written_time": "0000-10-10T06:48:00",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 30)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessDarwin(self):
        """Tests the Process function with a Darwin syslog file."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["syslog", "syslog_osx"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "syslog:line",
            "facility": None,
            "hostname": "osx-machine",
            "last_written_time": "0000-03-11T19:26:39",
            "reporter": "kernel",
            "severity": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessRsyslogSysklogd(self):
        """Tests the Process function with a syslogkd rsyslog file."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_rsyslog_SysklogdFileFormat"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 9)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "syslog:line",
            "hostname": "hostname",
            "last_written_time": "0000-03-06T04:07:28",
            "reporter": "log_tag",
            "severity": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessRsyslogTraditional(self):
        """Tests the Process function with a traditional rsyslog file."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_rsyslog_traditional"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 8)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "syslog:line",
            "facility": None,
            "hostname": "myhostname.myhost.com",
            "last_written_time": "0000-01-22T07:54:32",
            "reporter": "Job",
            "severity": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessRsyslogTraditionalLongProcessIdentifier(self):
        """Tests the Process function with 5, 6 and 7 digit process identifiers."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_rsyslog_traditional_long_pid"], plugin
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

        for index, (pid, port) in enumerate(
            ((12345, "50022"), (123456, "50023"), (1234567, "50024"))
        ):
            expected_event_values = {
                "data_type": "syslog:ssh:login",
                "ip_address": "192.0.2.10",
                "pid": pid,
                "port": port,
                "reporter": "sshd",
                "username": "alice",
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)

    def testProcessSshd(self):
        """Tests the Process function with a sshd syslog file."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_ssh.log"], plugin
        )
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
            "data_type": "syslog:line",
            "last_written_time": "0000-03-11T00:00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "syslog:ssh:login",
            "fingerprint": "RSA 00:aa:bb:cc:dd:ee:ff:11:22:33:44:55:66:77:88:99",
            "ip_address": "192.168.0.1",
            "last_written_time": "0000-03-11T19:26:39",
            "message_body": (
                "Accepted publickey for plaso from 192.168.0.1 port 59229 ssh2: "
                "RSA 00:aa:bb:cc:dd:ee:ff:11:22:33:44:55:66:77:88:99"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "syslog:ssh:failed_connection",
            "ip_address": "001:db8:a0b:12f0::1",
            "last_written_time": "0000-03-11T22:55:30",
            "port": "8759",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "syslog:ssh:opened_connection",
            "ip_address": "188.124.3.41",
            "last_written_time": "0000-03-11T22:55:31",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "authentication_method": "password",
            "data_type": "syslog:ssh:failed_connection",
            "ip_address": "188.124.3.41",
            "is_invalid_user": False,
            "last_written_time": "0000-03-11T22:55:32",
            "port": "32889",
            "protocol": "ssh2",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "authentication_method": "publickey",
            "data_type": "syslog:ssh:login",
            "fingerprint": ("RSA SHA256:5xyQ+PG1Z3CIiShclJ2iNya5TOdKDgE/HrOXr21IdOo"),
            "ip_address": "192.0.2.60",
            "last_written_time": "0000-03-11T22:55:35",
            "port": "59915",
            "username": "fred",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 8)
        self.CheckEventData(event_data, expected_event_values)

        # Unsuccessful authentication for a user name that does not resolve to an
        # account, which sshd writes with "invalid user" before the name.
        expected_event_values = {
            "authentication_method": "password",
            "data_type": "syslog:ssh:failed_connection",
            "ip_address": "192.168.1.92",
            "is_invalid_user": True,
            "last_written_time": "0000-07-28T22:16:48",
            "port": "35932",
            "protocol": "ssh2",
            "username": "admin",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 9)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessSshdSession(self):
        """Tests the Process function with a sshd-session syslog file."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_sshd_session.log"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 8)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "authentication_method": "password",
            "data_type": "syslog:ssh:failed_connection",
            "ip_address": "192.168.1.62",
            "last_written_time": "0000-08-02T11:41:04",
            "port": "60203",
            "protocol": "ssh2",
            "reporter": "sshd-session",
            "username": "svc-backup",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "syslog:ssh:failed_connection",
            "last_written_time": "0000-08-02T11:41:08",
            "reporter": "sshd-session",
            "username": "john.doe",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "syslog:ssh:login",
            "last_written_time": "0000-08-02T11:42:13",
            "reporter": "sshd-session",
            "username": "svc-backup",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "syslog:ssh:login",
            "last_written_time": "0000-08-02T11:42:16",
            "reporter": "sshd-session",
            "username": "test_user",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "syslog:ssh:received_disconnect",
            "disconnect_reason": "disconnected by user",
            "disconnect_reason_code": 11,
            "ip_address": "192.168.1.62",
            "last_written_time": "0000-08-02T11:42:18",
            "port": "60218",
            "reporter": "sshd-session",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "syslog:ssh:closed_connection",
            "ip_address": "192.168.1.62",
            "is_authenticated": True,
            "is_invalid_user": False,
            "last_written_time": "0000-08-02T11:42:18",
            "port": "60218",
            "reporter": "sshd-session",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 6)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "authentication_method": "publickey",
            "data_type": "syslog:ssh:login",
            "fingerprint": (
                "ED25519 SHA256:a79QfkCiaM8pEpw/wmP0Qfkl3ttsHxPlSKgqilMv9K8"
            ),
            "ip_address": "192.168.1.62",
            "last_written_time": "0000-08-02T11:42:48",
            "port": "60220",
            "protocol": "ssh2",
            "reporter": "sshd-session",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 7)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessSudo(self):
        """Tests the Process function with a sudo syslog file."""
        plugin = syslog.TraditionalSyslogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["syslog", "syslog_sudo_traditional.log"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 9)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "account": "root",
            "command_line": "/usr/bin/id -un",
            "data_type": "syslog:sudo:command",
            "last_written_time": "0000-07-28T14:06:52",
            "pid": 3824,
            "reporter": "sudo",
            "terminal": "pts/1",
            "username": "svc-backup",
            "working_directory": "/home/svc-backup",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        # A denied command record is not a command record.
        expected_event_values = {
            "data_type": "syslog:line",
            "last_written_time": "0000-07-28T14:06:57",
            "pid": 3870,
            "reporter": "sudo",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.CheckEventData(event_data, expected_event_values)

        # A command record where sudo padded the user name to 8 characters, with
        # a control character in the command line stored as logged.
        expected_event_values = {
            "command_line": "/bin/echo x#011hey",
            "data_type": "syslog:sudo:command",
            "last_written_time": "0000-07-29T05:37:17",
            "pid": 1762,
            "terminal": None,
            "username": "root",
            "working_directory": "/root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 7)
        self.CheckEventData(event_data, expected_event_values)

        # The last record of the file is a command record.
        expected_event_values = {
            "command_line": "/usr/bin/id -un",
            "data_type": "syslog:sudo:command",
            "pid": 1765,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 8)
        self.CheckEventData(event_data, expected_event_values)

    def _ProcessByteStream(self, plugin, data):
        """Parses an in-memory byte stream with a traditional syslog plugin.

        Args:
          plugin (TextPlugin): text log file plugin.
          data (bytes): contents of the log file to parse.

        Returns:
          FakeStorageWriter: storage writer.
        """
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/file.txt", data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        parser_mediator.AppendToParserChain("text")

        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object, encoding="utf-8")
        text_reader.ReadLines()

        required_format = plugin.CheckRequiredFormat(parser_mediator, text_reader)
        self.assertTrue(required_format)

        plugin.UpdateChainAndProcess(parser_mediator, file_object=file_object)

        return storage_writer

    def testProcessComment(self):
        """Tests the Process function with a syslog comment line."""
        plugin = syslog.TraditionalSyslogTextPlugin()

        data = (
            b"Jan 22 07:54:32 myhostname client[30840]: starting up\n"
            b"Jan 22 07:54:32: --- last message repeated 5 times ---\n"
        )

        storage_writer = self._ProcessByteStream(plugin, data)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        expected_event_values = {
            "data_type": "syslog:line",
            "message_body": "last message repeated 5 times ---",
            "reporter": "---",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessLogLine(self):
        """Tests the Process function with variations of the log line."""
        plugin = syslog.TraditionalSyslogTextPlugin()

        # The first 3 and the last log line are parsed with the log line regular
        # expression, the other log lines with the log line grammar.
        data = (
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in \xc3\xadmynd.dd.\n"
            b"Jan 23 00:00:00.123456 myhostname client[1234]<auth>: with facility\n"
            b"Jan 24 01:02:03 myhostname client:first line  \nsecond line\n"
            b"Jan 25 01:02:03 kernel: [  123.456789] without hostname\n"
            b"Jan 26\t01:02:03 myhostname client: tab separator\n"
            b"Jan 27 01:02:03 myhostname client[123456]: PID out of bounds\n"
            b"Jan 28 01:02:03 myhostname client [123]: space before the PID\n"
            b"Jan 29 01:02:03 myhostname client :space before the colon\n"
            b"Feb 1 01:02:03 myhostname client: single space\n"
            b"Feb  2 01:02:03 myhostname client: without end of line"
        )

        storage_writer = self._ProcessByteStream(plugin, data)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 10)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = [
            ("0000-01-22T07:52:33", 30840, "INFO No new content in \u00edmynd.dd."),
            ("0000-01-23T00:00:00", 1234, "with facility"),
            ("0000-01-24T01:02:03", None, "first line  \nsecond line"),
            ("0000-01-25T01:02:03", None, "[  123.456789] without hostname"),
            ("0000-01-26T01:02:03", None, "tab separator"),
            ("0000-01-27T01:02:03", None, "[123456]: PID out of bounds"),
            ("0000-01-28T01:02:03", 123, "space before the PID"),
            ("0000-01-29T01:02:03", None, "space before the colon"),
            ("0000-02-01T01:02:03", None, "single space"),
            ("0000-02-02T01:02:03", None, "without end of line"),
        ]
        for index, (last_written_time, pid, message_body) in enumerate(
            expected_event_values
        ):
            expected_hostname = "myhostname"
            expected_reporter = "client"
            if index == 0:
                expected_hostname = "myhostname.myhost.com"
            elif index == 3:
                expected_hostname = None
                expected_reporter = "kernel"

            expected_values = {
                "data_type": "syslog:line",
                "hostname": expected_hostname,
                "last_written_time": last_written_time,
                "message_body": message_body,
                "pid": pid,
                "reporter": expected_reporter,
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_values)

    def testLogLineRegexWithLongReporter(self):
        """Tests the log line regular expression with a long reporter.

        The processing time must be linear to the size of a line that does not match. If
        it is quadratic matching these lines takes more than 20 seconds.
        """
        # pylint: disable=protected-access
        plugin = syslog.TraditionalSyslogTextPlugin()

        reporter = "a" * 200000

        match = plugin._LOG_LINE_REGEX.match(
            f"Jan 22 07:52:33 myhostname {reporter:s}[123]: message\n"
        )
        self.assertIsNotNone(match)
        self.assertEqual(match["reporter"], reporter)
        self.assertEqual(match["pid"], "123")

        start_time = time.process_time()

        for suffix in (" [123]: message\n", "  \n"):
            match = plugin._LOG_LINE_REGEX.match(
                f"Jan 22 07:52:33 myhostname {reporter:s}{suffix:s}"
            )
            self.assertIsNone(match)

        self.assertLess(time.process_time() - start_time, 5.0)

    def testProcessLongComment(self):
        """Tests the Process function with a long syslog comment line.

        Bounding the comment-body scan to the current line leaves the parsed message
        body unchanged, whether the comment body is short or long. This parses a long
        comment line and checks that it produces the same event data structure and
        message body as the short comment line parsed by testProcessComment.
        """
        plugin = syslog.TraditionalSyslogTextPlugin()

        comment_body = ("the quick brown fox jumps over the lazy dog " * 200).strip()

        data = (
            b"Jan 22 07:54:32 myhostname client[30840]: starting up\n"
            + f"Jan 22 07:54:32: --- {comment_body:s} ---\n".encode("utf-8")
        )

        storage_writer = self._ProcessByteStream(plugin, data)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        expected_event_values = {
            "data_type": "syslog:line",
            "message_body": f"{comment_body:s} ---",
            "reporter": "---",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessSudoContinuedAndCheckRequiredFormatErrors(self):
        """Tests TraditionalSyslogTextPlugin sudo continuation and format checks."""
        plugin = syslog.TraditionalSyslogTextPlugin()

        data = (
            b"Jan 22 07:54:32 myhostname sudo[100]:   ubuntu : TTY=pts/0 ; "
            b"PWD=/home/ubuntu ; USER=root ; COMMAND=/bin/echo first\n"
            b"Jan 22 07:54:32 myhostname sudo[100]:   ubuntu : "
            b"(command continued) second\n"
        )
        storage_writer = self._ProcessByteStream(plugin, data)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.command_line, "/bin/echo first second")

        # CheckRequiredFormat invalid date (ParseError) returns False.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(
            "/file.txt", b"Jan 99 07:54:32 myhostname client[1]: msg\n"
        )
        file_entry = file_system_builder.file_system.GetFileEntryByPath("/file.txt")
        parser_mediator = self._CreateParserMediator(None, file_entry=file_entry)
        file_object = file_entry.GetFileObject()
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()
        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

    def testProcessRFC3339HourOnlyOffset(self):
        """Tests RFC-3339 syslog lines with +HH offsets do not merge."""
        plugin = syslog.SyslogTextPlugin()
        data = (
            b"2020-05-31T00:00:45.698463+00 myhost app: first\n"
            b"2020-05-31T00:00:46.698463+00 myhost app: second\n"
        )
        storage_writer = self._ProcessByteStream(plugin, data)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        first_event = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        second_event = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(first_event.message_body, "first")
        self.assertEqual(second_event.message_body, "second")

    def testProcessRsyslogOversizedProcessIdentifier(self):
        """Tests the Process function with oversized process identifiers."""
        plugin = syslog.SyslogTextPlugin()

        oversized_pid = "9" * 5000
        data = (
            "2026-12-03T05:10:01.000001+00:00 myhostname sshd[4294967295]: "
            "Accepted publickey for alice from 192.0.2.10 port 50022 ssh2\n"
            "2026-12-03T05:10:02.000002+00:00 myhostname sshd[99999999999]: "
            "Accepted publickey for alice from 192.0.2.10 port 50023 ssh2\n"
            f"2026-12-03T05:10:03.000003+00:00 myhostname sshd[{oversized_pid:s}]: "
            "Accepted publickey for alice from 192.0.2.10 port 50024 ssh2\n"
            "2026-12-03T05:10:04.000004+00:00 myhostname sshd[12345]: "
            "Accepted publickey for alice from 192.0.2.10 port 50025 ssh2\n"
        )
        storage_writer = self._ProcessByteStream(plugin, data.encode("utf-8"))

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        for index, pid, port in ((0, 4294967295, "50022"), (3, 12345, "50025")):
            expected_event_values = {
                "data_type": "syslog:ssh:login",
                "ip_address": "192.0.2.10",
                "pid": pid,
                "port": port,
                "reporter": "sshd",
                "username": "alice",
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)

        # An oversized process identifier is preserved in the message body.
        for index, pid, port in ((1, "99999999999", 50023), (2, oversized_pid, 50024)):
            expected_event_values = {
                "data_type": "syslog:line",
                "hostname": "myhostname",
                "message_body": (
                    f"[{pid:s}]: Accepted publickey for alice from 192.0.2.10 "
                    f"port {port:d} ssh2"
                ),
                "pid": None,
                "reporter": "sshd",
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)

    def testProcessRsyslogProtocol23OversizedProcessIdentifier(self):
        """Tests the Process function with oversized process identifiers."""
        plugin = syslog.SyslogTextPlugin()

        oversized_pid = "9" * 5000
        data = (
            "<86>1 2026-12-03T05:10:01.000001+00:00 myhostname sshd 4294967295 - - "
            "Accepted publickey for alice from 192.0.2.10 port 50022 ssh2\n"
            "<86>1 2026-12-03T05:10:02.000002+00:00 myhostname sshd 99999999999 - - "
            "Accepted publickey for alice from 192.0.2.10 port 50023 ssh2\n"
            "<86>1 2026-12-03T05:10:03.000003+00:00 myhostname sshd "
            f"{oversized_pid:s} - - "
            "Accepted publickey for alice from 192.0.2.10 port 50024 ssh2\n"
            "<86>1 2026-12-03T05:10:04.000004+00:00 myhostname sshd 12345 - - "
            "Accepted publickey for alice from 192.0.2.10 port 50025 ssh2\n"
        )
        storage_writer = self._ProcessByteStream(plugin, data.encode("utf-8"))

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        for index, pid, port in ((0, 4294967295, "50022"), (3, 12345, "50025")):
            expected_event_values = {
                "data_type": "syslog:ssh:login",
                "ip_address": "192.0.2.10",
                "message_identifier": "-",
                "pid": pid,
                "port": port,
                "reporter": "sshd",
                "username": "alice",
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)

        # An oversized process identifier is preserved in the message body.
        for index, pid, port in ((1, "99999999999", 50023), (2, oversized_pid, 50024)):
            expected_event_values = {
                "data_type": "syslog:line",
                "hostname": "myhostname",
                "message_body": (
                    f"{pid:s} - - Accepted publickey for alice from 192.0.2.10 "
                    f"port {port:d} ssh2"
                ),
                "pid": None,
                "reporter": "sshd",
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)

    def testProcessRsyslogTraditionalOversizedProcessIdentifier(self):
        """Tests the Process function with oversized process identifiers."""
        plugin = syslog.TraditionalSyslogTextPlugin()

        oversized_pid = "9" * 5000
        data = (
            "Dec  3 05:10:01 myhostname sshd[4294967295]: "
            "Accepted publickey for alice from 192.0.2.10 port 50022 ssh2\n"
            "Dec  3 05:10:02 myhostname sshd[99999999999]: "
            "Accepted publickey for alice from 192.0.2.10 port 50023 ssh2\n"
            f"Dec  3 05:10:03 myhostname sshd[{oversized_pid:s}]: "
            "Accepted publickey for alice from 192.0.2.10 port 50024 ssh2\n"
            "Dec  3 05:10:04 myhostname sshd[12345]: "
            "Accepted publickey for alice from 192.0.2.10 port 50025 ssh2\n"
        )
        storage_writer = self._ProcessByteStream(plugin, data.encode("utf-8"))

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        for index, pid, port in ((0, 4294967295, "50022"), (3, 12345, "50025")):
            expected_event_values = {
                "data_type": "syslog:ssh:login",
                "ip_address": "192.0.2.10",
                "pid": pid,
                "port": port,
                "reporter": "sshd",
                "username": "alice",
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)

        # An oversized process identifier is preserved in the message body.
        for index, pid, port in ((1, "99999999999", 50023), (2, oversized_pid, 50024)):
            expected_event_values = {
                "data_type": "syslog:line",
                "hostname": "myhostname",
                "message_body": (
                    f"[{pid:s}]: Accepted publickey for alice from 192.0.2.10 "
                    f"port {port:d} ssh2"
                ),
                "pid": None,
                "reporter": "sshd",
            }
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
