#!/usr/bin/env python3
"""Tests for the Chrome Cache files parser."""

import struct
import unittest
from unittest import mock

from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.lib import errors
from plaso.parsers import chrome_cache

from tests.parsers import test_lib


class ChromeCacheParserTest(test_lib.ParserTestCase):
    """Tests for the Chrome Cache files parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = chrome_cache.ChromeCacheParser()
        storage_writer = self._ParseFile(["chrome_cache", "index"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 217)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "creation_time": "2014-04-30T16:44:36.226091+00:00",
            "data_type": "chrome:cache:entry",
            "original_url": (
                "https://s.ytimg.com/yts/imgbin/player-common-vfliLfqPT.webp"
            ),
            "payloads": ["data_3 (offset: 0x0005c000)"],
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseWithVersion3(self):
        """Tests the Parse function with version 3 Chrome Cache."""
        parser = chrome_cache.ChromeCacheParser()
        storage_writer = self._ParseFile(["chrome_cache_v3", "index"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 862)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "creation_time": "2023-06-20T22:38:46.862881+00:00",
            "data_type": "chrome:cache:entry",
            "original_url": (
                "https://m.media-amazon.com/images/"
                "G/01/gno/sprites/nav-sprite-global-1x-reorg-privacy"
                "._CB587940754_.png"
            ),
            "payloads": ["data_3 (offset: 0x00330000)", "data_3 (offset: 0x00332000)"],
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testIndexAndDataBlockParserErrors(self):
        """Tests error handling in index and data block parsers."""
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        index_parser = chrome_cache.ChromeCacheIndexFileParser()

        # Truncated index header.
        with self.assertRaises(errors.ParseError):
            index_parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("index", b"bad")
            )

        # Unsupported index format version.
        bad_index_version = struct.pack("<IHH", 0xC103CAC3, 0, 9) + (b"\x00" * 248)
        with self.assertRaises(errors.ParseError):
            index_parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("index", bad_index_version)
            )

        # Error while mapping cache address in _ParseIndexTable.
        with mock.patch.object(
            index_parser,
            "_ReadStructureFromByteStream",
            side_effect=errors.ParseError("bad address"),
        ):
            with self.assertRaises(errors.ParseError):
                # pylint: disable=protected-access
                index_parser._ParseIndexTable(
                    self._CreateFileObject("index", b"\x01\x00\x00\x00")
                )

        data_parser = chrome_cache.ChromeCacheDataBlockFileParser()

        # Truncated data block header.
        with self.assertRaises(errors.ParseError):
            data_parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("data_1", b"bad")
            )

        # Unsupported data block format version.
        bad_data_version = struct.pack("<IHHHHI", 0xC104CAC3, 0, 9, 1, 0, 256) + (
            b"\x00" * 8176
        )
        with self.assertRaises(errors.ParseError):
            data_parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("data_1", bad_data_version)
            )

        # Unsupported data block size.
        bad_block_size = struct.pack("<IHHHHI", 0xC104CAC3, 0, 2, 1, 0, 128) + (
            b"\x00" * 8176
        )
        with self.assertRaises(errors.ParseError):
            data_parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("data_1", bad_block_size)
            )

        # Truncated cache entry.
        with self.assertRaises(errors.ParseError):
            data_parser.ParseCacheEntry(self._CreateFileObject("data_1", b"bad"), 0)

        # Cache entry with non-ASCII key and separate-file payload address.
        entry_prefix = bytearray(96)
        # data_stream_addresses[0] at offset 56 -> separate file f_000001.
        struct.pack_into("<I", entry_prefix, 56, 0x80000001)
        bad_key_entry = bytes(entry_prefix) + b"\xff\xfe\x00" + (b"\x00" * 157)
        with self.assertRaises(errors.ParseError):
            data_parser.ParseCacheEntry(
                self._CreateFileObject("data_1", bad_key_entry), 0
            )

    def testParseCacheEntriesAndIndexTableErrors(self):
        """Tests _ParseCacheEntries, _ParseIndexTable, and ParseFileEntry errors."""
        parser = chrome_cache.ChromeCacheParser()
        storage_writer = self._CreateStorageWriter()
        fake_mediator_entry = mock.MagicMock(path_spec=None)
        fake_mediator_entry.name = "index"
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=fake_mediator_entry
        )

        # Missing data file, parse error on entry, and chain length >= 64.
        addr_missing = chrome_cache.CacheAddress(0xA0010000)
        addr_parse_err = chrome_cache.CacheAddress(0xA0020000)
        addr_cycle = chrome_cache.CacheAddress(0xA0030000)

        cycle_entry = chrome_cache.CacheEntry()
        cycle_entry.creation_time = 130000000000000000
        cycle_entry.original_url = "https://example.com"
        cycle_entry.payloads = []
        cycle_entry.next = addr_cycle

        def _FakeParseCacheEntry(file_object, _block_offset):
            if file_object == "err_file":
                raise errors.ParseError("corrupt entry")
            return cycle_entry

        # pylint: disable=protected-access
        with mock.patch.object(
            parser._data_block_file_parser,
            "ParseCacheEntry",
            side_effect=_FakeParseCacheEntry,
        ):
            parser._ParseCacheEntries(
                parser_mediator,
                [addr_missing, addr_parse_err, addr_cycle],
                {"data_2": "err_file", "data_3": "cycle_file"},
            )

        # 3 warnings: missing data file, corrupt entry, max chain length.
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 3)

        # Test _ParseIndexTable with parent path_spec, RuntimeError, None entry,
        # and invalid data block file header.
        file_system = mock.MagicMock()
        file_system.SplitPath.return_value = ["cache", "index"]
        file_system.JoinPath.side_effect = lambda parts: "/" + "/".join(parts)

        file_entry = mock.MagicMock()
        file_entry.path_spec.location = "/cache/index"
        file_entry.path_spec.parent = mock.MagicMock()
        file_entry.path_spec.TYPE_INDICATOR = "OS"

        bad_data_entry = mock.MagicMock()
        bad_data_entry.GetFileObject.return_value = self._CreateFileObject(
            "data_3", b"bad"
        )

        with (
            mock.patch.object(
                path_spec_factory.Factory,
                "NewPathSpec",
                return_value=mock.MagicMock(),
            ),
            mock.patch.object(
                path_spec_resolver.Resolver,
                "OpenFileEntry",
                side_effect=[RuntimeError("open error"), None, bad_data_entry],
            ),
        ):
            parser._ParseIndexTable(
                parser_mediator,
                file_system,
                file_entry,
                [addr_missing, addr_parse_err, addr_cycle],
            )

        # ParseFileEntry with None file object -> WrongParser.
        empty_entry = mock.MagicMock()
        empty_entry.GetFileObject.return_value = None
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileEntry(parser_mediator, empty_entry)

        # ParseFileEntry with invalid index file -> WrongParser.
        invalid_entry = mock.MagicMock()
        invalid_entry.GetFileObject.return_value = self._CreateFileObject(
            "index", b"bad"
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileEntry(parser_mediator, invalid_entry)


if __name__ == "__main__":
    unittest.main()
