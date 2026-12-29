#!/usr/bin/env python3
"""Tests for the Windows preprocessor plugins."""

import unittest

from dfvfs.helpers import fake_file_system_builder
from dfvfs.helpers import file_system_searcher
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import fake as dfwinreg_fake
from dfwinreg import regf as dfwinreg_regf
from dfwinreg import registry as dfwinreg_registry
from dfwinreg import registry_searcher

from plaso.containers import artifacts
from plaso.lib import errors
from plaso.preprocessors import manager
from plaso.preprocessors import mediator
from plaso.preprocessors import windows
from plaso.storage.fake import writer as fake_writer

from tests.preprocessors import test_lib


class WindowsArtifactPreprocessorPluginTestCase(
    test_lib.ArtifactPreprocessorPluginTestCase
):
    """Windows artifact preprocessor plugin test case."""

    def _GetWinRegistryFromFileEntry(self, file_entry):
        """Retrieves a Windows Registry from a file entry.

        Args:
          file_entry (dfvfs.FileEntry): file entry that references a test file.

        Returns:
          dfwinreg.WinRegistry: Windows Registry or None.
        """
        file_object = file_entry.GetFileObject()
        if not file_object:
            return None

        registry_file = dfwinreg_regf.REGFWinRegistryFile(ascii_codepage="cp1252")
        registry_file.Open(file_object)

        win_registry = dfwinreg_registry.WinRegistry()
        key_path_prefix = win_registry.GetRegistryFileMapping(registry_file)
        win_registry.MapFile(key_path_prefix, registry_file)

        return win_registry

    def _RunPreprocessorPluginOnWindowsRegistryValue(
        self, file_system, mount_point, storage_writer, plugin
    ):
        """Runs a preprocessor plugin on a Windows Registry value.

        Args:
          file_system (dfvfs.FileSystem): file system to be preprocessed.
          mount_point (dfvfs.PathSpec): mount point path specification that refers
              to the base location of the file system.
          storage_writer (StorageWriter): storage writer.
          plugin (ArtifactPreprocessorPlugin): preprocessor plugin.

        Return:
          PreprocessMediator: preprocess mediator.
        """
        artifact_definition = self._artifacts_registry.GetDefinitionByName(
            plugin.ARTIFACT_DEFINITION_NAME
        )
        self.assertIsNotNone(artifact_definition)

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="SystemRoot", value="C:\\Windows"
        )

        registry_file_reader = manager.FileSystemWinRegistryFileReader(
            file_system, mount_point, environment_variables=[environment_variable]
        )
        win_registry = dfwinreg_registry.WinRegistry(
            registry_file_reader=registry_file_reader
        )

        test_mediator = mediator.PreprocessMediator(storage_writer)

        searcher = registry_searcher.WinRegistrySearcher(win_registry)

        plugin.Collect(test_mediator, artifact_definition, searcher)

        return test_mediator

    def _RunPreprocessorPluginOnWindowsRegistryValueSoftware(
        self, storage_writer, plugin
    ):
        """Runs a preprocessor plugin on a Windows Registry value in SOFTWARE.

        Args:
          storage_writer (StorageWriter): storage writer.
          plugin (ArtifactPreprocessorPlugin): preprocessor plugin.

        Return:
          PreprocessMediator: preprocess mediator.
        """
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        file_system_builder.AddFileReadData(
            "/Windows/System32/config/SOFTWARE", test_file_path
        )

        mount_point = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/"
        )

        return self._RunPreprocessorPluginOnWindowsRegistryValue(
            file_system_builder.file_system, mount_point, storage_writer, plugin
        )

    def _RunPreprocessorPluginOnWindowsRegistryValueSystem(
        self, storage_writer, plugin
    ):
        """Runs a preprocessor plugin on a Windows Registry value in SYSTEM.

        Args:
          storage_writer (StorageWriter): storage writer.
          plugin (ArtifactPreprocessorPlugin): preprocessor plugin.

        Return:
          PreprocessMediator: preprocess mediator.
        """
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        test_file_path = self._GetTestFilePath(["SYSTEM"])
        file_system_builder.AddFileReadData(
            "/Windows/System32/config/SYSTEM", test_file_path
        )

        mount_point = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/"
        )

        return self._RunPreprocessorPluginOnWindowsRegistryValue(
            file_system_builder.file_system, mount_point, storage_writer, plugin
        )


