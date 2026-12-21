#!/usr/bin/env python3
"""Tests for the Windows Registry file parser."""

import types
import unittest
from unittest import mock

from artifacts import reader as artifacts_reader
from artifacts import registry as artifacts_registry

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver
from dfwinreg import errors as dfwinreg_errors
from dfwinreg import regf as dfwinreg_regf
from dfwinreg import registry as dfwinreg_registry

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

    def testEdgeCasesAndErrorPaths(self):
        """Tests plugin filtering, duplicate paths, errors, AMCache, and abort."""
        parser = winreg_parser.WinRegistryParser()

        # _CanProcessKeyWithPlugin skips filters with key_paths.
        path_filter_obj = types.SimpleNamespace(
            key_paths=["HKEY_LOCAL_MACHINE\\Software"],
            Match=mock.MagicMock(return_value=True),
        )
        plugin_stub = types.SimpleNamespace(FILTERS=[path_filter_obj])
        self.assertFalse(parser._CanProcessKeyWithPlugin(mock.MagicMock(), plugin_stub))
        path_filter_obj.Match.assert_not_called()

        # EnablePlugins returns early when _plugin_classes is empty.
        with mock.patch.object(parser, "_plugin_classes", {}):
            parser.EnablePlugins(parser.ALL_PLUGINS)
            self.assertEqual(parser._plugins_per_name, {})

        # EnablePlugins logs warning and skips duplicate key_paths.
        class _DupPlugin1:
            NAME = "dup1"
            FILTERS = [types.SimpleNamespace(key_paths=["HKEY_LOCAL_MACHINE\\Dup"])]

        class _DupPlugin2:
            NAME = "dup2"
            FILTERS = [types.SimpleNamespace(key_paths=["HKEY_LOCAL_MACHINE\\Dup"])]

        with mock.patch.object(
            parser, "_plugin_classes", {"dup1": _DupPlugin1, "dup2": _DupPlugin2}
        ):
            parser.EnablePlugins(parser.ALL_PLUGINS)
            self.assertEqual(
                parser._plugins_per_key_path["hkey_local_machine\\dup"].NAME,
                "dup1",
            )

        # _ParseKeyWithPlugin catches WinRegistryValueError and emits warning.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        bad_plugin = types.SimpleNamespace(
            CONTEXT_KEYS={},
            UpdateChainAndProcess=mock.MagicMock(
                side_effect=dfwinreg_errors.WinRegistryValueError("bad value")
            ),
        )
        fake_key = types.SimpleNamespace(path="HKEY_LOCAL_MACHINE\\Bad")
        parser._ParseKeyWithPlugin(
            parser_mediator, mock.MagicMock(), fake_key, bad_plugin
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # _ParseRecurseKeys stops when parser_mediator.abort is True.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator.SignalAbort()
        root_key = mock.MagicMock(path="HKEY_LOCAL_MACHINE\\Root", number_of_subkeys=2)
        with mock.patch.object(parser, "_ParseKey"):
            parser._ParseRecurseKeys(parser_mediator, mock.MagicMock(), root_key)
        root_key.GetSubkeyByIndex.assert_not_called()

        # _ParseKeysFromFindSpecs stops when parser_mediator.abort is True.
        with mock.patch.object(
            winreg_parser.dfwinreg_registry_searcher.WinRegistrySearcher,
            "Find",
            return_value=["HKEY_LOCAL_MACHINE\\Sub"],
        ):
            with mock.patch.object(parser, "_ParseKey") as mock_parse_key:
                parser._ParseKeysFromFindSpecs(parser_mediator, mock.MagicMock(), [])
        mock_parse_key.assert_not_called()

        # ParseFileObject handles OSError when opening invalid regf file.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        bad_file = self._CreateFileObject("not_regf.hiv", b"not a registry file")
        parser.ParseFileObject(parser_mediator, bad_file)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # ParseFileObject AMCache root key path.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        amcache_root = mock.MagicMock(
            name="{11517b7c-e79d-4e20-961b-75a811715add}",
            path="\\",
            number_of_subkeys=0,
        )
        amcache_root.name = "{11517b7c-e79d-4e20-961b-75a811715add}"
        with (
            mock.patch.object(dfwinreg_regf.REGFWinRegistryFile, "Open"),
            mock.patch.object(
                dfwinreg_regf.REGFWinRegistryFile,
                "GetRootKey",
                return_value=amcache_root,
            ),
            mock.patch.object(dfwinreg_regf.REGFWinRegistryFile, "Close"),
            mock.patch.object(
                dfwinreg_registry.WinRegistry,
                "GetRegistryFileMapping",
                return_value="",
            ),
            mock.patch.object(parser, "_ParseRecurseKeys") as mock_recurse,
        ):
            parser.ParseFileObject(parser_mediator, bad_file)
        mock_recurse.assert_called_once()

        # ParseFileObject with incompatible artifact filters logs warning.
        parser = winreg_parser.WinRegistryParser()
        storage_writer = self._ParseFile(
            ["regf", "100_sub_keys.hiv"],
            parser,
            registry_find_specs=[mock.MagicMock()],
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

        # ParseFileObject catches OSError during parsing and produces warning.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        with (
            mock.patch.object(dfwinreg_regf.REGFWinRegistryFile, "Open"),
            mock.patch.object(dfwinreg_regf.REGFWinRegistryFile, "Close"),
            mock.patch.object(
                dfwinreg_registry.WinRegistry,
                "GetRegistryFileMapping",
                side_effect=OSError("mapping failure"),
            ),
        ):
            parser.ParseFileObject(parser_mediator, bad_file)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )


if __name__ == "__main__":
    unittest.main()
