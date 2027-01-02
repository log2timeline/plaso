#!/usr/bin/env python3
"""Tests for the nginx error log text parser plugin."""

import io
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import nginx_error
from plaso.serializer import json_serializer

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

    def _ParseMessages(self, data):
        """Parses data of a log file, for which no warnings are expected.

        Args:
          data (bytes): data of a log file.

        Returns:
          list[str]: message body per event data.
        """
        plugin = nginx_error.NginxErrorLogTextPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        plugin.UpdateChainAndProcess(parser_mediator, file_object=io.BytesIO(data))

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        return [
            event_data.message_body
            for event_data in storage_writer.GetAttributeContainers("event_data")
        ]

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

        # Check that a log line that is split over lines does not match.
        for data in (
            b"2025\n/10/07 11:02:13 [error] 2310#2310: failure\n",
            b"2025/\n10/07 11:02:13 [error] 2310#2310: failure\n",
            b"2025/10/07\n11:02:13 [error] 2310#2310: failure\n",
            b"2025/10/07 11\n:02:13 [error] 2310#2310: failure\n",
            b"2025/10/07 11:02:13\n[error] 2310#2310: failure\n",
            b"2025/10/07 11:02:13 [\nerror] 2310#2310: failure\n",
            b"2025/10/07 11:02:13 [error\n] 2310#2310: failure\n",
            b"2025/10/07 11:02:13 [error]\n2310#2310: failure\n",
            b"2025/10/07 11:02:13 [error] 2310\n#2310: failure\n",
            b"2025/10/07 11:02:13 [error] 2310#\n2310: failure\n",
            b"2025/10/07 11:02:13 [error] 2310#2310\n: failure\n",
        ):
            with self.subTest(data=data):
                self.assertFalse(self._CheckRequiredFormat(data))

        # Check that an empty line before the first log line is ignored.
        result = self._CheckRequiredFormat(
            b"\n2025/10/07 11:02:13 [error] 2310#2310: failure\n"
        )
        self.assertTrue(result)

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
        self.assertEqual(number_of_event_data, 10)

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

        # A log line with a message that contains newlines.
        expected_event_values = {
            "connection_identifier": 15,
            "data_type": "nginx:error_log:entry",
            "level": "error",
            "message_body": (
                'FastCGI sent in stderr: "PHP message: PHP Fatal error:  Uncaught '
                "RuntimeException: Unable to load report 2025/10/06 in "
                "/var/www/html/report.php:42 Stack trace: "
                "#0 /var/www/html/report.php(57): load_report() "
                "#1 /var/www/html/index.php(12): show_report() #2 {main}   thrown in "
                '/var/www/html/report.php on line 42" while reading response header '
                "from upstream, client: 203.0.113.77, server: localhost, request: "
                '"GET /index.php?page=report HTTP/1.1", upstream: '
                '"fastcgi://unix:/run/php/php8.2-fpm.sock:", host: "www.example.com"'
            ),
            "process_identifier": 1203,
            "recorded_time": "2025-10-06T09:31:12",
            "thread_identifier": 1203,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 8)
        self.CheckEventData(event_data, expected_event_values)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 9)
        self.CheckEventData(event_data, {"recorded_time": "2025-10-06T09:31:13"})

    def testProcessWithInvalidDate(self):
        """Tests the Process function with an invalid date."""
        plugin = nginx_error.NginxErrorLogTextPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = io.BytesIO(
            b"2025/10/07 11:02:13 [error] 2310#2310: *4 first\n"
            b"2025/02/30 11:02:13 [error] 2310#2310: *5 second\n"
            b"#0 trace\n"
            b"2025/10/07 11:02:15 [error] 2310#2310: *6 third\n"
        )
        plugin.UpdateChainAndProcess(parser_mediator, file_object=file_object)

        messages = [
            event_data.message_body
            for event_data in storage_writer.GetAttributeContainers("event_data")
        ]
        self.assertEqual(messages, ["first", "third"])

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        warning = storage_writer.GetAttributeContainerByIndex("extraction_warning", 0)
        self.assertIn("Unable to parse time elements", warning.message)

    def testProcessWithLineContinuation(self):
        """Tests the Process function on messages that contain newlines."""
        # A continuation line that contains a log line does not start a new record.
        messages = self._ParseMessages(
            b"2025/10/07 11:02:13 [error] 2310#2310: *4 first\n"
            b"#0 2025/10/07 11:02:12 [error] 2310#2310: *3 nested\n"
            b"2025/10/07 11:02:14 [error] 2310#2310: *5 second\n"
        )
        self.assertEqual(
            messages,
            ["first #0 2025/10/07 11:02:12 [error] 2310#2310: *3 nested", "second"],
        )

        # A log line that is split over lines does not start a new record.
        messages = self._ParseMessages(
            b"2025/10/07 11:02:13 [error] 2310#2310: *4 first\n"
            b"2025/10/07 11:02:13\n[error]\n2310#2310: failure\n"
            b"2025/10/07 11:02:14 [error] 2310#2310: *\n5 second\n"
        )
        self.assertEqual(
            messages,
            ["first 2025/10/07 11:02:13 [error] 2310#2310: failure", "* 5 second"],
        )

        # Empty lines, an empty message and a last line without end of line.
        messages = self._ParseMessages(
            b"2025/10/07 11:02:13 [error] 2310#2310: *4 first\r\n\r\n"
            b"2025/10/07 11:02:14 [error] 2310#2310:\n"
            b"2025/10/07 11:02:15 [error] 2310#2310: *5 third\n"
            b"last, client: 192.0.2.5"
        )
        self.assertEqual(messages, ["first", None, "third last, client: 192.0.2.5"])

        messages = self._ParseMessages(
            b"2025/10/07 11:02:13 [error] 2310#2310: *4 first\n"
            b"2025/10/07 11:02:14 [error] 2310#2310: *5 second"
        )
        self.assertEqual(messages, ["first", "second"])

        # Many long messages do not stop the parsing of the remainder of the file.
        trace_data = b"".join(
            [b"#%d /var/www/html/index.php(12): call()\n" % line for line in range(50)]
        )
        messages = self._ParseMessages(
            b"".join(
                [b"2025/10/07 11:02:13 [error] 2310#2310: *4 trace\n", trace_data] * 10
            )
        )
        self.assertEqual(len(messages), 10)
        self.assertTrue(messages[9].endswith("#49 /var/www/html/index.php(12): call()"))

    def testProcessWithSerialization(self):
        """Tests that event data of the Process function can be stored."""
        plugin = nginx_error.NginxErrorLogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["nginx_error.log"], plugin)

        serializer = json_serializer.JSONAttributeContainerSerializer

        number_of_event_data = 0
        for event_data in storage_writer.GetAttributeContainers("event_data"):
            json_string = serializer.WriteSerialized(event_data)
            stored_event_data = serializer.ReadSerialized(json_string)

            expected_event_values = {
                "connection_identifier": event_data.connection_identifier,
                "data_type": "nginx:error_log:entry",
                "level": event_data.level,
                "message_body": event_data.message_body,
                "process_identifier": event_data.process_identifier,
                "recorded_time": event_data.recorded_time.CopyToDateTimeStringISO8601(),
                "thread_identifier": event_data.thread_identifier,
            }
            self.CheckEventData(stored_event_data, expected_event_values)
            self.assertTrue(stored_event_data.recorded_time.is_local_time)
            number_of_event_data += 1

        self.assertEqual(number_of_event_data, 10)

    def testProcessWithStartInMessage(self):
        """Tests the Process function on a file that starts within a message."""
        data = (
            b"#1 /var/www/html/index.php(12): show_report()\n"
            b"#2 {main}\n"
            b"2025/10/07 11:02:14 [error] 2310#2310: *5 second\n"
        )
        self.assertFalse(self._CheckRequiredFormat(data))
        self.assertEqual(self._ParseMessages(data), ["second"])


if __name__ == "__main__":
    unittest.main()