class WindowsAllUsersAppDataKnowledgeBasePluginTest(
    test_lib.ArtifactPreprocessorPluginTestCase
):
    """Tests for the allusersdata knowledge base value plugin."""

    # pylint: disable=protected-access

    def testCollect(self):
        """Tests the Collect function."""
        plugin = windows.WindowsAllUsersAppDataKnowledgeBasePlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        plugin.Collect(test_mediator)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 0)

    def testCollectWithAllUsersProfile(self):
        """Tests the Collect function with the %AllUsersProfile% variable."""
        plugin = windows.WindowsAllUsersAppDataKnowledgeBasePlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False,
            name="allusersprofile",
            value="C:\\Documents and Settings\\All Users",
        )

        test_mediator._environment_variables["ALLUSERSPROFILE"] = environment_variable

        plugin.Collect(test_mediator)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The %AllUsersAppData% environment variable is derived from
        # the %AllUsersProfile% environment variable.
        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 1)

        environment_variable = storage_writer.GetAttributeContainerByIndex(
            "environment_variable", 0
        )
        self.assertIsNotNone(environment_variable)
        self.assertEqual(environment_variable.name, "allusersappdata")
        self.assertEqual(
            environment_variable.value,
            "C:\\Documents and Settings\\All Users\\Application Data",
        )

    def testCollectWithProgramData(self):
        """Tests the Collect function with the %ProgramData% variable."""
        plugin = windows.WindowsAllUsersAppDataKnowledgeBasePlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="programdata", value="%SystemDrive%\\ProgramData"
        )

        test_mediator._environment_variables["PROGRAMDATA"] = environment_variable

        plugin.Collect(test_mediator)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The %AllUsersAppData% environment variable is derived from
        # the %ProgramData% environment variable.
        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 1)

        environment_variable = storage_writer.GetAttributeContainerByIndex(
            "environment_variable", 0
        )
        self.assertIsNotNone(environment_variable)
        self.assertEqual(environment_variable.name, "allusersappdata")
        self.assertEqual(environment_variable.value, "%SystemDrive%\\ProgramData")


class WindowsAllUsersProfileEnvironmentVariablePluginTest(
    WindowsArtifactPreprocessorPluginTestCase
):
    """Tests for the %AllUsersProfile% environment variable plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsAllUsersProfileEnvironmentVariablePlugin()
        self._RunPreprocessorPluginOnWindowsRegistryValueSoftware(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 0)


class WindowsAllUsersAppProfileKnowledgeBasePluginTest(
    test_lib.ArtifactPreprocessorPluginTestCase
):
    """Tests for the allusersprofile knowledge base value plugin."""

    # pylint: disable=protected-access

    def testCollect(self):
        """Tests the Collect function."""
        plugin = windows.WindowsAllUsersAppProfileKnowledgeBasePlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        plugin.Collect(test_mediator)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 0)

    def testCollectWithAllUsersProfile(self):
        """Tests the Collect function with the %AllUsersProfile% variable."""
        plugin = windows.WindowsAllUsersAppProfileKnowledgeBasePlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False,
            name="allusersprofile",
            value="C:\\Documents and Settings\\All Users",
        )

        test_mediator._environment_variables["ALLUSERSPROFILE"] = environment_variable

        plugin.Collect(test_mediator)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The %AllUsersProfile% environment variable is already set in
        # the knowledge base and should not be created.
        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 0)

    def testCollectWithProgramData(self):
        """Tests the Collect function with the %ProgramData% variable."""
        plugin = windows.WindowsAllUsersAppProfileKnowledgeBasePlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="programdata", value="%SystemDrive%\\ProgramData"
        )

        test_mediator._environment_variables["PROGRAMDATA"] = environment_variable

        plugin.Collect(test_mediator)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The %AllUsersProfile% environment variable is derived from
        # the %ProgramData% environment variable.
        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 1)

        environment_variable = storage_writer.GetAttributeContainerByIndex(
            "environment_variable", 0
        )
        self.assertIsNotNone(environment_variable)
        self.assertEqual(environment_variable.name, "allusersprofile")
        self.assertEqual(environment_variable.value, "%SystemDrive%\\ProgramData")


class WindowsAvailableTimeZonesPluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the Windows available time zones plugin."""

    # pylint: disable=protected-access

    def testParseKey(self):
        """Tests the _ParseKey function."""
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsAvailableTimeZonesPlugin()
        self._RunPreprocessorPluginOnWindowsRegistryValueSoftware(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers("time_zone")
        self.assertEqual(number_of_artifacts, 101)

        available_time_zone = storage_writer.GetAttributeContainerByIndex(
            "time_zone", 7
        )

        self.assertEqual(available_time_zone.name, "AUS Central Standard Time")

    def testParseKeyWithInvalidTZIValue(self):
        """Tests the _ParseKey function with a missing or invalid TZI value."""
        key_path_prefix = (
            "HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\"
            "Time Zones"
        )
        relative_key_path = "Microsoft\\Windows NT\\CurrentVersion\\Time Zones"

        plugin = windows.WindowsAvailableTimeZonesPlugin()

        # Test key without a TZI value.
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Test Standard Time",
            key_path_prefix=key_path_prefix,
            relative_key_path=relative_key_path,
        )

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)
        plugin._ParseKey(test_mediator, registry_key, None)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers("time_zone")
        self.assertEqual(number_of_artifacts, 0)

        # Test key with a TZI value that is too small.
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "Test Standard Time",
            key_path_prefix=key_path_prefix,
            relative_key_path=relative_key_path,
        )
        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "TZI", data=b"\x00" * 8, data_type=dfwinreg_definitions.REG_BINARY
        )
        registry_key.AddValue(registry_value)

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)
        plugin._ParseKey(test_mediator, registry_key, None)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers("time_zone")
        self.assertEqual(number_of_artifacts, 0)

        # Test TZI value where both bias and standard_bias are non-zero:
        # offset must be bias + standard_bias (not standard_bias alone).
        tzi_data = (
            (300).to_bytes(4, "little", signed=True)
            + (60).to_bytes(4, "little", signed=True)
            + (-60).to_bytes(4, "little", signed=True)
            + (b"\x00" * 32)
        )
        time_zone_artifact = artifacts.TimeZoneArtifact(name="Custom Standard Time")
        plugin._ParseTZIValue(tzi_data, time_zone_artifact)
        self.assertEqual(time_zone_artifact.offset, 360)


class WindowsCodePagePluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the Windows code page plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SYSTEM"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsCodePagePlugin()
        test_mediator = self._RunPreprocessorPluginOnWindowsRegistryValueSystem(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        self.assertEqual(test_mediator.code_page, "cp1252")


class WindowsEventLogPublishersPluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the Windows Event Log publishers plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsEventLogPublishersPlugin()
        self._RunPreprocessorPluginOnWindowsRegistryValueSoftware(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "windows_eventlog_provider"
        )
        self.assertEqual(number_of_artifacts, 438)


class _SingleKeyWinRegistrySearcher:
    """Windows Registry searcher that returns a single, fixed key.

    This is used to exercise WindowsRegistryKeyArtifactPreprocessorPlugin
    .Collect() without requiring a full Windows Registry file or virtual
    key hierarchy to be constructed.
    """

    # pylint: disable=unused-argument

    def __init__(self, key_path, registry_key):
        """Initializes a Windows Registry searcher.

        Args:
          key_path (str): key path to return as the single match.
          registry_key (dfwinreg.WinRegistryKey): Windows Registry key to
              return for key_path.
        """
        super().__init__()
        self._key_path = key_path
        self._registry_key = registry_key

    def Find(self, find_specs=None):
        """Searches for matching keys within the Windows Registry.

        Args:
          find_specs (list[FindSpec]): find specifications, which are
              ignored by this implementation.

        Yields:
          str: key path of a matching Windows Registry key.
        """
        yield self._key_path

    def GetKeyByPath(self, key_path):
        """Retrieves a specific key within the Windows Registry.

        Args:
          key_path (str): key path, which is ignored by this implementation.

        Returns:
          dfwinreg.WinRegistryKey: Windows Registry key.
        """
        return self._registry_key


class WindowsEventLogSourcesPluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the Windows Event Log sources plugin."""

    def testCollectWithCorruptedCategoryMessageFileValue(self):
        """Tests Collect() with a corrupted CategoryMessageFile value.

        This is a regression test for a Windows Registry value that cannot be decoded,
        for example a REG_EXPAND_SZ value with a truncated UTF-16 little-endian byte
        stream. Previously the dfwinreg.errors.Error raised by
        WinRegistryValue.GetDataAsObject() while parsing such a value was not caught,
        causing the error to propagate out of Collect() and abort the entire
        preprocessing run instead of being reported as a single preprocessing warning.
        """
        registry_key = dfwinreg_fake.FakeWinRegistryKey("TestProvider")
        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "CategoryMessageFile",
            data=b"\x01",
            data_type=dfwinreg_definitions.REG_EXPAND_SZ,
        )
        registry_key.AddValue(registry_value)

        searcher = _SingleKeyWinRegistrySearcher(
            "HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Services\\EventLog\\"
            "Application\\TestProvider",
            registry_key,
        )

        artifact_definition = self._artifacts_registry.GetDefinitionByName(
            "WindowsEventLogSources"
        )
        self.assertIsNotNone(artifact_definition)

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        plugin = windows.WindowsEventLogSourcesPlugin()
        with self.assertRaises(errors.PreProcessFail):
            plugin.Collect(test_mediator, artifact_definition, searcher)

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SYSTEM"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsEventLogSourcesPlugin()
        self._RunPreprocessorPluginOnWindowsRegistryValueSystem(storage_writer, plugin)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "windows_eventlog_provider"
        )
        self.assertEqual(number_of_artifacts, 374)


class WindowsHostnamePluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the Windows hostname plugin."""

    # pylint: disable=protected-access

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SYSTEM"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsHostnamePlugin()
        test_mediator = self._RunPreprocessorPluginOnWindowsRegistryValueSystem(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        self.assertEqual(test_mediator.hostname.name, "WKS-WIN732BITA")

        value_data = ["MyHost", ""]
        plugin._ParseValueData(test_mediator, value_data)


class WindowsLanguagePlugin(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the Windows language plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SYSTEM"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsLanguagePlugin()
        test_mediator = self._RunPreprocessorPluginOnWindowsRegistryValueSystem(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        self.assertEqual(test_mediator.language, "en-US")


class WindowsMountedDevicesPluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the Windows mounted devices plugin."""

    # pylint: disable=protected-access

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SYSTEM"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsMountedDevicesPlugin()
        self._RunPreprocessorPluginOnWindowsRegistryValueSystem(storage_writer, plugin)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_windows_mounted_devices = (
            storage_writer._attribute_containers_counter["windows_mounted_device"]
        )
        self.assertEqual(number_of_windows_mounted_devices, 11)

        attribute_containers = list(
            storage_writer.GetAttributeContainers("windows_mounted_device")
        )
        self.assertEqual(len(attribute_containers), 11)

        mounted_device_artifact = attribute_containers[0]
        self.assertEqual(mounted_device_artifact.identifier, "\\DosDevices\\C:")
        self.assertEqual(mounted_device_artifact.disk_identity, 0x5CBEA03E)
        self.assertEqual(mounted_device_artifact.partition_offset, 1048576)


class WindowsProgramDataEnvironmentVariablePluginTest(
    WindowsArtifactPreprocessorPluginTestCase
):
    """Tests for the %ProgramData% environment variable plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsProgramDataEnvironmentVariablePlugin()
        self._RunPreprocessorPluginOnWindowsRegistryValueSoftware(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 1)

        environment_variable = storage_writer.GetAttributeContainerByIndex(
            "environment_variable", 0
        )
        self.assertIsNotNone(environment_variable)
        self.assertEqual(environment_variable.name, "programdata")
        self.assertEqual(environment_variable.value, "%SystemDrive%\\ProgramData")


class WindowsProgramDataKnowledgeBasePluginTest(
    test_lib.ArtifactPreprocessorPluginTestCase
):
    """Tests for the programdata knowledge base value plugin."""

    # pylint: disable=protected-access

    def testCollect(self):
        """Tests the Collect function."""
        plugin = windows.WindowsProgramDataKnowledgeBasePlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        plugin.Collect(test_mediator)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 0)

    def testCollectWithAllUsersProfile(self):
        """Tests the Collect function with the %AllUsersProfile% variable."""
        plugin = windows.WindowsProgramDataKnowledgeBasePlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False,
            name="allusersprofile",
            value="C:\\Documents and Settings\\All Users",
        )

        test_mediator._environment_variables["ALLUSERSPROFILE"] = environment_variable

        plugin.Collect(test_mediator)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The %ProgramData% environment variable is derived from
        # the %AllUsersProfile% environment variable.
        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 1)

        environment_variable = storage_writer.GetAttributeContainerByIndex(
            "environment_variable", 0
        )
        self.assertIsNotNone(environment_variable)
        self.assertEqual(environment_variable.name, "programdata")
        self.assertEqual(
            environment_variable.value, "C:\\Documents and Settings\\All Users"
        )

    def testCollectWithProgramData(self):
        """Tests the Collect function with the %ProgramData% variable."""
        plugin = windows.WindowsProgramDataKnowledgeBasePlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="programdata", value="%SystemDrive%\\ProgramData"
        )

        test_mediator._environment_variables["PROGRAMDATA"] = environment_variable

        plugin.Collect(test_mediator)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The %ProgramData% environment variable is already set in
        # the knowledge base and should not be created.
        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 0)


