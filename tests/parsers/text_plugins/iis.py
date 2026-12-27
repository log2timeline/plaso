#!/usr/bin/env python3
"""Tests for the Windows IIS log text parser plugin."""

import io
import unittest

from plaso.parsers.text_plugins import iis

from tests.parsers.text_plugins import test_lib


class WinIISTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for the Windows IIS text parser plugin."""

    def testProcessWithIIS6Log(self):
        """Tests the Process function with an IIS 6 log file."""
        plugin = iis.WinIISTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["iis", "iis6.log"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 12)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "iis:log:line",
            "dest_ip": "10.10.10.100",
            "dest_port": 80,
            "http_method": "GET",
            "http_status": 200,
            "last_written_time": "2013-07-30T00:00:00+00:00",
            "requested_uri_stem": "/some/image/path/something.jpg",
            "source_ip": "10.10.10.100",
            "user_agent": "Mozilla/4.0+(compatible;+Win32;+WinHttp.WinHttpRequest.5)",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithIIS7LogAndSQLI(self):
        """Tests the Process function with an IIS 7 log file with SQLI."""
        plugin = iis.WinIISTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["iis", "iis7_sqli.log"], plugin)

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
            "data_type": "iis:log:line",
            "dest_ip": "111.111.111.111",
            "dest_port": 443,
            "http_method": "GET",
            "http_status": 500,
            "last_written_time": "2015-10-16T13:01:02+00:00",
            "requested_uri_stem": "/foo/bar/baz.asp",
            "source_ip": "222.222.222.222",
            "user_agent": (
                "Mozilla/5.0+(Macintosh;+Intel+Mac+OS+X+10_9_2)+AppleWebKit/"
                "537.36+(KHTML,+like+Gecko)+Chrome/34.0.1847.131+Safari/537.36"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithIIS7OWALog(self):
        """Tests the Process function with an IIS 7 OWA log file."""
        plugin = iis.WinIISTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["iis", "iis7_owa.log"], plugin)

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
            "data_type": "iis:log:line",
            "dest_ip": "10.11.2.3",
            "dest_port": 443,
            "http_method": "GET",
            "http_status": 200,
            "last_written_time": "2015-12-31T00:19:48+00:00",
            "requested_uri_stem": "/owa/",
            "source_ip": "77.123.22.98",
            "user_agent": (
                "Mozilla/5.0+(Windows+NT+6.1;+WOW64)+AppleWebKit/537.36+"
                "(KHTML,+like+Gecko)+Chrome/39.0.2171.95+Safari/537.36"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithoutDate(self):
        """Tests the Process function with logs without a date column."""
        plugin = iis.WinIISTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["iis", "iis_without_date.log"], plugin
        )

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

        expected_event_values = {
            "data_type": "iis:log:line",
            "last_written_time": "2013-07-30T00:00:03+00:00",
            "protocol_version": "HTTP/1.1",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithIIS10Log(self):
        """Tests the Process function with an IIS 10 log file."""
        plugin = iis.WinIISTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["iis", "iis10.log"], plugin)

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
            "data_type": "iis:log:line",
            "dest_ip": "111.111.111.111",
            "dest_port": 80,
            "http_method": "GET",
            "http_status": 200,
            "last_written_time": "2021-04-01T00:00:21+00:00",
            "requested_uri_stem": "/foo/bar/baz.asp",
            "source_ip": "222.222.222.222",
            "user_agent": (
                "Mozilla/5.0+(Windows+NT+5.1)+AppleWebKit/"
                "537.36+(KHTML,+like+Gecko)"
                "+Chrome/35.0.2309.372+Safari/537.36"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        plugin = iis.WinIISTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["iis", "iis10_edge_cases.log"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 16)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "dest_ip": "fe80::1ff:fe23:4567:890a%3",
            "source_ip": "::1",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 15)
        self.CheckEventData(event_data, expected_event_values)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testProcessWithIIS10LogAndCookieField(self):
        """Tests the Process function with an IIS 10 log file and cs(Cookie)."""
        plugin = iis.WinIISTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["iis", "iis10_cookies.log"], plugin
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

    def testProcessMidFileCommentAndFieldsRestart(self):
        """Tests mid-file IIS #Fields restart blocks do not abort parsing."""
        plugin = iis.WinIISTextPlugin()
        log_data = (
            b"#Software: Microsoft Internet Information Services 10.0\n"
            b"#Version: 1.0\n"
            b"#Date: 2024-01-01 00:00:00\n"
            b"#Fields: date time cs-method cs-uri-stem\n"
            b"2024-01-01 00:00:01 GET /first\n"
            b"#Software: Microsoft Internet Information Services 10.0\n"
            b"#Version: 1.0\n"
            b"#Date: 2024-01-01 00:01:00\n"
            b"#Fields: date time cs-method cs-uri-stem sc-status\n"
            b"2024-01-01 00:01:01 POST /second 201\n"
        )
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin.UpdateChainAndProcess(parser_mediator, file_object=io.BytesIO(log_data))
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )
        second_event = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(second_event.http_method, "POST")
        self.assertEqual(second_event.requested_uri_stem, "/second")
        self.assertEqual(second_event.http_status, 201)


if __name__ == "__main__":
    unittest.main()
