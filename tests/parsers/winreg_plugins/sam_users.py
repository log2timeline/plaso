#!/usr/bin/env python3
"""Tests for the SAM Users Account information plugin."""

import struct
import unittest

from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import fake as dfwinreg_fake

from plaso.lib import errors
from plaso.parsers.winreg_plugins import sam_users

from tests.parsers.winreg_plugins import test_lib


class SAMUsersWindowsRegistryPluginTest(test_lib.RegistryPluginTestCase):
    """Tests the SAM Users Account information plugin."""

    def testFilters(self):
        """Tests the FILTERS class attribute."""
        plugin = sam_users.SAMUsersWindowsRegistryPlugin()

        self._AssertFiltersOnKeyPath(
            plugin, "HKEY_LOCAL_MACHINE\\SAM", "SAM\\Domains\\Account\\Users"
        )
        self._AssertNotFiltersOnKeyPath(plugin, "HKEY_LOCAL_MACHINE\\SAM", "Bogus")

    def testProcess(self):
        """Tests the Process function."""
        test_file_entry = self._GetTestFileEntry(["regf", "SAM"])
        key_path = "HKEY_LOCAL_MACHINE\\SAM\\SAM\\Domains\\Account\\Users"
        plugin = sam_users.SAMUsersWindowsRegistryPlugin()

        storage_writer = self._ParseKeyPathWithFileEntry(
            test_file_entry,
            key_path,
            plugin,
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 3)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "account_rid": 500,
            "comments": "Built-in account for administering the computer/domain",
            "data_type": "windows:registry:sam_users",
            "key_path": key_path,
            "last_login_time": "2014-03-18T10:20:47.3414256+00:00",
            "last_password_set_time": "2014-03-18T10:20:51.0757954+00:00",
            "last_written_time": "2015-11-23T02:26:36.0266868+00:00",
            "login_count": 3,
            "username": "Administrator",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testErrorAndCorruptPaths(self):
        """Tests error handling for missing/corrupt SAM Users keys and values."""
        plugin = sam_users.SAMUsersWindowsRegistryPlugin()

        # pylint: disable=protected-access
        # _ParseFValue missing and truncated.
        empty_user_key = dfwinreg_fake.FakeWinRegistryKey("000001F4")
        with self.assertRaises(errors.ParseError):
            plugin._ParseFValue(empty_user_key)

        bad_f_key = dfwinreg_fake.FakeWinRegistryKey("000001F4")
        bad_f_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "F", data=b"\x01\x02", data_type=dfwinreg_definitions.REG_BINARY
            )
        )
        with self.assertRaises(errors.ParseError):
            plugin._ParseFValue(bad_f_key)

        # _ParseVValueString with invalid UTF-16LE surrogate triggers warning.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        descriptor = type("Descriptor", (), {"offset": 0, "size": 2})()
        v_data = b"\x00" * 0xCC + b"\x00\xd8"
        decoded, corrupted = plugin._ParseVValueString(
            parser_mediator, v_data, descriptor
        )
        self.assertTrue(corrupted)
        self.assertIn("\\", decoded)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Missing Names subkey produces warning and returns.
        users_no_names = dfwinreg_fake.FakeWinRegistryKey("Users")
        storage_writer = self._ParseKeyWithPlugin(users_no_names, plugin)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Subkeys with missing F, missing V, and corrupt V produce warnings.
        users_key = dfwinreg_fake.FakeWinRegistryKey("Users")
        users_key.AddSubkey("Names", dfwinreg_fake.FakeWinRegistryKey("Names"))

        subkey_no_f = dfwinreg_fake.FakeWinRegistryKey("000001F4")
        users_key.AddSubkey("000001F4", subkey_no_f)

        valid_f_data = b"\x00" * 80
        subkey_no_v = dfwinreg_fake.FakeWinRegistryKey("000001F5")
        subkey_no_v.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "F", data=valid_f_data, data_type=dfwinreg_definitions.REG_BINARY
            )
        )
        users_key.AddSubkey("000001F5", subkey_no_v)

        subkey_bad_v = dfwinreg_fake.FakeWinRegistryKey("000001F6")
        subkey_bad_v.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "F", data=valid_f_data, data_type=dfwinreg_definitions.REG_BINARY
            )
        )
        subkey_bad_v.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "V",
                data=struct.pack("<I", 1),
                data_type=dfwinreg_definitions.REG_BINARY,
            )
        )
        users_key.AddSubkey("000001F6", subkey_bad_v)

        storage_writer = self._ParseKeyWithPlugin(users_key, plugin)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 3
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

        # Lowercase 'names' subkey is skipped without warning and matches username
        # case-insensitively.
        case_users_key = dfwinreg_fake.FakeWinRegistryKey("Users")
        lower_names = dfwinreg_fake.FakeWinRegistryKey("names")
        lower_names.AddSubkey(
            "alice",
            dfwinreg_fake.FakeWinRegistryKey(
                "alice", last_written_time=130000000000000000
            ),
        )
        case_users_key.AddSubkey("names", lower_names)

        user_key = dfwinreg_fake.FakeWinRegistryKey("000003E8")
        f_data = bytearray(80)
        struct.pack_into("<I", f_data, 48, 1000)
        user_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "F", data=bytes(f_data), data_type=dfwinreg_definitions.REG_BINARY
            )
        )
        username_bytes = "Alice".encode("utf-16-le")
        v_data = bytearray(0xCC + len(username_bytes))
        struct.pack_into("<III", v_data, 12, 0, len(username_bytes), 0)
        v_data[0xCC : 0xCC + len(username_bytes)] = username_bytes
        user_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "V", data=bytes(v_data), data_type=dfwinreg_definitions.REG_BINARY
            )
        )
        case_users_key.AddSubkey("000003E8", user_key)

        storage_writer = self._ParseKeyWithPlugin(case_users_key, plugin)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 0
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.username, "Alice")
        self.assertIsNotNone(event_data.last_written_time)


if __name__ == "__main__":
    unittest.main()