class WindowsProgramFilesEnvironmentVariablePluginTest(
    WindowsArtifactPreprocessorPluginTestCase
):
    """Tests for the %ProgramFiles% environment variable plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsProgramFilesEnvironmentVariablePlugin()
        self._RunPreprocessorPluginOnWindowsRegistryValueSoftware(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 1)

        environment_variable = storage_writer.GetAttributeContainerByIndex(
            "environment_variable", 0
        )
        self.assertIsNotNone(environment_variable)
        self.assertEqual(environment_variable.name, "programfiles")
        self.assertEqual(environment_variable.value, "C:\\Program Files")


class WindowsProgramFilesX86EnvironmentVariablePluginTest(
    WindowsArtifactPreprocessorPluginTestCase
):
    """Tests for the %ProgramFilesX86% environment variable plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsProgramFilesX86EnvironmentVariablePlugin()
        self._RunPreprocessorPluginOnWindowsRegistryValueSoftware(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The test SOFTWARE Registry file does not contain a value for
        # the Program Files X86 path.
        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "environment_variable"
        )
        self.assertEqual(number_of_artifacts, 0)


class WindowsSystemRootEnvironmentVariablePluginTest(
    test_lib.ArtifactPreprocessorPluginTestCase
):
    """Tests for the %SystemRoot% environment variable plugin."""

    _FILE_DATA = b"regf"

    def testParsePathSpecification(self):
        """Tests the _ParsePathSpecification function."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/Windows/System32/config/SYSTEM", self._FILE_DATA)

        mount_point = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/"
        )
        storage_writer = fake_writer.FakeStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        searcher = file_system_searcher.FileSystemSearcher(
            file_system_builder.file_system, mount_point
        )
        plugin = windows.WindowsSystemRootEnvironmentVariablePlugin()

        storage_writer.Open()

        try:
            plugin.Collect(
                test_mediator, None, searcher, file_system_builder.file_system
            )
            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "preprocessing_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
                "environment_variable"
            )
            self.assertEqual(number_of_artifacts, 1)

            environment_variable = storage_writer.GetAttributeContainerByIndex(
                "environment_variable", 0
            )
            self.assertIsNotNone(environment_variable)
            self.assertEqual(environment_variable.name, "systemroot")
            self.assertEqual(environment_variable.value, "\\Windows")
        finally:
            storage_writer.Close()


class WindowsServicesAndDriversPluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the Windows service (and driver) configurations plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SYSTEM"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsServicesAndDriversPlugin()
        self._RunPreprocessorPluginOnWindowsRegistryValueSystem(storage_writer, plugin)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "windows_service_configuration"
        )
        self.assertEqual(number_of_artifacts, 416)


class WindowsSystemProductPluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the system product information plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsSystemProductPlugin()
        test_mediator = self._RunPreprocessorPluginOnWindowsRegistryValueSoftware(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        system_product = test_mediator.GetValue("operating_system_product")
        self.assertEqual(system_product, "Windows 7 Ultimate")


class WindowsSystemVersionPluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the system version information plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsSystemVersionPlugin()
        test_mediator = self._RunPreprocessorPluginOnWindowsRegistryValueSoftware(
            storage_writer, plugin
        )

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        system_version = test_mediator.GetValue("operating_system_version")
        self.assertEqual(system_version, "6.1")


class WindowsTimeZonePluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the time zone plugin."""

    def testParseValueData(self):
        """Tests the _ParseValueData function."""
        test_file_path = self._GetTestFilePath(["SYSTEM"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = self._CreateTestStorageWriter()

        plugin = windows.WindowsTimeZonePlugin()
        test_mediator = self._RunPreprocessorPluginOnWindowsRegistryValueSystem(
            storage_writer, plugin
        )

        # Unable to map: "@tzres.dll,-112" to time zone with error: Unsupported
        # time zone: @tzres.dll,-112
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        self.assertEqual(test_mediator.time_zone.zone, "America/New_York")


class WindowsUserAccountsPluginTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for the Windows user accounts artifacts mapping."""

    # pylint: disable=protected-access

    def _CreateTestKey(self):
        """Creates Registry keys and values for testing.

        Returns:
          dfwinreg.WinRegistryKey: a Windows Registry key.
        """
        key_path_prefix = (
            "HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion"
        )
        relative_key_path = "Microsoft\\Windows NT\\CurrentVersion"
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "ProfileList",
            key_path_prefix=key_path_prefix,
            relative_key_path=relative_key_path,
        )

        # Setup user profile sub key.

        profile_key_name = "S-1-5-21-2036804247-3058324640-2116585241-1114"
        profile_key = dfwinreg_fake.FakeWinRegistryKey(profile_key_name)
        registry_key.AddSubkey(profile_key_name, profile_key)

        return profile_key

    def testParseKey(self):
        """Tests the _ParseKey function."""
        test_file_entry = self._GetTestFileEntry(["SOFTWARE"])
        win_registry = self._GetWinRegistryFromFileEntry(test_file_entry)

        registry_key = win_registry.GetKeyByPath(
            "HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\"
            "ProfileList\\S-1-5-21-2036804247-3058324640-2116585241-1114"
        )
        plugin = windows.WindowsUserAccountsPlugin()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)
        plugin._ParseKey(test_mediator, registry_key, "ProfileImagePath")

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "user_account"
        )
        self.assertEqual(number_of_artifacts, 1)

        user_account = storage_writer.GetAttributeContainerByIndex("user_account", 0)

        self.assertEqual(
            user_account.identifier, "S-1-5-21-2036804247-3058324640-2116585241-1114"
        )
        self.assertEqual(user_account.username, "rsydow")
        self.assertEqual(user_account.user_directory, "C:\\Users\\rsydow")

        # Test key with empty ProfileImagePath value.
        registry_key = self._CreateTestKey()

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)
        plugin._ParseKey(test_mediator, registry_key, "ProfileImagePath")

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "user_account"
        )
        self.assertEqual(number_of_artifacts, 1)

        user_account = storage_writer.GetAttributeContainerByIndex("user_account", 0)

        self.assertEqual(
            user_account.identifier, "S-1-5-21-2036804247-3058324640-2116585241-1114"
        )
        self.assertIsNone(user_account.username)
        self.assertIsNone(user_account.user_directory)


class WindowsWinDirEnvironmentVariablePluginTest(
    test_lib.ArtifactPreprocessorPluginTestCase
):
    """Tests for the %WinDir% environment variable plugin."""

    _FILE_DATA = b"regf"

    def testParsePathSpecification(self):
        """Tests the _ParsePathSpecification function."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/Windows/System32/config/SYSTEM", self._FILE_DATA)

        mount_point = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/"
        )
        storage_writer = fake_writer.FakeStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        searcher = file_system_searcher.FileSystemSearcher(
            file_system_builder.file_system, mount_point
        )
        plugin = windows.WindowsWinDirEnvironmentVariablePlugin()

        storage_writer.Open()

        try:
            plugin.Collect(
                test_mediator, None, searcher, file_system_builder.file_system
            )
            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "preprocessing_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
                "environment_variable"
            )
            self.assertEqual(number_of_artifacts, 1)

            environment_variable = storage_writer.GetAttributeContainerByIndex(
                "environment_variable", 0
            )
            self.assertIsNotNone(environment_variable)
            self.assertEqual(environment_variable.name, "windir")
            self.assertEqual(environment_variable.value, "\\Windows")
        finally:
            storage_writer.Close()


