#!/usr/bin/env python3
"""Tests for the AMCache Registry plugin."""

import types
import unittest

from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import errors as dfwinreg_errors
from dfwinreg import fake as dfwinreg_fake
from dfwinreg import regf as dfwinreg_regf

from plaso.parsers.winreg_plugins import amcache

from tests.parsers.winreg_plugins import test_lib


class _FakeErrorWinRegistryValue(dfwinreg_fake.FakeWinRegistryValue):
    """Fake Windows Registry value whose GetDataAsObject raises an error."""

    def GetDataAsObject(self):
        """Raises WinRegistryValueError to simulate corrupt value data."""
        raise dfwinreg_errors.WinRegistryValueError("bad")


class AMCachePluginTest(test_lib.RegistryPluginTestCase):
    """Tests for the AMCache.hve Windows Registry plugin."""

    def testFilters(self):
        """Tests the FILTERS class attribute."""
        plugin = amcache.AMCachePlugin()

        self._AssertFiltersOnKeyPath(plugin, "", "Root")
        self._AssertNotFiltersOnKeyPath(plugin, "", "Root\\File")

        self._AssertNotFiltersOnKeyPath(plugin, "", "Bogus")

    def testProcess(self):
        """Tests the Process function."""
        test_file_entry = self._GetTestFileEntry(["winreg", "Amcache.hve"])

        file_object = test_file_entry.GetFileObject()

        registry_file = dfwinreg_regf.REGFWinRegistryFile(ascii_codepage="cp1252")
        registry_file.Open(file_object)

        registry_key = registry_file.GetKeyByPath("\\Root")

        plugin = amcache.AMCachePlugin()
        storage_writer = self._ParseKeyWithPlugin(
            registry_key, plugin, file_entry=test_file_entry
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 3497)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_full_path = (
            "c:\\users\\user\\appdata\\local\\temp\\chocolatey\\"
            "is-f4510.tmp\\idafree50.tmp"
        )
        expected_event_values = {
            "application_key_last_written_time": None,
            "data_type": "windows:registry:amcache",
            "file_creation_time": "2017-08-01T12:43:35.1772758+00:00",
            "file_modification_time": "2017-08-01T12:43:35.3024523+00:00",
            "full_path": expected_full_path,
            "installation_time": None,
            "last_written_time": "2017-08-01T12:43:35.3715211+00:00",
            "link_time": "1992-06-19T22:22:17+00:00",
            "msi_installation_time": None,
            "sha1": "82274eef0911a948f91425f5e5b0e730517fe75e",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1420)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "windows:registry:amcache:programs",
            "entry_type": "AddRemoveProgram",
            "file_paths": [
                "c:\\program files (x86)\\fileinsight\\plugins",
                "c:\\program files (x86)\\fileinsight\\plugins\\anomaly chart",
                "c:\\program files (x86)\\fileinsight",
            ],
            "installation_time": "2017-08-01T12:52:59+00:00",
            "name": "FileInsight - File analysis tool",
            "publisher": "McAfee Inc.",
            "uninstall_key": [
                "HKEY_LOCAL_MACHINE\\Software\\Wow6432Node\\Microsoft\\Windows\\"
                "CurrentVersion\\Uninstall\\FileInsight"
            ],
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3480)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWindows10(self):
        """Tests the Process function on a Windows 10 1807 AMCache.hve file."""
        test_file_entry = self._GetTestFileEntry(["winreg", "win10-Amcache.hve"])

        file_object = test_file_entry.GetFileObject()

        registry_file = dfwinreg_regf.REGFWinRegistryFile(ascii_codepage="cp1252")
        registry_file.Open(file_object)

        registry_key = registry_file.GetKeyByPath("\\Root")

        plugin = amcache.AMCachePlugin()
        storage_writer = self._ParseKeyWithPlugin(
            registry_key, plugin, file_entry=test_file_entry
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 236)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "application_key_last_written_time": "2019-12-17T05:30:28.2416496+00:00",
            "data_type": "windows:registry:amcache",
            "file_creation_time": None,
            "file_identifier": "000075c5a97f521f760e32a4a9639a653eed862e9c61",
            "file_modification_time": None,
            "filename": "svchost.exe",
            "full_path": "c:\\windows\\system32\\svchost.exe",
            "installation_time": None,
            "last_written_time": None,
            "link_time": "1997-01-10T22:26:24+00:00",
            "msi_installation_time": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 135)
        self.CheckEventData(event_data, expected_event_values)

    def testHelperAndErrorPaths(self):
        """Tests value extraction, date parsing, and file reference edge cases."""
        plugin = amcache.AMCachePlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # pylint: disable=protected-access
        # _GetValueDataAsObject: None data, binary data, and WinRegistryValueError.
        empty_val = types.SimpleNamespace(data=None)
        self.assertEqual(
            plugin._GetValueDataAsObject(parser_mediator, "\\Root", "Empty", empty_val),
            "(empty)",
        )
        bin_val = dfwinreg_fake.FakeWinRegistryValue(
            "Bin", data=b"\x01\x02", data_type=dfwinreg_definitions.REG_BINARY
        )
        self.assertEqual(
            plugin._GetValueDataAsObject(parser_mediator, "\\Root", "Bin", bin_val),
            b"\x01\x02",
        )
        err_val = _FakeErrorWinRegistryValue(
            "Err", data=b"\x01", data_type=dfwinreg_definitions.REG_SZ
        )
        self.assertIsNone(
            plugin._GetValueDataAsObject(parser_mediator, "\\Root", "Err", err_val)
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # _ParseApplicationSubKey with InstallDate and InstallDateMsi.
        app_key = dfwinreg_fake.FakeWinRegistryKey("app|1")
        app_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "InstallDate",
                data="04/07/2014 15:18:49\x00".encode("utf-16-le"),
                data_type=dfwinreg_definitions.REG_SZ,
            )
        )
        app_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "InstallDateMsi",
                data="04/08/2014 16:20:00\x00".encode("utf-16-le"),
                data_type=dfwinreg_definitions.REG_SZ,
            )
        )
        plugin._ParseApplicationSubKey(parser_mediator, app_key)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertIsNotNone(event_data.installation_time)
        self.assertIsNotNone(event_data.msi_installation_time)

        # _ParseDateStringValue error cases.
        int_val = dfwinreg_fake.FakeWinRegistryValue(
            "LinkDate",
            data=b"\x01\x00\x00\x00",
            data_type=dfwinreg_definitions.REG_DWORD_LE,
        )
        self.assertEqual(
            plugin._ParseDateStringValue(parser_mediator, "\\Root", int_val),
            (None, False),
        )
        empty_str_val = dfwinreg_fake.FakeWinRegistryValue(
            "LinkDate", data=b"", data_type=dfwinreg_definitions.REG_SZ
        )
        self.assertEqual(
            plugin._ParseDateStringValue(parser_mediator, "\\Root", empty_str_val),
            (None, False),
        )
        bad_fmt_val = dfwinreg_fake.FakeWinRegistryValue(
            "LinkDate",
            data="not-a-date\x00".encode("utf-16-le"),
            data_type=dfwinreg_definitions.REG_SZ,
        )
        self.assertEqual(
            plugin._ParseDateStringValue(parser_mediator, "\\Root", bad_fmt_val),
            (None, False),
        )
        bad_cal_val = dfwinreg_fake.FakeWinRegistryValue(
            "LinkDate",
            data="99/99/2020 99:99:99\x00".encode("utf-16-le"),
            data_type=dfwinreg_definitions.REG_SZ,
        )
        self.assertEqual(
            plugin._ParseDateStringValue(parser_mediator, "\\Root", bad_cal_val),
            (None, True),
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 5
        )

        # _ParseFileReferenceKey with FAT reference and invalid hex name.
        fat_key = dfwinreg_fake.FakeWinRegistryKey("1a2b")
        plugin._ParseFileReferenceKey(parser_mediator, fat_key)
        fat_event = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(fat_event.file_reference, "6699")

        invalid_ref_key = dfwinreg_fake.FakeWinRegistryKey("not_hex")
        plugin._ParseFileReferenceKey(parser_mediator, invalid_ref_key)
        invalid_event = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.assertIsNone(invalid_event.file_reference)


if __name__ == "__main__":
    unittest.main()
