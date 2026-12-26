#!/usr/bin/env python3
"""Tests for the Microsoft Internet Explorer (MSIE) Cache Files (CF) parser."""

import unittest

import pymsiecf

from plaso.parsers import msiecf

from tests.parsers import test_lib


class TestMSIECFLeak:
    """MSIECF leak item for testing.

    Attributes:
      cache_directory_index (int): cache directory index.
      cached_file_size (int): cached file size.
      filename (str): cached filename.
      offset (int): item offset.
    """

    def __init__(self, filename, cached_file_size, cache_directory_index, offset):
        """Initializes an MSIECF leak item for testing.

        Args:
          filename (str): cached filename.
          cached_file_size (int): cached file size.
          cache_directory_index (int): cache directory index.
          offset (int): item offset.
        """
        super().__init__()
        self.cache_directory_index = cache_directory_index
        self.cached_file_size = cached_file_size
        self.filename = filename
        self.offset = offset


class TestMSIECFRedirected:
    """MSIECF redirected item for testing.

    Attributes:
      location (str): location URL.
      offset (int): item offset.
    """

    def __init__(self, location, offset):
        """Initializes an MSIECF redirected item for testing.

        Args:
          location (str): location URL.
          offset (int): item offset.
        """
        super().__init__()
        self.location = location
        self.offset = offset


class TestMSIECFFile:
    """MSIECF file for testing.

    Attributes:
      cache_directories (list[bytes]): cache directory names.
      format_version (str): format version.
      number_of_items (int): number of items.
      number_of_recovered_items (int): number of recovered items.
    """

    # pylint: disable=invalid-name

    def __init__(self, format_version, cache_directories, items, recovered_items):
        """Initializes an MSIECF file for testing.

        Args:
          format_version (str): format version.
          cache_directories (list[bytes]): cache directory names.
          items (list[object]): regular items or exceptions to raise.
          recovered_items (list[object]): recovered items or exceptions to raise.
        """
        super().__init__()
        self._items = items
        self._recovered_items = recovered_items
        self.cache_directories = cache_directories
        self.format_version = format_version
        self.number_of_items = len(items)
        self.number_of_recovered_items = len(recovered_items)

    def get_item(self, item_index):
        """Retrieves a specific item.

        Args:
          item_index (int): index of the item.

        Returns:
          object: MSIECF item.

        Raises:
          Exception: if the configured item is an exception.
        """
        item = self._items[item_index]
        if isinstance(item, Exception):
            raise item
        return item

    def get_recovered_item(self, item_index):
        """Retrieves a specific recovered item.

        Args:
          item_index (int): index of the recovered item.

        Returns:
          object: MSIECF item.

        Raises:
          Exception: if the configured item is an exception.
        """
        item = self._recovered_items[item_index]
        if isinstance(item, Exception):
            raise item
        return item


class TestMSIECFURL:
    """MSIECF URL item for testing.

    Attributes:
      cache_directory_index (int): cache directory index.
      cached_file_size (int): cached file size.
      data (bytes): item data.
      filename (str): cached filename.
      location (str): location URL.
      number_of_hits (int): number of hits.
      offset (int): item offset.
      type (str): item type.
    """

    # pylint: disable=invalid-name

    def __init__(
        self,
        item_type,
        location,
        offset,
        primary_time=130000000000000000,
        secondary_time=130000000000000000,
        expiration_time=0,
        last_checked_time=0,
    ):
        """Initializes an MSIECF URL item for testing.

        Args:
          item_type (str): item type.
          location (str): location URL.
          offset (int): item offset.
          primary_time (Optional[int]): primary FILETIME value.
          secondary_time (Optional[int]): secondary FILETIME value.
          expiration_time (Optional[int]): expiration timestamp value.
          last_checked_time (Optional[int]): last checked timestamp value.
        """
        super().__init__()
        self._expiration_time = expiration_time
        self._last_checked_time = last_checked_time
        self._primary_time = primary_time
        self._secondary_time = secondary_time
        self.cache_directory_index = -1
        self.cached_file_size = 0
        self.data = None
        self.filename = ""
        self.location = location
        self.number_of_hits = 0
        self.offset = offset
        self.type = item_type

    def get_expiration_time_as_integer(self):
        """Retrieves the expiration time as an integer.

        Returns:
          int: expiration timestamp value.
        """
        return self._expiration_time

    def get_last_checked_time_as_integer(self):
        """Retrieves the last checked time as an integer.

        Returns:
          int: last checked timestamp value.
        """
        return self._last_checked_time

    def get_primary_time_as_integer(self):
        """Retrieves the primary time as an integer.

        Returns:
          int: primary timestamp value.
        """
        return self._primary_time

    def get_secondary_time_as_integer(self):
        """Retrieves the secondary time as an integer.

        Returns:
          int: secondary timestamp value.
        """
        return self._secondary_time


