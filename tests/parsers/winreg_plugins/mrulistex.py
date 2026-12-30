#!/usr/bin/env python3
"""Tests for the MRUListEx Windows Registry plugin."""

import unittest

from dfdatetime import filetime as dfdatetime_filetime
from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import fake as dfwinreg_fake

from plaso.lib import errors
from plaso.parsers.winreg_plugins import mrulistex

from tests.parsers.winreg_plugins import test_lib


class TestMRUListExStringWindowsRegistryPlugin(test_lib.RegistryPluginTestCase):
    """Tests for the string MRUListEx plugin."""

    # The order is: 2, 0, 1
    _MRULISTEX_VALUE_DATA = (
        b"\x02\x00\x00\x00\x00\x00\x00\x00\x01\x00\x00\x00\xff\xff\xff\xff"
    )

    def _CreateTestKey(self):
        """Creates Registry keys and values for testing.

        Returns:
          dfwinreg.WinRegistryKey: a Windows Registry key.
        """
        filetime = dfdatetime_filetime.Filetime()
        filetime.CopyFromDateTimeString("2012-08-28 09:23:49.002031")
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "MRUlist",
            key_path_prefix="HKEY_CURRENT_USER",
            last_written_time=filetime.timestamp,
            offset=1456,
            relative_key_path=(
                "Software\\Microsoft\\Some Windows\\InterestingApp\\MRUlist"
            ),
        )
        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "MRUListEx",
            data=self._MRULISTEX_VALUE_DATA,
            data_type=dfwinreg_definitions.REG_BINARY,
            offset=123,
        )
        registry_key.AddValue(registry_value)

        value_data = "Some random text here".encode("utf_16_le")
        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "0", data=value_data, data_type=dfwinreg_definitions.REG_SZ, offset=1892
        )
        registry_key.AddValue(registry_value)

        value_data = "c:\\evil.exe\x00".encode("utf_16_le")
        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "1", data=value_data, data_type=dfwinreg_definitions.REG_BINARY, offset=612
        )
        registry_key.AddValue(registry_value)

        value_data = "C:\\looks_legit.exe".encode("utf_16_le")
        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "2", data=value_data, data_type=dfwinreg_definitions.REG_SZ, offset=1001
        )
        registry_key.AddValue(registry_value)

        return registry_key

    def testFilters(self):
        """Tests the FILTERS class attribute."""
        plugin = mrulistex.MRUListExStringWindowsRegistryPlugin()

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "MRUlist",
            key_path_prefix="HKEY_CURRENT_USER",
            relative_key_path=(
                "Software\\Microsoft\\Some Windows\\InterestingApp\\MRUlist"
            ),
        )
        result = self._CheckFiltersOnKeyPath(plugin, registry_key)
        self.assertFalse(result)

        registry_value = dfwinreg_fake.FakeWinRegistryValue("MRUListEx")
        registry_key.AddValue(registry_value)

        registry_value = dfwinreg_fake.FakeWinRegistryValue("0")
        registry_key.AddValue(registry_value)

        result = self._CheckFiltersOnKeyPath(plugin, registry_key)
        self.assertTrue(result)

        self._AssertNotFiltersOnKeyPath(plugin, "HKEY_CURRENT_USER", "Bogus")

        self._AssertNotFiltersOnKeyPath(
            plugin, "HKEY_CURRENT_USER", "Software\\Microsoft\\Windows\\Shell\\BagMRU"
        )
        self._AssertNotFiltersOnKeyPath(
            plugin,
            "HKEY_CURRENT_USER",
            "Software\\Microsoft\\Windows\\Shell\\BagMRU\\0",
        )
        self._AssertNotFiltersOnKeyPath(
            plugin,
            "HKEY_CURRENT_USER",
            (
                "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\ComDlg32\\"
                "OpenSavePidlMRU"
            ),
        )

    def testProcess(self):
        """Tests the Process function."""
        registry_key = self._CreateTestKey()

        plugin = mrulistex.MRUListExStringWindowsRegistryPlugin()
        storage_writer = self._ParseKeyWithPlugin(registry_key, plugin)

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
            "data_type": "windows:registry:mrulistex",
            "entries": [
                "Index: 1 [MRU Value 2]: C:\\looks_legit.exe",
                "Index: 2 [MRU Value 0]: Some random text here",
                "Index: 3 [MRU Value 1]: c:\\evil.exe",
            ],
            "key_path": (
                "HKEY_CURRENT_USER\\Software\\Microsoft\\Some Windows\\"
                "InterestingApp\\MRUlist"
            ),
            "last_written_time": "2012-08-28T09:23:49.0020310+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)


