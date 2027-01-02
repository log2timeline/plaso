#!/usr/bin/env python3
"""Tests for the PuTTY Windows Registry plugin."""

import unittest

from dfdatetime import filetime as dfdatetime_filetime
from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import errors as dfwinreg_errors
from dfwinreg import fake as dfwinreg_fake

from plaso.parsers.winreg_plugins import putty

from tests.parsers.winreg_plugins import test_lib


class PuTTYSessionsPluginTest(test_lib.RegistryPluginTestCase):
    """Tests for the PuTTY saved sessions Windows Registry plugin."""

    def _CreateSessionSubkey(self, name, date_time_string, offset, values):
        """Creates a PuTTY saved session Registry key for testing.

        Args:
          name (str): name of the Registry key.
          date_time_string (str): last written date and time of the Registry key.
          offset (int): offset of the Registry key.
          values (list[tuple[str, int, object]]): name, data type and data of
              the Registry values.

        Returns:
          dfwinreg.WinRegistryKey: a Windows Registry key.
        """
        filetime = dfdatetime_filetime.Filetime()
        filetime.CopyFromDateTimeString(date_time_string)
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            name, last_written_time=filetime.timestamp, offset=offset
        )
        for value_name, data_type, data in values:
            if data_type == dfwinreg_definitions.REG_SZ:
                value_data = data.encode("utf_16_le")
            else:
                value_data = data.to_bytes(4, "little")

            registry_value = dfwinreg_fake.FakeWinRegistryValue(
                value_name, data=value_data, data_type=data_type
            )
            registry_key.AddValue(registry_value)

        return registry_key

    def _CreateTestKey(self):
        """Creates PuTTY saved sessions Registry keys and values for testing.

        Returns:
          dfwinreg.WinRegistryKey: a Windows Registry key.
        """
        filetime = dfdatetime_filetime.Filetime()
        filetime.CopyFromDateTimeString("2026-10-20 08:12:44.123456")
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Sessions",
            key_path_prefix="HKEY_CURRENT_USER",
            last_written_time=filetime.timestamp,
            offset=1024,
            relative_key_path="Software\\SimonTatham\\PuTTY\\Sessions",
        )
        subkey = self._CreateSessionSubkey(
            "Default%20Settings",
            "2026-10-18 14:02:10.000000",
            1456,
            [
                ("HostName", dfwinreg_definitions.REG_SZ, ""),
                ("PortNumber", dfwinreg_definitions.REG_DWORD_LITTLE_ENDIAN, 22),
                ("Protocol", dfwinreg_definitions.REG_SZ, "ssh"),
                ("PublicKeyFile", dfwinreg_definitions.REG_SZ, ""),
                ("UserName", dfwinreg_definitions.REG_SZ, ""),
            ],
        )
        registry_key.AddSubkey(subkey.name, subkey)

        subkey = self._CreateSessionSubkey(
            "web%20server",
            "2026-10-20 08:12:44.123456",
            2048,
            [
                ("HostName", dfwinreg_definitions.REG_SZ, "192.168.1.10"),
                ("PortNumber", dfwinreg_definitions.REG_DWORD_LITTLE_ENDIAN, 2222),
                ("Protocol", dfwinreg_definitions.REG_SZ, "ssh"),
                (
                    "PublicKeyFile",
                    dfwinreg_definitions.REG_SZ,
                    "C:\\Users\\john\\Documents\\web.ppk",
                ),
                ("UserName", dfwinreg_definitions.REG_SZ, "admin"),
            ],
        )
        registry_key.AddSubkey(subkey.name, subkey)

        # Session that only defines a host name.
        subkey = self._CreateSessionSubkey(
            "minimal",
            "2026-10-21 17:45:03.000000",
            3072,
            [("HostName", dfwinreg_definitions.REG_SZ, "git.example.com")],
        )
        registry_key.AddSubkey(subkey.name, subkey)

        return registry_key

    def testFilters(self):
        """Tests the FILTERS class attribute."""
        plugin = putty.PuTTYSessionsPlugin()

        self._AssertFiltersOnKeyPath(
            plugin, "HKEY_CURRENT_USER", "Software\\SimonTatham\\PuTTY\\Sessions"
        )
        self._AssertNotFiltersOnKeyPath(plugin, "HKEY_LOCAL_MACHINE", "Bogus")

    def testProcess(self):
        """Tests the Process function."""
        registry_key = self._CreateTestKey()

        plugin = putty.PuTTYSessionsPlugin()
        storage_writer = self._ParseKeyWithPlugin(registry_key, plugin)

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

        expected_event_values = {
            "data_type": "windows:registry:putty:session",
            "key_path": (
                "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions\\"
                "Default%20Settings"
            ),
            "last_written_time": "2026-10-18T14:02:10.0000000+00:00",
            "port_number": 22,
            "protocol": "ssh",
            "public_key_file": None,
            "remote_hostname": None,
            "session_name": "Default Settings",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)
        self.assertFalse(getattr(event_data, "_corrupted"))

        expected_event_values = {
            "data_type": "windows:registry:putty:session",
            "key_path": (
                "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions\\"
                "web%20server"
            ),
            "last_written_time": "2026-10-20T08:12:44.1234560+00:00",
            "port_number": 2222,
            "protocol": "ssh",
            "public_key_file": "C:\\Users\\john\\Documents\\web.ppk",
            "remote_hostname": "192.168.1.10",
            "session_name": "web server",
            "username": "admin",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)
        self.assertFalse(getattr(event_data, "_corrupted"))

        expected_event_values = {
            "data_type": "windows:registry:putty:session",
            "key_path": (
                "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions\\minimal"
            ),
            "last_written_time": "2026-10-21T17:45:03.0000000+00:00",
            "port_number": None,
            "protocol": None,
            "public_key_file": None,
            "remote_hostname": "git.example.com",
            "session_name": "minimal",
            "username": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)
        self.assertFalse(getattr(event_data, "_corrupted"))

        expected_event_values = {
            "data_type": "windows:registry:key_value",
            "key_path": "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions",
            "last_written_time": "2026-10-20T08:12:44.1234560+00:00",
            "values": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithNonASCIISessionName(self):
        """Tests the Process function with a non-ASCII session name."""
        filetime = dfdatetime_filetime.Filetime()
        filetime.CopyFromDateTimeString("2026-10-20 08:12:44.123456")
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Sessions",
            key_path_prefix="HKEY_CURRENT_USER",
            last_written_time=filetime.timestamp,
            offset=1024,
            relative_key_path="Software\\SimonTatham\\PuTTY\\Sessions",
        )
        # typos:disable
        subkey = self._CreateSessionSubkey(
            "caf%E9",
            "2026-10-20 08:12:44.123456",
            2048,
            [("HostName", dfwinreg_definitions.REG_SZ, "git.example.com")],
        )
        # typos:enable

        registry_key.AddSubkey(subkey.name, subkey)

        plugin = putty.PuTTYSessionsPlugin()
        storage_writer = self._ParseKeyWithPlugin(registry_key, plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        # typos:disable
        expected_event_values = {
            "data_type": "windows:registry:putty:session",
            "key_path": (
                "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions\\caf%E9"
            ),
            "remote_hostname": "git.example.com",
            "session_name": "caf\u00e9",
        }
        # typos:enable

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithoutSessions(self):
        """Tests the Process function on a key without saved sessions."""
        filetime = dfdatetime_filetime.Filetime()
        filetime.CopyFromDateTimeString("2026-10-22 11:30:15.000000")
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Sessions",
            key_path_prefix="HKEY_CURRENT_USER",
            last_written_time=filetime.timestamp,
            offset=1024,
            relative_key_path="Software\\SimonTatham\\PuTTY\\Sessions",
        )
        plugin = putty.PuTTYSessionsPlugin()
        storage_writer = self._ParseKeyWithPlugin(registry_key, plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        expected_event_values = {
            "data_type": "windows:registry:key_value",
            "key_path": "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions",
            "last_written_time": "2026-10-22T11:30:15.0000000+00:00",
            "values": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithUnsupportedValueDataType(self):
        """Tests the Process function with values of an unsupported data type."""
        filetime = dfdatetime_filetime.Filetime()
        filetime.CopyFromDateTimeString("2026-10-20 08:12:44.123456")
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Sessions",
            key_path_prefix="HKEY_CURRENT_USER",
            last_written_time=filetime.timestamp,
            offset=1024,
            relative_key_path="Software\\SimonTatham\\PuTTY\\Sessions",
        )
        subkey = self._CreateSessionSubkey(
            "server",
            "2026-10-20 08:12:44.123456",
            2048,
            [
                ("HostName", dfwinreg_definitions.REG_DWORD_LITTLE_ENDIAN, 1),
                ("PortNumber", dfwinreg_definitions.REG_SZ, "22"),
                ("Protocol", dfwinreg_definitions.REG_SZ, "ssh"),
            ],
        )
        registry_key.AddSubkey(subkey.name, subkey)

        plugin = putty.PuTTYSessionsPlugin()
        storage_writer = self._ParseKeyWithPlugin(registry_key, plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        extraction_warnings = list(
            storage_writer.GetAttributeContainers("extraction_warning")
        )
        self.assertEqual(len(extraction_warnings), 2)

        expected_message = (
            "unsupported data type of value: PortNumber in key: "
            "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions\\server, "
            "expected integer"
        )
        self.assertEqual(extraction_warnings[0].message, expected_message)

        expected_message = (
            "unsupported data type of value: HostName in key: "
            "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions\\server, "
            "expected string"
        )
        self.assertEqual(extraction_warnings[1].message, expected_message)

        expected_event_values = {
            "data_type": "windows:registry:putty:session",
            "port_number": None,
            "protocol": "ssh",
            "remote_hostname": None,
            "session_name": "server",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)
        self.assertTrue(getattr(event_data, "_corrupted"))

    def testProcessWithUnreadableValueData(self):
        """Tests Process when value data cannot be read as an object."""

        class _UnreadableWinRegistryValue(dfwinreg_fake.FakeWinRegistryValue):
            """Fake Windows Registry value that raises WinRegistryValueError."""

            def GetDataAsObject(self):
                """Raises WinRegistryValueError to simulate corrupt data."""
                raise dfwinreg_errors.WinRegistryValueError("corrupt integer data")

        filetime = dfdatetime_filetime.Filetime()
        filetime.CopyFromDateTimeString("2026-10-20 08:12:44.123456")
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Sessions",
            key_path_prefix="HKEY_CURRENT_USER",
            last_written_time=filetime.timestamp,
            offset=1024,
            relative_key_path="Software\\SimonTatham\\PuTTY\\Sessions",
        )
        corrupt_subkey = dfwinreg_fake.FakeWinRegistryKey(
            "corrupt", last_written_time=filetime.timestamp, offset=2048
        )
        corrupt_subkey.AddValue(
            _UnreadableWinRegistryValue(
                "PortNumber",
                data=b"\x16\x00",
                data_type=dfwinreg_definitions.REG_DWORD_LITTLE_ENDIAN,
            )
        )
        corrupt_subkey.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "HostName",
                data=b"\x00",
                data_type=dfwinreg_definitions.REG_SZ,
            )
        )
        corrupt_subkey.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "Protocol",
                data="ssh".encode("utf_16_le"),
                data_type=dfwinreg_definitions.REG_SZ,
            )
        )
        registry_key.AddSubkey(corrupt_subkey.name, corrupt_subkey)

        valid_subkey = self._CreateSessionSubkey(
            "valid",
            "2026-10-21 17:45:03.000000",
            3072,
            [
                ("HostName", dfwinreg_definitions.REG_SZ, "git.example.com"),
                ("PortNumber", dfwinreg_definitions.REG_DWORD_LITTLE_ENDIAN, 22),
            ],
        )
        registry_key.AddSubkey(valid_subkey.name, valid_subkey)

        plugin = putty.PuTTYSessionsPlugin()
        storage_writer = self._ParseKeyWithPlugin(registry_key, plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 3)

        extraction_warnings = list(
            storage_writer.GetAttributeContainers("extraction_warning")
        )
        self.assertEqual(len(extraction_warnings), 2)
        self.assertIn(
            "unable to retrieve data of value: PortNumber in key: "
            "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions\\corrupt",
            extraction_warnings[0].message,
        )
        self.assertIn(
            "unable to retrieve data of value: HostName in key: "
            "HKEY_CURRENT_USER\\Software\\SimonTatham\\PuTTY\\Sessions\\corrupt",
            extraction_warnings[1].message,
        )
        expected_event_values = {
            "data_type": "windows:registry:putty:session",
            "port_number": None,
            "protocol": "ssh",
            "remote_hostname": None,
            "session_name": "corrupt",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)
        self.assertTrue(getattr(event_data, "_corrupted"))

        expected_event_values = {
            "data_type": "windows:registry:putty:session",
            "port_number": 22,
            "remote_hostname": "git.example.com",
            "session_name": "valid",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)
        self.assertFalse(getattr(event_data, "_corrupted"))


if __name__ == "__main__":
    unittest.main()