class MSIECFParserTest(test_lib.ParserTestCase):
    """Tests for the MSIE Cache Files (MSIECF) parser."""

    # pylint: disable=protected-access

    def testGetUsernameFromLocation(self):
        """Tests the _GetUsernameFromLocation function."""
        parser = msiecf.MSIECFParser()

        username = parser._GetUsernameFromLocation(
            "history", "Visited: user1@http://example.com/"
        )
        self.assertEqual(username, "user1")

        username = parser._GetUsernameFromLocation(
            "history", "Visited: Mr. Evil@http://www.yahoo.com"
        )
        self.assertEqual(username, "Mr. Evil")

        # Test with location strings that should not match.
        username = parser._GetUsernameFromLocation(
            "cache", "Visited: user1@http://example.com/"
        )
        self.assertIsNone(username)

        username = parser._GetUsernameFromLocation(
            "history", "http://user1@example.com/"
        )
        self.assertIsNone(username)

        username = parser._GetUsernameFromLocation(
            "history", "Visited: http://user1@example.com/"
        )
        self.assertIsNone(username)

        username = parser._GetUsernameFromLocation(
            "history", "Visited: http://example.com/"
        )
        self.assertIsNone(username)

        username = parser._GetUsernameFromLocation(
            "history", "Visited:user1@http://example.com/"
        )
        self.assertIsNone(username)

        username = parser._GetUsernameFromLocation(
            "history", "Visited: @http://example.com/"
        )
        self.assertIsNone(username)

        username = parser._GetUsernameFromLocation("history", None)
        self.assertIsNone(username)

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
            "username": None,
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
            "username": "gold_administrator",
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
        fake_leak = TestMSIECFLeak("leak.txt", 10, 0, 100)
        fake_redirected = TestMSIECFRedirected("http://redirect.example.com", 200)

        fake_file = TestMSIECFFile(
            "5.2",
            [b"DIR\xff"],
            [OSError("bad item")],
            [fake_leak, fake_redirected, OSError("bad recovered item")],
        )

        # pylint: disable=protected-access
        original_leak = pymsiecf.leak
        original_redirected = pymsiecf.redirected
        pymsiecf.leak = TestMSIECFLeak
        pymsiecf.redirected = TestMSIECFRedirected
        try:
            parser._ParseItems(parser_mediator, fake_file)
        finally:
            pymsiecf.leak = original_leak
            pymsiecf.redirected = original_redirected

        # _ParseUrl with cache + non-ASCII HTTP headers, version 4.7 never-expiring.
        url_cache = TestMSIECFURL(
            "cache",
            "http://example.com",
            300,
            expiration_time=0x7FFFFFFFFFFFFFFF,
        )
        url_cache.data = b"HTTP/1.1 200 OK\xff\x00"
        url_cache.filename = "a.htm"
        url_cache.cached_file_size = 5
        url_cache.cache_directory_index = 0
        url_cache.number_of_hits = 1

        parser._ParseUrl(parser_mediator, "4.7", ["DIR"], url_cache)

        # _ParseUrl with history-weekly + version 4.7 finite FILETIME expiration.
        url_weekly = TestMSIECFURL(
            "history-weekly",
            "http://weekly.example.com",
            400,
            expiration_time=130000000000000000,
        )
        url_weekly.number_of_hits = 1

        parser._ParseUrl(parser_mediator, "4.7", [], url_weekly)

        # _ParseUrl with unknown type (else branch).
        url_unknown = TestMSIECFURL("other", "http://other.example.com", 500)

        parser._ParseUrl(parser_mediator, "5.2", [], url_unknown)

        # _ParseUrl with invalid FAT expiration and last_checked timestamps.
        url_bad_fat = TestMSIECFURL(
            "cache",
            "http://badfat.example.com",
            600,
            expiration_time=0x00000001,
            last_checked_time=0x000001E0,
        )
        parser._ParseUrl(parser_mediator, "5.2", [], url_bad_fat)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 6)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 6)

        number_of_recovery_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_recovery_warnings, 1)


if __name__ == "__main__":
    unittest.main()
