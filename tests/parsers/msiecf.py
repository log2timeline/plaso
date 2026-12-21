#!/usr/bin/env python3
"""Tests for the Microsoft Internet Explorer (MSIE) Cache Files (CF) parser."""

import unittest
from unittest import mock

import pymsiecf

from plaso.parsers import msiecf

from tests.parsers import test_lib


class MSIECFParserTest(test_lib.ParserTestCase):
    """Tests for the MSIE Cache Files (MSIECF) parser."""

    def testParseWithContentIE5(self):
        """Tests the Parse function on a Content.IE5 index.dat file."""
        parser = msiecf.MSIECFParser()
        storage_writer = self._ParseFile(["msiecf", "Content.IE5", "index.dat"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 35)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "access_time": "2015-08-25T11:05:37.1370000+00:00",
            "cache_directory_index": 2,
            "cached_file_size": 1150,
            "creation_time": None,
            "data_type": "msiecf:url",
            "expiration_time": "2016-02-21T11:05:36+00:00",
            "last_visited_time": None,
            "modification_time": "2013-10-19T01:08:06.0000000+00:00",
            "number_of_hits": 3,
            "offset": 25472,
            "primary_time": None,
            "secondary_time": None,
            "synchronization_time": "2015-08-25T11:05:36+00:00",
            "url": "http://www.bing.com/favicon.ico",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "msiecf:redirected",
            "offset": 27392,
            "url": "http://go.microsoft.com/fwlink/?LinkId=299196",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 7)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithHistoryIE5(self):
        """Tests the Parse function on a History.IE5 index.dat file."""
        parser = msiecf.MSIECFParser()
        storage_writer = self._ParseFile(["msiecf", "History.IE5", "index.dat"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 17)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "access_time": None,
            "cache_directory_index": -2,
            "cached_file_size": 0,
            "creation_time": None,
            "data_type": "msiecf:url",
            "expiration_time": "2015-09-20T10:58:10+00:00",
            "last_visited_time": "2015-08-25T11:05:18.5120000+00:00",
            "modification_time": None,
            "number_of_hits": 1,
            "offset": 20480,
            "primary_time": None,
            "secondary_time": "2015-08-25T11:05:18.5120000+00:00",
            "synchronization_time": "2015-08-25T11:05:20+00:00",
            "url": "Visited: gold_administrator@http://www.msn.com/?ocid=iehp",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithLeak(self):
        """Tests the Parse function with leak records."""
        parser = msiecf.MSIECFParser()
        storage_writer = self._ParseFile(["msiecf", "nfury_index.dat"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1035)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "cache_directory_index": 1,
            "cache_directory_name": "VUQHQA73",
            "cached_file_size": 1966,
            "cached_filename": "ADSAdClient31[1].htm",
            "data_type": "msiecf:leak",
            "offset": 26368,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

    def testParseItemsAndUrlEdgeCases(self):
        """Tests _ParseItems, _ParseUrl, and ParseFileObject edge cases."""
        parser = msiecf.MSIECFParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # ParseFileObject with invalid file produces warning.
        parser.ParseFileObject(
            parser_mediator, self._CreateFileObject("index.dat", b"not msiecf")
        )

        # Fake recovered leak and redirected items.
        fake_leak = mock.MagicMock(spec=pymsiecf.leak)
        fake_leak.filename = "leak.txt"
        fake_leak.cached_file_size = 10
        fake_leak.cache_directory_index = 0
        fake_leak.offset = 100

        fake_redirected = mock.MagicMock(spec=pymsiecf.redirected)
        fake_redirected.offset = 200
        fake_redirected.location = "http://redirect.example.com"

        fake_file = mock.MagicMock()
        fake_file.format_version = "5.2"
        fake_file.cache_directories = [b"DIR\xff"]
        fake_file.number_of_items = 1
        fake_file.get_item.side_effect = OSError("bad item")
        fake_file.number_of_recovered_items = 3
        fake_file.get_recovered_item.side_effect = [
            fake_leak,
            fake_redirected,
            OSError("bad recovered item"),
        ]

        # pylint: disable=protected-access
        parser._ParseItems(parser_mediator, fake_file)

        # _ParseUrl with cache + non-ASCII HTTP headers, version 4.7 never-expiring.
        url_cache = mock.MagicMock()
        url_cache.type = "cache"
        url_cache.data = b"HTTP/1.1 200 OK\xff\x00"
        url_cache.filename = "a.htm"
        url_cache.cached_file_size = 5
        url_cache.cache_directory_index = 0
        url_cache.number_of_hits = 1
        url_cache.offset = 300
        url_cache.location = "http://example.com"
        url_cache.get_primary_time_as_integer.return_value = 130000000000000000
        url_cache.get_secondary_time_as_integer.return_value = 130000000000000000
        url_cache.get_expiration_time_as_integer.return_value = 0x7FFFFFFFFFFFFFFF
        url_cache.get_last_checked_time_as_integer.return_value = 0

        parser._ParseUrl(parser_mediator, "4.7", ["DIR"], url_cache)

        # _ParseUrl with history-weekly + version 4.7 finite FILETIME expiration.
        url_weekly = mock.MagicMock()
        url_weekly.type = "history-weekly"
        url_weekly.data = None
        url_weekly.filename = ""
        url_weekly.cached_file_size = 0
        url_weekly.cache_directory_index = -1
        url_weekly.number_of_hits = 1
        url_weekly.offset = 400
        url_weekly.location = "http://weekly.example.com"
        url_weekly.get_primary_time_as_integer.return_value = 130000000000000000
        url_weekly.get_secondary_time_as_integer.return_value = 130000000000000000
        url_weekly.get_expiration_time_as_integer.return_value = 130000000000000000
        url_weekly.get_last_checked_time_as_integer.return_value = 0

        parser._ParseUrl(parser_mediator, "4.7", [], url_weekly)

        # _ParseUrl with unknown type (else branch).
        url_unknown = mock.MagicMock()
        url_unknown.type = "other"
        url_unknown.data = None
        url_unknown.filename = ""
        url_unknown.cached_file_size = 0
        url_unknown.cache_directory_index = -1
        url_unknown.number_of_hits = 0
        url_unknown.offset = 500
        url_unknown.location = "http://other.example.com"
        url_unknown.get_primary_time_as_integer.return_value = 130000000000000000
        url_unknown.get_secondary_time_as_integer.return_value = 130000000000000000
        url_unknown.get_expiration_time_as_integer.return_value = 0
        url_unknown.get_last_checked_time_as_integer.return_value = 0

        parser._ParseUrl(parser_mediator, "5.2", [], url_unknown)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 4)

        number_of_recovery_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_recovery_warnings, 1)


if __name__ == "__main__":
    unittest.main()