class _TestFailingWinRegistryKey(dfwinreg_fake.FakeWinRegistryKey):
    """Fake Windows Registry key that raises OSError for configured value names."""

    def __init__(self, name, fail_on_names=None):
        """Initializes a failing fake Windows Registry key."""
        super().__init__(name)
        self._fail_on_names = set(fail_on_names or [])

    def GetValueByName(self, name):
        """Retrieves a value by name or raises OSError for configured names."""
        if not self._fail_on_names or name in self._fail_on_names:
            raise OSError(f"io fail: {name:s}")
        return super().GetValueByName(name)


class _TestNoneRelativePathSearcher(file_system_searcher.FileSystemSearcher):
    """File system searcher whose GetRelativePath always returns None."""

    def GetRelativePath(self, unused_path_spec):
        """Returns None."""
        return None


class _TestFailingPreprocessMediator(mediator.PreprocessMediator):
    """Preprocess mediator that raises configured errors on selected methods."""

    def __init__(self, storage_writer, fail_methods=None):
        """Initializes a failing preprocess mediator."""
        super().__init__(storage_writer)
        self._fail_methods = fail_methods or {}

    def AddArtifact(self, artifact_attribute_container):
        """Adds an artifact or raises a configured error."""
        error = self._fail_methods.get("AddArtifact")
        if error:
            raise error
        super().AddArtifact(artifact_attribute_container)

    def AddEnvironmentVariable(self, environment_variable_artifact):
        """Adds an environment variable or raises a configured error."""
        error = self._fail_methods.get("AddEnvironmentVariable")
        if error:
            raise error
        super().AddEnvironmentVariable(environment_variable_artifact)

    def AddUserAccount(self, user_account):
        """Adds a user account or raises a configured error."""
        error = self._fail_methods.get("AddUserAccount")
        if error:
            raise error
        super().AddUserAccount(user_account)

    def AddWindowsEventLogProvider(self, windows_eventlog_provider):
        """Adds an EventLog provider or raises a configured error."""
        error = self._fail_methods.get("AddWindowsEventLogProvider")
        if error:
            raise error
        super().AddWindowsEventLogProvider(windows_eventlog_provider)

    def SetCodePage(self, code_page):
        """Sets the code page or raises a configured error."""
        error = self._fail_methods.get("SetCodePage")
        if error:
            raise error
        super().SetCodePage(code_page)


