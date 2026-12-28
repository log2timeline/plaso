#!/usr/bin/env python3
"""Tests for Firefox cache files parser."""

import struct
import unittest

from dfvfs.helpers import fake_file_system_builder

from plaso.lib import errors
from plaso.parsers import firefox_cache

from tests.parsers import test_lib


class _FailingBodyFirefoxCacheParser(firefox_cache.FirefoxCacheParser):
    """Firefox cache v1 parser that raises ParseError on byte stream reads."""

    # pylint: disable=unused-argument
    def _ReadStructureFromByteStream(
        self, byte_stream, file_offset, data_type_map, context=None
    ):
        """Raises ParseError to simulate a corrupted cache entry body."""
        raise errors.ParseError("bad body")


class _FailingOffsetFirefoxCache2Parser(firefox_cache.FirefoxCache2Parser):
    """Firefox cache v2 parser that raises ParseError on file object reads."""

    # pylint: disable=unused-argument
    def _ReadStructureFromFileObject(self, file_object, file_offset, data_type_map):
        """Raises ParseError to simulate a corrupted metadata header offset."""
        raise errors.ParseError("bad offset")


class FirefoxCacheParserTest(test_lib.ParserTestCase):
    """Tests for the Firefox cache version 1 file parser."""

    def testParseCache_InvalidFile(self):
        """Verify that parser do not accept small, invalid files."""
        parser = firefox_cache.FirefoxCacheParser()
        path_segments = ["firefox_cache", "invalid_file"]

        with self.assertRaises(errors.WrongParser):
            self._ParseFile(path_segments, parser)

    def testParseCache_001(self):
        """Test Firefox 28 cache file _CACHE_001_ parsing."""
        parser = firefox_cache.FirefoxCacheParser()
        storage_writer = self._ParseFile(
            ["firefox_cache", "firefox28", "_CACHE_001_"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 575)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "expiration_time": "2014-07-03T02:24:30+00:00",
            "fetch_count": 2,
            "last_fetched_time": "2014-04-21T14:13:35+00:00",
            "last_modified_time": "2014-04-21T14:10:53+00:00",
            "request_method": "GET",
            "response_code": "HTTP/1.0 200 OK",
            "url": "HTTP:http://start.ubuntu.com/12.04/sprite.png",
            "version": "1.19",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testParseCache_002(self):
        """Test Firefox 28 cache file _CACHE_002_ parsing."""
        parser = firefox_cache.FirefoxCacheParser()
        storage_writer = self._ParseFile(
            ["firefox_cache", "firefox28", "_CACHE_002_"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 58)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "expiration_time": None,
            "fetch_count": 1,
            "last_fetched_time": "2014-04-21T14:10:58+00:00",
            "last_modified_time": "2014-04-21T14:10:59+00:00",
            "request_method": "GET",
            "response_code": "HTTP/1.1 200 OK",
            "url": (
                "HTTP:http://www.google-analytics.com/__utm.gif?utmwv=5.5.0&utms="
                "1&utmn=1106893631&utmhn=www.dagbladet.no&utmcs=windows-1252&ut"
                "msr=1920x1080&utmvp=1430x669&utmsc=24-bit&utmul=en-us&utmje=0&"
                "utmfl=-&utmdt=Dagbladet.no%20-%20forsiden&utmhid=460894302&utm"
                "r=-&utmp=%2F&utmht=1398089458997&utmac=UA-3072159-1&utmcc=__ut"
                "ma%3D68537988.718312608.1398089459.1398089459.1398089459.1%3B%"
                "2B__utmz%3D68537988.1398089459.1.1.utmcsr%3D(direct)%7Cutmccn"
                "%3D(direct)%7Cutmcmd%3D(none)%3B&aip=1&utmu=qBQ~"
            ),
            "version": "1.19",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testParseCache_003(self):
        """Test Firefox 28 cache file _CACHE_003_ parsing."""
        parser = firefox_cache.FirefoxCacheParser()
        storage_writer = self._ParseFile(
            ["firefox_cache", "firefox28", "_CACHE_003_"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "expiration_time": "2015-04-15T01:02:45+00:00",
            "fetch_count": 3,
            "last_fetched_time": "2014-04-21T14:11:07+00:00",
            "last_modified_time": "2014-04-21T14:11:07+00:00",
            "request_method": "GET",
            "response_code": "HTTP/1.1 200 OK",
            "url": (
                "HTTP:https://ajax.googleapis.com/ajax/libs/jquery/1.8.2/"
                "jquery.min.js"
            ),
            "version": "1.19",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

    def testParseAlternativeFilename(self):
        """Test Firefox 28 cache 003 file with alternative filename."""
        parser = firefox_cache.FirefoxCacheParser()
        storage_writer = self._ParseFile(
            ["firefox_cache", "firefox28", "E8D65m01"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "expiration_time": None,
            "fetch_count": 1,
            "last_fetched_time": "2014-04-21T14:10:55+00:00",
            "last_modified_time": "2014-04-21T14:10:56+00:00",
            "request_method": "GET",
            "response_code": "HTTP/1.1 200 OK",
            "url": (
                "HTTP~4294967294~0:https://sb-ssl.google.com/safebrowsing/"
                "newkey?client=Firefox&appver=28.0&pver=2.2"
            ),
            "version": "1.19",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseLegacyCache_001(self):
        """Test Firefox 3 cache file _CACHE_001_ parsing."""
        parser = firefox_cache.FirefoxCacheParser()
        storage_writer = self._ParseFile(
            ["firefox_cache", "firefox3", "_CACHE_001_"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 25)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "expiration_time": "2014-05-03T14:15:02+00:00",
            "fetch_count": 1,
            "last_fetched_time": "2014-05-02T14:15:03+00:00",
            "last_modified_time": "2014-05-02T14:15:03+00:00",
            "request_method": "GET",
            "response_code": "HTTP/1.1 200 OK",
            "url": "HTTP:http://start.mozilla.org/en-US/",
            "version": "1.11",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseLegacyCache_002(self):
        """Test Firefox 3 cache file _CACHE_002_ parsing."""
        parser = firefox_cache.FirefoxCacheParser()
        storage_writer = self._ParseFile(
            ["firefox_cache", "firefox3", "_CACHE_002_"], parser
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

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "expiration_time": None,
            "fetch_count": 1,
            "last_fetched_time": "2014-05-02T14:25:55+00:00",
            "last_modified_time": "2014-05-02T14:25:56+00:00",
            "request_method": "GET",
            "response_code": "HTTP/1.1 200 OK",
            "url": (
                "HTTP:http://pubads.g.doubleclick.net/gampad/ads?gdfp_req=1&correla"
                "tor=4077823583010238&output=json_html&callback=window.parent.googl"
                "etag.impl.pubads.setAdContentsBySlotForAsync&impl=fifs&json_a=1&sf"
                "v=1-0-0&iu_parts=8578%2Cdagbladet.no%2Cforside&enc_prev_ius=%2F0%2"
                "F1%2F2%2C%2F0%2F1%2F2%2C%2F0%2F1%2F2%2C%2F0%2F1%2F2%2C%2F0%2F1%2F2"
                "%2C%2F0%2F1%2F2%2C%2F0%2F1%2F2%2C%2F0%2F1%2F2%2C%2F0%2F1%2F2%2C%2F"
                "0%2F1%2F2&prev_iu_szs=980x150%7C980x300%7C988x150%7C988x300%7C996x"
                "150%7C980x90%7C980x420%7C980x120%7C970x250%2C1920x1200%2C458x1000%"
                "7C268x1000%7C180x500%7C1x1%7C160x600%7C300x600%2C620x530%7C468x400"
                "%7C580x500%7C580x400%2C980x600%7C980x400%2C458x1000%7C268x1000%7C1"
                "80x500%7C1x1%7C160x600%7C300x600%2C268x1001%2C230x400%2C980x225%7C"
                "980x120%2C300x250&prev_scp=seqNo%3D1%7CseqNo%3D1%7CseqNo%3D1%7Cseq"
                "No%3D1%7CseqNo%3D1%7CseqNo%3D2%7CseqNo%3D2%7CseqNo%3D1%7CseqNo%3D1"
                "%7CseqNo%3D1&cust_params=inURL%3D%252F%26URLIs%3D%252F%26Query%3D%"
                "26Domain%3Dwww.dagbladet.no&cookie=ID%3D49f2358866de8ec4%3AT%3D139"
                "9040755%3AS%3DALNI_MbZadiDZK7K41FUWDO-8oTOKEM_qA&lmt=1399040752&dt"
                "=1399040755893&cc=100&biw=981&bih=524&oid=3&gut=v2&ifi=1&u_tz=-420"
                "&u_his=3&u_h=711&u_w=1137&u_ah=711&u_aw=1137&u_cd=24&u_nplug=1&u_n"
                "mime=1&flash=0&url=http%3A%2F%2Fwww.dagbladet.no%2F&adks=102621492"
                "7%2C1984650426%2C453428387%2C394044041%2C3551794028%2C453428390%2C"
                "119054132%2C1101158140%2C2808405456%2C2815534088&vrg=38&vrp=38&ga_"
                "vid=530740800.1399040756&ga_sid=1399040756&ga_hid=1397472294&ga_fc"
                "=true"
            ),
            "version": "1.11",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testParseLegacyCache_003(self):
        """Test Firefox 3 cache file _CACHE_003_ parsing."""
        parser = firefox_cache.FirefoxCacheParser()
        storage_writer = self._ParseFile(
            ["firefox_cache", "firefox3", "_CACHE_003_"], parser
        )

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
            "data_type": "firefox:cache:record",
            "expiration_time": "2014-05-02T14:58:27+00:00",
            "fetch_count": 1,
            "last_fetched_time": "2014-05-02T14:15:07+00:00",
            "last_modified_time": "2014-05-02T14:15:08+00:00",
            "request_method": "GET",
            "response_code": "HTTP/1.1 200 OK",
            "url": (
                "HTTP:https://www.google-analytics.com/plugins/ga/inpage_linkid.js"
            ),
            "version": "1.11",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testParseCache1ErrorPaths(self):
        """Tests Firefox cache1 error paths."""
        # pylint: disable=protected-access
        parser = firefox_cache.FirefoxCacheParser()

        # File with valid filename but no valid cache records raises WrongParser.
        builder = fake_file_system_builder.FakeFileSystemBuilder()
        builder.AddFile("/_CACHE_001_", b"\x00" * 512)
        file_entry = builder.file_system.GetFileEntryByPath("/_CACHE_001_")
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_entry.GetFileObject())

        # Truncated cache entry header raises ParseError.
        short_file = self._CreateFileObject("_CACHE_001_", b"\x00" * 8)
        with self.assertRaises(errors.ParseError):
            parser._ParseCacheEntry(parser_mediator, short_file, "_CACHE_001_", 256)

        # Corrupted cache entry body raises ParseError.
        test_file_path = self._GetTestFilePath(
            ["firefox_cache", "firefox28", "_CACHE_001_"]
        )
        with open(test_file_path, "rb") as file_obj:
            valid_data = file_obj.read()
        cache_file = self._CreateFileObject("_CACHE_001_", valid_data)
        config = parser._GetFirefoxConfig(cache_file, "_CACHE_001_")
        cache_file.seek(config.first_record_offset)
        failing_parser = _FailingBodyFirefoxCacheParser()
        with self.assertRaises(errors.ParseError):
            failing_parser._ParseCacheEntry(
                parser_mediator, cache_file, "_CACHE_001_", config.block_size
            )

        # ParseError inside _GetFirefoxConfig advances past bad blocks to EOF
        # instead of infinite-looping.
        slice_end = config.first_record_offset + config.block_size * 4
        small_file = self._CreateFileObject("_CACHE_001_", valid_data[:slice_end])
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            failing_parser.ParseFileObject(parser_mediator, small_file)

        # ParseError inside ParseFileObject advances by block_size and continues.
        class _FailAfterFirstFirefoxCacheParser(firefox_cache.FirefoxCacheParser):
            """Parser that fails body parsing after _GetFirefoxConfig succeeds."""

            def _ParseCacheEntry(
                self, parser_mediator, file_object, display_name, block_size
            ):
                if parser_mediator is not None:
                    raise errors.ParseError("corrupt body")
                return super()._ParseCacheEntry(
                    parser_mediator, file_object, display_name, block_size
                )

        small_file = self._CreateFileObject("_CACHE_001_", valid_data[:slice_end])
        _FailAfterFirstFirefoxCacheParser().ParseFileObject(parser_mediator, small_file)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)


class FirefoxCache2ParserTest(test_lib.ParserTestCase):
    """Tests for the Firefox cache version 2 file parser."""

    _TEST_FILENAME = "0123456789ABCDEF0123456789ABCDEF01234567"

    def _ParseCache2Data(self, http_headers_data):
        """Parses a synthetic Firefox cache2 file with specific HTTP headers data.

        Args:
          http_headers_data (bytes): HTTP headers data.

        Returns:
          FakeStorageWriter: storage writer.
        """
        url = b":https://example.com/"

        # Cache2 file without content: hash, version 1 metadata header, key,
        # elements and metadata offset.
        file_data = b"".join(
            [
                b"\x00\x00\x00\x00",
                struct.pack(">7I", 1, 1, 1430580931, 1430580931, 0, 0, len(url)),
                url,
                http_headers_data,
                b"\x00\x00\x00\x00",
            ]
        )

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(f"/{self._TEST_FILENAME:s}", file_data)
        file_entry = file_system_builder.file_system.GetFileEntryByPath(
            f"/{self._TEST_FILENAME:s}"
        )

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        parser = firefox_cache.FirefoxCache2Parser()
        file_object = file_entry.GetFileObject()
        parser.ParseFileObject(parser_mediator, file_object)

        return storage_writer

    def testParseHTTPHeadersWithUnknownRequestMethod(self):
        """Tests parsing HTTP headers with an unknown request method."""
        storage_writer = self._ParseCache2Data(b"request-method\x00PROPFIND\x00")

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "request_method": "PROPFIND",
            "response_code": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseHTTPHeadersWithMissingRequestMethod(self):
        """Tests parsing HTTP headers without a request method value."""
        storage_writer = self._ParseCache2Data(b"request-method")

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "request_method": None,
            "response_code": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseHTTPHeadersWithMissingResponseHead(self):
        """Tests parsing HTTP headers without a response head value."""
        storage_writer = self._ParseCache2Data(
            b"request-method\x00GET\x00response-head"
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "request_method": "GET",
            "response_code": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseHTTPHeadersWithEmptyResponseHead(self):
        """Tests parsing HTTP headers with an empty response head."""
        storage_writer = self._ParseCache2Data(
            b"request-method\x00GET\x00response-head\x00\x00"
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "request_method": "GET",
            "response_code": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseHTTPHeadersWithValidResponseHead(self):
        """Tests parsing well-formed HTTP headers, a near-miss of the above."""
        storage_writer = self._ParseCache2Data(
            b"request-method\x00GET\x00response-head\x00HTTP/1.1 200 OK\r\n\x00"
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "request_method": "GET",
            "response_code": "HTTP/1.1 200 OK",
            "url": ":https://example.com/",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseCache2Entry(self):
        """Test Firefox cache2 file parsing."""
        parser = firefox_cache.FirefoxCache2Parser()
        path_segments = [
            "firefox_cache",
            "cache2",
            "1F4B3A4FC81FB19C530758231FA54313BE8F6FA2",
        ]
        storage_writer = self._ParseFile(path_segments, parser)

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
            "data_type": "firefox:cache:record",
            "expiration_time": "2016-05-01T15:35:31+00:00",
            "fetch_count": 2,
            "last_fetched_time": "2015-05-02T15:35:31+00:00",
            "last_modified_time": "2015-05-02T15:35:31+00:00",
            "request_method": "GET",
            "response_code": "HTTP/1.1 200 OK",
            "url": (
                ":https://tiles.cdn.mozilla.net/images/"
                "8acf9436e1b315f5f04b9435a518bcd1aef131f8.5663.png"
            ),
            "version": "2",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseInvalidCache2Entry(self):
        """Test file with valid filename and invalid content."""
        parser = firefox_cache.FirefoxCache2Parser()
        path_segments = [
            "firefox_cache",
            "cache2",
            "C966EB70794E44E7E3E8A260106D0C72439AF65B",
        ]

        with self.assertRaises(errors.WrongParser):
            self._ParseFile(path_segments, parser)

    def testParseVersion3Entry(self):
        """Test Firefox version 3 cache2 file parsing."""
        parser = firefox_cache.FirefoxCache2Parser()
        path_segments = [
            "firefox_cache",
            "cache2",
            "9E599395B8E39ED759C56FC9CD6BBD80FBB426DC",
        ]

        storage_writer = self._ParseFile(path_segments, parser)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "expiration_time": "2106-02-07T06:28:15+00:00",
            "fetch_count": 9,
            "last_fetched_time": "2021-07-18T02:52:12+00:00",
            "last_modified_time": "2021-07-18T02:52:12+00:00",
            "request_method": None,
            "response_code": None,
            "url": "~predictor-origin,:http://github.com/",
            "version": "2",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseVersion3Entry2(self):
        """Test Firefox version 3 cache2 file parsing."""
        parser = firefox_cache.FirefoxCache2Parser()
        path_segments = [
            "firefox_cache",
            "cache2",
            "0EDDF8C091E2FED62E44BEDDDC1723F5BF38FE4F",
        ]

        storage_writer = self._ParseFile(path_segments, parser)

        expected_event_values = {
            "data_type": "firefox:cache:record",
            "expiration_time": "2106-02-07T06:28:15+00:00",
            "fetch_count": 1,
            "last_fetched_time": "2021-08-07T22:42:42+00:00",
            "last_modified_time": "2021-08-07T22:42:44+00:00",
            "request_method": None,
            "response_code": None,
            "url": "~predictor-origin,:https://www.mozilla.org/",
            "version": "2",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseCache2EdgeCasesAndErrors(self):
        """Tests cache2 non-ASCII headers/URL, bad response code, and errors."""
        # Non-ASCII HTTP headers + non-HTTP response code.
        storage_writer = self._ParseCache2Data(
            b"request-method\x00GET\x00\xffresponse-head\x00INVALID 200\r\n\x00"
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.response_code, "INVALID 200")

        # Non-ASCII URL produces a warning and escapes unsupported bytes.
        url = b":https://example.com/\xff"
        file_data = b"".join(
            [
                b"\x00\x00\x00\x00",
                struct.pack(">7I", 1, 1, 1430580931, 1430580931, 0, 0, len(url)),
                url,
                b"request-method\x00GET\x00response-head\x00HTTP/1.1 200 OK\r\n\x00",
                b"\x00\x00\x00\x00",
            ]
        )
        builder = fake_file_system_builder.FakeFileSystemBuilder()
        builder.AddFile(f"/{self._TEST_FILENAME:s}", file_data)
        file_entry = builder.file_system.GetFileEntryByPath(f"/{self._TEST_FILENAME:s}")
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        parser = firefox_cache.FirefoxCache2Parser()
        parser.ParseFileObject(parser_mediator, file_entry.GetFileObject())
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.url, ":https://example.com/\\xff")

        # Non-SHA1 filename raises WrongParser.
        builder = fake_file_system_builder.FakeFileSystemBuilder()
        builder.AddFile("/not_a_sha1", file_data)
        file_entry = builder.file_system.GetFileEntryByPath("/not_a_sha1")
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_entry.GetFileObject())

        # Invalid cache2 metadata header fails validation -> WrongParser.
        bad_header = b"".join(
            [
                b"\x00\x00\x00\x00",
                struct.pack(">7I", 99, 1, 1430580931, 1430580931, 0, 0, len(url)),
                url,
                b"\x00\x00\x00\x00",
            ]
        )
        builder = fake_file_system_builder.FakeFileSystemBuilder()
        builder.AddFile(f"/{self._TEST_FILENAME:s}", bad_header)
        file_entry = builder.file_system.GetFileEntryByPath(f"/{self._TEST_FILENAME:s}")
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_entry.GetFileObject())

        # _GetCacheFileMetadataHeaderOffset ParseError raises WrongParser.
        # pylint: disable=protected-access
        failing_parser = _FailingOffsetFirefoxCache2Parser()
        with self.assertRaises(errors.WrongParser):
            failing_parser._GetCacheFileMetadataHeaderOffset(file_entry.GetFileObject())


if __name__ == "__main__":
    unittest.main()
