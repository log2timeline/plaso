#!/usr/bin/env python3
"""Tests for the .automaticDestinations-ms OLECF parser plugin."""

import io
import struct
import types
import unittest

from plaso.lib import errors
from plaso.parsers.olecf_plugins import automatic_destinations

from tests.parsers.olecf_plugins import test_lib


class _FakeOLECFItem(io.BytesIO):
    """Fake OLECF item for testing."""

    def __init__(self, name, data=b"", sub_items=None):
        """Initializes a fake OLECF item."""
        super().__init__(data)
        self.name = name
        self.size = len(data)
        self.sub_items = sub_items or []


class _FakeWinLnkParser:
    """Fake WinLnkParser that records ParseFileLNKFile calls."""

    NAME = "lnk"

    def __init__(self):
        """Initializes a fake WinLnkParser."""
        self.calls = []

    def ParseFileLNKFile(self, parser_mediator, file_object, display_name):
        """Records a ParseFileLNKFile call."""
        self.calls.append((parser_mediator, file_object, display_name))


class _FailingDTIAutomaticDestinationsOLECFPlugin(
    automatic_destinations.AutomaticDestinationsOLECFPlugin
):
    """Automatic destinations plugin whose DTI parser raises ValueError."""

    # pylint: disable=unused-argument
    def _ParseDistributedTrackingIdentifier(self, parser_mediator, uuid_object, origin):
        """Raises ValueError to simulate an invalid UUID."""
        raise ValueError("invalid uuid")


