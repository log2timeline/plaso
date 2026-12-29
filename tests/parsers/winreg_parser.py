#!/usr/bin/env python3
"""Tests for the Windows Registry file parser."""

import contextlib
import gzip
import os
import struct
import types
import unittest

from artifacts import reader as artifacts_reader
from artifacts import registry as artifacts_registry

from dfvfs.helpers import fake_file_system_builder
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.lib import errors as dfvfs_errors
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import context as dfvfs_context
from dfvfs.resolver import resolver as path_spec_resolver
from dfvfs.vfs import fake_file_system
from dfwinreg import errors as dfwinreg_errors
from dfwinreg import regf as dfwinreg_regf
from dfwinreg import registry as dfwinreg_registry

from plaso.containers import events
from plaso.engine import artifact_filters
from plaso.parsers import winreg_parser

# Register all plugins.
from plaso.parsers import winreg_plugins  # pylint: disable=unused-import

from tests import test_lib as shared_test_lib
from tests.parsers import test_lib


@contextlib.contextmanager
def _PatchAttribute(target, attribute_name, value):
    """Temporarily replaces an attribute on a target object.

    Args:
      target (object): object whose attribute should be replaced.
      attribute_name (str): name of the attribute to replace.
      value (object): replacement value.
    """
    target_dict = getattr(target, "__dict__", {})
    has_own_attribute = attribute_name in target_dict
    if has_own_attribute:
        original_value = target_dict[attribute_name]
    else:
        original_value = None
    setattr(target, attribute_name, value)
    try:
        yield
    finally:
        if has_own_attribute:
            setattr(target, attribute_name, original_value)
        else:
            delattr(target, attribute_name)


class _DamagedFakeFileSystem(fake_file_system.FakeFileSystem):
    """Fake file system of which the directories cannot be read."""

    def GetFileEntryByPathSpec(self, path_spec):
        """Raises BackEndError to simulate a damaged directory."""
        raise dfvfs_errors.BackEndError("damaged directory")


