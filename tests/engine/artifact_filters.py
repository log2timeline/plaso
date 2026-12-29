#!/usr/bin/env python3
"""Tests for the artifacts file filter functions."""

import io
import os
import unittest

from artifacts import reader as artifacts_reader
from artifacts import registry as artifacts_registry

from dfvfs.helpers import fake_file_system_builder
from dfvfs.helpers import file_system_searcher
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.path import fake_path_spec
from dfvfs.resolver import resolver as path_spec_resolver

from dfwinreg import regf as dfwinreg_regf
from dfwinreg import registry as dfwinreg_registry
from dfwinreg import registry_searcher as dfwinreg_registry_searcher

from plaso.containers import artifacts
from plaso.engine import artifact_filters
from plaso.serializer import json_serializer

from tests import test_lib as shared_test_lib


class ArtifactDefinitionsFiltersHelperTest(shared_test_lib.BaseTestCase):
    """Tests for artifact definitions filters helper."""

    # pylint: disable=protected-access

    def _CreateTestArtifactDefinitionsFiltersHelper(self):
        """Creates an artifact definitions filters helper for testing.

        Returns:
          ArtifactDefinitionsFiltersHelper: artifact definitions filters helper.

        Raises:
          SkipTest: if the path inside the test data directory does not exist and
              the test should be skipped.
        """
        registry = artifacts_registry.ArtifactDefinitionsRegistry()
        reader = artifacts_reader.YamlArtifactsReader()

        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        registry.ReadFromDirectory(reader, test_artifacts_path)

        return artifact_filters.ArtifactDefinitionsFiltersHelper(registry)

    def _CreateTestUserAccounts(self):
        """Creates user accounts for testing Windows paths.

        Returns:
          list[UserAccountArtifact]: user accounts.
        """
        test_user1 = artifacts.UserAccountArtifact(
            identifier="1000",
            path_separator="\\",
            user_directory="C:\\Users\\testuser1",
            username="testuser1",
        )

        test_user2 = artifacts.UserAccountArtifact(
            identifier="1001",
            path_separator="\\",
            user_directory="%SystemDrive%\\Users\\testuser2",
            username="testuser2",
        )

        return [test_user1, test_user2]

    def testBuildFindSpecsWithFileSystem(self):
        """Tests the BuildFindSpecs function for file type artifacts."""
        test_file_path = self._GetTestFilePath(["evtx", "System.evtx"])
        self._SkipIfPathNotExists(test_file_path)

        test_file_path = self._GetTestFilePath(["evtx", "System2.evtx"])
        self._SkipIfPathNotExists(test_file_path)

        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        test_file_path = self._GetTestFilePath(["testdir", "filter_3.txt"])
        self._SkipIfPathNotExists(test_file_path)

        artifact_filter_names = ["TestFiles", "TestFiles2"]
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="SystemDrive", value="C:"
        )
        test_user_accounts = self._CreateTestUserAccounts()

        test_filters_helper.BuildFindSpecs(
            artifact_filter_names,
            environment_variables=[environment_variable],
            user_accounts=test_user_accounts,
        )

        self.assertEqual(len(test_filters_helper.file_system_find_specs), 17)
        self.assertEqual(len(test_filters_helper.registry_find_specs), 0)

        # Last find_spec should contain the testuser2 profile path.
        location_segments = sorted(
            [
                find_spec._location_segments
                for find_spec in test_filters_helper.file_system_find_specs
            ]
        )
        path_segments = [
            "Users",
            "testuser2",
            "Documents",
            "WindowsPowerShell",
            "profile\\.ps1",
        ]
        self.assertEqual(location_segments[2], path_segments)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="."
        )
        file_system = path_spec_resolver.Resolver.OpenFileSystem(path_spec)
        searcher = file_system_searcher.FileSystemSearcher(file_system, path_spec)

        path_spec_generator = searcher.Find(
            find_specs=test_filters_helper.file_system_find_specs
        )
        self.assertIsNotNone(path_spec_generator)

        path_specs = list(path_spec_generator)

        # Two evtx, one symbolic link to evtx, one AUTHORS, two filter_*.txt files,
        # total 6 path specifications.
        self.assertEqual(len(path_specs), 6)

    def testBuildFindSpecsWithFileSystemAndGroup(self):
        """Tests the BuildFindSpecs function for file type artifacts."""
        test_file_path = self._GetTestFilePath(["evtx", "System.evtx"])
        self._SkipIfPathNotExists(test_file_path)

        test_file_path = self._GetTestFilePath(["evtx", "System2.evtx"])
        self._SkipIfPathNotExists(test_file_path)

        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        test_file_path = self._GetTestFilePath(["testdir", "filter_3.txt"])
        self._SkipIfPathNotExists(test_file_path)

        artifact_filter_names = ["TestGroupExtract"]
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="SystemDrive", value="C:"
        )
        test_user_accounts = self._CreateTestUserAccounts()

        test_filters_helper.BuildFindSpecs(
            artifact_filter_names,
            environment_variables=[environment_variable],
            user_accounts=test_user_accounts,
        )

        self.assertEqual(len(test_filters_helper.file_system_find_specs), 17)
        self.assertEqual(len(test_filters_helper.registry_find_specs), 0)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="."
        )
        file_system = path_spec_resolver.Resolver.OpenFileSystem(path_spec)
        searcher = file_system_searcher.FileSystemSearcher(file_system, path_spec)

        path_spec_generator = searcher.Find(
            find_specs=test_filters_helper.file_system_find_specs
        )
        self.assertIsNotNone(path_spec_generator)

        path_specs = list(path_spec_generator)

        # Two evtx, one symbolic link to evtx, one AUTHORS, two filter_*.txt
        # files, which total 6 path specifications.
        self.assertEqual(len(path_specs), 6)

    def testBuildFindSpecsWithStoredUserAccounts(self):
        """Tests the BuildFindSpecs function with user accounts from storage."""
        registry = artifacts_registry.ArtifactDefinitionsRegistry()
        reader = artifacts_reader.YamlArtifactsReader()

        file_object = io.StringIO(
            "name: TestWebCache\n"
            "doc: Test Doc\n"
            "sources:\n"
            "- type: FILE\n"
            "  attributes:\n"
            "    paths:\n"
            "    - '%%users.localappdata%%\\Microsoft\\Windows\\WebCache\\"
            "WebCacheV*.dat'\n"
            "    separator: '\\'\n"
            "supported_os: [Windows]\n"
        )
        registry.ReadFileObject(reader, file_object)

        # User accounts read back from storage do not preserve the path segment
        # separator.
        serializer = json_serializer.JSONAttributeContainerSerializer
        test_user_accounts = [
            serializer.ReadSerializedDict(serializer.WriteSerializedDict(user_account))
            for user_account in self._CreateTestUserAccounts()
        ]

        test_filters_helper = artifact_filters.ArtifactDefinitionsFiltersHelper(
            registry
        )
        test_filters_helper.BuildFindSpecs(
            ["TestWebCache"], user_accounts=test_user_accounts
        )

        self.assertEqual(len(test_filters_helper.file_system_find_specs), 4)

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        for path in (
            "/Users/testuser1/AppData/Local/Microsoft/Windows/WebCache/WebCacheV01.dat",
            (
                "/Users/testuser2/Local Settings/Application Data/Microsoft/Windows/"
                "WebCache/WebCacheV24.dat"
            ),
            # Near-misses: a user that is not a known user account and a file
            # name that does not match the path filter.
            "/Users/testuser3/AppData/Local/Microsoft/Windows/WebCache/WebCacheV01.dat",
            "/Users/testuser1/AppData/Local/Microsoft/Windows/WebCache/V01.log",
        ):
            file_system_builder.AddFile(path, b"")

        mount_point = fake_path_spec.FakePathSpec(location="/")
        searcher = file_system_searcher.FileSystemSearcher(
            file_system_builder.file_system, mount_point
        )

        locations = sorted(
            path_spec.location
            for path_spec in searcher.Find(
                find_specs=test_filters_helper.file_system_find_specs
            )
        )
        expected_locations = [
            "/Users/testuser1/AppData/Local/Microsoft/Windows/WebCache/WebCacheV01.dat",
            (
                "/Users/testuser2/Local Settings/Application Data/Microsoft/Windows/"
                "WebCache/WebCacheV24.dat"
            ),
        ]
        self.assertEqual(locations, expected_locations)

    def testBuildFindSpecsWithRegistry(self):
        """Tests the BuildFindSpecs function on Windows Registry sources."""
        artifact_filter_names = ["TestRegistry", "TestRegistryValue"]
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        test_filters_helper.BuildFindSpecs(artifact_filter_names)

        # There should be 3 Windows Registry find specifications.
        self.assertEqual(len(test_filters_helper.file_system_find_specs), 0)
        self.assertEqual(len(test_filters_helper.registry_find_specs), 3)

        file_entry = self._GetTestFileEntry(["SYSTEM"])
        file_object = file_entry.GetFileObject()

        registry_file = dfwinreg_regf.REGFWinRegistryFile(ascii_codepage="cp1252")
        registry_file.Open(file_object)

        win_registry = dfwinreg_registry.WinRegistry()
        key_path_prefix = win_registry.GetRegistryFileMapping(registry_file)
        registry_file.SetKeyPathPrefix(key_path_prefix)
        win_registry.MapFile(key_path_prefix, registry_file)

        searcher = dfwinreg_registry_searcher.WinRegistrySearcher(win_registry)
        key_paths = list(
            searcher.Find(find_specs=test_filters_helper.registry_find_specs)
        )

        self.assertIsNotNone(key_paths)
        self.assertEqual(len(key_paths), 8)

    def testCheckKeyCompatibility(self):
        """Tests the CheckKeyCompatibility function."""
        test_filter_file = self._CreateTestArtifactDefinitionsFiltersHelper()

        # Compatible Key.
        key_path = "HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Control"
        compatible_key = test_filter_file.CheckKeyCompatibility(key_path)
        self.assertTrue(compatible_key)

        # NOT a Compatible Key.
        key_path = "HKEY_USERS\\S-1-5-18"
        compatible_key = test_filter_file.CheckKeyCompatibility(key_path)
        self.assertTrue(compatible_key)

    def testBuildFindSpecsWithMultipleSources(self):
        """Tests the BuildFindSpecs function with multiple sources.

        The first sources of the artifact definition do not apply: an unsupported
        source type, an unsupported Windows Registry key and a users variable
        without user accounts.
        """
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        test_filters_helper.BuildFindSpecs(["TestMultipleSources"])

        self.assertEqual(len(test_filters_helper.file_system_find_specs), 1)
        self.assertEqual(len(test_filters_helper.registry_find_specs), 0)
        self.assertEqual(
            test_filters_helper.file_system_artifact_names, {"TestMultipleSources"}
        )
        self.assertEqual(test_filters_helper.registry_artifact_names, set())

        location_segments = test_filters_helper.file_system_find_specs[
            0
        ]._location_segments
        self.assertEqual(location_segments, ["a_directory", "another_file"])

    def testBuildFindSpecsWithAlias(self):
        """Tests the BuildFindSpecs function with an artifact definition alias."""
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        test_filters_helper.BuildFindSpecs(["TestFilesAlias"])

        self.assertEqual(len(test_filters_helper.file_system_find_specs), 1)
        self.assertEqual(
            test_filters_helper.file_system_artifact_names, {"TestAliasedFiles"}
        )

        location_segments = test_filters_helper.file_system_find_specs[
            0
        ]._location_segments
        self.assertEqual(location_segments, ["passwords\\.txt"])

    def testBuildFindSpecsWithNestedGroup(self):
        """Tests the BuildFindSpecs function with a nested group."""
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        test_filters_helper.BuildFindSpecs(["TestNestedGroup"])

        self.assertEqual(len(test_filters_helper.file_system_find_specs), 1)
        self.assertEqual(
            test_filters_helper.file_system_artifact_names, {"TestAliasedFiles"}
        )

    def testBuildFindSpecsWithUndefinedName(self):
        """Tests the BuildFindSpecs function with an undefined name."""
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        test_filters_helper.BuildFindSpecs(["DoesNotExist"])

        self.assertEqual(len(test_filters_helper.file_system_find_specs), 0)
        self.assertEqual(len(test_filters_helper.registry_find_specs), 0)
        self.assertEqual(test_filters_helper.file_system_artifact_names, set())

    def testBuildFindSpecsWithUndefinedGroupMember(self):
        """Tests the BuildFindSpecs function with an undefined group member."""
        registry = artifacts_registry.ArtifactDefinitionsRegistry()
        reader = artifacts_reader.YamlArtifactsReader()

        artifact_definition_values = [
            {
                "name": "TestFile",
                "doc": "Test file artifact definition.",
                "sources": [
                    {
                        "type": "FILE",
                        "attributes": {
                            "paths": ["\\Windows\\test.txt"],
                            "separator": "\\",
                        },
                    }
                ],
            },
            {
                "name": "TestGroupWithUndefined",
                "doc": "Test group with an undefined artifact definition.",
                "sources": [
                    {
                        "type": "ARTIFACT_GROUP",
                        "attributes": {"names": ["DoesNotExist", "TestFile"]},
                    }
                ],
            },
        ]
        for values in artifact_definition_values:
            definition = reader.ReadArtifactDefinitionValues(values)
            registry.RegisterDefinition(definition)

        test_filters_helper = artifact_filters.ArtifactDefinitionsFiltersHelper(
            registry
        )

        # The undefined group member should be skipped.
        test_filters_helper.BuildFindSpecs(["TestGroupWithUndefined"])

        self.assertEqual(len(test_filters_helper.file_system_find_specs), 1)
        self.assertEqual(len(test_filters_helper.registry_find_specs), 0)

    def testBuildFindSpecsWithUsersVariableWithoutUserAccounts(self):
        """Tests the BuildFindSpecs function with a users variable."""
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        test_filters_helper.BuildFindSpecs(["TestUsersFiles"])

        self.assertEqual(len(test_filters_helper.file_system_find_specs), 0)

        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()
        test_user_accounts = self._CreateTestUserAccounts()

        test_filters_helper.BuildFindSpecs(
            ["TestUsersFiles"], user_accounts=test_user_accounts
        )

        location_segments = sorted(
            find_spec._location_segments
            for find_spec in test_filters_helper.file_system_find_specs
        )
        expected_location_segments = [
            ["Users", "testuser1", "a_file"],
            ["Users", "testuser2", "a_file"],
        ]
        self.assertEqual(location_segments, expected_location_segments)

    def testBuildFindSpecsFromArtifact(self):
        """Tests the _BuildFindSpecsFromArtifact function."""
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        environment_variables = [
            artifacts.EnvironmentVariableArtifact(
                case_sensitive=False, name="SystemDrive", value="C:"
            )
        ]

        # Test a file source artifact definition.
        definition = test_filters_helper._artifacts_registry.GetDefinitionByName(
            "TestFiles3"
        )
        find_specs = test_filters_helper._BuildFindSpecsFromArtifact(
            definition, environment_variables, []
        )
        self.assertEqual(len(find_specs), 2)

        location_segments = sorted(
            [find_spec._location_segments for find_spec in find_specs]
        )
        self.assertEqual(
            location_segments, [["a_directory"], ["a_directory", "a_file"]]
        )

        self.assertEqual(test_filters_helper.file_system_artifact_names, {"TestFiles3"})
        self.assertEqual(test_filters_helper.registry_artifact_names, set())

        # Test a Windows Registry key source artifact definition.
        definition = test_filters_helper._artifacts_registry.GetDefinitionByName(
            "TestRegistry"
        )
        find_specs = test_filters_helper._BuildFindSpecsFromArtifact(
            definition, environment_variables, []
        )
        self.assertEqual(len(find_specs), 1)

        expected_key_path_segments = [
            "HKEY_LOCAL_MACHINE",
            "System",
            "ControlSet.*",
            "Control",
            "SecurityProviders",
            ".*",
        ]
        self.assertEqual(find_specs[0]._key_path_segments, expected_key_path_segments)
        self.assertEqual(test_filters_helper.registry_artifact_names, {"TestRegistry"})

        # Test a Windows Registry value source artifact definition, of which only
        # the keys are extracted.
        definition = test_filters_helper._artifacts_registry.GetDefinitionByName(
            "TestRegistryValue"
        )
        find_specs = test_filters_helper._BuildFindSpecsFromArtifact(
            definition, environment_variables, []
        )
        self.assertEqual(len(find_specs), 2)

        key_path_segments = sorted(
            [find_spec._key_path_segments for find_spec in find_specs]
        )
        expected_key_path_segments = [
            "HKEY_LOCAL_MACHINE",
            "System",
            "ControlSet001",
            "Control",
            "Session\\ Manager",
        ]
        self.assertEqual(key_path_segments[0], expected_key_path_segments)

        self.assertEqual(
            test_filters_helper.registry_artifact_names,
            {"TestRegistry", "TestRegistryValue"},
        )

        # Test an artifact group source artifact definition.
        definition = test_filters_helper._artifacts_registry.GetDefinitionByName(
            "TestGroupExport"
        )
        find_specs = test_filters_helper._BuildFindSpecsFromArtifact(
            definition, environment_variables, []
        )
        self.assertEqual(len(find_specs), 4)

        location_segments = sorted(
            [find_spec._location_segments for find_spec in find_specs]
        )
        expected_location_segments = [
            ["a_directory"],
            ["a_directory", "a_file"],
            ["a_directory", "another_file"],
            ["passwords\\.txt"],
        ]
        self.assertEqual(location_segments, expected_location_segments)

        self.assertEqual(
            test_filters_helper.file_system_artifact_names,
            {"TestFiles3", "TestFiles4"},
        )

        # Test with multiple sources and a Windows Registry key with globstars.
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        definition = test_filters_helper._artifacts_registry.GetDefinitionByName(
            "TestMultipleSources"
        )
        find_specs = test_filters_helper._BuildFindSpecsFromArtifact(definition, [], [])
        self.assertEqual(len(find_specs), 1)
        self.assertIsInstance(find_specs[0], file_system_searcher.FindSpec)

        definition = test_filters_helper._artifacts_registry.GetDefinitionByName(
            "TestRegistryKey"
        )
        find_specs = test_filters_helper._BuildFindSpecsFromArtifact(definition, [], [])
        # Two globstars that expand to 10 levels each and one key path.
        self.assertEqual(len(find_specs), 21)
        for find_spec in find_specs:
            self.assertIsInstance(find_spec, dfwinreg_registry_searcher.FindSpec)

        self.assertEqual(
            test_filters_helper.registry_artifact_names, {"TestRegistryKey"}
        )

        # Test that the find specifications are not stored by the helper.
        self.assertEqual(len(test_filters_helper.file_system_find_specs), 0)
        self.assertEqual(len(test_filters_helper.registry_find_specs), 0)

    def testBuildFindSpecsFromGroupName(self):
        """Tests the _BuildFindSpecsFromGroupName function."""
        test_filters_helper = self._CreateTestArtifactDefinitionsFiltersHelper()

        environment_variables = [
            artifacts.EnvironmentVariableArtifact(
                case_sensitive=False, name="SystemDrive", value="C:"
            )
        ]

        find_specs = test_filters_helper._BuildFindSpecsFromGroupName(
            "TestFiles4", environment_variables, []
        )
        self.assertEqual(len(find_specs), 2)

        location_segments = sorted(
            [find_spec._location_segments for find_spec in find_specs]
        )
        expected_location_segments = [
            ["a_directory", "another_file"],
            ["passwords\\.txt"],
        ]
        self.assertEqual(location_segments, expected_location_segments)

        self.assertEqual(test_filters_helper.file_system_artifact_names, {"TestFiles4"})

        # Test with a name that does not match an artifact definition.
        find_specs = test_filters_helper._BuildFindSpecsFromGroupName(
            "Bogus", environment_variables, []
        )
        self.assertEqual(find_specs, [])

        # Test with a group and an alias.
        find_specs = test_filters_helper._BuildFindSpecsFromGroupName(
            "TestGroupExport", [], []
        )
        self.assertEqual(len(find_specs), 4)

        find_specs = test_filters_helper._BuildFindSpecsFromGroupName(
            "TestFilesAlias", [], []
        )
        self.assertEqual(len(find_specs), 1)

    def testBuildFindSpecsFromFileSourcePath(self):
        """Tests the _BuildFindSpecsFromFileSourcePath function on file sources."""
        test_filter_file = self._CreateTestArtifactDefinitionsFiltersHelper()

        separator = "\\"
        test_user_accounts = []

        # Test expansion of environment variables.
        path_entry = "%%environ_systemroot%%\\test_data\\*.evtx"
        artifact_name = "Test"
        environment_variable = [
            artifacts.EnvironmentVariableArtifact(
                case_sensitive=False, name="SystemRoot", value="C:\\Windows"
            )
        ]

        find_specs = test_filter_file._BuildFindSpecsFromFileSourcePath(
            artifact_name,
            path_entry,
            separator,
            environment_variable,
            test_user_accounts,
            enable_artifacts_map=True,
        )

        # Should build 1 find_spec.
        self.assertEqual(len(find_specs), 1)

        # Location segments should be equivalent to \Windows\test_data\*.evtx.
        # Underscores are not escaped in regular expressions in supported versions
        # of Python 3. See https://bugs.python.org/issue2650.
        expected_location_segments = ["Windows", "test_data", ".*\\.evtx"]

        self.assertEqual(find_specs[0]._location_segments, expected_location_segments)

        # Test expansion of globs.
        path_entry = "\\test_data\\**"
        artifact_name = "Test"
        find_specs = test_filter_file._BuildFindSpecsFromFileSourcePath(
            artifact_name,
            path_entry,
            separator,
            environment_variable,
            test_user_accounts,
            enable_artifacts_map=True,
        )

        # Glob expansion should by default recurse ten levels.
        self.assertEqual(len(find_specs), 10)

        # Last entry in find_specs list should be 10 levels of depth.
        # Underscores are not escaped in regular expressions in supported versions
        # of Python 3. See https://bugs.python.org/issue2650
        expected_location_segments = ["test_data"]

        expected_location_segments.extend(
            [".*", ".*", ".*", ".*", ".*", ".*", ".*", ".*", ".*", ".*"]
        )

        self.assertEqual(find_specs[9]._location_segments, expected_location_segments)

        # Test expansion of user home directories
        separator = "/"
        test_user1 = artifacts.UserAccountArtifact(
            user_directory="/homes/testuser1", username="testuser1"
        )
        test_user2 = artifacts.UserAccountArtifact(
            user_directory="/home/testuser2", username="testuser2"
        )
        test_user_accounts = [test_user1, test_user2]

        path_entry = "%%users.homedir%%/.thumbnails/**3"
        artifact_name = "Test"
        find_specs = test_filter_file._BuildFindSpecsFromFileSourcePath(
            artifact_name,
            path_entry,
            separator,
            environment_variable,
            test_user_accounts,
            enable_artifacts_map=True,
        )

        # 6 find specs should be created for testuser1 and testuser2.
        self.assertEqual(len(find_specs), 6)

        # Last entry in find_specs list should be testuser2 with a depth of 3
        expected_location_segments = [
            "home",
            "testuser2",
            "\\.thumbnails",
            ".*",
            ".*",
            ".*",
        ]
        self.assertEqual(find_specs[5]._location_segments, expected_location_segments)

        # Test Windows path with profile directories and globs with a depth of 4.
        separator = "\\"
        test_user1 = artifacts.UserAccountArtifact(
            path_separator="\\",
            user_directory="C:\\Users\\testuser1",
            username="testuser1",
        )
        test_user2 = artifacts.UserAccountArtifact(
            path_separator="\\",
            user_directory="%SystemDrive%\\Users\\testuser2",
            username="testuser2",
        )
        test_user_accounts = [test_user1, test_user2]

        path_entry = "%%users.userprofile%%\\AppData\\**4"
        artifact_name = "Test"
        find_specs = test_filter_file._BuildFindSpecsFromFileSourcePath(
            artifact_name,
            path_entry,
            separator,
            environment_variable,
            test_user_accounts,
            enable_artifacts_map=True,
        )

        # 8 find specs should be created for testuser1 and testuser2.
        self.assertEqual(len(find_specs), 8)

        # Last entry in find_specs list should be testuser2, with a depth of 4.
        expected_location_segments = [
            "Users",
            "testuser2",
            "AppData",
            ".*",
            ".*",
            ".*",
            ".*",
        ]
        self.assertEqual(find_specs[7]._location_segments, expected_location_segments)

        path_entry = "%%users.localappdata%%\\Microsoft\\**4"
        artifact_name = "Test"
        find_specs = test_filter_file._BuildFindSpecsFromFileSourcePath(
            artifact_name,
            path_entry,
            separator,
            environment_variable,
            test_user_accounts,
            enable_artifacts_map=True,
        )

        # 16 find specs should be created for testuser1 and testuser2.
        self.assertEqual(len(find_specs), 16)

        # Last entry in find_specs list should be testuser2, with a depth of 4.
        expected_location_segments = [
            "Users",
            "testuser2",
            "Local\\ Settings",
            "Application\\ Data",
            "Microsoft",
            ".*",
            ".*",
            ".*",
            ".*",
        ]
        self.assertEqual(find_specs[15]._location_segments, expected_location_segments)

        # Test that paths are added to artifacts trie.
        self.assertIn(os.sep, test_filter_file.artifacts_trie.root.children)
        path_trie_node = test_filter_file.artifacts_trie.root.children[os.sep]
        path_trie_node_children = path_trie_node.children
        self.assertEqual(path_trie_node.artifacts_names, [])
        self.assertEqual(len(path_trie_node_children), 5)
        self.assertIn("Windows", path_trie_node_children)
        self.assertIn("test_data", path_trie_node_children)
        self.assertIn("home", path_trie_node_children)
        self.assertIn("Users", path_trie_node_children)
        self.assertIn("homes", path_trie_node_children)

        self.assertEqual(path_trie_node_children["Windows"].artifacts_names, [])
        self.assertIn("test_data", path_trie_node_children["Windows"].children)

        test_data_children = path_trie_node_children["test_data"].children
        self.assertEqual(path_trie_node_children["test_data"].artifacts_names, [])
        self.assertEqual(len(test_data_children), 1)
        self.assertIn("*", test_data_children)

        star_children = test_data_children["*"].children
        self.assertEqual(test_data_children["*"].artifacts_names, [artifact_name])
        self.assertEqual(len(star_children), 1)
        self.assertIn("*", star_children)

        self.assertEqual(star_children["*"].artifacts_names, [artifact_name])
        self.assertEqual(len(star_children["*"].children), 1)
        self.assertIn("*", star_children["*"].children)

        self.assertEqual(path_trie_node_children["home"].artifacts_names, [])
        self.assertIn("testuser2", path_trie_node_children["home"].children)

        self.assertEqual(path_trie_node_children["Users"].artifacts_names, [])
        self.assertIn("testuser2", path_trie_node_children["Users"].children)

        self.assertEqual(path_trie_node_children["homes"].artifacts_names, [])
        self.assertIn("testuser1", path_trie_node_children["homes"].children)

    def testBuildFindSpecsFromRegistrySourceKey(self):
        """Tests the _BuildFindSpecsFromRegistrySourceKey function."""
        test_filter_file = self._CreateTestArtifactDefinitionsFiltersHelper()

        # Test expansion of multiple repeated stars.
        key_path = "HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Control\\**"
        find_specs = test_filter_file._BuildFindSpecsFromRegistrySourceKey(key_path)

        # Glob expansion should by default recurse ten levels.
        self.assertEqual(len(find_specs), 10)

        # The dfwinreg.FindSpec calls glob2regex, thus the dot in ControlSet.*
        first_expected_key_path_segments = [
            "HKEY_LOCAL_MACHINE",
            "System",
            "ControlSet.*",
            "Control",
            ".*",
        ]
        last_expected_key_path_segments = [
            "HKEY_LOCAL_MACHINE",
            "System",
            "ControlSet.*",
            "Control",
            ".*",
            ".*",
            ".*",
            ".*",
            ".*",
            ".*",
            ".*",
            ".*",
            ".*",
            ".*",
        ]

        first_find_spec = find_specs[0]
        last_find_spec = find_specs[-1]
        self.assertEqual(
            first_find_spec._key_path_segments, first_expected_key_path_segments
        )
        self.assertEqual(
            last_find_spec._key_path_segments, last_expected_key_path_segments
        )

        # Test CurrentControlSet
        key_path = "HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Control"
        find_specs = test_filter_file._BuildFindSpecsFromRegistrySourceKey(key_path)

        self.assertEqual(len(find_specs), 1)

        # The dfwinreg.FindSpec calls glob2regex, thus the dot in ControlSet.*
        expected_key_path_segments = [
            "HKEY_LOCAL_MACHINE",
            "System",
            "ControlSet.*",
            "Control",
        ]

        self.assertEqual(find_specs[0]._key_path_segments, expected_key_path_segments)

        # Test expansion of user home directories
        key_path = "HKEY_USERS\\%%users.sid%%\\Software"
        find_specs = test_filter_file._BuildFindSpecsFromRegistrySourceKey(key_path)

        self.assertEqual(len(find_specs), 1)

        expected_key_path_segments = ["HKEY_CURRENT_USER", "Software"]

        self.assertEqual(find_specs[0]._key_path_segments, expected_key_path_segments)

        # Test expansion of single star
        key_path = "HKEY_LOCAL_MACHINE\\Software\\*\\Classes"
        find_specs = test_filter_file._BuildFindSpecsFromRegistrySourceKey(key_path)

        self.assertEqual(len(find_specs), 1)

        expected_key_path_segments = ["HKEY_LOCAL_MACHINE", "Software", ".*", "Classes"]

        self.assertEqual(find_specs[0]._key_path_segments, expected_key_path_segments)


if __name__ == "__main__":
    unittest.main()
