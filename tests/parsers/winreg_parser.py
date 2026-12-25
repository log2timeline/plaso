#!/usr/bin/env python3
"""Tests for the Windows Registry file parser."""

import unittest

from unittest import mock

from artifacts import reader as artifacts_reader
from artifacts import registry as artifacts_registry

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver

from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import fake as dfwinreg_fake

from plaso.containers import events
from plaso.engine import artifact_filters
from plaso.parsers import winreg_parser

# Register all plugins.
from plaso.parsers import winreg_plugins  # pylint: disable=unused-import

from tests.parsers import test_lib


class WinRegistryParserTest(test_lib.ParserTestCase):
    """Tests for the Windows Registry file parser."""

    # pylint: disable=protected-access

    def _GetParserChainOfPlugin(self, plugin_name):
        """Determines the parser chain of a parser plugin.

        Args:
          plugin_name (str): name of the parser plugin.

        Return:
          str: parser chain of the parser plugin.
        """
        return f"winreg/{plugin_name:s}"

    def _CreateTestKey(self, key_path, value_names):
        """Creates a Windows Registry key for testing.

        Args:
          key_path (str): Windows Registry key path.
          value_names (list[str]): names of the values.

        Returns:
          dfwinreg.WinRegistryKey: Windows Registry key.
        """
        _, _, name = key_path.rpartition("\\")
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            name, key_path_prefix="HKEY_LOCAL_MACHINE", relative_key_path=key_path
        )
        for value_name in value_names:
            registry_key.AddValue(
                dfwinreg_fake.FakeWinRegistryValue(
                    value_name,
                    data=b"\x01\x00\x00\x00",
                    data_type=dfwinreg_definitions.REG_DWORD,
                )
            )
        return registry_key

    def _GetMatchingPluginName(self, parser, registry_key):
        """Determines the name of the plugin a key is parsed with.

        Args:
          parser (WinRegistryParser): Windows Registry parser.
          registry_key (dfwinreg.WinRegistryKey): Windows Registry key.

        Returns:
          str: name of the plugin.
        """
        parser_mediator = self._CreateParserMediator(self._CreateStorageWriter())
        with mock.patch.object(parser, "_ParseKeyWithPlugin") as mock_method:
            parser._ParseKey(parser_mediator, None, registry_key)

        return mock_method.call_args[0][3].NAME

    def testCanProcessKeyWithPlugin(self):
        """Tests the _CanProcessKeyWithPlugin function."""
        parser = winreg_parser.WinRegistryParser()
        parser.EnablePlugins(["windows_services"])
        plugin = parser._plugins_per_name["windows_services"]

        value_names = frozenset(["ErrorControl", "Start", "Type"])
        registry_key = self._CreateTestKey("\\System\\Test", value_names)
        self.assertTrue(
            parser._CanProcessKeyWithPlugin(registry_key, plugin, value_names)
        )

        value_names = frozenset(["Start"])
        registry_key = self._CreateTestKey("\\System\\Test", value_names)
        self.assertFalse(
            parser._CanProcessKeyWithPlugin(registry_key, plugin, value_names)
        )

    def testEnablePlugins(self):
        """Tests the EnablePlugins function."""
        parser = winreg_parser.WinRegistryParser()

        number_of_plugins = len(parser._plugin_classes)

        parser.EnablePlugins([])
        self.assertEqual(len(parser._plugins_per_name), 0)

        parser.EnablePlugins(parser.ALL_PLUGINS)
        # Extract 1 for the default plugin.
        self.assertEqual(len(parser._plugins_per_name), number_of_plugins - 1)

        parser.EnablePlugins(["appcompatcache"])
        self.assertEqual(len(parser._plugins_per_name), 1)

    def testParseKey(self):
        """Tests the _ParseKey function."""
        parser = winreg_parser.WinRegistryParser()
        parser.EnablePlugins(parser.ALL_PLUGINS)

        # Test with a plugin that defines a key path, with different case and
        # a specific control set.
        registry_key = self._CreateTestKey(
            "\\SYSTEM\\ControlSet001\\Control\\TimeZoneInformation", []
        )
        plugin_name = self._GetMatchingPluginName(parser, registry_key)
        self.assertEqual(plugin_name, "windows_timezone")

        # Test with a sub key of a key path defined by a plugin.
        registry_key = self._CreateTestKey(
            "\\System\\ControlSet001\\Control\\TimeZoneInformation\\Sub", []
        )
        plugin_name = self._GetMatchingPluginName(parser, registry_key)
        self.assertEqual(plugin_name, "winreg_default")

        # Test with plugins that define value names.
        registry_key = self._CreateTestKey("\\Software\\Test", ["Start", "Type"])
        plugin_name = self._GetMatchingPluginName(parser, registry_key)
        self.assertEqual(plugin_name, "windows_services")

        registry_key = self._CreateTestKey("\\Software\\Test", ["a", "MRUList"])
        plugin_name = self._GetMatchingPluginName(parser, registry_key)
        self.assertEqual(plugin_name, "mrulist_string")

        # Test with a key for which a filter ignores the key path.
        registry_key = self._CreateTestKey(
            "\\Software\\Explorer\\DesktopStreamMRU", ["a", "MRUList"]
        )
        plugin_name = self._GetMatchingPluginName(parser, registry_key)
        self.assertEqual(plugin_name, "winreg_default")

    def testParseKeyEnumeratesValuesOnce(self):
        """Tests the _ParseKey function enumerates the values of a key once."""
        parser = winreg_parser.WinRegistryParser()
        parser.EnablePlugins(parser.ALL_PLUGINS)

        registry_key = self._CreateTestKey("\\Software\\Test", ["Value"])
        with mock.patch.object(
            registry_key, "GetValues", wraps=registry_key.GetValues
        ) as mock_method:
            self._GetMatchingPluginName(parser, registry_key)

        self.assertEqual(mock_method.call_count, 1)

    def testParse(self):
        """Test the parse function on a Windows NT Registry file."""
        parser = winreg_parser.WinRegistryParser()
        storage_writer = self._ParseFile(["regf", "100_sub_keys.hiv"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 101)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseCorruptionInSubKeyList(self):
        """Test the parse function on a corrupted Windows NT Registry file."""
        parser = winreg_parser.WinRegistryParser()
        storage_writer = self._ParseFile(["regf", "corrupt_sub_key_list.hiv"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 100)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseNTUserDat(self):
        """Tests the Parse function on a NTUSER.DAT file."""
        parser = winreg_parser.WinRegistryParser()
        parser.EnablePlugins(parser.ALL_PLUGINS)
        storage_writer = self._ParseFile(["NTUSER.DAT"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1190)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseNTUserDatWithTypedURLsTime(self):
        """Tests the Parse function on a NTUSER.DAT file with TypedURLsTime."""
        parser = winreg_parser.WinRegistryParser()
        parser.EnablePlugins(parser.ALL_PLUGINS)
        storage_writer = self._ParseFile(["regf", "NTUSER.DAT"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1620)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseNoRootKey(self):
        """Test the parse function on a Registry file with no root key."""
        parser = winreg_parser.WinRegistryParser()
        storage_writer = self._ParseFile(["ntuser.dat.LOG"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseSystem(self):
        """Tests the Parse function on a SYSTEM file."""
        parser = winreg_parser.WinRegistryParser()
        parser.EnablePlugins(parser.ALL_PLUGINS)
        storage_writer = self._ParseFile(["SYSTEM"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 31432)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseSystemWithArtifactFilters(self):
        """Tests the Parse function on a SYSTEM file with artifact filters."""
        artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(artifacts_path)

        parser = winreg_parser.WinRegistryParser()
        parser.EnablePlugins(parser.ALL_PLUGINS)

        artifact_filter_names = ["TestRegistryKey", "TestRegistryValue"]
        registry = artifacts_registry.ArtifactDefinitionsRegistry()
        reader = artifacts_reader.YamlArtifactsReader()

        registry.ReadFromDirectory(reader, artifacts_path)

        artifacts_filters_helper = artifact_filters.ArtifactDefinitionsFiltersHelper(
            registry
        )

        artifacts_filters_helper.BuildFindSpecs(artifact_filter_names)

        storage_writer = self._ParseFile(
            ["SYSTEM"],
            parser,
            registry_find_specs=artifacts_filters_helper.registry_find_specs,
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 3535)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseSystemWithBinaryValues(self):
        """Tests the Parse function on a SYSTEM file with binary values."""
        test_file_path = self._GetTestFilePath(["SYSTEM"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        parser = winreg_parser.WinRegistryParser()
        parser.EnablePlugins(parser.ALL_PLUGINS)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)
        parser_mediator.SetFileEntry(file_entry)

        parser_mediator.SetExtractWinRegBinaryValues(True)

        event_data_stream = events.EventDataStream()
        event_data_stream.path_spec = file_entry.path_spec
        parser_mediator.ProduceEventDataStream(event_data_stream)

        file_object = file_entry.GetFileObject()
        parser.Parse(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 31432)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)


if __name__ == "__main__":
    unittest.main()
