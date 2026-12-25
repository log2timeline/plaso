#!/usr/bin/env python3
"""Tests for the artifact preprocessor plugin interface classes."""

import unittest

from artifacts import artifact as artifacts_artifact
from artifacts import definitions as artifact_definitions
from dfvfs.helpers import fake_file_system_builder
from dfvfs.helpers import file_system_searcher
from dfvfs.path import fake_path_spec
from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import errors as dfwinreg_errors
from dfwinreg import fake as dfwinreg_fake
from dfwinreg import registry as dfwinreg_registry
from dfwinreg import registry_searcher

from plaso.lib import errors
from plaso.preprocessors import interface
from plaso.preprocessors import mediator as preprocessors_mediator
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib


class _TestFileSystemPlugin(interface.FileSystemArtifactPreprocessorPlugin):
    """Test file system artifact preprocessor plugin."""

    ARTIFACT_DEFINITION_NAME = "TestFileSystemArtifact"

    def __init__(self, fail_paths=None):
        """Initializes the test plugin."""
        super().__init__()
        self._fail_paths = set(fail_paths or [])
        self.parsed_paths = []

    def _ParsePathSpecification(
        self, mediator, searcher, file_system, path_specification, path_separator
    ):
        """Records parsed paths or raises PreProcessFail for configured paths."""
        if path_specification.location in self._fail_paths:
            raise errors.PreProcessFail(f"Failed: {path_specification.location:s}")
        self.parsed_paths.append(path_specification.location)


class _TestFileEntryPlugin(interface.FileEntryArtifactPreprocessorPlugin):
    """Test file entry artifact preprocessor plugin."""

    ARTIFACT_DEFINITION_NAME = "TestFileEntryArtifact"

    def __init__(self):
        """Initializes the test plugin."""
        super().__init__()
        self.parsed_entries = []

    def _ParseFileEntry(self, mediator, file_entry):
        """Records parsed file entries."""
        self.parsed_entries.append(file_entry.name)


class _TestFilePlugin(interface.FileArtifactPreprocessorPlugin):
    """Test file artifact preprocessor plugin."""

    ARTIFACT_DEFINITION_NAME = "TestFileArtifact"

    def __init__(self):
        """Initializes the test plugin."""
        super().__init__()
        self.parsed_data = []

    def _ParseFileData(self, mediator, file_object):
        """Records file content."""
        self.parsed_data.append(file_object.read())


class _TestRegistryKeyPlugin(interface.WindowsRegistryKeyArtifactPreprocessorPlugin):
    """Test Windows Registry key artifact preprocessor plugin."""

    ARTIFACT_DEFINITION_NAME = "TestRegistryKeyArtifact"

    def __init__(self, raise_error=None):
        """Initializes the test plugin."""
        super().__init__()
        self._raise_error = raise_error
        self.parsed_keys = []

    def _ParseKey(self, mediator, registry_key, value_name):
        """Records parsed keys or raises configured error."""
        if self._raise_error:
            raise self._raise_error
        self.parsed_keys.append((registry_key.path, value_name))


class _TestRegistryValuePlugin(
    interface.WindowsRegistryValueArtifactPreprocessorPlugin
):
    """Test Windows Registry value artifact preprocessor plugin."""

    ARTIFACT_DEFINITION_NAME = "TestRegistryValueArtifact"

    def __init__(self):
        """Initializes the test plugin."""
        super().__init__()
        self.parsed_values = []

    def _ParseValueData(self, mediator, value_data):
        """Records parsed values."""
        self.parsed_values.append(value_data)


class _TestFailingFileSystemSearcher(file_system_searcher.FileSystemSearcher):
    """File system searcher that raises OSError when retrieving a file entry."""

    def GetFileEntryByPathSpec(self, unused_path_specification):
        """Raises OSError."""
        raise OSError("io error")


class _TestWinRegistrySearcher:
    """Windows Registry searcher stub for testing key lookup and error handling."""

    def __init__(self, find_paths=None, registry_key=None, raise_error=None):
        """Initializes a Windows Registry searcher stub."""
        super().__init__()
        self._find_paths = list(find_paths or [])
        self._raise_error = raise_error
        self._registry_key = registry_key
        self.seen_specs = []

    def Find(self, find_specs=None):
        """Records find specs and yields configured key paths."""
        self.seen_specs.extend(find_specs or [])
        yield from self._find_paths

    def GetKeyByPath(self, unused_key_path):
        """Returns the configured key or raises the configured error."""
        if self._raise_error:
            raise self._raise_error
        return self._registry_key


