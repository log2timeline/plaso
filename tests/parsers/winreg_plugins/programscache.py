#!/usr/bin/env python3
"""Tests for the Explorer ProgramsCache Windows Registry plugin."""

import struct
import unittest

from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import fake as dfwinreg_fake

from plaso.lib import errors
from plaso.parsers.winreg_plugins import programscache

from tests.parsers.winreg_plugins import test_lib


class _TestProgramsCachePluginWithReadError(
    programscache.ExplorerProgramsCacheWindowsRegistryPlugin
):
    """Test ProgramsCache plugin whose _ReadStructureFromByteStream fails."""

    # pylint: disable=unused-argument
    def _ReadStructureFromByteStream(
        self, byte_stream, file_offset, data_type_map, context=None
    ):
        """Raises ParseError to simulate a header parse failure."""
        raise errors.ParseError("bad header")


class ExplorerProgramCacheWindowsRegistryPluginTest(test_lib.RegistryPluginTestCase):
    """Tests for the Explorer ProgramsCache Windows Registry plugin."""

    def testFilters(self):
        """Tests the FILTERS class attribute."""
        plugin = programscache.ExplorerProgramsCacheWindowsRegistryPlugin()

        self._AssertFiltersOnKeyPath(
            plugin,
            "HKEY_CURRENT_USER",
            "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartPage",
        )
        self._AssertFiltersOnKeyPath(
            plugin,
            "HKEY_CURRENT_USER",
            "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartPage2",
        )
        self._AssertNotFiltersOnKeyPath(plugin, "HKEY_CURRENT_USER", "Bogus")

    def testProcessStartPage(self):
        """Tests the Process function on a StartPage key."""
        test_file_entry = self._GetTestFileEntry(["NTUSER.DAT"])
        key_path = (
            "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
            "Explorer\\StartPage"
        )
        plugin = programscache.ExplorerProgramsCacheWindowsRegistryPlugin()

        storage_writer = self._ParseKeyPathWithFileEntry(
            test_file_entry,
            key_path,
            plugin,
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 27)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The ProgramsCache entry shell item event.
        expected_event_values = {
            "data_type": "windows:shell_item:file_entry",
            "creation_time": "2009-08-04T15:12:24+00:00",
            "localized_name": "@shell32.dll,-21782",
            "long_name": "Programs",
            "name": "Programs",
            "origin": f"{key_path:s} ProgramsCache",
            "shell_item_path": "Programs",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # The ProgramsCache list event.
        expected_entries = (
            "0: Programs "
            "1: Internet Explorer.lnk "
            "2: Outlook Express.lnk "
            "3: Remote Assistance.lnk "
            "4: Windows Media Player.lnk "
            "5: Programs Accessories "
            "6: Address Book.lnk "
            "7: Command Prompt.lnk "
            "8: Notepad.lnk "
            "9: Program Compatibility Wizard.lnk "
            "10: Synchronize.lnk "
            "11: Tour Windows XP.lnk "
            "12: Windows Explorer.lnk "
            "13: Programs Accessories\\\\Accessibility "
            "14: Magnifier.lnk "
            "15: Narrator.lnk "
            "16: On-Screen Keyboard.lnk "
            "17: Utility Manager.lnk "
            "18: Programs Accessories\\\\System Tools "
            "19: Internet Explorer (No Add-ons).lnk"
        )
        expected_event_values = {
            "data_type": "windows:registry:explorer:programcache",
            "entries": expected_entries,
            "key_path": key_path,
            "last_written_time": "2009-08-04T15:22:18.4196250+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 25)
        self.CheckEventData(event_data, expected_event_values)

        # The Windows Registry key event.
        expected_event_values = {
            "data_type": "windows:registry:key_value",
            "key_path": key_path,
            "last_written_time": "2009-08-04T15:22:18.4196250+00:00",
            "values": [
                ("StartMenu_Start_Time", "REG_BINARY", "(8 bytes)"),
                ("FavoritesResolve", "REG_BINARY", "(8 bytes)"),
                ("Favorites", "REG_BINARY", "(55 bytes)"),
                ("FavoritesChanges", "REG_DWORD_LE", "1"),
                ("StartMenu_Balloon_Time", "REG_BINARY", "(8 bytes)"),
            ],
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 26)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessStartPage2(self):
        """Tests the Process function on a StartPage2 key."""
        test_file_entry = self._GetTestFileEntry(["NTUSER-WIN7.DAT"])
        key_path = (
            "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
            "Explorer\\StartPage2"
        )
        plugin = programscache.ExplorerProgramsCacheWindowsRegistryPlugin()

        storage_writer = self._ParseKeyPathWithFileEntry(
            test_file_entry,
            key_path,
            plugin,
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 42)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "access_time": "2010-11-10T07:51:24+00:00",
            "creation_time": "2010-11-10T07:50:38+00:00",
            "data_type": "windows:shell_item:file_entry",
            "modification_time": "2010-11-10T07:51:24+00:00",
            "origin": f"{key_path:s} ProgramsCache",
            "shell_item_path": "Programs",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseValueDataEdgeCases(self):
        """Tests _ParseValueData error and boundary conditions."""
        plugin = programscache.ExplorerProgramsCacheWindowsRegistryPlugin()

        def _MakeStartPageKey(value_data):
            key = dfwinreg_fake.FakeWinRegistryKey("StartPage")
            key.AddValue(
                dfwinreg_fake.FakeWinRegistryValue(
                    "ProgramsCache",
                    data=value_data,
                    data_type=dfwinreg_definitions.REG_BINARY,
                )
            )
            return key

        # Data shorter than 4 bytes returns early (only default key event emitted).
        storage_writer = self._ParseKeyWithPlugin(
            _MakeStartPageKey(b"\x01\x02"), plugin
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )

        # Header parse error produces warning.
        error_plugin = _TestProgramsCachePluginWithReadError()
        storage_writer = self._ParseKeyWithPlugin(
            _MakeStartPageKey(b"\x01\x00\x00\x00"), error_plugin
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Unsupported format version produces warning.
        storage_writer = self._ParseKeyWithPlugin(
            _MakeStartPageKey(struct.pack("<I", 99) + b"\x00" * 16), plugin
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Format version 1 missing initial sentinel at offset 8 produces warning.
        storage_writer = self._ParseKeyWithPlugin(
            _MakeStartPageKey(struct.pack("<II", 1, 0)), plugin
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Format version 1 with sentinel 0x00 and no bytes remaining breaks cleanly.
        storage_writer = self._ParseKeyWithPlugin(
            _MakeStartPageKey(struct.pack("<IIB", 1, 0, 0)), plugin
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )

        # Format version 1 with sentinel 0x00 and truncated entry header (<4 bytes).
        storage_writer = self._ParseKeyWithPlugin(
            _MakeStartPageKey(struct.pack("<IIB", 1, 0, 0) + b"\x01\x02"), plugin
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Format version 1 with sentinel 0x00, 2-byte empty shell item list, and
        # missing entry footer.
        storage_writer = self._ParseKeyWithPlugin(
            _MakeStartPageKey(struct.pack("<IIBIH", 1, 0, 0, 2, 0)), plugin
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )


if __name__ == "__main__":
    unittest.main()
