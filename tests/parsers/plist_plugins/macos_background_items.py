#!/usr/bin/env python3
"""Tests for the Mac OS background items plist plugin."""

import struct
import unittest

from plaso.lib import errors
from plaso.parsers.plist_plugins import macos_background_items

from tests.parsers.plist_plugins import test_lib


class _FakeNSKeyedArchiverDecoder:
    """Fake NSKeyedArchiverDecoder for testing."""

    def __init__(self, decoded_plist):
        """Initializes a fake decoder."""
        self._decoded_plist = decoded_plist

    def IsEncoded(self, unused_plist_object):
        """Determines if the plist is encoded."""
        return True

    def Decode(self, unused_plist_object):
        """Returns the configured decoded plist."""
        return self._decoded_plist


class MacOSBackgroundItemsPlistPluginTest(test_lib.PlistPluginTestCase):
    """Tests for the Mac OS background items plist parser plugin."""

    # pylint: disable=protected-access

    def _BuildMinimalBookmarkData(
        self,
        data_area_offset=48,
        name=None,
        next_toc_offset=0,
        signature=b"book",
        size=None,
    ):
        """Builds a minimal synthetic bookmark data byte stream."""
        data_records = b""
        tagged_values = b""
        number_of_tags = 0

        if name is not None:
            encoded_name = name.encode("utf-8")
            record_offset = 4
            data_records = (
                struct.pack("<II", len(encoded_name), 0x00000101) + encoded_name
            )
            tagged_values = struct.pack("<III", 0x0000F017, record_offset, 0)
            number_of_tags = 1

        data_area_size = 4 + len(data_records)
        toc = (
            struct.pack(
                "<IIIII",
                12 + len(tagged_values),
                0xFFFFFFFE,
                1,
                next_toc_offset,
                number_of_tags,
            )
            + tagged_values
        )
        body = struct.pack("<I", data_area_size) + data_records + toc
        total_size = 48 + len(body) if size is None else size
        header = (
            signature
            + struct.pack("<III", total_size, 0, data_area_offset)
            + b"\x00" * 32
        )
        return header + body

    def testProcessWithBackgroundItemsBtm(self):
        """Tests the Process function with a backgrounditems.btm file."""
        plist_name = "backgrounditems.btm"

        plugin = macos_background_items.MacOSBackgroundItemsPlistPlugin()
        storage_writer = self._ParsePlistFileWithPlugin(
            plugin, [plist_name], plist_name
        )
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
            "data_type": "macos:background_items:entry",
            "name": "iTunesHelper",
            "target_creation_time": "2017-07-12T18:29:32.000000+00:00",
            "target_path": "/Applications/iTunes.app/Contents/MacOS/iTunesHelper.app",
            "volume_creation_time": "2017-10-20T07:52:27.000000+00:00",
            "volume_flags": 0x100000081,
            "volume_mount_point": "/",
            "volume_name": "Macintosh HD",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseBookmarkDataErrorsAndIntegersArray(self):
        """Tests _ParseBookmarkData validation errors and _ParseIntegersArray."""
        plugin = macos_background_items.MacOSBackgroundItemsPlistPlugin()
        event_data = macos_background_items.MacOSBackgroundItemEventData()

        # Unsupported signature.
        bad_sig = self._BuildMinimalBookmarkData(signature=b"XXXX")
        with self.assertRaises(errors.ParseError):
            plugin._ParseBookmarkData(bad_sig, event_data)

        # Unsupported size.
        bad_size = self._BuildMinimalBookmarkData(size=999)
        with self.assertRaises(errors.ParseError):
            plugin._ParseBookmarkData(bad_size, event_data)

        # Unsupported data area offset.
        bad_offset = self._BuildMinimalBookmarkData(data_area_offset=16)
        with self.assertRaises(errors.ParseError):
            plugin._ParseBookmarkData(bad_offset, event_data)

        # Unsupported next TOC offset.
        bad_toc = self._BuildMinimalBookmarkData(next_toc_offset=12)
        with self.assertRaises(errors.ParseError):
            plugin._ParseBookmarkData(bad_toc, event_data)

    def testParsePlistVariantsAndErrors(self):
        """Tests _ParsePlist for unsupported encoding, missing items, and v4+."""
        plugin = macos_background_items.MacOSBackgroundItemsPlistPlugin()

        # Not NSKeyedArchiver encoded.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin._ParsePlist(parser_mediator, top_level={"plain": "dict"})
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Decoded plist missing both backgroundItems and store.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin._decoder = _FakeNSKeyedArchiverDecoder({})
        plugin._ParsePlist(parser_mediator, top_level={})
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        valid_bookmark = self._BuildMinimalBookmarkData(name="TestApp")
        invalid_bookmark = self._BuildMinimalBookmarkData(signature=b"XXXX")

        # Format version 2 with container-level and internal bookmark errors.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        decoded_v2 = {
            "backgroundItems": {
                "allContainers": [
                    {
                        "bookmark": {"data": valid_bookmark},
                        "internalItems": {"bookmark": {"data": invalid_bookmark}},
                    },
                    {
                        "bookmark": {"data": invalid_bookmark},
                        "internalItems": {},
                    },
                ]
            }
        }
        plugin._decoder = _FakeNSKeyedArchiverDecoder(decoded_v2)
        plugin._ParsePlist(parser_mediator, top_level={})

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 4)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.name, "TestApp")

        # Format version 4/7/8 using the "store" property.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        decoded_store = {
            "store": {
                "itemsByUserIdentifier": {
                    "501": [
                        {"bookmark": valid_bookmark},
                        {"bookmark": invalid_bookmark},
                    ]
                }
            }
        }
        plugin._decoder = _FakeNSKeyedArchiverDecoder(decoded_store)
        plugin._ParsePlist(parser_mediator, top_level={})

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.name, "TestApp")

        # Unexpected decoded root / container / item types produce warnings or skip.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin._decoder = _FakeNSKeyedArchiverDecoder(["not-a-dict"])
        plugin._ParsePlist(parser_mediator, top_level={})
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Non-list allContainers and non-dict container entries.
        plugin._decoder = _FakeNSKeyedArchiverDecoder(
            {"backgroundItems": {"allContainers": "bad"}}
        )
        plugin._ParsePlist(parser_mediator, top_level={})
        plugin._decoder = _FakeNSKeyedArchiverDecoder(
            {"backgroundItems": {"allContainers": ["not-a-dict"]}}
        )
        plugin._ParsePlist(parser_mediator, top_level={})

        # Non-dict itemsByUserIdentifier, non-list user container, non-dict item.
        plugin._decoder = _FakeNSKeyedArchiverDecoder(
            {"store": {"itemsByUserIdentifier": "bad"}}
        )
        plugin._ParsePlist(parser_mediator, top_level={})
        plugin._decoder = _FakeNSKeyedArchiverDecoder(
            {"store": {"itemsByUserIdentifier": {"501": "bad", "502": ["bad"]}}}
        )
        plugin._ParsePlist(parser_mediator, top_level={})
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

        # RuntimeError from NSKeyedArchiver decoder emits warning.
        class _FailingDecoder(_FakeNSKeyedArchiverDecoder):
            """Decoder stub that raises RuntimeError."""

            def Decode(self, unused_plist_object):
                """Raises RuntimeError."""
                raise RuntimeError("corrupt archive")

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        plugin._decoder = _FailingDecoder({})
        plugin._ParsePlist(parser_mediator, top_level={})
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testParseStringsArrayCapsEntries(self):
        """Tests _ParseStringsArray rejects excessive segment counts."""
        plugin = macos_background_items.MacOSBackgroundItemsPlistPlugin()
        too_many_offsets = [0] * (plugin._MAXIMUM_STRINGS_ARRAY_ENTRIES + 1)
        with self.assertRaises(errors.ParseError):
            plugin._ParseStringsArray(b"", 0, too_many_offsets)


if __name__ == "__main__":
    unittest.main()