class _TestFailingWinRegistryKey(dfwinreg_fake.FakeWinRegistryKey):
    """Fake Windows Registry key that raises OSError from GetValueByName."""

    def GetValueByName(self, unused_name):
        """Raises OSError."""
        raise OSError("val error")


class FileSystemArtifactPreprocessorPluginTest(shared_test_lib.BaseTestCase):
    """Tests for FileSystem, FileEntry, and File artifact preprocessor plugins."""

    # pylint: disable=protected-access

    def _CreateMediator(self):
        """Creates a preprocess mediator backed by a fake storage writer."""
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        return preprocessors_mediator.PreprocessMediator(storage_writer)

    def testCollectSkipsUnsupportedSourceAndRaisesLastException(self):
        """Tests Collect skips non-file sources and propagates PreProcessFail."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/etc/fail.txt", b"data")
        mount_point = fake_path_spec.FakePathSpec(location="/")
        searcher = file_system_searcher.FileSystemSearcher(
            file_system_builder.file_system, mount_point
        )

        artifact_definition = artifacts_artifact.ArtifactDefinition(
            name="TestFileSystemArtifact"
        )
        # Non-file source is ignored.
        artifact_definition.AppendSource(
            artifact_definitions.TYPE_INDICATOR_WINDOWS_REGISTRY_KEY,
            {"keys": ["HKEY_LOCAL_MACHINE\\Software"]},
        )
        artifact_definition.AppendSource(
            artifact_definitions.TYPE_INDICATOR_FILE,
            {"paths": ["/etc/fail.txt"]},
        )

        test_mediator = self._CreateMediator()
        plugin = _TestFileSystemPlugin(fail_paths={"/etc/fail.txt"})

        with self.assertRaises(errors.PreProcessFail):
            plugin.Collect(
                test_mediator,
                artifact_definition,
                searcher,
                file_system_builder.file_system,
            )

        # If a later source succeeds, the earlier PreProcessFail is cleared.
        file_system_builder.AddFile("/etc/ok.txt", b"ok")
        artifact_definition.AppendSource(
            artifact_definitions.TYPE_INDICATOR_FILE,
            {"paths": ["/etc/ok.txt"]},
        )
        plugin = _TestFileSystemPlugin(fail_paths={"/etc/fail.txt"})
        plugin.Collect(
            test_mediator,
            artifact_definition,
            searcher,
            file_system_builder.file_system,
        )
        self.assertEqual(plugin.parsed_paths, ["/etc/ok.txt"])

    def testFileEntryParsePathSpecificationOSError(self):
        """Tests _ParsePathSpecification handles OSError and separator conversion."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/etc/test.txt", b"data")
        mount_point = fake_path_spec.FakePathSpec(location="/")
        searcher = _TestFailingFileSystemSearcher(
            file_system_builder.file_system, mount_point
        )
        path_spec = fake_path_spec.FakePathSpec(location="/etc/test.txt")

        test_mediator = self._CreateMediator()
        plugin = _TestFileEntryPlugin()

        with self.assertRaises(errors.PreProcessFail) as context:
            plugin._ParsePathSpecification(
                test_mediator,
                searcher,
                file_system_builder.file_system,
                path_spec,
                "\\",
            )
        self.assertIn("\\etc\\test.txt", str(context.exception))

    def testFileArtifactPreprocessorPluginRejectsDirectory(self):
        """Tests FileArtifactPreprocessorPlugin raises PreProcessFail on dirs."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddDirectory("/etc")
        file_system_builder.AddFile("/etc/file.txt", b"hello")

        test_mediator = self._CreateMediator()
        plugin = _TestFilePlugin()

        dir_entry = file_system_builder.file_system.GetFileEntryByPathSpec(
            fake_path_spec.FakePathSpec(location="/etc")
        )
        with self.assertRaises(errors.PreProcessFail):
            plugin._ParseFileEntry(test_mediator, dir_entry)

        file_entry = file_system_builder.file_system.GetFileEntryByPathSpec(
            fake_path_spec.FakePathSpec(location="/etc/file.txt")
        )
        plugin._ParseFileEntry(test_mediator, file_entry)
        self.assertEqual(plugin.parsed_data, [b"hello"])


class WindowsRegistryArtifactPreprocessorPluginTest(shared_test_lib.BaseTestCase):
    """Tests for Windows Registry artifact preprocessor plugin interfaces."""

    # pylint: disable=protected-access

    def _CreateRegistrySearcher(self):
        """Creates a fake Windows Registry searcher with one key and value."""
        key_path_prefix = "HKEY_LOCAL_MACHINE\\Software"
        root_key = dfwinreg_fake.FakeWinRegistryKey(
            "TestRoot",
            key_path_prefix=key_path_prefix,
            relative_key_path="TestRoot",
        )
        test_key = dfwinreg_fake.FakeWinRegistryKey(
            "TestKey",
            key_path_prefix=key_path_prefix,
            relative_key_path="TestRoot\\TestKey",
        )
        value = dfwinreg_fake.FakeWinRegistryValue(
            "TestValue",
            data="hello".encode("utf-16-le"),
            data_type=dfwinreg_definitions.REG_SZ,
        )
        test_key.AddValue(value)
        root_key.AddSubkey(test_key.name, test_key)

        registry_file = dfwinreg_fake.FakeWinRegistryFile(
            key_path_prefix=key_path_prefix
        )
        registry_file.AddKeyByPath("\\", root_key)

        win_registry = dfwinreg_registry.WinRegistry()
        win_registry.MapFile(key_path_prefix, registry_file)

        return registry_searcher.WinRegistrySearcher(win_registry), test_key

    def testCollectRegistryKeyAndErrors(self):
        """Tests Collect for Windows Registry keys and error handling."""
        searcher, test_key = self._CreateRegistrySearcher()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        test_mediator = preprocessors_mediator.PreprocessMediator(storage_writer)

        artifact_definition = artifacts_artifact.ArtifactDefinition(
            name="TestRegistryKeyArtifact"
        )
        # Non-registry source is skipped.
        artifact_definition.AppendSource(
            artifact_definitions.TYPE_INDICATOR_FILE,
            {"paths": ["/etc/hostname"]},
        )
        reg_source = artifact_definition.AppendSource(
            artifact_definitions.TYPE_INDICATOR_WINDOWS_REGISTRY_KEY,
            {"keys": ["HKEY_LOCAL_MACHINE\\Software\\TestRoot\\TestKey"]},
        )

        plugin = _TestRegistryKeyPlugin()
        plugin.Collect(test_mediator, artifact_definition, searcher)
        self.assertEqual(len(plugin.parsed_keys), 1)

        # Verify %%CURRENT_CONTROL_SET%% prefix rewriting.
        reg_source.keys = ["%%CURRENT_CONTROL_SET%%\\Control"]
        recording_searcher = _TestWinRegistrySearcher(
            find_paths=["HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Control"],
            registry_key=test_key,
        )
        plugin.Collect(test_mediator, artifact_definition, recording_searcher)
        self.assertEqual(len(recording_searcher.seen_specs), 1)
        reg_source.keys = ["HKEY_LOCAL_MACHINE\\Software\\TestRoot\\TestKey"]

        # GetKeyByPath raising OSError becomes PreProcessFail.
        failing_searcher = _TestWinRegistrySearcher(
            find_paths=["HKEY_LOCAL_MACHINE\\Software\\TestRoot\\TestKey"],
            raise_error=OSError("read error"),
        )
        with self.assertRaises(errors.PreProcessFail):
            plugin.Collect(test_mediator, artifact_definition, failing_searcher)

        # _ParseKey raising dfwinreg_errors.Error becomes PreProcessFail.
        failing_plugin = _TestRegistryKeyPlugin(
            raise_error=dfwinreg_errors.WinRegistryValueError("bad value")
        )
        with self.assertRaises(errors.PreProcessFail):
            failing_plugin.Collect(test_mediator, artifact_definition, searcher)

    def testRegistryValueParseKeyOSError(self):
        """Tests _ParseKey handles OSError from GetValueByName."""
        _, control_set_key = self._CreateRegistrySearcher()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        test_mediator = preprocessors_mediator.PreprocessMediator(storage_writer)

        plugin = _TestRegistryValuePlugin()
        plugin._ParseKey(test_mediator, control_set_key, "TestValue")
        self.assertEqual(plugin.parsed_values, ["hello"])

        failing_key = _TestFailingWinRegistryKey("TestKey")
        with self.assertRaises(errors.PreProcessFail):
            plugin._ParseKey(test_mediator, failing_key, "TestValue")


if __name__ == "__main__":
    unittest.main()
