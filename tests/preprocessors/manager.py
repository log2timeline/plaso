#!/usr/bin/env python3
"""Tests for the preprocess plugins manager."""

import unittest

from artifacts import reader as artifacts_reader
from artifacts import registry as artifacts_registry
from dfvfs.helpers import fake_file_system_builder
from dfvfs.helpers import file_system_searcher
from dfvfs.lib import errors as dfvfs_errors
from dfvfs.path import fake_path_spec
from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import fake as dfwinreg_fake
from dfwinreg import registry as dfwinreg_registry
from dfwinreg import registry_searcher

from plaso.containers import artifacts
from plaso.lib import errors
from plaso.preprocessors import interface
from plaso.preprocessors import manager
from plaso.preprocessors import mediator as preprocessors_mediator
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib


class TestArtifactPreprocessorPlugin(interface.ArtifactPreprocessorPlugin):
    """Test artifact preprocessor plugin."""

    ARTIFACT_DEFINITION_NAME = "TestArtifactDefinition"

    # pylint: disable=unused-argument
    def ParseValueData(self, value_data):
        """Parses artifact value data for a preprocessing attribute.

        Args:
          value_data (object): artifact value data.
        """
        return


class SecondTestArtifactPreprocessorPlugin(TestArtifactPreprocessorPlugin):
    """Second test artifact preprocessor plugin."""

    ARTIFACT_DEFINITION_NAME = "SecondTestArtifactDefinition"


class TestKnowledgeBasePreprocessorPlugin(interface.KnowledgeBasePreprocessorPlugin):
    """Test knowledge base preprocessor plugin."""

    def __init__(self, dependencies):
        """Initializes a test knowledge base preprocessor plugin.

        Args:
          dependencies (list[str]): names of the preprocessor plugins that need to
              run before this plugin.
        """
        super().__init__()
        self.DEPENDENCIES = frozenset(dependencies)  # pylint: disable=invalid-name

    # pylint: disable=redefined-outer-name,unused-argument
    def Collect(self, mediator):
        """Collects values from the knowledge base.

        Args:
          mediator (PreprocessMediator): mediates interactions between preprocess
              plugins and other components, such as storage.
        """
        return


class _RecordingPlugin(TestKnowledgeBasePreprocessorPlugin):
    """Preprocessor plugin that records when it is run."""

    def __init__(self, name, dependencies, collected_names):
        """Initializes a recording preprocessor plugin.

        Args:
          name (str): name of the artifact definition.
          dependencies (list[str]): names of the preprocessor plugins that need to
              run before this plugin.
          collected_names (list[str]): names of the plugins that have run.
        """
        super().__init__(dependencies)
        self.ARTIFACT_DEFINITION_NAME = name  # pylint: disable=invalid-name
        self._collected_names = collected_names

    # pylint: disable=unused-argument
    def Collect(self, mediator, *unused_arguments):
        """Records the name of the plugin."""
        self._collected_names.append(self.ARTIFACT_DEFINITION_NAME)


class _FailingFileSystemPlugin(interface.FileSystemArtifactPreprocessorPlugin):
    """File system preprocessor plugin that always raises PreProcessFail."""

    ARTIFACT_DEFINITION_NAME = "LinuxHostnameFile"

    def _ParsePathSpecification(
        self, mediator, searcher, file_system, path_specification, path_separator
    ):
        """Raises PreProcessFail."""
        raise errors.PreProcessFail("fs failure")


class _FailingKnowledgeBasePlugin(interface.KnowledgeBasePreprocessorPlugin):
    """Knowledge base preprocessor plugin that always raises PreProcessFail."""

    def Collect(self, mediator):
        """Raises PreProcessFail."""
        raise errors.PreProcessFail("kb failure")


class _FailingWindowsRegistryPlugin(
    interface.WindowsRegistryKeyArtifactPreprocessorPlugin
):
    """Windows Registry preprocessor plugin that always raises PreProcessFail."""

    ARTIFACT_DEFINITION_NAME = "WindowsProductName"

    def _ParseKey(self, mediator, registry_key, value_name):
        """Raises PreProcessFail."""
        raise errors.PreProcessFail("reg failure")


class _TestNoneFileObjectFileEntry:
    """File entry stub whose GetFileObject returns None."""

    def GetFileObject(self):
        """Returns None."""
        return None


class _TestFailingPathResolver:
    """Windows path resolver stub that raises BackEndError."""

    def ResolvePath(self, unused_path):
        """Raises dfVFS BackEndError."""
        raise dfvfs_errors.BackEndError("backend boom")


