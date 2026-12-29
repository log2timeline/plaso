#!/usr/bin/env python3
"""Tests for the Windows IIS log text parser plugin."""

import io
import unittest

from plaso.parsers import text_parser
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
            "destination_ip_address": "10.10.10.100",
            "destination_port": 80,
            "http_method": "GET",
            "http_status_code": 200,
            "last_written_time": "2013-07-30T00:00:00+00:00",
            "requested_uri_stem": "/some/image/path/something.jpg",
            "source_ip_address": "10.10.10.100",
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
            "destination_ip_address": "111.111.111.111",
            "destination_port": 443,
            "http_method": "GET",
            "http_status_code": 500,
            "last_written_time": "2015-10-16T13:01:02+00:00",
            "requested_uri_stem": "/foo/bar/baz.asp",
            "source_ip_address": "222.222.222.222",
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
            "destination_ip_address": "10.11.2.3",
            "destination_port": 443,
            "http_method": "GET",
            "http_status_code": 200,
            "last_written_time": "2015-12-31T00:19:48+00:00",
            "requested_uri_stem": "/owa/",
            "source_ip_address": "77.123.22.98",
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
            "destination_ip_address": "111.111.111.111",
            "destination_port": 80,
            "http_method": "GET",
            "http_status_code": 200,
            "last_written_time": "2021-04-01T00:00:21+00:00",
            "requested_uri_stem": "/foo/bar/baz.asp",
            "source_ip_address": "222.222.222.222",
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
            "destination_ip_address": "fe80::1ff:fe23:4567:890a%3",
            "source_ip_address": "::1",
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
        self.assertEqual(second_event.http_status_code, 201)

    def testProcessUnsafeCharactersAndMidLineHash(self):
        """Tests arbitrary non-whitespace characters and mid-line '#' values."""
        plugin = iis.WinIISTextPlugin()
        log_data = (
            b"#Software: Microsoft Internet Information Services 10.0\r\n"
            b"#Version: 1.0\r\n"
            b"#Date: 2026-03-04 00:00:00\r\n"
            b"#Fields: date time s-ip cs-method cs-uri-stem cs-uri-query "
            b"s-port cs-username c-ip cs(User-Agent) cs(Referer) sc-status\r\n"
            b"2026-03-04 09:00:01 203.0.113.5 GET /default.aspx c=<!-- 443 - "
            b"198.51.100.23 Mozilla/5.0 - 200\r\n"
            b"2026-03-04 09:00:02 203.0.113.5 GET /default.aspx "
            b"id=1/**/UNION/**/SELECT+1 443 - 198.51.100.23 Mozilla/5.0 - 200\r\n"
            b"2026-03-04 09:00:03 203.0.113.5 GET /default.aspx tpl={7*7} 443 - "
            b"198.51.100.23 sqlmap/1.8.3#stable+(https://sqlmap.org) - 404\r\n"
            b"2026-03-04 09:00:04 203.0.113.5 GET /\xc3\xbcber-uns.aspx - 443 - "
            b"198.51.100.23 Mozilla/5.0 - 200\r\n"
        )
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin.UpdateChainAndProcess(parser_mediator, file_object=io.BytesIO(log_data))

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 4)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.cs_uri_query, "c=<!--")

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(event_data.cs_uri_query, "id=1/**/UNION/**/SELECT+1")

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.assertEqual(event_data.cs_uri_query, "tpl={7*7}")
        self.assertEqual(
            event_data.user_agent, "sqlmap/1.8.3#stable+(https://sqlmap.org)"
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.assertEqual(event_data.requested_uri_stem, "/\u00fcber-uns.aspx")
        self.assertIsNone(event_data.cs_uri_query)
        self.assertIsNone(event_data.cs_username)
        self.assertIsNone(event_data.cs_referrer)

    def testProcessIIS6FallbackWithoutFields(self):
        """Tests IIS 6.0 default fields when #Fields is omitted."""
        plugin = iis.WinIISTextPlugin()
        log_data = (
            b"#Software: Microsoft Internet Information Services 6.0\n"
            b"#Version: 1.0\n"
            b"#Date: 2026-03-04 00:00:00\n"
            b"2026-03-04 09:10:02 W3SVC1 203.0.113.5 GET /page.aspx id=1' "
            b"443 - 198.51.100.23 Mozilla/5.0 200 0 0\n"
        )
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin.UpdateChainAndProcess(parser_mediator, file_object=io.BytesIO(log_data))

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.cs_uri_query, "id=1'")
        self.assertEqual(event_data.s_sitename, "W3SVC1")

    def testProcessANSIEncodingThroughTextLogParser(self):
        """Tests ANSI (cp1252) bytes inside the 64 KiB buffer and beyond."""
        log_data = (
            b"#Software: Microsoft Internet Information Services 10.0\r\n"
            b"#Version: 1.0\r\n"
            b"#Date: 2026-03-04 00:00:00\r\n"
            b"#Fields: date time c-ip cs-method cs-uri-stem sc-status\r\n"
            b"2026-03-04 09:00:00 198.51.100.23 GET /\xfcber-uns.aspx 200\r\n"
            b"2026-03-04 09:00:01 198.51.100.23 GET /\xe4pfel.aspx 200\r\n"
        )
        parser = text_parser.TextLogParser()
        parser.EnablePlugins(["winiis"])

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject("iis_ansi.log", log_data)

        parser.ParseFileObject(parser_mediator, file_object)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )
        first_event = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(first_event.requested_uri_stem, "/\u00fcber-uns.aspx")
        second_event = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(second_event.requested_uri_stem, "/\u00e4pfel.aspx")

    def testProcessMalformedLinesDoNotAbortAndCorruptedFieldsPreserved(self):
        """Tests >20 bad lines do not abort and corrupted records are kept."""
        plugin = iis.WinIISTextPlugin()
        bad_lines = b"malformed line\n" * 25
        log_data = (
            b"#Software: Microsoft Internet Information Services 10.0\n"
            b"#Version: 1.0\n"
            b"#Fields: time c-ip cs-method cs-uri-stem sc-status\n"
            b"09:10:01 198.51.100.23 GET /no-date.aspx 200\n"
            b"#Date: 2026-03-04 00:00:00\n"
            b"#Fields: date time c-ip cs-method cs-uri-stem sc-status\n"
            + bad_lines
            + b"2026-03-04 24:00:00 198.51.100.23 GET /bad-hour.aspx 200\n"
            b"2026-03-04 11:00:01 198.51.100.23 GET /valid.aspx 200\n"
        )
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin.UpdateChainAndProcess(parser_mediator, file_object=io.BytesIO(log_data))

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 3)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 27
        )

        # Time without date or #Date produces corrupted event with None time.
        no_date_event = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertIsNone(no_date_event.last_written_time)
        self.assertEqual(no_date_event.requested_uri_stem, "/no-date.aspx")
        self.assertTrue(getattr(no_date_event, "_corrupted"))

        # Invalid hour (24:00:00) produces corrupted event with None time.
        bad_hour_event = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertIsNone(bad_hour_event.last_written_time)
        self.assertEqual(bad_hour_event.requested_uri_stem, "/bad-hour.aspx")
        self.assertTrue(getattr(bad_hour_event, "_corrupted"))

        # Valid line after 25 consecutive malformed lines is still parsed.
        valid_event = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.assertEqual(valid_event.requested_uri_stem, "/valid.aspx")
        self.assertFalse(getattr(valid_event, "_corrupted"))

    def testProcessSkipsOversizedLine(self):
        """Tests Process warns and continues past lines exceeding max size."""
        plugin = iis.WinIISTextPlugin()
        # pylint: disable=protected-access
        oversized_line = b"A" * (plugin._MAXIMUM_LINE_SIZE + 128) + b"\n"
        log_data = (
            b"#Software: Microsoft Internet Information Services 10.0\n"
            b"#Version: 1.0\n"
            b"#Date: 2026-03-04 00:00:00\n"
            b"#Fields: date time c-ip cs-method cs-uri-stem sc-status\n"
            + oversized_line
            + b"2026-03-04 11:00:01 198.51.100.23 GET /after-oversized.aspx 200\n"
        )
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin.UpdateChainAndProcess(parser_mediator, file_object=io.BytesIO(log_data))

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.requested_uri_stem, "/after-oversized.aspx")

    def testProcessWithScannerAndNonASCIIPayloads(self):
        """Tests URI, query, User-Agent, and Referer scanner/non-ASCII edge cases."""
        plugin = iis.WinIISTextPlugin()
        log_lines = [
            "#Software: Microsoft Internet Information Services 10.0",
            "#Version: 1.0",
            "#Date: 2024-11-11 10:06:24",
            (
                "#Fields: date time s-ip cs-method cs-uri-stem cs-uri-query "
                "s-port cs-username c-ip cs(User-Agent) cs(Referer) sc-status "
                "sc-substatus sc-win32-status time-taken"
            ),
            # '*' in cs-uri-stem.
            "2024-11-11 18:59:21 10.0.2.15 GET /1UNkBV0Q.* - 80 - 10.0.2.15 "
            "Mozilla/5.0 - 404 0 2 0",
            # '~' in cs-uri-stem.
            "2024-11-11 18:59:21 10.0.2.15 GET /1UNkBV0Q.php~ - 80 - 10.0.2.15 "
            "Mozilla/5.0 - 404 0 2 0",
            # '|' in cs-uri-stem.
            "2024-11-11 18:59:21 10.0.2.15 GET /1UNkBV0Q.bat|dir - 80 - "
            "10.0.2.15 Mozilla/5.0 - 404 0 2 0",
            # Shellshock '[]<>{}$' in cs(User-Agent) and cs(Referer).
            "2024-11-11 18:59:21 10.0.2.15 GET / - 80 - 10.0.2.15 "
            "()+{+:;+};+echo+93e4r0-CVE-2014-6271:+true;echo;echo; "
            "()+{+_;+}+>_[$($())]+{+echo+93e4r0-CVE-2014-6278:+true;+"
            "echo;echo;+} 200 0 0 0",
            # Single quote in cs-uri-stem.
            "2024-11-11 18:59:21 10.0.2.15 GET "
            "/site/'+UNION+ALL+SELECT+FileToClob('/etc/passwd','server')"
            "::html,0+FROM+sysusers+WHERE+username=USER+--/.html - 80 - "
            "10.0.2.15 Mozilla/5.0 - 404 0 2 0",
            # '<', '>', '"' in cs-uri-stem.
            "2024-11-11 18:59:21 10.0.2.15 GET "
            '/<script>alert("xss")</script>/index.html - 80 - 10.0.2.15 '
            "Mozilla/5.0 - 404 0 2 0",
            # '!' in cs-uri-stem.
            "2024-11-11 18:59:21 10.0.2.15 GET /chat/!nicks.txt - 80 - "
            "10.0.2.15 Mozilla/5.0 - 404 0 2 0",
            # Backtick and '#' in cs-uri-query.
            "2024-11-11 18:59:21 10.0.2.15 GET /forum.asp "
            "n=%60/etc/passwd%60|41|80040e14|[Microsoft][ODBC_SQL_Server_Driver]"
            "[SQL_Server]Line_1:_Incorrect_syntax_near_&#039;`&#039;. 80 - "
            "10.0.2.15 Mozilla/5.0 - 404 0 2 0",
            # Non-ASCII UTF-8 characters ('À¯', 'Ã§', 'Ã¡') in cs-uri-stem.
            "2024-11-11 18:59:21 10.0.2.15 GET "
            "/certsrv/..\u00c0\u00af../winnt/system32/cmd.exe /c+dir 80 - "
            "10.0.2.15 Mozilla/5.0 - 404 0 2 0",
            "2024-11-11 18:59:21 10.0.2.15 GET "
            "/administra\u00c3\u00a7ao.php - 80 - 10.0.2.15 Mozilla/5.0 - "
            "404 0 2 0",
            "2024-11-11 18:59:21 10.0.2.15 GET "
            "/adminisztr\u00c3\u00a1tora.php - 80 - 10.0.2.15 Mozilla/5.0 - "
            "404 0 2 0",
            # '@' and '\\' in cs(User-Agent).
            "2024-11-11 18:59:21 10.0.2.15 GET / - 80 - 10.0.2.15 "
            "Mozilla/5.0;declare+@q+varchar(99);set+@q='\\\\host.example"
            "\\inx';+exec+master.dbo.xp_dirtree+@q;-- - 200 0 0 0",
            # '@' and '\\' in cs(Referer).
            "2024-11-11 18:59:21 10.0.2.15 GET / - 80 - 10.0.2.15 Mozilla/5.0 "
            "https://example.com/;declare+@q+varchar(99);set+@q='\\\\host."
            "example\\zmv';+exec+master.dbo.xp_dirtree+@q;-- 200 0 0 0",
            # OPTIONS * (URI stem without leading '/').
            "2024-11-11 18:59:21 10.0.2.15 OPTIONS * - 80 - 10.0.2.15 "
            "Mozilla/5.0 - 200 0 0 0",
            # Lowercase method and leading '-' query value (not empty '-').
            "2024-11-11 18:59:21 10.0.2.15 get / -dump 80 - 10.0.2.15 "
            "Mozilla/5.0 - 405 0 1 0",
            # Non-standard method, '#' in cs-uri-stem and cs(Referer).
            "2024-11-11 18:59:21 10.0.2.15 QVFVMKXW /#xse5ie.css - 80 - "
            "10.0.2.15 Mozilla/5.0 "
            "https://example.com/|echo+a+#'+|echo+a+#|\"+# 405 0 1 0",
            # '[', ']', '$', '?', '@', '`' in cs-uri-stem; XXE in cs(Referer).
            "2024-11-11 18:59:21 10.0.2.15 GET /[SecCheck]/$?@`test.svc - "
            "80 - 10.0.2.15 Mozilla/5.0 "
            '(select+extractvalue(xmltype(\'<?xml+version="1.0"?><!DOCTYPE+'
            "root+[<!ENTITY+%+x+SYSTEM+\"http://example.com\">]>'),'/l')) "
            "404 0 2 0",
        ]
        log_data = ("\r\n".join(log_lines) + "\r\n").encode("utf-8")

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin.UpdateChainAndProcess(parser_mediator, file_object=io.BytesIO(log_data))

        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("event_data"), 17
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )

        # Spot-check key parsed fields across the edge cases.
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.requested_uri_stem, "/1UNkBV0Q.*")

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(event_data.requested_uri_stem, "/1UNkBV0Q.php~")

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.assertEqual(event_data.requested_uri_stem, "/1UNkBV0Q.bat|dir")

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.assertEqual(
            event_data.user_agent,
            "()+{+:;+};+echo+93e4r0-CVE-2014-6271:+true;echo;echo;",
        )
        self.assertEqual(
            event_data.cs_referrer,
            "()+{+_;+}+>_[$($())]+{+echo+93e4r0-CVE-2014-6278:+true;+echo;echo;+}",
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.assertEqual(
            event_data.requested_uri_stem,
            "/site/'+UNION+ALL+SELECT+FileToClob('/etc/passwd','server')"
            "::html,0+FROM+sysusers+WHERE+username=USER+--/.html",
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.assertEqual(
            event_data.requested_uri_stem,
            '/<script>alert("xss")</script>/index.html',
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 6)
        self.assertEqual(event_data.requested_uri_stem, "/chat/!nicks.txt")

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 7)
        self.assertIn("&#039;`&#039;", event_data.cs_uri_query)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 8)
        self.assertEqual(
            event_data.requested_uri_stem,
            "/certsrv/..\u00c0\u00af../winnt/system32/cmd.exe",
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 9)
        self.assertEqual(event_data.requested_uri_stem, "/administra\u00c3\u00a7ao.php")

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 10)
        self.assertEqual(
            event_data.requested_uri_stem, "/adminisztr\u00c3\u00a1tora.php"
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 11)
        self.assertIn("\\\\host.example\\inx", event_data.user_agent)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 12)
        self.assertIn("\\\\host.example\\zmv", event_data.cs_referrer)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 13)
        self.assertEqual(event_data.http_method, "OPTIONS")
        self.assertEqual(event_data.requested_uri_stem, "*")
        self.assertIsNone(event_data.cs_uri_query)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 14)
        self.assertEqual(event_data.http_method, "get")
        self.assertEqual(event_data.cs_uri_query, "-dump")

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 15)
        self.assertEqual(event_data.http_method, "QVFVMKXW")
        self.assertEqual(event_data.requested_uri_stem, "/#xse5ie.css")
        self.assertEqual(
            event_data.cs_referrer,
            "https://example.com/|echo+a+#'+|echo+a+#|\"+#",
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 16)
        self.assertEqual(event_data.requested_uri_stem, "/[SecCheck]/$?@`test.svc")
        self.assertIn("<!DOCTYPE+root+", event_data.cs_referrer)

    def testProcessLSEPInUri(self):
        """Tests URI with LSEP characters."""
        plugin = iis.WinIISTextPlugin()

        storage_writer = self._ParseTextFileWithPlugin(["iis", "iis_lsep.log"], plugin)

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
            "destination_ip_address": "10.10.245.254",
            "destination_port": 443,
            "http_method": "GET",
            "http_status_code": 404,
            "last_written_time": "2026-12-09T23:59:38+00:00",
            "requested_uri_stem": r"/:”,1) #If+P=0 End+Sub Shared"
            r"+Sub+New Dim+r=HttpContext.Current.Response r.Write"
            r"(“NEMESIIS-R”) r.Write(“CE:”) r.Write(System.Environment."
            r"MachineName) r.Flush r.End End+Sub Sub+R(__ctrl) #Const+P=1 "
            r"#EndIf 'ab138392/.../.../.../.../.../.../.../.../Windows/WinSxS/x86"
            r"_netfx4-aspnet_webadmin_b03f5f7f11d50a3a_4.0.15806.0_none_"
            r"ef6ed2fb18694515/default.aspx"
            r"/?\..\..\..\..\..\..\..\..\..\..\..\..\..\..",
            "source_ip_address": "10.10.1.28",
            "user_agent": "nemesiis-cve-2026-142748-poc",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
