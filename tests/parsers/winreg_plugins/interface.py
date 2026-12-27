#!/usr/bin/env python3
"""Tests for the Windows Registry plugin interface."""

import struct
import unittest

from dfdatetime import filetime as dfdatetime_filetime
from dfdatetime import semantic_time as dfdatetime_semantic_time
from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import errors as dfwinreg_errors
from dfwinreg import fake as dfwinreg_fake

from plaso.containers import sessions
from plaso.lib import errors
from plaso.parsers.winreg_plugins import interface
from plaso.storage.fake import writer as fake_writer

from tests.parsers.winreg_plugins import test_lib


class BaseWindowsRegistryKeyFilterTest(test_lib.RegistryPluginTestCase):
    """Tests for the Windows Registry key filter interface."""

    def testKeyPaths(self):
        """Tests the key_paths property."""
        path_filter = interface.BaseWindowsRegistryKeyFilter()
        self.assertEqual(path_filter.key_paths, [])


class WindowsRegistryKeyPathFilterTest(test_lib.RegistryPluginTestCase):
    """Tests for the Windows Registry key path filter."""

    def testInitialize(self):
        """Tests the __init__ function."""
        path_filter = interface.WindowsRegistryKeyPathFilter(
            "HKEY_LOCAL_MACHINE\\System"
        )
        self.assertIsNotNone(path_filter)

    def testKeyPaths(self):
        """Tests the key_paths property."""
        path_filter = interface.WindowsRegistryKeyPathFilter(
            "HKEY_LOCAL_MACHINE\\System"
        )
        self.assertEqual(path_filter.key_paths, ["HKEY_LOCAL_MACHINE\\System"])

        path_filter = interface.WindowsRegistryKeyPathFilter(
            "HKEY_CURRENT_USER\\Software\\Microsoft"
        )
        self.assertEqual(
            path_filter.key_paths,
            [
                "HKEY_CURRENT_USER\\Software\\Microsoft",
                "HKEY_CURRENT_USER\\Software\\Wow6432Node\\Microsoft",
            ],
        )

    def testMatch(self):
        """Tests the Match function."""
        path_filter = interface.WindowsRegistryKeyPathFilter(
            "HKEY_LOCAL_MACHINE\\System"
        )

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "System", key_path_prefix="HKEY_LOCAL_MACHINE\\System", relative_key_path=""
        )

        result = path_filter.Match(registry_key)
        self.assertTrue(result)

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Select",
            key_path_prefix="HKEY_LOCAL_MACHINE\\System",
            relative_key_path="Select",
        )

        result = path_filter.Match(registry_key)
        self.assertFalse(result)

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Software",
            key_path_prefix="HKEY_LOCAL_MACHINE\\Software",
            relative_key_path="",
        )

        result = path_filter.Match(registry_key)
        self.assertFalse(result)


class WindowsRegistryKeyPathPrefixFilterTest(test_lib.RegistryPluginTestCase):
    """Tests for Windows Registry key path prefix filter."""

    def testInitialize(self):
        """Tests the __init__ function."""
        path_filter = interface.WindowsRegistryKeyPathPrefixFilter(
            "HKEY_LOCAL_MACHINE\\System"
        )
        self.assertIsNotNone(path_filter)

    def testKeyPaths(self):
        """Tests the key_paths property."""
        path_filter = interface.WindowsRegistryKeyPathPrefixFilter(
            "HKEY_LOCAL_MACHINE\\System"
        )
        self.assertEqual(path_filter.key_paths, [])

    def testMatch(self):
        """Tests the Match function."""
        path_filter = interface.WindowsRegistryKeyPathPrefixFilter(
            "HKEY_LOCAL_MACHINE\\System"
        )

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "System", key_path_prefix="HKEY_LOCAL_MACHINE\\System", relative_key_path=""
        )

        result = path_filter.Match(registry_key)
        self.assertTrue(result)

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Select",
            key_path_prefix="HKEY_LOCAL_MACHINE\\System",
            relative_key_path="Select",
        )

        result = path_filter.Match(registry_key)
        self.assertTrue(result)

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Software",
            key_path_prefix="HKEY_LOCAL_MACHINE\\Software",
            relative_key_path="",
        )

        result = path_filter.Match(registry_key)
        self.assertFalse(result)