class WinRegistryParserTest(test_lib.ParserTestCase):
    """Tests for the Windows Registry file parser."""

    # pylint: disable=protected-access

    def _CheckParseDirtyFileEntry(self, file_entry, expected_file_names):
        """Checks the result of parsing a file entry of the dirty.hiv test file.

        Args:
          file_entry (dfvfs.FileEntry): file entry.
          expected_file_names (list[str]): expected names of the transaction log
              files in the warning.
        """
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        parser = winreg_parser.WinRegistryParser()
        parser.Parse(parser_mediator, file_entry.GetFileObject())

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 12)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        expected_message = (
            "Windows Registry file is dirty (primary sequence number: 2, "
            "secondary sequence number: 1), transaction logs were not "
            "applied and recent changes may be missing"
        )
        if expected_file_names:
            file_names = ", ".join(expected_file_names)
            expected_message = (
                f"{expected_message:s}, transaction log files: {file_names:s}"
            )

        extraction_warning = storage_writer.GetAttributeContainerByIndex(
            "extraction_warning", 0
        )
        self.assertEqual(extraction_warning.message, expected_message)

    def _ReadDirtyFileData(self):
        """Reads the data of the dirty.hiv test file.

        Returns:
          bytes: data of the test file.
        """
        test_file_path = self._GetTestFilePath(["regf", "dirty.hiv"])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            return file_object.read()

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

    def testParseDirty(self):
        """Tests the Parse function on a dirty Windows NT Registry file."""
        parser = winreg_parser.WinRegistryParser()
        storage_writer = self._ParseFile(["regf", "dirty.hiv"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 12)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        extraction_warning = storage_writer.GetAttributeContainerByIndex(
            "extraction_warning", 0
        )
        self.assertEqual(
            extraction_warning.message,
            (
                "Windows Registry file is dirty (primary sequence number: 2, "
                "secondary sequence number: 1), transaction logs were not "
                "applied and recent changes may be missing"
            ),
        )

    def testParseDirtyWithDamagedDirectory(self):
        """Tests the Parse function on a dirty file in a damaged directory."""
        file_system = _DamagedFakeFileSystem(
            dfvfs_context.Context(),
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/"
            ),
        )
        file_system.AddFileEntry("/dirty.hiv", file_data=self._ReadDirtyFileData())

        file_entry = file_system.GetFileEntryByPath("/dirty.hiv")
        self._CheckParseDirtyFileEntry(file_entry, [])

    def testParseDirtyWithTransactionLogFile(self):
        """Tests the Parse function on a dirty file with a transaction log file."""
        file_data = self._ReadDirtyFileData()

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/dirty.hiv", file_data)
        file_system_builder.AddFile("/dirty.hiv.LOG1", b"")

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/dirty.hiv")
        self._CheckParseDirtyFileEntry(file_entry, ["dirty.hiv.LOG1"])

        # Test with names of which the case differs.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/Users/test/ntuser.dat.LOG2", b"")
        file_system_builder.AddFile("/Users/test/ntuser.dat.LOG1", b"")
        file_system_builder.AddFile("/Users/test/ntuser.dat.LOG", b"")
        file_system_builder.AddFile("/Users/test/UsrClass.dat.LOG1", b"")
        file_system_builder.AddFile("/Users/test/NTUSER.DAT", file_data)

        file_entry = file_system_builder.file_system.GetFileEntryByPath(
            "/Users/test/NTUSER.DAT"
        )
        self._CheckParseDirtyFileEntry(
            file_entry, ["ntuser.dat.LOG", "ntuser.dat.LOG1", "ntuser.dat.LOG2"]
        )

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/SYSTEM", file_data)
        file_system_builder.AddFile("/system.log1", b"")

        file_entry = file_system_builder.file_system.GetFileEntryByPath("/SYSTEM")
        self._CheckParseDirtyFileEntry(file_entry, ["system.log1"])

    def testParseDirtyWithTransactionLogFileType(self):
        """Tests the Parse function on a file with a transaction log file type."""
        parser = winreg_parser.WinRegistryParser()

        for file_type in (1, 6):
            file_data = bytearray(self._ReadDirtyFileData())
            file_data[28:32] = file_type.to_bytes(4, "little")

            # Update the checksum, which is a XOR of the preceding 32-bit values.
            checksum = 0
            for value in struct.unpack("<127I", file_data[:508]):
                checksum ^= value
            file_data[508:512] = checksum.to_bytes(4, "little")

            # The file header of a file of type 1 is followed by a dirty vector.
            file_data[512:516] = b"DIRT"

            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)
            file_object = self._CreateFileObject("dirty.hiv.LOG1", bytes(file_data))

            parser.Parse(parser_mediator, file_object)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

    def testParseDirtyWithoutParent(self):
        """Tests the Parse function on a dirty file without a parent directory."""
        with shared_test_lib.TempDirectory() as temp_directory:
            path = os.path.join(temp_directory, "dirty.hiv.gz")
            with gzip.open(path, "wb") as file_object:
                file_object.write(self._ReadDirtyFileData())

            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=path
            )
            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_GZIP, parent=path_spec
            )
            file_entry = path_spec_resolver.Resolver.OpenFileEntry(
                path_spec, resolver_context=dfvfs_context.Context()
            )
            self._CheckParseDirtyFileEntry(file_entry, [])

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

        def _NoOp(*unused_args, **unused_kwargs):
            """No-op helper for patching."""

        # _CanProcessKeyWithPlugin skips filters with key_paths.
        match_calls = []

        def _Match(registry_key):
            match_calls.append(registry_key)
            return True

        path_filter_obj = types.SimpleNamespace(
            key_paths=["HKEY_LOCAL_MACHINE\\Software"],
            Match=_Match,
        )
        plugin_stub = types.SimpleNamespace(FILTERS=[path_filter_obj])
        self.assertFalse(
            parser._CanProcessKeyWithPlugin(types.SimpleNamespace(), plugin_stub)
        )
        self.assertEqual(match_calls, [])

        # EnablePlugins returns early when _plugin_classes is empty.
        with _PatchAttribute(parser, "_plugin_classes", {}):
            parser.EnablePlugins(parser.ALL_PLUGINS)
            self.assertEqual(parser._plugins_per_name, {})

        # EnablePlugins logs warning and skips duplicate key_paths.
        class _DupPlugin1:
            NAME = "dup1"
            FILTERS = [types.SimpleNamespace(key_paths=["HKEY_LOCAL_MACHINE\\Dup"])]

        class _DupPlugin2:
            NAME = "dup2"
            FILTERS = [types.SimpleNamespace(key_paths=["HKEY_LOCAL_MACHINE\\Dup"])]

        with _PatchAttribute(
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

        def _RaiseValueError(unused_mediator, unused_key, **unused_kwargs):
            raise dfwinreg_errors.WinRegistryValueError("bad value")

        bad_plugin = types.SimpleNamespace(
            CONTEXT_KEYS={},
            UpdateChainAndProcess=_RaiseValueError,
        )
        fake_key = types.SimpleNamespace(path="HKEY_LOCAL_MACHINE\\Bad")
        parser._ParseKeyWithPlugin(
            parser_mediator, types.SimpleNamespace(), fake_key, bad_plugin
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # _ParseRecurseKeys stops when parser_mediator.abort is True.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator.SignalAbort()
        subkey_calls = []

        def _GetSubkeyByIndex(index):
            subkey_calls.append(index)

        root_key = types.SimpleNamespace(
            path="HKEY_LOCAL_MACHINE\\Root",
            number_of_subkeys=2,
            GetSubkeyByIndex=_GetSubkeyByIndex,
        )
        with _PatchAttribute(parser, "_ParseKey", _NoOp):
            parser._ParseRecurseKeys(parser_mediator, types.SimpleNamespace(), root_key)
        self.assertEqual(subkey_calls, [])

        # _ParseKeysFromFindSpecs stops when parser_mediator.abort is True.
        parse_key_calls = []

        def _RecordParseKey(*args, **kwargs):
            parse_key_calls.append((args, kwargs))

        def _FakeFind(unused_self, **unused_kwargs):
            return ["HKEY_LOCAL_MACHINE\\Sub"]

        with (
            _PatchAttribute(
                winreg_parser.dfwinreg_registry_searcher.WinRegistrySearcher,
                "Find",
                _FakeFind,
            ),
            _PatchAttribute(parser, "_ParseKey", _RecordParseKey),
        ):
            parser._ParseKeysFromFindSpecs(parser_mediator, types.SimpleNamespace(), [])
        self.assertEqual(parse_key_calls, [])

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
        amcache_root = types.SimpleNamespace(
            name="{11517b7c-e79d-4e20-961b-75a811715add}",
            path="\\",
            number_of_subkeys=0,
        )
        recurse_calls = []

        def _RecordRecurseKeys(*args, **kwargs):
            recurse_calls.append((args, kwargs))

        def _GetAmcacheRootKey(unused_self):
            return amcache_root

        def _GetEmptyMapping(unused_self, unused_file):
            return ""

        with (
            _PatchAttribute(dfwinreg_regf.REGFWinRegistryFile, "Open", _NoOp),
            _PatchAttribute(
                dfwinreg_regf.REGFWinRegistryFile,
                "GetRootKey",
                _GetAmcacheRootKey,
            ),
            _PatchAttribute(dfwinreg_regf.REGFWinRegistryFile, "Close", _NoOp),
            _PatchAttribute(
                dfwinreg_registry.WinRegistry,
                "GetRegistryFileMapping",
                _GetEmptyMapping,
            ),
            _PatchAttribute(parser, "_ParseRecurseKeys", _RecordRecurseKeys),
        ):
            parser.ParseFileObject(parser_mediator, bad_file)
        self.assertEqual(len(recurse_calls), 1)

        # ParseFileObject with incompatible artifact filters logs warning.
        parser = winreg_parser.WinRegistryParser()
        storage_writer = self._ParseFile(
            ["regf", "100_sub_keys.hiv"],
            parser,
            registry_find_specs=[types.SimpleNamespace()],
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

        # ParseFileObject catches OSError during parsing and produces warning.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        def _RaiseMappingError(unused_self, unused_file):
            raise OSError("mapping failure")

        with (
            _PatchAttribute(dfwinreg_regf.REGFWinRegistryFile, "Open", _NoOp),
            _PatchAttribute(dfwinreg_regf.REGFWinRegistryFile, "Close", _NoOp),
            _PatchAttribute(
                dfwinreg_registry.WinRegistry,
                "GetRegistryFileMapping",
                _RaiseMappingError,
            ),
        ):
            parser.ParseFileObject(parser_mediator, bad_file)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )


if __name__ == "__main__":
    unittest.main()