class TestAutomaticDestinationsOLECFPlugin(test_lib.OLECFPluginTestCase):
    """Tests for the .automaticDestinations-ms OLECF parser plugin."""

    def testProcessVersion1(self):
        """Tests the Process function on version 1 .automaticDestinations-ms."""
        plugin = automatic_destinations.AutomaticDestinationsOLECFPlugin()
        storage_writer = self._ParseOLECFFileWithPlugin(
            ["automaticDestinations-ms", "1b4dd67f29cb1962.automaticDestinations-ms"],
            plugin,
        )
        # Number of events:
        # olecf:dest_list:entry: 11
        # windows:lnk:link 33
        # windows:distributed_link_tracking:creation: 44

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

        # Check a AutomaticDestinationsDestListEntryEvent.
        expected_event_values = {
            "birth_droid_file_identifier": "{9b1ce584-4a4c-11e5-b5c9-080027ac3d7f}",
            "birth_droid_volume_identifier": "{fb6af886-05d7-402d-9741-d1ee9e64c41f}",
            "data_type": "olecf:dest_list:entry",
            "droid_file_identifier": "{9b1ce584-4a4c-11e5-b5c9-080027ac3d7f}",
            "droid_volume_identifier": "{fb6af886-05d7-402d-9741-d1ee9e64c41f}",
            "entry_number": 7,
            "hostname": "student-pc1",
            "modification_time": "2015-08-29T15:32:44.0343008+00:00",
            "offset": 32,
            "path": "C:\\Users\\bperry\\Downloads",
            "pin_status": -1,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        # Check a WinLnkLinkEvent.
        expected_event_values = {
            "access_time": "2015-08-25T10:30:31.7294695+00:00",
            "creation_time": "2015-08-25T10:30:26.4794695+00:00",
            "data_type": "windows:lnk:link",
            "drive_serial_number": 0x885029E6,
            "drive_type": 3,
            "file_attribute_flags": 0x00002020,
            "file_size": 3541,
            "link_target": "<Users Libraries> <Users property view>",
            "local_path": (
                "C:\\\\Users\\\\bperry\\\\AppData\\\\Roaming\\\\Microsoft\\\\"
                "Windows\\\\Libraries\\\\Documents.library-ms"
            ),
            "modification_time": "2015-08-25T10:30:31.7294695+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Check a WindowsDistributedLinkTrackingCreationEvent.
        expected_event_values = {
            "creation_time": "2015-08-24T10:40:58.5000324+00:00",
            "data_type": "windows:distributed_link_tracking:creation",
            "mac_address": "08:00:27:ac:3d:7f",
            "origin": "DestList entry at offset: 0x00000020",
            "uuid": "9b1ce584-4a4c-11e5-b5c9-080027ac3d7f",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessVersion3(self):
        """Tests the Process function on version 3 .automaticDestinations-ms."""
        plugin = automatic_destinations.AutomaticDestinationsOLECFPlugin()
        storage_writer = self._ParseOLECFFileWithPlugin(
            ["automaticDestinations-ms", "9d1f905ce5044aee.automaticDestinations-ms"],
            plugin,
        )
        # Event data types:
        # olecf:dest_list:entry: 2
        # windows:lnk:link 2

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

        # Check a AutomaticDestinationsDestListEntryEvent.
        expected_event_values = {
            "birth_droid_file_identifier": "{00000000-0000-0000-0000-000000000000}",
            "birth_droid_volume_identifier": "{00000000-0000-0000-0000-000000000000}",
            "data_type": "olecf:dest_list:entry",
            "droid_file_identifier": "{00000000-0000-0000-0000-000000000000}",
            "droid_volume_identifier": "{00000000-0000-0000-0000-000000000000}",
            "entry_number": 2,
            "hostname": None,
            "modification_time": "2016-01-17T13:08:08.2475045+00:00",
            "offset": 32,
            "path": "http://support.microsoft.com/kb/3124263",
            "pin_status": -1,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Check a WinLnkLinkEvent.
        expected_event_values = {
            "access_time": None,
            "creation_time": None,
            "data_type": "windows:lnk:link",
            "drive_serial_number": None,
            "drive_type": None,
            "file_attribute_flags": 0,
            "file_size": 0,
            "link_target": "<Internet Folder> <UNKNOWN: 0x61>",
            "local_path": None,
            "modification_time": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseDestListEdgeCases(self):
        """Tests ParseDestList with empty, corrupt, and unsupported streams."""
        plugin = automatic_destinations.AutomaticDestinationsOLECFPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Empty DestList stream should return without producing events or warnings.
        plugin.ParseDestList(parser_mediator, _FakeOLECFItem("DestList", b""))
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

        # Truncated DestList header raises WrongParser.
        with self.assertRaises(errors.WrongParser):
            plugin.ParseDestList(
                parser_mediator, _FakeOLECFItem("DestList", b"\x01\x00")
            )

        # Unsupported format version produces a warning and returns.
        unsupported_header = struct.pack("<IIIfIIII", 99, 0, 0, 0.0, 0, 0, 0, 0)
        plugin.ParseDestList(
            parser_mediator, _FakeOLECFItem("DestList", unsupported_header)
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Valid v1 header followed by truncated entry produces an extraction warning.
        v1_header = struct.pack("<IIIfIIII", 1, 1, 0, 0.0, 1, 0, 1, 0)
        plugin.ParseDestList(
            parser_mediator, _FakeOLECFItem("DestList", v1_header + b"\x00\x01")
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )

        # Valid v1 entry where distributed tracking identifier parsing raises errors.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        v1_entry = (
            b"\x00" * 8
            + b"\x00" * 16 * 4
            + b"host\x00"
            + b"\x00" * 11
            + struct.pack("<IIfQiH", 1, 0, 0.0, 0, -1, 2)
            + b"a\x00\x00\x00"
        )
        failing_plugin = _FailingDTIAutomaticDestinationsOLECFPlugin()
        failing_plugin.ParseDestList(
            parser_mediator, _FakeOLECFItem("DestList", v1_header + v1_entry)
        )

        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 4
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)

    def testProcessEdgeCases(self):
        """Tests Process with missing root_item and empty display_name."""
        plugin = automatic_destinations.AutomaticDestinationsOLECFPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        with self.assertRaises(ValueError):
            plugin.Process(parser_mediator, root_item=None)

        lnk_item = _FakeOLECFItem("1a", b"")
        root_item = _FakeOLECFItem("Root Entry", sub_items=[lnk_item])
        fake_winlnk_parser = _FakeWinLnkParser()

        class _TestPlugin(automatic_destinations.AutomaticDestinationsOLECFPlugin):
            """Test plugin using a fake WinLnk parser."""

            _WINLNK_PARSER = fake_winlnk_parser

        parser_mediator = self._CreateParserMediator(
            storage_writer,
            file_entry=types.SimpleNamespace(name="", path_spec=None),
        )
        _TestPlugin().Process(parser_mediator, root_item=root_item)

        self.assertEqual(
            fake_winlnk_parser.calls, [(parser_mediator, lnk_item, "# 1a")]
        )

        # Corrupt DestList and failing LNK stream do not prevent parsing sibling LNKs.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer,
            file_entry=types.SimpleNamespace(
                name="jump.automaticDestinations-ms", path_spec=None
            ),
        )
        bad_dest_list = _FakeOLECFItem("DestList", b"\x00\x01")
        bad_lnk = _FakeOLECFItem("1", b"bad")
        good_lnk = _FakeOLECFItem("2", b"good")
        root_item = _FakeOLECFItem(
            "Root Entry", sub_items=[bad_dest_list, bad_lnk, good_lnk]
        )

        class _PartialFailWinLnkParser(_FakeWinLnkParser):
            """Fake WinLnk parser that raises OSError on stream '1'."""

            def ParseFileLNKFile(self, parser_mediator, file_object, display_name):
                if file_object.name == "1":
                    raise OSError("corrupt stream")
                super().ParseFileLNKFile(parser_mediator, file_object, display_name)

        partial_parser = _PartialFailWinLnkParser()

        class _PartialTestPlugin(
            automatic_destinations.AutomaticDestinationsOLECFPlugin
        ):
            """Test plugin using a partially failing WinLnk parser."""

            _WINLNK_PARSER = partial_parser

        _PartialTestPlugin().Process(parser_mediator, root_item=root_item)
        self.assertEqual(len(partial_parser.calls), 1)
        self.assertEqual(partial_parser.calls[0][1].name, "2")
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )


if __name__ == "__main__":
    unittest.main()