class _TestFailingMountedDevicesPlugin(windows.WindowsMountedDevicesPlugin):
    """Mounted devices plugin that raises ParseError when reading structures."""

    def _ReadStructureFromByteStream(self, *unused_args, **unused_kwargs):
        """Raises ParseError."""
        raise errors.ParseError("bad struct")


class WindowsPreprocessorEdgeCasesTest(WindowsArtifactPreprocessorPluginTestCase):
    """Tests for error handling and edge cases across Windows preprocessor plugins."""

    # pylint: disable=protected-access

    def testEnvironmentVariablePluginsEdgeCases(self):
        """Tests WindowsEnvironmentVariableArtifactPreprocessorPlugin error paths."""
        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)
        plugin = windows.WindowsProgramFilesEnvironmentVariablePlugin()

        with self.assertRaises(errors.PreProcessFail):
            plugin._ParseValueData(test_mediator, 12345)

        plugin._ParseValueData(test_mediator, "C:\\Program Files")
        # Duplicate environment variable produces a preprocessing warning.
        plugin._ParseValueData(test_mediator, "C:\\Program Files")
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("preprocessing_warning"), 1
        )

    def testProfilePathEnvironmentVariableEdgeCases(self):
        """Tests WindowsProfilePathEnvironmentVariableArtifactPreprocessorPlugin."""
        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)
        plugin = windows.WindowsAllUsersProfileEnvironmentVariablePlugin()

        failing_reg_key = _TestFailingWinRegistryKey("ProfileList")
        with self.assertRaises(errors.PreProcessFail):
            plugin._ParseKey(test_mediator, failing_reg_key, "AllUsersProfile")

        # Second GetValueByName raises OSError.
        profiles_dir_val = dfwinreg_fake.FakeWinRegistryValue(
            "ProfilesDirectory",
            data="C:\\Users\\".encode("utf-16-le"),
            data_type=dfwinreg_definitions.REG_SZ,
        )
        second_failing_key = _TestFailingWinRegistryKey(
            "ProfileList", fail_on_names={"AllUsersProfile"}
        )
        second_failing_key.AddValue(profiles_dir_val)
        with self.assertRaises(errors.PreProcessFail):
            plugin._ParseKey(test_mediator, second_failing_key, "AllUsersProfile")

        # Non-string value raises PreProcessFail.
        reg_key = dfwinreg_fake.FakeWinRegistryKey("ProfileList")
        reg_key.AddValue(profiles_dir_val)
        int_val = dfwinreg_fake.FakeWinRegistryValue(
            "AllUsersProfile",
            data=b"\x01\x00\x00\x00",
            data_type=dfwinreg_definitions.REG_DWORD_LE,
        )
        reg_key.AddValue(int_val)
        with self.assertRaises(errors.PreProcessFail):
            plugin._ParseKey(test_mediator, reg_key, "AllUsersProfile")

        # Relative profile path gets prefixed with ProfilesDirectory.
        reg_key_rel = dfwinreg_fake.FakeWinRegistryKey("ProfileList")
        reg_key_rel.AddValue(profiles_dir_val)
        reg_key_rel.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "AllUsersProfile",
                data="All Users".encode("utf-16-le"),
                data_type=dfwinreg_definitions.REG_SZ,
            )
        )
        plugin._ParseKey(test_mediator, reg_key_rel, "AllUsersProfile")
        env_var = test_mediator.GetEnvironmentVariable("allusersprofile")
        self.assertEqual(env_var.value, "C:\\Users\\All Users")

        # Environment variable prefix path and duplicate warning.
        reg_key_abs = dfwinreg_fake.FakeWinRegistryKey("ProfileList")
        reg_key_abs.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "AllUsersProfile",
                data="%SystemDrive%\\AllUsers".encode("utf-16-le"),
                data_type=dfwinreg_definitions.REG_SZ,
            )
        )
        plugin._ParseKey(test_mediator, reg_key_abs, "AllUsersProfile")
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("preprocessing_warning"), 1
        )

    def testPathEnvironmentVariableEdgeCases(self):
        """Tests WindowsPathEnvironmentVariablePreprocessorPlugin error paths."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/Windows/System32/config/SYSTEM", b"regf")
        mount_point = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/"
        )
        searcher = file_system_searcher.FileSystemSearcher(
            file_system_builder.file_system, mount_point
        )

        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)
        plugin = windows.WindowsSystemRootEnvironmentVariablePlugin()

        # Missing relative path raises PreProcessFail, propagated by Collect.
        none_searcher = _TestNoneRelativePathSearcher(
            file_system_builder.file_system, mount_point
        )
        with self.assertRaises(errors.PreProcessFail):
            plugin.Collect(
                test_mediator, None, none_searcher, file_system_builder.file_system
            )

        # Duplicate environment variable produces a warning.
        plugin.Collect(test_mediator, None, searcher, file_system_builder.file_system)
        plugin.Collect(test_mediator, None, searcher, file_system_builder.file_system)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("preprocessing_warning"), 1
        )

    def testKnowledgeBasePluginsDuplicateWarnings(self):
        """Tests KeyError warning paths in Windows knowledge base plugins."""
        # WindowsAllUsersAppDataKnowledgeBasePlugin duplicate warning.
        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)
        test_mediator.AddEnvironmentVariable(
            artifacts.EnvironmentVariableArtifact(
                case_sensitive=False, name="programdata", value="C:\\ProgramData"
            )
        )
        kb_appdata = windows.WindowsAllUsersAppDataKnowledgeBasePlugin()
        kb_appdata.Collect(test_mediator)
        kb_appdata.Collect(test_mediator)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("preprocessing_warning"), 1
        )

        # WindowsAllUsersAppProfileKnowledgeBasePlugin KeyError warning.
        storage_writer = self._CreateTestStorageWriter()
        test_mediator = _TestFailingPreprocessMediator(
            storage_writer,
            fail_methods={"AddEnvironmentVariable": KeyError("dup")},
        )
        test_mediator._environment_variables["PROGRAMDATA"] = (
            artifacts.EnvironmentVariableArtifact(
                case_sensitive=False, name="programdata", value="C:\\ProgramData"
            )
        )
        kb_profile = windows.WindowsAllUsersAppProfileKnowledgeBasePlugin()
        kb_profile.Collect(test_mediator)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("preprocessing_warning"), 1
        )

        # WindowsProgramDataKnowledgeBasePlugin KeyError warning.
        storage_writer = self._CreateTestStorageWriter()
        test_mediator = _TestFailingPreprocessMediator(
            storage_writer,
            fail_methods={"AddEnvironmentVariable": KeyError("dup")},
        )
        test_mediator._environment_variables["ALLUSERSPROFILE"] = (
            artifacts.EnvironmentVariableArtifact(
                case_sensitive=False, name="allusersprofile", value="C:\\AllUsers"
            )
        )
        kb_progdata = windows.WindowsProgramDataKnowledgeBasePlugin()
        kb_progdata.Collect(test_mediator)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("preprocessing_warning"), 1
        )

    def testAvailableTimeZonesDuplicateAndStandardBias(self):
        """Tests duplicate time zone warning and non-zero standard_bias in TZI."""
        plugin = windows.WindowsAvailableTimeZonesPlugin()
        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        # 44-byte TZI with bias=0, standard_bias=60 (0x3c).
        tzi_data = b"\x00\x00\x00\x00\x3c\x00\x00\x00" + (b"\x00" * 36)
        reg_key = dfwinreg_fake.FakeWinRegistryKey("Custom Standard Time")
        reg_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "TZI", data=tzi_data, data_type=dfwinreg_definitions.REG_BINARY
            )
        )

        plugin._ParseKey(test_mediator, reg_key, None)
        tz_artifact = storage_writer.GetAttributeContainerByIndex("time_zone", 0)
        self.assertEqual(tz_artifact.offset, 60)

        # Adding the same time zone twice triggers KeyError warning.
        plugin._ParseKey(test_mediator, reg_key, None)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("preprocessing_warning"), 1
        )

    def testCodePageEventLogHostnameLanguageProductVersionTimeZoneErrors(self):
        """Tests error and warning paths in scalar Windows preprocessor plugins."""
        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        failing_mediator = _TestFailingPreprocessMediator(
            storage_writer,
            fail_methods={
                "AddWindowsEventLogProvider": KeyError("dup"),
                "SetCodePage": ValueError("bad cp"),
            },
        )

        # WindowsCodePagePlugin: non-str and SetCodePage ValueError.
        cp_plugin = windows.WindowsCodePagePlugin()
        with self.assertRaises(errors.PreProcessFail):
            cp_plugin._ParseValueData(test_mediator, 1252)
        cp_plugin._ParseValueData(failing_mediator, "99999")

        # WindowsEventLogPublishersPlugin: missing default value & KeyError.
        pub_plugin = windows.WindowsEventLogPublishersPlugin()
        empty_pub_key = dfwinreg_fake.FakeWinRegistryKey("{guid}")
        pub_plugin._ParseKey(test_mediator, empty_pub_key, None)

        pub_key = dfwinreg_fake.FakeWinRegistryKey("{guid}")
        pub_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "",
                data="TestSource".encode("utf-16-le"),
                data_type=dfwinreg_definitions.REG_SZ,
            )
        )
        pub_plugin._ParseKey(failing_mediator, pub_key, None)

        # WindowsEventLogSourcesPlugin: AddWindowsEventLogProvider KeyError.
        src_plugin = windows.WindowsEventLogSourcesPlugin()
        src_key = dfwinreg_fake.FakeWinRegistryKey(
            "TestSource",
            key_path_prefix="HKEY_LOCAL_MACHINE\\System",
            relative_key_path="EventLog\\Application\\TestSource",
        )
        src_plugin._ParseKey(failing_mediator, src_key, None)

        # WindowsHostnamePlugin: non-iterable non-str.
        host_plugin = windows.WindowsHostnamePlugin()
        with self.assertRaises(errors.PreProcessFail):
            host_plugin._ParseValueData(test_mediator, 42)

        # WindowsLanguagePlugin: non-str and invalid LCID.
        lang_plugin = windows.WindowsLanguagePlugin()
        with self.assertRaises(errors.PreProcessFail):
            lang_plugin._ParseValueData(test_mediator, 42)
        lang_plugin._ParseValueData(test_mediator, "zzzz")

        # WindowsSystemProductPlugin / Version / TimeZone: non-str.
        with self.assertRaises(errors.PreProcessFail):
            windows.WindowsSystemProductPlugin()._ParseValueData(test_mediator, 1)
        with self.assertRaises(errors.PreProcessFail):
            windows.WindowsSystemVersionPlugin()._ParseValueData(test_mediator, 1)
        with self.assertRaises(errors.PreProcessFail):
            windows.WindowsTimeZonePlugin()._ParseValueData(test_mediator, 1)

        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("preprocessing_warning"), 5
        )

    def testMountedDevicesServicesAndUserAccountsEdgeCases(self):
        """Tests edge cases in MountedDevices, Services, and UserAccounts plugins."""
        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        # WindowsMountedDevicesPlugin: GPT (24 bytes), ParseError on MBR/GPT,
        # UnicodeDecodeError on invalid UTF-16-LE, and AddArtifact KeyError.
        md_plugin = windows.WindowsMountedDevicesPlugin()
        md_key = dfwinreg_fake.FakeWinRegistryKey("MountedDevices")
        # 24-byte GPT partition entry.
        md_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "\\DosDevices\\G:",
                data=b"DMIO:ID:" + bytes(range(16)),
                data_type=dfwinreg_definitions.REG_BINARY,
            )
        )
        # Odd-length bytes causing UnicodeDecodeError for UTF-16-LE.
        md_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "\\DosDevices\\X:",
                data=b"\x01",
                data_type=dfwinreg_definitions.REG_BINARY,
            )
        )
        md_plugin._ParseKey(test_mediator, md_key, None)

        # MBR (12 bytes) and GPT (24 bytes) ParseError paths + AddArtifact KeyError.
        err_key = dfwinreg_fake.FakeWinRegistryKey("MountedDevices")
        err_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "\\DosDevices\\M:",
                data=b"\x00" * 12,
                data_type=dfwinreg_definitions.REG_BINARY,
            )
        )
        err_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "\\DosDevices\\P:",
                data=b"\x00" * 24,
                data_type=dfwinreg_definitions.REG_BINARY,
            )
        )
        failing_mediator = _TestFailingPreprocessMediator(
            storage_writer,
            fail_methods={
                "AddArtifact": KeyError("dup"),
                "AddUserAccount": KeyError("dup"),
            },
        )
        failing_md_plugin = _TestFailingMountedDevicesPlugin()
        failing_md_plugin._ParseKey(failing_mediator, err_key, None)

        # WindowsServicesAndDriversPlugin: AddArtifact KeyError.
        svc_plugin = windows.WindowsServicesAndDriversPlugin()
        svc_key = dfwinreg_fake.FakeWinRegistryKey("MyService")
        svc_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "Type",
                data=b"\x10\x00\x00\x00",
                data_type=dfwinreg_definitions.REG_DWORD_LE,
            )
        )
        svc_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "Start",
                data=b"\x02\x00\x00\x00",
                data_type=dfwinreg_definitions.REG_DWORD_LE,
            )
        )
        svc_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "ObjectName",
                data="LocalSystem".encode("utf-16-le"),
                data_type=dfwinreg_definitions.REG_SZ,
            )
        )
        svc_plugin._ParseKey(failing_mediator, svc_key, None)

        # WindowsUserAccountsPlugin: trailing backslash, empty username warning,
        # and AddUserAccount KeyError.
        ua_plugin = windows.WindowsUserAccountsPlugin()
        self.assertEqual(
            ua_plugin._GetUsernameFromProfilePath("C:\\Users\\alice\\"), "alice"
        )
        ua_key = dfwinreg_fake.FakeWinRegistryKey("S-1-5-21-1")
        ua_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "ProfileImagePath",
                data="\\\\".encode("utf-16-le"),
                data_type=dfwinreg_definitions.REG_SZ,
            )
        )
        ua_plugin._ParseKey(failing_mediator, ua_key, "ProfileImagePath")

        # Warnings: 1 (UTF-16) + 2 (MBR/GPT parse) + 2 (AddArtifact) + 1 (svc) + 2 (ua)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("preprocessing_warning"), 8
        )


if __name__ == "__main__":
    unittest.main()