class TestMRUListExShellItemListWindowsRegistryPlugin(test_lib.RegistryPluginTestCase):
    """Tests for the shell item list MRUListEx plugin."""

    def testFilters(self):
        """Tests the FILTERS class attribute."""
        plugin = mrulistex.MRUListExShellItemListWindowsRegistryPlugin()

        self._AssertFiltersOnKeyPath(
            plugin,
            "HKEY_CURRENT_USER",
            (
                "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\ComDlg32\\"
                "OpenSavePidlMRU"
            ),
        )
        self._AssertFiltersOnKeyPath(
            plugin,
            "HKEY_CURRENT_USER",
            "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StreamMRU",
        )
        self._AssertNotFiltersOnKeyPath(plugin, "HKEY_CURRENT_USER", "Bogus")

    def testProcess(self):
        """Tests the Process function."""
        test_file_entry = self._GetTestFileEntry(["NTUSER-WIN7.DAT"])
        key_path = (
            "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
            "Explorer\\ComDlg32\\OpenSavePidlMRU"
        )
        plugin = mrulistex.MRUListExShellItemListWindowsRegistryPlugin()

        storage_writer = self._ParseKeyPathWithFileEntry(
            test_file_entry,
            key_path,
            plugin,
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 25)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Check MRUListEx event data.
        expected_event_values = {
            "data_type": "windows:registry:mrulistex",
            "entries": [
                (
                    "Index: 1 [MRU Value 1]: Shell item path: <My Computer> "
                    "P:\\\\Application Tools\\\\Firefox 6.0\\\\Firefox Setup 6.0.exe"
                ),
                (
                    "Index: 2 [MRU Value 0]: Shell item path: <Computers and Devices> "
                    "<Users property view>\\\\controller\\WebDavShare\\\\Firefox Setup "
                    "3.6.12.exe"
                ),
            ],
            "key_path": f"{key_path:s}\\exe",
            "last_written_time": "2011-08-28T22:48:28.1593086+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 14)
        self.CheckEventData(event_data, expected_event_values)

        # Check Shell item event data.
        expected_event_values = {
            "access_time": "2012-03-12T20:50:00+00:00",
            "creation_time": "2012-03-08T22:16:02+00:00",
            "data_type": "windows:shell_item:file_entry",
            "file_reference": "44518-33",
            "long_name": "Alloy Research",
            "name": "ALLOYR~1",
            "modification_time": "2012-03-12T20:50:00+00:00",
            "origin": f"{key_path:s}\\*",
            "shell_item_path": (
                "<Shared Documents Folder> <Users property view>\\\\Alloy Research"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)


class TestMRUListExStringAndShellItemWindowsRegistryPlugin(
    test_lib.RegistryPluginTestCase
):
    """Tests for the string and shell item MRUListEx plugin."""

    def testFilters(self):
        """Tests the FILTERS class attribute."""
        plugin = mrulistex.MRUListExStringAndShellItemWindowsRegistryPlugin()

        self._AssertFiltersOnKeyPath(
            plugin,
            "HKEY_CURRENT_USER",
            "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\RecentDocs",
        )
        self._AssertNotFiltersOnKeyPath(plugin, "HKEY_CURRENT_USER", "Bogus")

    def testProcess(self):
        """Tests the Process function."""
        test_file_entry = self._GetTestFileEntry(["NTUSER-WIN7.DAT"])
        key_path = (
            "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
            "Explorer\\RecentDocs"
        )
        plugin = mrulistex.MRUListExStringAndShellItemWindowsRegistryPlugin()

        storage_writer = self._ParseKeyPathWithFileEntry(
            test_file_entry,
            key_path,
            plugin,
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 6)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "windows:registry:mrulistex",
            "entries": [
                (
                    "Index: 1 [MRU Value 17]: Path: The SHIELD, "
                    "Shell item: [The SHIELD.lnk]"
                ),
                (
                    "Index: 2 [MRU Value 18]: "
                    "Path: captain_america_shield_by_almogrem-d48x9x8.jpg, "
                    "Shell item: [captain_america_shield_by_almogrem-d48x9x8.lnk]"
                ),
                (
                    "Index: 3 [MRU Value 16]: Path: captain-america-shield-front.jpg, "
                    "Shell item: [captain-america-shield-front.lnk]"
                ),
                (
                    "Index: 4 [MRU Value 12]: Path: Leadership, "
                    "Shell item: [Leadership.lnk]"
                ),
                (
                    "Index: 5 [MRU Value 15]: Path: followership.pdf, "
                    "Shell item: [followership.lnk]"
                ),
                (
                    "Index: 6 [MRU Value 14]: Path: leaderqualities.pdf, "
                    "Shell item: [leaderqualities.lnk]"
                ),
                "Index: 7 [MRU Value 13]: Path: htlhtl.pdf, Shell item: [htlhtl.lnk]",
                (
                    "Index: 8 [MRU Value 8]: Path: StarFury, "
                    "Shell item: [StarFury (2).lnk]"
                ),
                (
                    "Index: 9 [MRU Value 7]: Path: Earth_SA-26_Thunderbolt.jpg, "
                    "Shell item: [Earth_SA-26_Thunderbolt.lnk]"
                ),
                (
                    "Index: 10 [MRU Value 11]: Path: 5031RR_BalancedLeadership.pdf, "
                    "Shell item: [5031RR_BalancedLeadership.lnk]"
                ),
                (
                    "Index: 11 [MRU Value 10]: "
                    "Path: SA-23E Mitchell-Hyundyne Starfury.docx, "
                    "Shell item: [SA-23E Mitchell-Hyundyne Starfury.lnk]"
                ),
                (
                    "Index: 12 [MRU Value 9]: Path: StarFury.docx, "
                    "Shell item: [StarFury (3).lnk]"
                ),
                (
                    "Index: 13 [MRU Value 6]: Path: StarFury.zip, "
                    "Shell item: [StarFury.lnk]"
                ),
                (
                    "Index: 14 [MRU Value 4]: Path: VIBRANIUM.docx, "
                    "Shell item: [VIBRANIUM.lnk]"
                ),
                (
                    "Index: 15 [MRU Value 5]: Path: ADAMANTIUM-Background.docx, "
                    "Shell item: [ADAMANTIUM-Background.lnk]"
                ),
                "Index: 16 [MRU Value 3]: Path: Pictures, Shell item: [Pictures.lnk]",
                (
                    "Index: 17 [MRU Value 2]: Path: nick_fury_77831.jpg, "
                    "Shell item: [nick_fury_77831.lnk]"
                ),
                "Index: 18 [MRU Value 1]: Path: Downloads, Shell item: [Downloads.lnk]",
                (
                    "Index: 19 [MRU Value 0]: Path: wallpaper_medium.jpg, "
                    "Shell item: [wallpaper_medium.lnk]"
                ),
            ],
            "key_path": key_path,
            "last_written_time": "2012-04-01T13:52:39.1137417+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)


class TestMRUListExStringAndShellItemListWindowsRegistryPlugin(
    test_lib.RegistryPluginTestCase
):
    """Tests for the string and shell item list MRUListEx plugin."""

    def testFilters(self):
        """Tests the FILTERS class attribute."""
        plugin = mrulistex.MRUListExStringAndShellItemListWindowsRegistryPlugin()

        self._AssertFiltersOnKeyPath(
            plugin,
            "HKEY_CURRENT_USER",
            (
                "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\ComDlg32\\"
                "LastVisitedPidlMRU"
            ),
        )
        self._AssertNotFiltersOnKeyPath(plugin, "HKEY_CURRENT_USER", "Bogus")

    def testProcess(self):
        """Tests the Process function."""
        test_file_entry = self._GetTestFileEntry(["NTUSER-WIN7.DAT"])
        key_path = (
            "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\"
            "Explorer\\ComDlg32\\LastVisitedPidlMRU"
        )
        plugin = mrulistex.MRUListExStringAndShellItemListWindowsRegistryPlugin()

        storage_writer = self._ParseKeyPathWithFileEntry(
            test_file_entry,
            key_path,
            plugin,
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 11)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "windows:registry:mrulistex",
            "entries": [
                (
                    "Index: 1 [MRU Value 1]: Path: chrome.exe, "
                    "Shell item path: <Users Libraries> <Users property view> "
                    "<Users property view> <Users property view>"
                ),
                (
                    "Index: 2 [MRU Value 7]: "
                    "Path: {48E1ED6B-CF49-4609-B1C1-C082BFC3D0B4}, "
                    "Shell item path: <Shared Documents Folder> "
                    "<Users property view>\\\\Alloy Research"
                ),
                (
                    "Index: 3 [MRU Value 6]: "
                    "Path: {427865A0-03AF-4F25-82EE-10B6CB1DED3E}, "
                    "Shell item path: <Users Libraries> <Users property view> "
                    "<Users property view>"
                ),
                (
                    "Index: 4 [MRU Value 5]: "
                    "Path: {24B5C9BB-48B5-47FF-8343-40481DBA1E2B}, "
                    "Shell item path: <My Computer> C:\\\\Users\\\\nfury\\\\Documents"
                ),
                (
                    "Index: 5 [MRU Value 4]: "
                    "Path: {0B8CFE96-DB69-4D33-8E3C-36EAB4F709E0}, "
                    "Shell item path: <My Computer> C:\\\\Users\\\\nfury\\\\"
                    "Documents\\\\Alloy Research"
                ),
                (
                    "Index: 6 [MRU Value 3]: "
                    "Path: {D4F85F66-003D-4127-BCE9-CAD7A57B2857}, "
                    "Shell item path: <Users Libraries> <Users property view> "
                    "<Users property view>"
                ),
                (
                    "Index: 7 [MRU Value 0]: Path: iexplore.exe, "
                    "Shell item path: <My Computer> P:\\\\Application Tools\\\\"
                    "Firefox 6.0"
                ),
                (
                    "Index: 8 [MRU Value 2]: Path: Skype.exe, "
                    "Shell item path: <Users Libraries> <Users property view>"
                ),
            ],
            "key_path": key_path,
            "last_written_time": "2012-04-01T13:52:38.9662902+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 10)
        self.CheckEventData(event_data, expected_event_values)


class _TestMRUListExStringPluginWithParseError(
    mrulistex.MRUListExStringWindowsRegistryPlugin
):
    """Test string MRUListEx plugin whose _ParseMRUListExValue raises ParseError."""

    # pylint: disable=unused-argument
    def _ParseMRUListExValue(self, registry_key):
        """Raises ParseError to simulate a corrupt MRUListEx value."""
        raise errors.ParseError("corrupt MRUListEx")


class TestMRUListExEdgeCases(test_lib.RegistryPluginTestCase):
    """Tests edge cases and error handling across MRUListEx plugins."""

    def _CreateKeyWithMRU(self, name, extra_values=None, mru_data=None):
        """Creates a FakeWinRegistryKey with optional MRUListEx and entry values."""
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            name,
            key_path_prefix="HKEY_CURRENT_USER",
            relative_key_path=f"Software\\Test\\{name:s}",
        )
        if mru_data is not None:
            registry_key.AddValue(
                dfwinreg_fake.FakeWinRegistryValue(
                    "MRUListEx",
                    data=mru_data,
                    data_type=dfwinreg_definitions.REG_BINARY,
                )
            )
        for value in extra_values or []:
            registry_key.AddValue(value)
        return registry_key

    def testBaseAndStringEdgeCases(self):
        """Tests missing/corrupt MRUListEx and string entry errors."""
        plugin = mrulistex.MRUListExStringWindowsRegistryPlugin()

        # Key without MRUListEx value returns silently.
        key_no_mru = self._CreateKeyWithMRU("NoMRU")
        storage_writer = self._ParseKeyWithPlugin(key_no_mru, plugin)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

        # Corrupt MRUListEx data raising ParseError produces a warning.
        key_bad_mru = self._CreateKeyWithMRU("BadMRU", mru_data=b"\x01\x02")
        error_plugin = _TestMRUListExStringPluginWithParseError()
        storage_writer = self._ParseKeyWithPlugin(key_bad_mru, error_plugin)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Missing entry value produces a warning.
        mru_entry_0 = b"\x00\x00\x00\x00\xff\xff\xff\xff"
        key_missing_entry = self._CreateKeyWithMRU("Missing", mru_data=mru_entry_0)
        storage_writer = self._ParseKeyWithPlugin(key_missing_entry, plugin)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Corrupt UTF-16LE binary entry triggers error path in
        # _ParseMRUListExEntryValue.
        bad_binary_val = dfwinreg_fake.FakeWinRegistryValue(
            "0", data=b"\x00\xd8\x00\x00", data_type=dfwinreg_definitions.REG_BINARY
        )
        key_bad_binary = self._CreateKeyWithMRU(
            "BadBin", mru_data=mru_entry_0, extra_values=[bad_binary_val]
        )
        storage_writer = self._ParseKeyWithPlugin(key_bad_binary, plugin)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testShellItemListEdgeCases(self):
        """Tests MRUListExShellItemListWindowsRegistryPlugin edge cases."""
        plugin = mrulistex.MRUListExShellItemListWindowsRegistryPlugin()
        mru_0_1 = b"\x00\x00\x00\x00\x01\x00\x00\x00\xff\xff\xff\xff"
        non_bin = dfwinreg_fake.FakeWinRegistryValue(
            "1",
            data="not_binary".encode("utf-16-le"),
            data_type=dfwinreg_definitions.REG_SZ,
        )
        # Key name != OpenSavePidlMRU (StreamMRU) with missing entry 0 and non-binary 1.
        key = self._CreateKeyWithMRU(
            "StreamMRU", mru_data=mru_0_1, extra_values=[non_bin]
        )
        storage_writer = self._ParseKeyWithPlugin(key, plugin)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testStringAndShellItemEdgeCases(self):
        """Tests StringAndShellItem and StringAndShellItemList edge cases."""
        mru_0_1_2_3 = (
            b"\x00\x00\x00\x00\x01\x00\x00\x00\x02\x00\x00\x00"
            b"\x03\x00\x00\x00\xff\xff\xff\xff"
        )
        # 0: missing; 1: non-binary; 2: invalid UTF-16LE; 3: string with no shell item.
        extra_values = [
            dfwinreg_fake.FakeWinRegistryValue(
                "1",
                data="text".encode("utf-16-le"),
                data_type=dfwinreg_definitions.REG_SZ,
            ),
            dfwinreg_fake.FakeWinRegistryValue(
                "2",
                data=b"\x00\xd8\x00\x00",
                data_type=dfwinreg_definitions.REG_BINARY,
            ),
            dfwinreg_fake.FakeWinRegistryValue(
                "3",
                data="file.txt\x00".encode("utf-16-le"),
                data_type=dfwinreg_definitions.REG_BINARY,
            ),
        ]

        for plugin in (
            mrulistex.MRUListExStringAndShellItemWindowsRegistryPlugin(),
            mrulistex.MRUListExStringAndShellItemListWindowsRegistryPlugin(),
        ):
            key = self._CreateKeyWithMRU(
                "CustomKey", mru_data=mru_0_1_2_3, extra_values=extra_values
            )
            storage_writer = self._ParseKeyWithPlugin(key, plugin)
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("event_data"), 1
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 3
            )


if __name__ == "__main__":
    unittest.main()
