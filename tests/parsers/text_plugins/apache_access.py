#!/usr/bin/env python3
"""Tests for Apache access log text parser plugin."""

import io
import unittest

from plaso.containers import warnings
from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import apache_access

from tests.parsers.text_plugins import test_lib


class ApacheAccessLogTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for Apache access log text parser plugin."""

    def _ParseLogLines(self, plugin, data):
        """Parses log lines with a plugin.

        Args:
          plugin (ApacheAccessLogTextPlugin): Apache access log text plugin.
          data (bytes): log lines.

        Returns:
          FakeStorageWriter: storage writer.
        """
        storage_writer = self._CreateStorageWriter()

        parser_mediator = parsers_mediator.ParserMediator()
        parser_mediator.SetStorageWriter(storage_writer)

        file_object = io.BytesIO(data)
        plugin.Process(parser_mediator, file_object=file_object)

        return storage_writer

    def testCheckRequiredFormat(self):
        """Tests the CheckRequiredFormat function."""
        plugin = apache_access.ApacheAccessLogTextPlugin()
        parser_mediator = parsers_mediator.ParserMediator()

        file_object = io.BytesIO(
            b'10.0.0.1 - - [13/Jan/2016:19:31:16 +0000] "GET '
            b'/wp-content/themes/darkmode/header.php?install2 HTTP/1.1" 200 494\n'
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertTrue(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # A non-standard request method on the first line does not identify
        # the format.
        file_object = io.BytesIO(
            b'10.0.0.1 - - [13/Jan/2016:19:31:16 +0000] "PROPFIND /dav/ HTTP/1.1" '
            b"207 1024\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check non-matching format.
        file_object = io.BytesIO(
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in image.dd.\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

    def testProcess(self):
        """Tests the Process function."""
        plugin = apache_access.ApacheAccessLogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["apache_access.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 14)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test combined log format event.
        # 13/Jan/2016:19:31:20 +0200
        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": (
                "GET /wp-content/themes/darkmode/evil.php?cmd=uname+-a HTTP/1.1"
            ),
            "http_request_referer": "http://localhost/",
            "http_request_user_agent": (
                "Mozilla/5.0 (X11; Linux i686; rv:2.0b12pre) Gecko/20100101 "
                "Firefox/4"
            ),
            "http_response_code": 200,
            "http_response_bytes": 694,
            "ip_address": "192.168.0.2",
            "recorded_time": "2016-01-13T19:31:20+02:00",
            "remote_name": None,
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        # Test common log format parser event.
        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": (
                "GET /wp-content/themes/darkmode/header.php?install2 HTTP/1.1"
            ),
            "http_response_code": 200,
            "http_response_bytes": 494,
            "ip_address": "10.0.0.1",
            "is_webdav": False,
            "recorded_time": "2016-01-13T19:31:16+00:00",
            "remote_name": None,
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Test vhost_combined log format event.
        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": "GET /wp-content/themes/darkmode/evil.php HTTP/1.1",
            "http_request_referer": None,
            "http_request_user_agent": (
                "Mozilla/5.0 (Windows NT 7.1) AppleWebKit/534.30 (KHTML, like "
                "Gecko) Chrome/12.0.742.112 Safari/534.30"
            ),
            "http_response_code": 200,
            "http_response_bytes": 1063,
            "ip_address": "192.168.0.2",
            "port_number": 443,
            "recorded_time": "2018-01-13T19:31:17+00:00",
            "remote_name": None,
            "server_name": "plaso.log2timeline.net",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 8)
        self.CheckEventData(event_data, expected_event_values)

        # Test common log format parser event with Kerberos user name
        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": "GET / HTTP/1.1",
            "http_response_code": 200,
            "http_response_bytes": 8264,
            "ip_address": "192.168.0.64",
            "recorded_time": "2019-11-16T09:46:42+02:00",
            "remote_name": None,
            "username": "pyllyukko@EXAMPLE.COM",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 13)
        self.CheckEventData(event_data, expected_event_values)

        # Test an extraction warning.
        generator = storage_writer.GetAttributeContainers(
            warnings.ExtractionWarning.CONTAINER_TYPE
        )
        test_warnings = list(generator)
        test_warning = test_warnings[0]

        expected_message = (
            'unable to parse log line: 8 "46.118.127.106 - - [20/May/2015:12:05:17 '
            '+0000] "GET /scripts/grok-py-test/co..."'
        )
        self.assertEqual(test_warning.message, expected_message)
        self.assertEqual(test_warning.parser_chain, "text/apache_access")

    def testProcessWithEscapedQuotes(self):
        """Tests the Process function with escaped quotes in header values."""
        plugin = apache_access.ApacheAccessLogTextPlugin()
        storage_writer = self._ParseLogLines(
            plugin,
            b'10.0.0.1 - - [13/Jan/2016:19:31:16 +0000] "GET /index.html HTTP/1.1" '
            b'200 494 "http://localhost/?q=\\"a\\"" "Mozilla/5.0 \\"test\\""\n',
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": "GET /index.html HTTP/1.1",
            "http_request_referer": 'http://localhost/?q=\\"a\\"',
            "http_request_user_agent": 'Mozilla/5.0 \\"test\\"',
            "http_response_code": 200,
            "http_response_bytes": 494,
            "ip_address": "10.0.0.1",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithLeadingWhitespace(self):
        """Tests the Process function with leading whitespace in header values."""
        plugin = apache_access.ApacheAccessLogTextPlugin()
        storage_writer = self._ParseLogLines(
            plugin,
            b'10.0.0.1 - - [13/Jan/2016:19:31:16 +0000] "GET /index.html HTTP/1.1" '
            b'200 494 " http://localhost/" "  Mozilla/5.0"\n',
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request_referer": " http://localhost/",
            "http_request_user_agent": "  Mozilla/5.0",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithEmptyRequest(self):
        """Tests the Process function with an empty request line."""
        plugin = apache_access.ApacheAccessLogTextPlugin()
        storage_writer = self._ParseLogLines(
            plugin,
            b'10.0.0.1 - - [13/Jan/2016:19:31:16 +0000] "-" 408 -\n'
            b'10.0.0.1 - - [13/Jan/2016:19:31:17 +0000] "-" 408 - "-" "-"\n',
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": None,
            "http_response_code": 408,
            "ip_address": "10.0.0.1",
            "is_webdav": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithOtherRequestMethods(self):
        """Tests the Process function with other HTTP request methods."""
        plugin = apache_access.ApacheAccessLogTextPlugin()
        storage_writer = self._ParseLogLines(
            plugin,
            b'10.0.0.1 - - [13/Jan/2016:19:31:16 +0000] "PROPFIND /dav/ HTTP/1.1" '
            b"207 1024\n"
            b'10.0.0.1 - - [13/Jan/2016:19:31:17 +0000] "M-SEARCH * HTTP/1.1" '
            b"501 290\n",
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": "PROPFIND /dav/ HTTP/1.1",
            "http_response_code": 207,
            "is_webdav": True,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": "M-SEARCH * HTTP/1.1",
            "http_response_code": 501,
            "is_webdav": False,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithNginxCombinedLogFormat(self):
        """Tests the Process function with a nginx combined log format file."""
        plugin = apache_access.ApacheAccessLogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["nginx_access.log"], plugin)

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

        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": "POST /admin/login HTTP/1.1",
            "http_request_referer": "http://www.example.com/admin/",
            "http_request_user_agent": "curl/8.5.0",
            "http_response_bytes": 0,
            "http_response_code": 302,
            "ip_address": "198.51.100.23",
            "recorded_time": "2025-10-06T09:17:44+02:00",
            "remote_name": None,
            "username": "admin",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        # A request with an IPv6 address.
        expected_event_values = {
            "data_type": "apache:access_log:entry",
            "http_request": "HEAD /index.html HTTP/2.0",
            "http_request_referer": None,
            "ip_address": "2001:db8::17",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
