#!/usr/bin/env python3
"""Tests for the Apple iOS WiFi Known Networks plist plugin."""

import plistlib
import unittest

from plaso.parsers.plist_plugins import ios_wifi_known_networks
from plaso.storage.fake import writer as fake_writer

from tests.parsers.plist_plugins import test_lib


class TestStorageWriter(fake_writer.FakeStorageWriter):
    """Storage writer that keeps the added attribute containers for testing.

    Attributes:
      added_containers (list[AttributeContainer]): attribute containers that were
          added, which are not copies.
    """

    def __init__(self):
        """Initializes a storage writer."""
        super().__init__()
        self.added_containers = []

    def AddAttributeContainer(self, container):
        """Adds an attribute container.

        Args:
          container (AttributeContainer): attribute container.
        """
        super().AddAttributeContainer(container)
        self.added_containers.append(container)


class IOSWiFiKnownNetworksPlistPluginTest(test_lib.PlistPluginTestCase):
    """Tests for the Apple iOS WiFi Known Networks plist plugin."""

    def testProcess(self):
        """Tests the Process function."""
        plist_name = "com.apple.wifi.known-networks.plist"

        plugin = ios_wifi_known_networks.IOSWiFiKnownNetworksPlistPlugin()
        storage_writer = self._ParsePlistFileWithPlugin(
            plugin, ["ios", plist_name], plist_name
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 9)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_recovery_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_recovery_warnings, 0)

        expected_event_values = {
            "added_time": "2023-04-15T13:53:47.476017+00:00",
            "bssid": "76:a7:41:e7:7c:9d",
            "channel": 1,
            "data_type": "ios:wifi:known_networks:entry",
            "last_associated_time": "2023-05-14T01:15:45.013600+00:00",
            "ssid": "Matt_Foley",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithMultipleAccessPoints(self):
        """Tests the Process function creates event data per access point."""
        plist_name = "com.apple.wifi.known-networks.plist"
        test_file_path = self._GetTestFilePath(["ios", plist_name])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            top_level = plistlib.load(file_object)

        storage_writer = TestStorageWriter()
        storage_writer.Open()

        parser_mediator = self._CreateParserMediator(storage_writer)

        plugin = ios_wifi_known_networks.IOSWiFiKnownNetworksPlistPlugin()
        plugin.UpdateChainAndProcess(
            parser_mediator, plist_name=plist_name, top_level=top_level
        )

        # Storage writers can keep a reference to the event data instead of a copy.
        access_points = [
            (event_data.bssid, event_data.channel)
            for event_data in storage_writer.added_containers
        ]
        expected_access_points = [
            ("76:a7:41:e7:7c:9d", 1),
            ("7a:a7:41:e7:7c:9e", 36),
            ("7a:a7:41:e7:7c:66", 48),
            ("7e:45:58:f7:b3:30", 11),
            ("82:45:58:f7:b3:31", 153),
            ("66:22:32:98:f4:de", 1),
            ("66:22:32:1d:3e:a2", 11),
            ("6a:22:32:98:f4:df", 161),
            ("6a:22:32:1d:3e:a3", 44),
        ]
        self.assertEqual(access_points, expected_access_points)


if __name__ == "__main__":
    unittest.main()
