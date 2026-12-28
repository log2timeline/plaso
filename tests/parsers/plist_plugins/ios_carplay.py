#!/usr/bin/env python3
"""Tests for the Apple iOS Car Play application plist plugin."""

import unittest

from plaso.parsers.plist_plugins import ios_carplay

from tests.parsers.plist_plugins import test_lib


class IOSCarPlayPlistPluginTest(test_lib.PlistPluginTestCase):
    """Tests for the Apple iOS Car Play application plist plugin."""

    def testProcess(self):
        """Tests the Process function."""
        plist_name = "com.apple.CarPlayApp.plist"

        plugin = ios_carplay.IOSCarPlayPlistPlugin()
        storage_writer = self._ParsePlistFileWithPlugin(
            plugin, ["ios", plist_name], plist_name
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "application_identifier": "com.apple.mobilecal",
            "data_type": "ios:carplay:history:entry",
            "last_run_time": "2020-04-12T13:55:51.255235072+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Non-numeric CARRecentAppHistory values must not allocate or crash.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        # pylint: disable=protected-access
        plugin._ParsePlist(
            parser_mediator,
            match={"CARRecentAppHistory": {"com.example.app": "x", "com.big": 1e305}},
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        for index in range(2):
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.assertIsNone(event_data.last_run_time)


if __name__ == "__main__":
    unittest.main()
