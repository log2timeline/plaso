#!/usr/bin/env python3
"""Tests for the Chrome Cache files parser."""

import contextlib
import struct
import types
import unittest

from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.lib import errors
from plaso.parsers import chrome_cache

from tests.parsers import test_lib


@contextlib.contextmanager
def _PatchAttribute(target, attribute_name, value):
    """Temporarily replaces an attribute on a target object.

    Args:
      target (object): object whose attribute should be replaced.
      attribute_name (str): name of the attribute to replace.
      value (object): replacement value.
    """
    target_dict = getattr(target, "__dict__", {})
    has_own_attribute = attribute_name in target_dict
    if has_own_attribute:
        original_value = target_dict[attribute_name]
    else:
        original_value = None
    setattr(target, attribute_name, value)
    try:
        yield
    finally:
        if has_own_attribute:
            setattr(target, attribute_name, original_value)
        else:
            delattr(target, attribute_name)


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
            "payloads": ["data_3 (offset: 0x0005c000)", "f_000010"],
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
        def _RaiseParseError(*unused_args, **unused_kwargs):
            raise errors.ParseError("bad address")

        with _PatchAttribute(
            index_parser, "_ReadStructureFromByteStream", _RaiseParseError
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
        fake_mediator_entry = types.SimpleNamespace(path_spec=None, name="index")
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=fake_mediator_entry
        )

        # Missing data file, parse error on entry, chain length >= 64, and
        # FILE_TYPE_SEPARATE (block_offset is None).
        addr_missing = chrome_cache.CacheAddress(0xA0010000)
        addr_parse_err = chrome_cache.CacheAddress(0xA0020000)
        addr_cycle = chrome_cache.CacheAddress(0xA0030000)
        addr_separate = chrome_cache.CacheAddress(0x80000001)
        self.assertIsNone(addr_separate.block_offset)

        cycle_entry = chrome_cache.CacheEntry()
        cycle_entry.creation_time = 130000000000000000
        cycle_entry.original_url = "https://example.com"
        cycle_entry.payloads = []
        cycle_entry.next = addr_cycle

        def _FakeParseCacheEntry(file_object, unused_block_offset):
            if file_object == "err_file":
                raise errors.ParseError("corrupt entry")
            return cycle_entry

        # pylint: disable=protected-access
        with _PatchAttribute(
            parser._data_block_file_parser,
            "ParseCacheEntry",
            _FakeParseCacheEntry,
        ):
            parser._ParseCacheEntries(
                parser_mediator,
                [addr_missing, addr_parse_err, addr_cycle, addr_separate],
                {"data_2": "err_file", "data_3": "cycle_file", "f_000001": "sep_file"},
            )

        # 4 warnings: missing data file, corrupt entry, max chain length,
        # missing block offset for separate file address.
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 4)

        # Test _ParseIndexTable with parent path_spec, RuntimeError, None entry,
        # and invalid data block file header.
        file_system = types.SimpleNamespace(
            SplitPath=lambda unused_path: ["cache", "index"],
            JoinPath=lambda parts: "/" + "/".join(parts),
        )

        file_entry = types.SimpleNamespace(
            path_spec=types.SimpleNamespace(
                location="/cache/index",
                parent=types.SimpleNamespace(),
                TYPE_INDICATOR="OS",
            )
        )

        bad_data_file_object = self._CreateFileObject("data_3", b"bad")
        bad_data_entry = types.SimpleNamespace(
            GetFileObject=lambda: bad_data_file_object
        )

        open_results = iter([RuntimeError("open error"), None, bad_data_entry])

        def _FakeNewPathSpec(*unused_args, **unused_kwargs):
            return types.SimpleNamespace()

        def _FakeOpenFileEntry(unused_path_spec, **unused_kwargs):
            result = next(open_results)
            if isinstance(result, Exception):
                raise result
            return result

        with (
            _PatchAttribute(
                path_spec_factory.Factory,
                "NewPathSpec",
                staticmethod(_FakeNewPathSpec),
            ),
            _PatchAttribute(
                path_spec_resolver.Resolver,
                "OpenFileEntry",
                staticmethod(_FakeOpenFileEntry),
            ),
        ):
            parser._ParseIndexTable(
                parser_mediator,
                file_system,
                file_entry,
                [addr_missing, addr_parse_err, addr_cycle],
            )

        # ParseFileEntry with None file object -> WrongParser.
        empty_entry = types.SimpleNamespace(GetFileObject=lambda: None)
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileEntry(parser_mediator, empty_entry)

        # ParseFileEntry with invalid index file -> WrongParser.
        invalid_file_object = self._CreateFileObject("index", b"bad")
        invalid_entry = types.SimpleNamespace(GetFileObject=lambda: invalid_file_object)
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileEntry(parser_mediator, invalid_entry)


if __name__ == "__main__":
    unittest.main()
