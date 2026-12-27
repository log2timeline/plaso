#!/usr/bin/env python3
"""Tests for Santa log text parser plugin."""

import io
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import santa

from tests.parsers.text_plugins import test_lib


class SantaTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for Santa log text parser plugin."""

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        plugin = santa.SantaTextPlugin()
        parser_mediator = parsers_mediator.ParserMediator()

        file_object = io.BytesIO(
            b"[2018-08-19T03:09:13.120Z] I santad: action=DISKAPPEAR"
            b"|mount=|volume=EFI|bsdname=disk0s1|fs=msdos"
            b"|model=APPLE SSD SM0512G|serial=S29ANYAF566602"
            b"|bus=PCI|dmgpath=|appearance=2018-08-19T03:09:08.429Z\n"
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

        # Check log file turned over by newsyslog.
        file_object = io.BytesIO(
            b"Mar 31 06:30:02 hostname newsyslog[10904]: logfile turned over due "
            b"to size>25000K\n"
            b"[2023-03-31T06:29:57.423Z] I santad: action=EXIT|pid=10897"
            b"|pidversion=2243287|ppid=1|uid=262|gid=262\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertTrue(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check non-matching format with a line of another process.
        file_object = io.BytesIO(
            b"Mar 31 06:30:02 hostname sshd[10904]: logfile turned over\n"
            b"[2023-03-31T06:29:57.423Z] I santad: action=EXIT|pid=10897"
            b"|pidversion=2243287|ppid=1|uid=262|gid=262\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check non-matching format with another newsyslog message.
        file_object = io.BytesIO(
            b"Mar 31 06:30:02 hostname newsyslog[10904]: logfile first created\n"
            b"[2023-03-31T06:29:57.423Z] I santad: action=EXIT|pid=10897"
            b"|pidversion=2243287|ppid=1|uid=262|gid=262\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check non-matching format with only a newsyslog line.
        file_object = io.BytesIO(
            b"Mar 31 06:30:02 hostname newsyslog[10904]: logfile turned over\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

    def testProcessWithLegacyFormat(self):
        """Tests the Process function with the legacy Santa log format."""
        plugin = santa.SantaTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["santa.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 191)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Execution event with quarantine URL.
        expected_event_values = {
            "data_type": "santa:execution",
            "decision": "ALLOW",
            "last_run_time": "2018-08-19T03:17:55.765+00:00",
            "process_hash": (
                "78b43a13b5b608fe1a5a590f5f3ff112ff16ece7befc29fc84347125f6b9ca78"
            ),
            "process_path": "/Applications/Skype.app/Contents/MacOS/Skype",
            "quarantine_url": (
                "https://endpoint920510.azureedge.net/s4l/s4l/download/mac/"
                "Skype-8.28.0.41.dmg"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 35)
        self.CheckEventData(event_data, expected_event_values)

        # File operation event log
        expected_event_values = {
            "action": "WRITE",
            "data_type": "santa:file_system_event",
            "file_path": "/Users/qwerty/newfile",
            "gid": "20",
            "group": "staff",
            "last_written_time": "2018-08-19T04:02:47.911+00:00",
            "pid": "303",
            "ppid": "1",
            "process": "Finder",
            "process_path": (
                "/System/Library/CoreServices/Finder.app/Contents/MacOS/Finder"
            ),
            "uid": "501",
            "username": "qwerty",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 142)
        self.CheckEventData(event_data, expected_event_values)

        # Test a Disk mounts event.
        expected_event_values = {
            "action": "DISKAPPEAR",
            "appearance_time": "2018-08-19T03:17:28.982+00:00",
            "bsd_name": "disk2s1",
            "bus": "Virtual Interface",
            "data_type": "santa:diskmount",
            "dmg_path": "/Users/qwerty/Downloads/Skype-8.28.0.41.dmg",
            "fs": "hfs",
            "last_written_time": "2018-08-19T03:17:29.036+00:00",
            "model": "Apple Disk Image",
            "mount": None,
            "serial": None,
            "volume": "Skype",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 27)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithExecutionWithoutArguments(self):
        """Tests the Process function with an execution without arguments."""
        plugin = santa.SantaTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["santa_exec_without_args.log"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 6)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Execution event log without arguments followed by another line.
        expected_event_values = {
            "action": "EXEC",
            "data_type": "santa:execution",
            "last_run_time": "2023-04-02T10:15:20.100+00:00",
            "pid": "4242",
            "process_arguments": None,
            "process_path": "/usr/local/bin/example",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Execution event log with arguments.
        expected_event_values = {
            "action": "EXEC",
            "data_type": "santa:execution",
            "last_run_time": "2023-04-02T10:15:21.200+00:00",
            "pid": "4243",
            "process_arguments": "example --verbose",
            "process_path": "/usr/local/bin/example",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Event logs with an empty last field followed by another line.
        expected_event_values = {
            "action": "EXEC",
            "data_type": "santa:execution",
            "last_run_time": "2023-04-02T10:15:22.300+00:00",
            "pid": "4244",
            "process_arguments": None,
            "process_path": "/usr/local/bin/example",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "action": "DISKDISAPPEAR",
            "bsd_name": None,
            "data_type": "santa:diskmount",
            "mount": "/net",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "action": "WRITE",
            "data_type": "santa:file_system_event",
            "file_path": "/private/tmp/example",
            "group": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithCurrentFormat(self):
        """Tests the Process function with the current Santa log format."""
        plugin = santa.SantaTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["santa2.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 11)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # File rename operation event log
        expected_event_values = {
            "action": "RENAME",
            "data_type": "santa:file_system_event",
            "file_new_path": "/private/var/db/santa/santa.log.6.gz",
            "file_path": "/private/var/db/santa/santa.log.5.gz",
            "gid": "0",
            "group": "wheel",
            "last_written_time": "2022-02-17T16:30:05.253+00:00",
            "pid": "26150",
            "pid_version": "2228280",
            "ppid": "1",
            "process": "newsyslog",
            "process_path": "/usr/sbin/newsyslog",
            "uid": "0",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

        # Process exit log
        expected_event_values = {
            "action": "EXIT",
            "data_type": "santa:process_exit",
            "exit_time": "2022-02-09T16:47:02.893+00:00",
            "gid": "1",
            "pid": "75780",
            "pid_version": "1765713",
            "ppid": "155",
            "uid": "0",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Link file operation event log
        expected_event_values = {
            "action": "LINK",
            "data_type": "santa:file_system_event",
            "file_new_path": "/private/var/db/santa/santa.log.0",
            "file_path": "/private/var/db/santa/santa.log",
            "gid": "0",
            "group": "wheel",
            "last_written_time": "2022-02-17T16:30:05.257+00:00",
            "pid": "26150",
            "pid_version": "2228280",
            "ppid": "1",
            "process": "newsyslog",
            "process_path": "/usr/sbin/newsyslog",
            "uid": "0",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        # Execution event log
        expected_event_values = {
            "action": "EXEC",
            "certificate_common_name": "Software Signing",
            "certificate_hash": (
                "d84db96af8c2e60ac4c851a21ec460f6f84e0235beb17d24a78712b9b021ed57"
            ),
            "data_type": "santa:execution",
            "decision": "ALLOW",
            "gid": "0",
            "group": "wheel",
            "last_run_time": "2022-02-17T16:31:28.414+00:00",
            "long_reason": "critical system binary",
            "mode": "M",
            "pid": "26364",
            "pid_version": "2228711",
            "ppid": "1",
            "process_arguments": (
                "xpcproxy com.apple.mdworker.shared."
                "07000000-0000-0000-0000-000000000000"
            ),
            "process_hash": (
                "25977d1584525b571fc6d19dcac1a768d0555c58777876869255de312dcfcaf3"
            ),
            "process_path": "/usr/libexec/xpcproxy",
            "reason": "BINARY",
            "uid": "0",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 6)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithNewsyslogLines(self):
        """Tests the Process function with a log file turned over by newsyslog."""
        plugin = santa.SantaTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["santa_newsyslog.log"], plugin)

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

        expected_event_values = {
            "action": "EXIT",
            "data_type": "santa:process_exit",
            "exit_time": "2023-03-31T06:29:57.423+00:00",
            "gid": "262",
            "pid": "10897",
            "pid_version": "2243287",
            "ppid": "1",
            "uid": "262",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "action": "EXIT",
            "data_type": "santa:process_exit",
            "exit_time": "2023-04-01T06:30:01.588+00:00",
            "pid": "10898",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