class FileSystemWinRegistryFileReaderTest(shared_test_lib.BaseTestCase):
    """Tests for FileSystemWinRegistryFileReader."""

    # pylint: disable=protected-access

    def testOpenAndOpenPathSpec(self):
        """Tests _CreateWindowsPathResolver, _OpenPathSpec, and Open."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddDirectory("/Windows/System32/config")
        file_system_builder.AddFile(
            "/Windows/System32/config/INVALID", b"not a regf hive"
        )
        mount_point = fake_path_spec.FakePathSpec(location="/")

        # Default environment_variables=None.
        reader = manager.FileSystemWinRegistryFileReader(
            file_system_builder.file_system, mount_point
        )
        self.assertIsNone(reader._OpenPathSpec(None))

        # Missing file entry returns None.
        missing_spec = fake_path_spec.FakePathSpec(location="/does_not_exist")
        self.assertIsNone(reader._OpenPathSpec(missing_spec))

        # File entry returning None for GetFileObject() -> returns None.
        fake_entry = _TestNoneFileObjectFileEntry()

        def _ReturnFakeEntry(unused_path_spec):
            """Returns the fake file entry."""
            return fake_entry

        original_get_file_entry = file_system_builder.file_system.GetFileEntryByPathSpec
        file_system_builder.file_system.GetFileEntryByPathSpec = _ReturnFakeEntry
        try:
            self.assertIsNone(
                reader._OpenPathSpec(
                    fake_path_spec.FakePathSpec(location="/Windows/System32/config")
                )
            )
        finally:
            file_system_builder.file_system.GetFileEntryByPathSpec = (
                original_get_file_entry
            )

        # Invalid REGF file logs warning and returns None.
        invalid_spec = fake_path_spec.FakePathSpec(
            location="/Windows/System32/config/INVALID"
        )
        with self.assertLogs("preprocessors", level="WARNING"):
            self.assertIsNone(reader._OpenPathSpec(invalid_spec))

        # Valid REGF file returns opened registry file.
        test_file_path = self._GetTestFilePath(["NTUSER-RunTests.DAT"])
        self._SkipIfPathNotExists(test_file_path)
        file_system_builder.AddFileReadData(
            "/Windows/System32/config/VALID", test_file_path
        )
        valid_spec = fake_path_spec.FakePathSpec(
            location="/Windows/System32/config/VALID"
        )
        reg_file = reader._OpenPathSpec(valid_spec)
        self.assertIsNotNone(reg_file)
        reg_file.Close()

        # Environment variables filtering and BackEndError handling in Open().
        env_vars = [
            artifacts.EnvironmentVariableArtifact(
                case_sensitive=False, name="SystemRoot", value="C:\\Windows"
            ),
            artifacts.EnvironmentVariableArtifact(
                case_sensitive=False, name="Path", value="C:\\Windows\\System32"
            ),
        ]
        reader = manager.FileSystemWinRegistryFileReader(
            file_system_builder.file_system,
            mount_point,
            environment_variables=env_vars,
        )
        original_path_resolver = reader._path_resolver
        reader._path_resolver = _TestFailingPathResolver()
        try:
            with self.assertLogs("preprocessors", level="WARNING"):
                self.assertIsNone(reader.Open("%SystemRoot%\\System32\\config\\SYSTEM"))
        finally:
            reader._path_resolver = original_path_resolver


class PreprocessPluginsManagerTest(shared_test_lib.BaseTestCase):
    """Tests for the preprocess plugins manager."""

    # pylint: disable=protected-access

    def testGetPluginsInDependencyOrder(self):
        """Tests the _GetPluginsInDependencyOrder function."""
        first_plugin = TestKnowledgeBasePreprocessorPlugin(["Third"])
        second_plugin = TestKnowledgeBasePreprocessorPlugin([])
        third_plugin = TestKnowledgeBasePreprocessorPlugin(["Second"])

        plugins_per_name = {
            "first": first_plugin,
            "second": second_plugin,
            "third": third_plugin,
        }
        ordered_plugins = manager.PreprocessPluginsManager._GetPluginsInDependencyOrder(
            plugins_per_name
        )
        self.assertEqual(ordered_plugins, [second_plugin, third_plugin, first_plugin])

        # Test with a dependency that cannot be resolved.
        first_plugin = TestKnowledgeBasePreprocessorPlugin(["Missing", "Second"])

        plugins_per_name = {"first": first_plugin, "second": second_plugin}
        with self.assertLogs("preprocessors", level="WARNING") as log_context:
            ordered_plugins = (
                manager.PreprocessPluginsManager._GetPluginsInDependencyOrder(
                    plugins_per_name
                )
            )
        self.assertEqual(ordered_plugins, [second_plugin, first_plugin])
        self.assertEqual(len(log_context.output), 1)
        self.assertIn("Unable to resolve dependency: Missing", log_context.output[0])

        # Test with a circular dependency.
        first_plugin = TestKnowledgeBasePreprocessorPlugin(["Second"])
        second_plugin = TestKnowledgeBasePreprocessorPlugin(["First"])

        plugins_per_name = {"first": first_plugin, "second": second_plugin}
        with self.assertLogs("preprocessors", level="WARNING") as log_context:
            ordered_plugins = (
                manager.PreprocessPluginsManager._GetPluginsInDependencyOrder(
                    plugins_per_name
                )
            )
        self.assertEqual(ordered_plugins, [second_plugin, first_plugin])
        self.assertEqual(len(log_context.output), 1)
        self.assertIn("circular dependency", log_context.output[0])

    def testGetPluginsInDependencyOrderWithRegisteredPlugins(self):
        """Tests the dependencies of the registered plugins can be resolved."""
        for plugins_per_name in (
            manager.PreprocessPluginsManager._file_system_plugins,
            manager.PreprocessPluginsManager._knowledge_base_plugins,
            manager.PreprocessPluginsManager._windows_registry_plugins,
        ):
            with self.assertNoLogs("preprocessors", level="WARNING"):
                ordered_plugins = (
                    manager.PreprocessPluginsManager._GetPluginsInDependencyOrder(
                        plugins_per_name
                    )
                )
            self.assertEqual(len(ordered_plugins), len(plugins_per_name))

    def testGetPluginsInDependencyOrderWithWindowsRegistryPlugins(self):
        """Tests the _GetPluginsInDependencyOrder function with Windows plugins."""
        plugins_per_name = dict(
            reversed(manager.PreprocessPluginsManager._windows_registry_plugins.items())
        )
        ordered_plugins = manager.PreprocessPluginsManager._GetPluginsInDependencyOrder(
            plugins_per_name
        )
        plugin_names = [plugin.ARTIFACT_DEFINITION_NAME for plugin in ordered_plugins]

        self.assertLess(
            plugin_names.index("WindowsAvailableTimeZones"),
            plugin_names.index("WindowsTimezone"),
        )

    def _CreateLinuxFileSystem(self):
        """Creates a fake file system with Linux configuration files.

        Returns:
          dfvfs.FakeFileSystem: file system.
        """
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/etc/hostname", b"plaso.kiddaland.net\n")
        file_system_builder.AddFile(
            "/etc/system-release", b"Fedora release 26 (Twenty Six)\n"
        )
        return file_system_builder.file_system

    def _CreateTestArtifactsRegistry(self):
        """Creates an artifact definitions registry from the test data.

        Returns:
          artifacts.ArtifactDefinitionsRegistry: artifact definitions registry.

        Raises:
          SkipTest: if the artifact definitions test data does not exist.
        """
        artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(artifacts_path)

        registry = artifacts_registry.ArtifactDefinitionsRegistry()
        reader = artifacts_reader.YamlArtifactsReader()
        registry.ReadFromDirectory(reader, artifacts_path)

        return registry

    def _CreateTestStorageWriter(self):
        """Creates a storage writer for testing purposes.

        Returns:
          StorageWriter: storage writer.
        """
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        return storage_writer

    def testCollectFromFileSystem(self):
        """Tests the CollectFromFileSystem function."""
        registry = self._CreateTestArtifactsRegistry()

        file_system = self._CreateLinuxFileSystem()
        mount_point = fake_path_spec.FakePathSpec(location="/")
        searcher = file_system_searcher.FileSystemSearcher(file_system, mount_point)

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = preprocessors_mediator.PreprocessMediator(storage_writer)

        manager.PreprocessPluginsManager.CollectFromFileSystem(
            registry, test_mediator, searcher, file_system
        )

        self.assertEqual(test_mediator.hostname.name, "plaso.kiddaland.net")

        system_product = test_mediator.GetValue("operating_system_product")
        self.assertEqual(system_product, "Fedora release 26 (Twenty Six)")

        # Test with an artifact definitions registry without definitions.
        registry = artifacts_registry.ArtifactDefinitionsRegistry()
        test_mediator = preprocessors_mediator.PreprocessMediator(storage_writer)

        with self.assertLogs("preprocessors", level="WARNING") as log_context:
            manager.PreprocessPluginsManager.CollectFromFileSystem(
                registry, test_mediator, searcher, file_system
            )

        self.assertIn(
            "WARNING:preprocessors:Missing artifact definition: LinuxHostnameFile",
            log_context.output,
        )
        self.assertIsNone(test_mediator.hostname)
        self.assertIsNone(test_mediator.GetValue("operating_system_product"))

    def testCollectFromWindowsRegistry(self):
        """Tests the CollectFromWindowsRegistry function."""
        registry = self._CreateTestArtifactsRegistry()

        key_path_prefix = "HKEY_LOCAL_MACHINE\\Software"

        microsoft_key = dfwinreg_fake.FakeWinRegistryKey(
            "Microsoft", key_path_prefix=key_path_prefix, relative_key_path="Microsoft"
        )
        windows_nt_key = dfwinreg_fake.FakeWinRegistryKey(
            "Windows NT",
            key_path_prefix=key_path_prefix,
            relative_key_path="Microsoft\\Windows NT",
        )
        current_version_key = dfwinreg_fake.FakeWinRegistryKey(
            "CurrentVersion",
            key_path_prefix=key_path_prefix,
            relative_key_path="Microsoft\\Windows NT\\CurrentVersion",
        )
        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "ProductName",
            data="Windows 7 Ultimate".encode("utf-16-le"),
            data_type=dfwinreg_definitions.REG_SZ,
        )
        current_version_key.AddValue(registry_value)

        windows_nt_key.AddSubkey(current_version_key.name, current_version_key)
        microsoft_key.AddSubkey(windows_nt_key.name, windows_nt_key)

        registry_file = dfwinreg_fake.FakeWinRegistryFile(
            key_path_prefix=key_path_prefix
        )
        registry_file.AddKeyByPath("\\", microsoft_key)

        win_registry = dfwinreg_registry.WinRegistry()
        win_registry.MapFile(key_path_prefix, registry_file)

        searcher = registry_searcher.WinRegistrySearcher(win_registry)

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = preprocessors_mediator.PreprocessMediator(storage_writer)

        manager.PreprocessPluginsManager.CollectFromWindowsRegistry(
            registry, test_mediator, searcher
        )

        system_product = test_mediator.GetValue("operating_system_product")
        self.assertEqual(system_product, "Windows 7 Ultimate")

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test with an artifact definitions registry without definitions.
        registry = artifacts_registry.ArtifactDefinitionsRegistry()
        test_mediator = preprocessors_mediator.PreprocessMediator(storage_writer)

        with self.assertLogs("preprocessors", level="WARNING") as log_context:
            manager.PreprocessPluginsManager.CollectFromWindowsRegistry(
                registry, test_mediator, searcher
            )

        self.assertIn(
            "WARNING:preprocessors:Missing artifact definition: WindowsProductName",
            log_context.output,
        )
        self.assertIsNone(test_mediator.GetValue("operating_system_product"))

    def testGetNames(self):
        """Tests the GetNames function."""
        names = manager.PreprocessPluginsManager.GetNames()
        self.assertIn("LinuxHostnameFile", names)
        self.assertIn("WindowsComputerName", names)
        self.assertNotIn("TestArtifactDefinition", names)

        manager.PreprocessPluginsManager.RegisterPlugin(TestArtifactPreprocessorPlugin)

        try:
            names = manager.PreprocessPluginsManager.GetNames()
            self.assertIn("TestArtifactDefinition", names)

        finally:
            manager.PreprocessPluginsManager.DeregisterPlugin(
                TestArtifactPreprocessorPlugin
            )

        names = manager.PreprocessPluginsManager.GetNames()
        self.assertNotIn("TestArtifactDefinition", names)

    def testRegistrationPlugin(self):
        """Tests RegisterPlugin and DeregisterPlugin functions."""
        number_of_plugins = len(manager.PreprocessPluginsManager._plugins)

        manager.PreprocessPluginsManager.RegisterPlugin(TestArtifactPreprocessorPlugin)
        self.assertEqual(
            len(manager.PreprocessPluginsManager._plugins), number_of_plugins + 1
        )

        with self.assertRaises(KeyError):
            manager.PreprocessPluginsManager.RegisterPlugin(
                TestArtifactPreprocessorPlugin
            )

        manager.PreprocessPluginsManager.DeregisterPlugin(
            TestArtifactPreprocessorPlugin
        )
        self.assertEqual(
            len(manager.PreprocessPluginsManager._plugins), number_of_plugins
        )

    def testRegisterPlugins(self):
        """Tests the RegisterPlugins function."""
        number_of_plugins = len(manager.PreprocessPluginsManager._plugins)

        plugin_classes = [
            TestArtifactPreprocessorPlugin,
            SecondTestArtifactPreprocessorPlugin,
        ]
        manager.PreprocessPluginsManager.RegisterPlugins(plugin_classes)

        try:
            self.assertEqual(
                len(manager.PreprocessPluginsManager._plugins), number_of_plugins + 2
            )
            self.assertIn(
                "testartifactdefinition", manager.PreprocessPluginsManager._plugins
            )
            self.assertIn(
                "secondtestartifactdefinition",
                manager.PreprocessPluginsManager._plugins,
            )

            with self.assertRaises(KeyError):
                manager.PreprocessPluginsManager.RegisterPlugins(
                    [TestArtifactPreprocessorPlugin]
                )

        finally:
            for plugin_class in plugin_classes:
                manager.PreprocessPluginsManager.DeregisterPlugin(plugin_class)

        self.assertEqual(
            len(manager.PreprocessPluginsManager._plugins), number_of_plugins
        )

    def testRunPlugins(self):
        """Tests the RunPlugins function."""
        registry = self._CreateTestArtifactsRegistry()

        file_system = self._CreateLinuxFileSystem()
        mount_point = fake_path_spec.FakePathSpec(location="/")

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = preprocessors_mediator.PreprocessMediator(storage_writer)

        manager.PreprocessPluginsManager.RunPlugins(
            registry, file_system, mount_point, test_mediator
        )

        self.assertEqual(test_mediator.hostname.name, "plaso.kiddaland.net")

        system_product = test_mediator.GetValue("operating_system_product")
        self.assertEqual(system_product, "Fedora release 26 (Twenty Six)")

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testDeregisterPluginTypesAndErrors(self):
        """Tests DeregisterPlugin for all plugin types and missing plugin KeyError."""
        with self.assertRaises(KeyError):
            manager.PreprocessPluginsManager.DeregisterPlugin(
                TestArtifactPreprocessorPlugin
            )

        class _TempFSPlugin(_FailingFileSystemPlugin):
            ARTIFACT_DEFINITION_NAME = "TempFSPluginForDeregister"

        class _TempKBPlugin(_FailingKnowledgeBasePlugin):
            pass

        class _TempRegPlugin(_FailingWindowsRegistryPlugin):
            ARTIFACT_DEFINITION_NAME = "TempRegPluginForDeregister"

        for plugin_class in (_TempFSPlugin, _TempKBPlugin, _TempRegPlugin):
            manager.PreprocessPluginsManager.RegisterPlugin(plugin_class)
            manager.PreprocessPluginsManager.DeregisterPlugin(plugin_class)
            self.assertNotIn(
                (
                    getattr(plugin_class, "ARTIFACT_DEFINITION_NAME", None)
                    or plugin_class.__name__
                ).lower(),
                manager.PreprocessPluginsManager._plugins,
            )

    def testCollectErrorHandling(self):
        """Tests warning logging when FS, KB, and Registry plugins fail."""
        registry = self._CreateTestArtifactsRegistry()
        file_system = self._CreateLinuxFileSystem()
        mount_point = fake_path_spec.FakePathSpec(location="/")
        searcher = file_system_searcher.FileSystemSearcher(file_system, mount_point)

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = preprocessors_mediator.PreprocessMediator(storage_writer)

        # File system plugin failure logs a warning.
        class _TempFailingFS(_FailingFileSystemPlugin):
            ARTIFACT_DEFINITION_NAME = "LinuxHostnameFile"

        saved_fs = manager.PreprocessPluginsManager._file_system_plugins
        try:
            manager.PreprocessPluginsManager._file_system_plugins = {
                "temp": _TempFailingFS()
            }
            with self.assertLogs("preprocessors", level="WARNING") as log_context:
                manager.PreprocessPluginsManager.CollectFromFileSystem(
                    registry, test_mediator, searcher, file_system
                )
            self.assertTrue(any("fs failure" in msg for msg in log_context.output))
        finally:
            manager.PreprocessPluginsManager._file_system_plugins = saved_fs

        # Knowledge base plugin failure logs a warning.
        saved_kb = manager.PreprocessPluginsManager._knowledge_base_plugins
        try:
            manager.PreprocessPluginsManager._knowledge_base_plugins = {
                "temp": _FailingKnowledgeBasePlugin()
            }
            with self.assertLogs("preprocessors", level="WARNING") as log_context:
                manager.PreprocessPluginsManager.CollectFromKnowledgeBase(test_mediator)
            self.assertTrue(any("kb failure" in msg for msg in log_context.output))
        finally:
            manager.PreprocessPluginsManager._knowledge_base_plugins = saved_kb

        # Windows Registry plugin failure logs a warning.
        key_path_prefix = "HKEY_LOCAL_MACHINE\\Software"
        microsoft_key = dfwinreg_fake.FakeWinRegistryKey(
            "Microsoft", key_path_prefix=key_path_prefix, relative_key_path="Microsoft"
        )
        windows_nt_key = dfwinreg_fake.FakeWinRegistryKey(
            "Windows NT",
            key_path_prefix=key_path_prefix,
            relative_key_path="Microsoft\\Windows NT",
        )
        current_version_key = dfwinreg_fake.FakeWinRegistryKey(
            "CurrentVersion",
            key_path_prefix=key_path_prefix,
            relative_key_path="Microsoft\\Windows NT\\CurrentVersion",
        )
        windows_nt_key.AddSubkey(current_version_key.name, current_version_key)
        microsoft_key.AddSubkey(windows_nt_key.name, windows_nt_key)
        registry_file = dfwinreg_fake.FakeWinRegistryFile(
            key_path_prefix=key_path_prefix
        )
        registry_file.AddKeyByPath("\\", microsoft_key)
        win_registry = dfwinreg_registry.WinRegistry()
        win_registry.MapFile(key_path_prefix, registry_file)
        reg_searcher = registry_searcher.WinRegistrySearcher(win_registry)

        saved_reg = manager.PreprocessPluginsManager._windows_registry_plugins
        try:
            manager.PreprocessPluginsManager._windows_registry_plugins = {
                "temp": _FailingWindowsRegistryPlugin()
            }
            with self.assertLogs("preprocessors", level="WARNING") as log_context:
                manager.PreprocessPluginsManager.CollectFromWindowsRegistry(
                    registry, test_mediator, reg_searcher
                )
            self.assertTrue(any("reg failure" in msg for msg in log_context.output))
        finally:
            manager.PreprocessPluginsManager._windows_registry_plugins = saved_reg

    def testCollectInDependencyOrder(self):
        """Tests the Collect functions run plugins after their dependencies."""
        registry = self._CreateTestArtifactsRegistry()
        test_mediator = preprocessors_mediator.PreprocessMediator(None)

        # The dependent plugin is first, both by registration and alphabetically.
        collected_names = []
        plugins_per_name = {
            "windowscodepage": _RecordingPlugin(
                "WindowsCodePage", ["WindowsProductName"], collected_names
            ),
            "windowsproductname": _RecordingPlugin(
                "WindowsProductName", [], collected_names
            ),
        }
        expected_names = ["WindowsProductName", "WindowsCodePage"]

        saved_fs = manager.PreprocessPluginsManager._file_system_plugins
        try:
            manager.PreprocessPluginsManager._file_system_plugins = plugins_per_name
            manager.PreprocessPluginsManager.CollectFromFileSystem(
                registry, test_mediator, None, None
            )
        finally:
            manager.PreprocessPluginsManager._file_system_plugins = saved_fs

        self.assertEqual(collected_names, expected_names)

        collected_names.clear()
        saved_kb = manager.PreprocessPluginsManager._knowledge_base_plugins
        try:
            manager.PreprocessPluginsManager._knowledge_base_plugins = plugins_per_name
            manager.PreprocessPluginsManager.CollectFromKnowledgeBase(test_mediator)
        finally:
            manager.PreprocessPluginsManager._knowledge_base_plugins = saved_kb

        self.assertEqual(collected_names, expected_names)

        collected_names.clear()
        saved_reg = manager.PreprocessPluginsManager._windows_registry_plugins
        try:
            manager.PreprocessPluginsManager._windows_registry_plugins = (
                plugins_per_name
            )
            manager.PreprocessPluginsManager.CollectFromWindowsRegistry(
                registry, test_mediator, None
            )
        finally:
            manager.PreprocessPluginsManager._windows_registry_plugins = saved_reg

        self.assertEqual(collected_names, expected_names)


if __name__ == "__main__":
    unittest.main()
