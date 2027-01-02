#!/usr/bin/env python3
"""Tests for the Samba log text parser plugin."""

import io
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import samba

from tests.parsers.text_plugins import test_lib


class SambaLogTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for the Samba log text parser plugin."""

    def _CheckRequiredFormat(self, data):
        """Checks if data has the format required by the plugin.

        Args:
          data (bytes): data of a log file.

        Returns:
          bool: True if the data has the format required by the plugin.
        """
        plugin = samba.SambaLogTextPlugin()
        parser_mediator = parsers_mediator.ParserMediator()

        file_object = io.BytesIO(data)
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        return plugin.CheckRequiredFormat(parser_mediator, text_reader)

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        result = self._CheckRequiredFormat(
            b"[2025/10/07 11:02:13.640057,  1, pid=2310] "
            b"../../source3/smbd/service.c:1124(make_connection_snum)\n"
            b"  WS01 (ipv4:192.0.2.5:40112) connect to service data\n"
        )
        self.assertTrue(result)

        # Check that an Apache error log line does not match.
        result = self._CheckRequiredFormat(
            b"[Tue Oct 07 11:02:13.640057 2025] [core:error] [pid 2310] "
            b"AH00037: Symbolic link not allowed\n"
        )
        self.assertFalse(result)

        # Check that a header without a source location does not match.
        result = self._CheckRequiredFormat(
            b"[2025/10/07 11:02:13.640057,  1, pid=2310] connect to service data\n"
        )
        self.assertFalse(result)

        # Check that a header with an invalid date does not match.
        result = self._CheckRequiredFormat(
            b"[2025/02/30 11:02:13.640057,  1] "
            b"../../source3/smbd/service.c:1124(make_connection_snum)\n"
        )
        self.assertFalse(result)

        # Check that a header that is split over multiple lines does not match.
        for data in (
            b"[2025/10/07 11:02:13.640057,  1]\n"
            b"../../source3/smbd/service.c:1124(make_connection_snum)\n",
            b"[2025/10/07 11:02:13.640057,\n  1] "
            b"../../source3/smbd/service.c:1124(make_connection_snum)\n",
            b"[2025/10/07\n11:02:13.640057,  1] "
            b"../../source3/smbd/service.c:1124(make_connection_snum)\n",
        ):
            result = self._CheckRequiredFormat(data)
            self.assertFalse(result)

        # Check non-matching format.
        result = self._CheckRequiredFormat(
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in image.dd.\n"
        )
        self.assertFalse(result)

    def testProcess(self):
        """Tests the Process function."""
        plugin = samba.SambaLogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["samba.log"], plugin)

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

        # A log entry without process identifier and with multiple message lines.
        expected_event_values = {
            "data_type": "samba:log:entry",
            "debug_class": None,
            "debug_level": 0,
            "function_name": "main",
            "message_body": (
                "smbd version 4.19.5 started.\n"
                "configuration loaded from /etc/samba/smb.conf"
            ),
            "process_identifier": None,
            "recorded_time": "2025-10-06T09:15:02.104311",
            "source_file": "../../source3/smbd/server.c",
            "source_line": 1741,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # A log entry with process identifier, user identifiers and debug class.
        expected_event_values = {
            "data_type": "samba:log:entry",
            "debug_class": "auth_audit",
            "debug_level": 2,
            "function_name": "log_authentication_event_human_readable",
            "process_identifier": 1190,
            "recorded_time": "2025-10-06T09:18:10.000412",
            "source_file": "../../auth/auth_log.c",
            "source_line": 635,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

        # A log entry without fraction of second.
        expected_event_values = {
            "data_type": "samba:log:entry",
            "debug_level": 0,
            "message_body": "daemon_status: daemon 'smbd' : Shutting down",
            "recorded_time": "2025-10-06T09:25:58",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithHeaderVariants(self):
        """Tests the Process function with variants of the header line."""
        plugin = samba.SambaLogTextPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # A header with a trace identifier, a header with user identifiers that
        # are not initialized and a header that is split over two lines.
        file_object = self._CreateFileObject(
            "log.smbd",
            b"[2025/10/06 09:18:10.000412,  2, pid=1190, effective(0, 0), "
            b"real(0, 0), class=auth_audit, traceid=42] "
            b"../../auth/auth_log.c:635(log_json)\n"
            b"  message 1\n"
            b"[2025/10/06 09:18:11.000412, 10, effective(-1, -1), real(-1, -1)] "
            b"../../source3/smbd/server.c:1741(main)\n"
            b"  message 2\n"
            b"[2025/10/06 09:18:12.000412,  0]\n"
            b"../../source3/smbd/server.c:1741(main)\n",
        )
        plugin.Process(parser_mediator, file_object=file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

        expected_event_values = {
            "data_type": "samba:log:entry",
            "debug_class": "auth_audit",
            "debug_level": 2,
            "message_body": "message 1",
            "process_identifier": 1190,
            "recorded_time": "2025-10-06T09:18:10.000412",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "samba:log:entry",
            "debug_class": None,
            "debug_level": 10,
            "message_body": "message 2",
            "process_identifier": None,
            "recorded_time": "2025-10-06T09:18:11.000412",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithMessageLines(self):
        """Tests the Process function with white space around message lines."""
        plugin = samba.SambaLogTextPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # The first header line has trailing white space and the messages have
        # empty lines in between and after the message lines.
        file_object = self._CreateFileObject(
            "log.smbd",
            b"[2025/10/06 09:15:02.104311,  0] "
            b"../../source3/smbd/server.c:1741(main) \t\n"
            b"  smbd version 4.19.5 started.\n"
            b"[2025/10/06 09:15:03.104311,  0] "
            b"../../source3/smbd/server.c:1741(main)\n"
            b"  line 1\n"
            b"\n"
            b"  line 2\n"
            b"\n"
            b"[2025/10/06 09:15:04.104311,  0] "
            b"../../source3/smbd/server.c:1741(main) \n",
        )
        plugin.Process(parser_mediator, file_object=file_object)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        message_bodies = [
            event_data.message_body
            for event_data in storage_writer.GetAttributeContainers("event_data")
        ]
        self.assertEqual(
            message_bodies,
            ["smbd version 4.19.5 started.", "line 1\nline 2", None],
        )


if __name__ == "__main__":
    unittest.main()