class WindowsRegistryKeyPathSuffixFilterTest(test_lib.RegistryPluginTestCase):
    """Tests for Windows Registry key path suffix filter."""

    def testInitialize(self):
        """Tests the __init__ function."""
        path_filter = interface.WindowsRegistryKeyPathSuffixFilter("Windows\\Explorer")
        self.assertIsNotNone(path_filter)

    def testKeyPaths(self):
        """Tests the key_paths property."""
        path_filter = interface.WindowsRegistryKeyPathSuffixFilter("Windows\\Explorer")
        self.assertEqual(path_filter.key_paths, [])

    def testMatch(self):
        """Tests the Match function."""
        path_filter = interface.WindowsRegistryKeyPathSuffixFilter("Windows\\Explorer")

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Explorer",
            key_path_prefix="HKEY_LOCAL_MACHINE\\Software",
            relative_key_path="Windows\\Explorer",
        )

        result = path_filter.Match(registry_key)
        self.assertTrue(result)

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Windows",
            key_path_prefix="HKEY_LOCAL_MACHINE\\Software",
            relative_key_path="Windows",
        )

        result = path_filter.Match(registry_key)
        self.assertFalse(result)

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Explorer",
            key_path_prefix="HKEY_LOCAL_MACHINE\\Software",
            relative_key_path="Windows\\Explorer\\Zones",
        )

        result = path_filter.Match(registry_key)
        self.assertFalse(result)


class WindowsRegistryKeyWithValuesFilterTest(test_lib.RegistryPluginTestCase):
    """Tests for Windows Registry key with values filter."""

    def testInitialize(self):
        """Tests the __init__ function."""
        path_filter = interface.WindowsRegistryKeyWithValuesFilter(("a", "MRUList"))
        self.assertIsNotNone(path_filter)

    def testKeyPaths(self):
        """Tests the key_paths property."""
        path_filter = interface.WindowsRegistryKeyWithValuesFilter(("a", "MRUList"))
        self.assertEqual(path_filter.key_paths, [])

    def testMatch(self):
        """Tests the Match function."""
        path_filter = interface.WindowsRegistryKeyWithValuesFilter(("a", "MRUList"))

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Explorer",
            key_path_prefix="HKEY_LOCAL_MACHINE\\Software",
            relative_key_path="Windows\\MRU",
        )

        result = path_filter.Match(registry_key)
        self.assertFalse(result)

        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "MRUList", data_type=dfwinreg_definitions.REG_BINARY
        )
        registry_key.AddValue(registry_value)

        result = path_filter.Match(registry_key)
        self.assertFalse(result)

        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "a", data_type=dfwinreg_definitions.REG_SZ
        )
        registry_key.AddValue(registry_value)

        result = path_filter.Match(registry_key)
        self.assertTrue(result)

        # Matching is case-insensitive.
        lower_filter = interface.WindowsRegistryKeyWithValuesFilter(("A", "mrulist"))
        self.assertTrue(lower_filter.Match(registry_key))


class WindowsRegistryPluginTest(test_lib.RegistryPluginTestCase):
    """Tests for the Windows Registry plugin interface."""

    # pylint: disable=protected-access

    def testGetValuesFromKey(self):
        """Tests the _GetValuesFromKey function."""
        session = sessions.Session()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        parser_mediator = self._CreateParserMediator(session, storage_writer)

        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Explorer",
            key_path_prefix="HKEY_LOCAL_MACHINE\\Software",
            relative_key_path="Windows\\MRU",
        )

        value_data = b"a\x00"
        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "MRUList", data=value_data, data_type=dfwinreg_definitions.REG_BINARY
        )
        registry_key.AddValue(registry_value)

        value_data = b"o\x00n\x00e\x00"
        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "a", data=value_data, data_type=dfwinreg_definitions.REG_SZ
        )
        registry_key.AddValue(registry_value)

        plugin = interface.WindowsRegistryPlugin()

        expected_value_tuples = [
            ("MRUList", "REG_BINARY", "(2 bytes)"),
            ("a", "REG_SZ", "one"),
        ]

        value_tuples = plugin._GetValuesFromKey(parser_mediator, registry_key)
        self.assertEqual(sorted(value_tuples), expected_value_tuples)

        # _GetValueData catches WinRegistryValueError and emits a warning.
        class _BrokenValue:
            """Fake Registry value whose .data property raises."""

            name = "Broken"

            @property
            def data(self):
                """Raises WinRegistryValueError."""
                raise dfwinreg_errors.WinRegistryValueError("corrupt")

        test_storage_writer = self._CreateStorageWriter()
        test_parser_mediator = self._CreateParserMediator(test_storage_writer)
        self.assertIsNone(
            plugin._GetValueData(test_parser_mediator, registry_key, _BrokenValue())
        )
        self.assertEqual(
            test_storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # _ParseFiletime handles valid, zero, and truncated byte streams.
        self.assertIsInstance(
            plugin._ParseFiletime(struct.pack("<Q", 0)),
            dfdatetime_semantic_time.NotSet,
        )
        self.assertIsInstance(
            plugin._ParseFiletime(struct.pack("<Q", 130000000000000000)),
            dfdatetime_filetime.Filetime,
        )
        with self.assertRaises(errors.ParseError):
            plugin._ParseFiletime(b"\x01\x02")


if __name__ == "__main__":
    unittest.main()
