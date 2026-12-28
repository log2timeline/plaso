#!/usr/bin/env python3
"""Tests for the Mac OS login items plist plugin."""

import unittest

from plaso.parsers.plist_plugins import macos_login_items

from tests.parsers.plist_plugins import test_lib


class MacOSLoginItemsPlistPluginTest(test_lib.PlistPluginTestCase):
    """Tests for the Mac OS login items plist parser plugin."""

    def testProcess(self):
        """Tests the Process function."""
        plist_name = "com.apple.loginitems.plist"

        plugin = macos_login_items.MacOSLoginItemsPlistPlugin()
        storage_writer = self._ParsePlistFileWithPlugin(
            plugin, ["plist", plist_name], plist_name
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
            "data_type": "macos:login_items:entry",
            "name": "iTunesHelper",
            "hidden": True,
            "target_creation_time": "2018-03-26T04:33:05+00:00",
            "target_path": "/Applications/iTunes.app/Contents/MacOS/iTunesHelper.app",
            "volume_creation_time": "2016-10-08T17:34:06+00:00",
            "volume_flags": 0x920,
            "volume_mount_point": "/",
            "volume_name": "Macintosh HD",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParsePlistEdgeCases(self):
        """Tests _ParsePlist on malformed SessionItems, CustomListItems, and Alias."""
        # pylint: disable=protected-access
        plugin = macos_login_items.MacOSLoginItemsPlistPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Non-dict SessionItems and non-list CustomListItems return cleanly.
        plugin._ParsePlist(parser_mediator, top_level={"SessionItems": "bad"})
        plugin._ParsePlist(
            parser_mediator, top_level={"SessionItems": {"CustomListItems": "bad"}}
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

        # Non-dict item skipped; non-dict properties, non-bytes Alias, and bad
        # Alias bytes produce warnings and corrupted events without aborting.
        top_level = {
            "SessionItems": {
                "CustomListItems": [
                    "not-a-dict",
                    {
                        "Name": "BadAliasType",
                        "CustomItemProperties": "bad",
                        "Alias": "not-bytes",
                    },
                    {
                        "Name": "TruncatedAlias",
                        "Alias": b"\x00\x01",
                    },
                ]
            }
        }
        plugin._ParsePlist(parser_mediator, top_level=top_level)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )


if __name__ == "__main__":
    unittest.main()
