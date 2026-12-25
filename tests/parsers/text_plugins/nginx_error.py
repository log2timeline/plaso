#!/usr/bin/env python3
"""Tests for the nginx error log text parser plugin."""

import io
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import nginx_error

from tests.parsers.text_plugins import test_lib


class NginxErrorLogTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for the nginx error log text parser plugin."""

    def _CheckRequiredFormat(self, data):
        """Checks if data has the format required by the plugin.

        Args:
          data (bytes): data of a log file.

        Returns:
          bool: True if the data has the format required by the plugin.
        """
        plugin = nginx_error.NginxErrorLogTextPlugin()
        parser_mediator = parsers_mediator.ParserMediator()

        file_object = io.BytesIO(data)
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        return plugin.CheckRequiredFormat(parser_mediator, text_reader)

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        result = self._CheckRequiredFormat(
            b"2025/10/07 11:02:13 [error] 2310#2310: *4 open() "
            b'"/usr/share/nginx/html/robots.txt" failed (2: No such file or '
            b"directory), client: 192.0.2.5, server: localhost\n"
        )
        self.assertTrue(result)

        # Check a log line without a connection identifier.
        result = self._CheckRequiredFormat(
            b"2025/10/07 11:02:13 [notice] 2310#2310: start worker processes\n"
        )
        self.assertTrue(result)

        # Check that a nginx access log line does not match.
        result = self._CheckRequiredFormat(
            b'192.0.2.5 - - [07/Oct/2025:11:02:13 +0200] "GET / HTTP/1.1" 200 512 '
            b'"-" "curl/8.5.0"\n'
        )
        self.assertFalse(result)

        # Check that an Apache error log line does not match.
        result = self._CheckRequiredFormat(
            b"[Tue Oct 07 11:02:13.640057 2025] [core:error] [pid 2310:tid 2402] "
            b"[client 192.0.2.5:40112] AH00037: Symbolic link not allowed\n"
        )
        self.assertFalse(result)

        # Check that a log line with an unsupported severity level does not match.
        result = self._CheckRequiredFormat(
            b"2025/10/07 11:02:13 [fatal] 2310#2310: failure\n"
        )
        self.assertFalse(result)

        # Check that a log line without process and thread identifiers does not
        # match.
        result = self._CheckRequiredFormat(b"2025/10/07 11:02:13 [error] failure\n")
        self.assertFalse(result)

        # Check that a log line with an invalid date does not match.
        result = self._CheckRequiredFormat(
            b"2025/02/30 11:02:13 [error] 2310#2310: failure\n"
        )
        self.assertFalse(result)

        # Check non-matching format.
        result = self._CheckRequiredFormat(
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in image.dd.\n"
        )
        self.assertFalse(result)

    def testProcess(self):
        """Tests the Process function."""
        plugin = nginx_error.NginxErrorLogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["nginx_error.log"], plugin)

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

        # A log line without a connection identifier.
        expected_event_values = {
            "connection_identifier": None,
            "data_type": "nginx:error_log:entry",
            "level": "notice",
            "message_body": 'using the "epoll" event method',
            "process_identifier": 1021,
            "recorded_time": "2025-10-06T09:15:02",
            "thread_identifier": 1021,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # A log line with a connection identifier.
        expected_event_values = {
            "connection_identifier": 1,
            "data_type": "nginx:error_log:entry",
            "level": "error",
            "message_body": (
                'open() "/usr/share/nginx/html/favicon.ico" failed (2: No such '
                "file or directory), client: 192.0.2.10, server: localhost, "
                'request: "GET /favicon.ico HTTP/1.1", host: "www.example.com", '
                'referrer: "http://www.example.com/"'
            ),
            "process_identifier": 1022,
            "recorded_time": "2025-10-06T09:15:03",
            "thread_identifier": 1022,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "connection_identifier": None,
            "data_type": "nginx:error_log:entry",
            "level": "emerg",
            "message_body": (
                'unknown directive "servr" in /etc/nginx/conf.d/default.conf:2'
            ),
            "process_identifier": 1101,
            "recorded_time": "2025-10-06T09:20:31",
            "thread_identifier": 1101,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 6)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
