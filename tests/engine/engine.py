#!/usr/bin/env python3
"""Tests the engine."""

import os
import unittest

from artifacts import registry as artifacts_registry

from dfvfs.helpers import fake_file_system_builder
from dfvfs.helpers import file_system_searcher
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.lib import errors as dfvfs_errors
from dfvfs.path import factory as path_spec_factory
from dfvfs.path import path_spec
from dfvfs.resolver import context
from dfvfs.resolver import resolver as path_spec_resolver
from dfvfs.vfs import file_system as dfvfs_file_system

from plaso.containers import artifacts as containers_artifacts
from plaso.engine import configurations
from plaso.engine import engine
from plaso.lib import errors
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib


class TestEngine(engine.BaseEngine):
    """Class that defines the processing engine for testing."""

    def __init__(self, file_systems=None):
        """Initialize a test engine object.

        Args:
          file_systems (Optional[dict[str, dfvfs.FileSystem]]): file systems per
              volume location, where None represents a single Windows file system
              that is used for every location.
        """
        file_system = None
        if file_systems is None:
            file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
            test_file_path = shared_test_lib.GetTestFilePath(["SOFTWARE"])
            file_system_builder.AddFileReadData(
                "/Windows/System32/config/SOFTWARE", test_file_path
            )
            test_file_path = shared_test_lib.GetTestFilePath(["SYSTEM"])
            file_system_builder.AddFileReadData(
                "/Windows/System32/config/SYSTEM", test_file_path
            )
            file_system = file_system_builder.file_system

        super().__init__()
        self._file_system = file_system
        self._file_systems = file_systems
        self._mount_point = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/"
        )

    def GetSourceFileSystem(self, file_system_path_spec, resolver_context=None):
        """Retrieves the file system of the source.

        Args:
          file_system_path_spec (dfvfs.PathSpec): path specifications of
              the source file system to process.
          resolver_context (dfvfs.Context): resolver context.

        Returns:
          tuple: containing:

            dfvfs.FileSystem: file system
            path.PathSpec: mount point path specification. The mount point path
                specification refers to either a directory or a volume on a storage
                media device or image. It is needed by the dfVFS file system
                searcher (FileSystemSearcher) to indicate the base location of
                the file system
        """
        if self._file_systems is None:
            return self._file_system, self._mount_point

        return self._file_systems[file_system_path_spec.location], self._mount_point


class BaseEngineTest(shared_test_lib.BaseTestCase):
    """Tests for the engine object."""

    # pylint: disable=protected-access

    _PREFERRED_BACK_END_NAMES = [
        "PREFERRED_EXT_BACK_END",
        "PREFERRED_FAT_BACK_END",
        "PREFERRED_GPT_BACK_END",
        "PREFERRED_HFS_BACK_END",
        "PREFERRED_NTFS_BACK_END",
    ]

    def testCheckExcludedPathSpec(self):
        """Tests the _CheckExcludedPathSpec function."""
        resolver_context = context.Context()

        with shared_test_lib.TempDirectory() as temp_directory:
            path_specs = {}
            for path_segments in (
                ("a_file",),
                ("source",),
                ("source", "a_file"),
                ("source", "another_file"),
                ("source2",),
                ("source2", "a_file"),
                ("source2", "another_file"),
                ("source_file",),
            ):
                path = os.path.join(temp_directory, *path_segments)
                if path_segments[-1].endswith("file"):
                    with open(path, "w", encoding="utf-8") as file_object:
                        file_object.write("test")
                else:
                    os.mkdir(path)

                path_specs["/".join(path_segments)] = (
                    path_spec_factory.Factory.NewPathSpec(
                        dfvfs_definitions.TYPE_INDICATOR_OS, location=path
                    )
                )

            file_system = path_spec_resolver.Resolver.OpenFileSystem(
                path_specs["source"], resolver_context=resolver_context
            )

            relative_path = os.path.join(os.path.sep, "a_file")
            absolute_path = path_specs["a_file"].location

            for sources, excluded_path, expected_names in (
                # A directory source.
                (["source"], relative_path, ["source/a_file"]),
                (["source"], path_specs["source/a_file"].location, []),
                # Multiple directory sources, where the location of one is a prefix
                # of the location of the other.
                (
                    ["source", "source2"],
                    relative_path,
                    ["source/a_file", "source2/a_file"],
                ),
                (
                    ["source2", "source"],
                    relative_path,
                    ["source/a_file", "source2/a_file"],
                ),
                (["source", "source2"], os.path.join(os.path.sep, "2"), []),
                (["source", "source2"], os.path.join(os.path.sep, "2", "a_file"), []),
                (
                    ["source", "source_file"],
                    path_specs["source_file"].location,
                    ["source_file"],
                ),
                # A single file source.
                (["a_file"], absolute_path, ["a_file"]),
                (["a_file"], relative_path, []),
                # A directory and a single file source.
                (["source", "a_file"], absolute_path, ["a_file"]),
                (["source", "a_file"], relative_path, ["source/a_file"]),
            ):
                with self.subTest(sources=sources, excluded_path=excluded_path):
                    test_engine = engine.BaseEngine()
                    test_engine._excluded_file_system_find_specs = [
                        file_system_searcher.FindSpec(
                            case_sensitive=False,
                            location=excluded_path,
                            location_separator=os.path.sep,
                        )
                    ]
                    test_engine._SetMountPointPathSpecs(
                        [path_specs[name] for name in sources],
                        resolver_context=resolver_context,
                    )
                    names = [
                        name
                        for name, path_spec in path_specs.items()
                        if test_engine._CheckExcludedPathSpec(file_system, path_spec)
                    ]
                    self.assertEqual(names, expected_names)

    def testCheckExcludedPathSpecWithDirectoryCache(self):
        """Tests the _CheckExcludedPathSpec function with parent directories."""
        root_path = os.path.abspath(os.path.sep)
        source_path = os.path.join(root_path, "tmp", "source")
        file_system = path_spec_resolver.Resolver.OpenFileSystem(
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=root_path
            ),
            resolver_context=context.Context(),
        )

        for excluded_path, has_mount_point, expected_cache in (
            # The directories above the mount point are not checked.
            ("/tmp", True, {"a": False, "b": False}),
            ("/a", True, {"a": True, "b": True}),
            ("/a/b", True, {"a": None, "b": True}),
            ("/a/b/other", True, {"a": False, "b": False}),
            ("/a", False, {"a": False, "b": False}),
        ):
            with self.subTest(
                excluded_path=excluded_path, has_mount_point=has_mount_point
            ):
                test_engine = engine.BaseEngine()
                test_engine._excluded_file_system_find_specs = [
                    file_system_searcher.FindSpec(
                        case_sensitive=False,
                        location=excluded_path,
                        location_separator="/",
                    )
                ]
                if has_mount_point:
                    test_engine._mount_point_path_specs = [
                        path_spec_factory.Factory.NewPathSpec(
                            dfvfs_definitions.TYPE_INDICATOR_OS, location=source_path
                        )
                    ]

                file_path_spec = path_spec_factory.Factory.NewPathSpec(
                    dfvfs_definitions.TYPE_INDICATOR_OS,
                    location=os.path.join(source_path, "a", "b", "a_file"),
                )
                directory_cache = {}
                result = test_engine._CheckExcludedPathSpec(
                    file_system, file_path_spec, directory_cache=directory_cache
                )
                self.assertEqual(result, expected_cache["b"])

                for name, location in (
                    ("a", os.path.join(source_path, "a")),
                    ("b", os.path.join(source_path, "a", "b")),
                ):
                    self.assertEqual(
                        directory_cache.get(location), expected_cache[name]
                    )

                # The parent directories are only checked with a directory cache.
                self.assertFalse(
                    test_engine._CheckExcludedPathSpec(file_system, file_path_spec)
                )

    def testSetMountPointPathSpecs(self):
        """Tests the _SetMountPointPathSpecs function."""
        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        directory_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS,
            location=os.path.dirname(test_file_path),
        )
        file_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        missing_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=f"{test_file_path:s}.missing"
        )
        fake_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/"
        )

        test_engine = engine.BaseEngine()
        test_engine._SetMountPointPathSpecs(
            [file_path_spec, directory_path_spec, missing_path_spec, fake_path_spec]
        )
        self.assertEqual(test_engine._mount_point_path_specs, [directory_path_spec])

        test_engine._SetMountPointPathSpecs([file_path_spec])
        self.assertEqual(test_engine._mount_point_path_specs, [])

    def testSetMountPointPathSpecsWithOpenError(self):
        """Tests the _SetMountPointPathSpecs function with an open error."""
        with shared_test_lib.TempDirectory() as temp_directory:
            path_specs = []
            for name in ("source1", "source2"):
                path = os.path.join(temp_directory, name)
                os.mkdir(path)
                path_specs.append(
                    path_spec_factory.Factory.NewPathSpec(
                        dfvfs_definitions.TYPE_INDICATOR_OS, location=path
                    )
                )

            resolver_class = path_spec_resolver.Resolver
            open_file_entry = resolver_class.OpenFileEntry
            self.addCleanup(
                setattr,
                resolver_class,
                "OpenFileEntry",
                resolver_class.__dict__["OpenFileEntry"],
            )

            for error_class in (
                dfvfs_errors.AccessError,
                dfvfs_errors.BackEndError,
                dfvfs_errors.PathSpecError,
            ):

                def _OpenFileEntry(
                    path_spec_object, resolver_context=None, error_class=error_class
                ):
                    """Raises an error for the first source."""
                    if path_spec_object == path_specs[0]:
                        raise error_class("cannot open")
                    return open_file_entry(
                        path_spec_object, resolver_context=resolver_context
                    )

                resolver_class.OpenFileEntry = _OpenFileEntry

                with self.subTest(error_class=error_class.__name__):
                    test_engine = engine.BaseEngine()
                    with self.assertLogs("engine", level="WARNING") as log_context:
                        test_engine._SetMountPointPathSpecs(path_specs)

                    self.assertEqual(len(log_context.output), 1)
                    self.assertIn("cannot open", log_context.output[0])
                    self.assertEqual(
                        test_engine._mount_point_path_specs, [path_specs[1]]
                    )

    def testStartStopProfiling(self):
        """Tests the _StartProfiling and _StopProfiling functions."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.profiling.directory = temp_directory
            configuration.profiling.profilers = set(
                [
                    "memory",
                    "parsers",
                    "processing",
                    "serializers",
                    "storage",
                    "task_queue",
                ]
            )

            test_engine = engine.BaseEngine()

            test_engine._StartProfiling(None)

            test_engine._StartProfiling(configuration.profiling)
            test_engine._StopProfiling()

    def testBuildArtifactsRegistry(self):
        """Tests the BuildArtifactsRegistry function."""
        test_artifacts_path = shared_test_lib.GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_engine = TestEngine()

        self.assertIsNone(test_engine._artifacts_registry)

        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)

        self.assertIsNotNone(test_engine._artifacts_registry)

        # Test with a missing artifact definitions path.
        test_engine = TestEngine()

        with self.assertRaises(errors.BadConfigOption):
            test_engine.BuildArtifactsRegistry(None, None)

        self.assertIsNone(test_engine._artifacts_registry)

        with shared_test_lib.TempDirectory() as temp_directory:
            invalid_artifacts_path = os.path.join(temp_directory, "invalid.yaml")
            with open(invalid_artifacts_path, "w", encoding="utf-8") as file_object:
                file_object.write("name: Invalid\ndoc: Missing sources.\n")

            # Test with artifact definitions that cannot be read.
            with self.assertRaises(errors.BadConfigOption):
                test_engine.BuildArtifactsRegistry(invalid_artifacts_path, None)

            # Test with custom artifact definitions that cannot be read.
            with self.assertRaises(errors.BadConfigOption):
                test_engine.BuildArtifactsRegistry(
                    test_artifacts_path, invalid_artifacts_path
                )

        self.assertIsNone(test_engine._artifacts_registry)

        # Test with custom artifact definitions that redefine existing ones.
        with self.assertRaises(errors.BadConfigOption):
            test_engine.BuildArtifactsRegistry(test_artifacts_path, test_artifacts_path)

        self.assertIsNone(test_engine._artifacts_registry)

    def testSetArtifactsRegistry(self):
        """Tests the SetArtifactsRegistry function."""
        test_engine = TestEngine()

        self.assertIsNone(test_engine._artifacts_registry)

        registry = artifacts_registry.ArtifactDefinitionsRegistry()
        test_engine.SetArtifactsRegistry(registry)

        self.assertIs(test_engine._artifacts_registry, registry)

    def testBuildCollectionFilters(self):
        """Tests the BuildCollectionFilters function."""
        test_artifacts_path = shared_test_lib.GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_engine = TestEngine()
        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)

        # Test with artifact_filter_names
        artifact_filter_names = ["TestFiles", "TestFiles2"]
        environment_variables = [
            containers_artifacts.EnvironmentVariableArtifact(
                case_sensitive=False, name="systemdrive", value="C:"
            )
        ]
        test_user_accounts = [
            containers_artifacts.UserAccountArtifact(
                identifier="1000",
                path_separator="\\",
                user_directory="C:\\Users\\testuser1",
                username="testuser1",
            ),
            containers_artifacts.UserAccountArtifact(
                identifier="1001",
                path_separator="\\",
                user_directory="%%environ_systemdrive%%\\Users\\testuser2",
                username="testuser2",
            ),
        ]

        # Pass artifact_filter_names to CreateSession
        session = test_engine.CreateSession(artifact_filter_names=artifact_filter_names)
        test_engine.BuildCollectionFilters(
            environment_variables,
            test_user_accounts,
            artifact_filter_names=session.artifact_filters,
            enable_artifacts_map=True,
        )

        self.assertIsNotNone(test_engine._artifacts_trie)
        # Verify content of the artifacts trie
        artifacts_trie_root_children = test_engine._artifacts_trie.root.children
        self.assertIn(os.sep, artifacts_trie_root_children)
        trie_root = artifacts_trie_root_children[os.sep]
        self.assertIn("test_data", trie_root.children)
        self.assertIn("*.evtx", trie_root.children["test_data"].children)
        self.assertIn("Users", trie_root.children)
        users_child = trie_root.children["Users"]
        self.assertIn("testuser1", users_child.children)
        self.assertIn("testuser2", users_child.children)
        testuser1_child = users_child.children["testuser1"]
        testuser2_child = users_child.children["testuser2"]
        self.assertIn("Documents", testuser1_child.children)
        self.assertIn("Documents", testuser2_child.children)
        documents_child_user1 = testuser1_child.children["Documents"]
        documents_child_user2 = testuser2_child.children["Documents"]
        self.assertIn("WindowsPowerShell", documents_child_user1.children)
        self.assertIn("WindowsPowerShell", documents_child_user2.children)
        self.assertIn(
            "profile.ps1", documents_child_user1.children["WindowsPowerShell"].children
        )
        self.assertIn(
            "profile.ps1", documents_child_user2.children["WindowsPowerShell"].children
        )

        # Test with filter_file_path
        test_filter_file_path = self._GetTestFilePath(
            ["end_to_end", "filter_file2.yaml"]
        )
        self._SkipIfPathNotExists(test_filter_file_path)

        test_engine.BuildCollectionFilters(
            environment_variables,
            test_user_accounts,
            filter_file_path=test_filter_file_path,
            enable_artifacts_map=True,
        )

        self.assertIsNotNone(test_engine._included_file_system_find_specs)
        self.assertIsNotNone(test_engine._excluded_file_system_find_specs)

        # Test specific file paths from filter file.
        included_find_specs = test_engine.GetCollectionIncludedFindSpecs()
        self.assertGreater(len(included_find_specs), 0)

        # Test with invalid filter
        with self.assertRaises(errors.InvalidFilter):
            test_engine.BuildCollectionFilters(
                environment_variables,
                test_user_accounts,
                artifact_filter_names=["NonExistentArtifact"],
                enable_artifacts_map=True,
            )

    def testCreateSession(self):
        """Tests the CreateSession function."""
        test_engine = engine.BaseEngine()

        session = test_engine.CreateSession()
        self.assertIsNotNone(session)

    def testGetSourceFileSystem(self):
        """Tests the GetSourceFileSystem function."""
        test_engine = engine.BaseEngine()

        test_file_path = self._GetTestFilePath(["ímynd.dd"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=os_path_spec
        )

        resolver_context = context.Context()
        (
            test_file_system,
            test_mount_point,
        ) = test_engine.GetSourceFileSystem(
            source_path_spec, resolver_context=resolver_context
        )

        self.assertIsNotNone(test_file_system)
        self.assertIsInstance(test_file_system, dfvfs_file_system.FileSystem)

        self.assertIsNotNone(test_mount_point)
        self.assertIsInstance(test_mount_point, path_spec.PathSpec)

        with self.assertRaises(RuntimeError):
            test_engine.GetSourceFileSystem(None)

    def testPreprocessSource(self):
        """Tests the PreprocessSource function."""
        test_file_path = self._GetTestFilePath(["SOFTWARE"])
        self._SkipIfPathNotExists(test_file_path)

        test_file_path = self._GetTestFilePath(["SYSTEM"])
        self._SkipIfPathNotExists(test_file_path)

        test_artifacts_path = shared_test_lib.GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_engine = TestEngine()
        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)

        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/"
        )

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        source_configurations = test_engine.PreprocessSource(
            [source_path_spec], storage_writer
        )

        self.assertEqual(len(source_configurations), 1)
        self.assertEqual(source_configurations[0].operating_system, "Windows NT")

    def testPreprocessSourceWithVolumeWithoutOperatingSystem(self):
        """Tests the PreprocessSource function with a volume without OS."""
        test_plist_path = self._GetTestFilePath(["plist", "com.apple.HIToolbox.plist"])
        self._SkipIfPathNotExists(test_plist_path)

        test_artifacts_path = shared_test_lib.GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        # The first volume contains a macOS keyboard layout but no operating
        # system and the second volume contains a Linux operating system.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFileReadData(
            "/Library/Preferences/com.apple.HIToolbox.plist", test_plist_path
        )
        first_file_system = file_system_builder.file_system

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/etc/hostname", b"plaso.example.com\n")
        second_file_system = file_system_builder.file_system

        test_engine = TestEngine(
            {"/volume1": first_file_system, "/volume2": second_file_system}
        )
        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)

        file_system_path_specs = [
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/volume1"
            ),
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/volume2"
            ),
        ]

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        source_configurations = test_engine.PreprocessSource(
            file_system_path_specs, storage_writer
        )

        self.assertEqual(len(source_configurations), 1)
        self.assertEqual(source_configurations[0].operating_system, "Linux")
        self.assertIsNone(source_configurations[0].keyboard_layout)

    def testPreprocessSourceWithMultipleOperatingSystems(self):
        """Tests the PreprocessSource function with multiple operating systems."""
        test_artifacts_path = shared_test_lib.GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        # The first volume contains a Windows operating system and the second
        # volume contains a Linux operating system.
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/Windows/System32/ntoskrnl.exe", b"")
        first_file_system = file_system_builder.file_system

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/etc/hostname", b"plaso.example.com\n")
        second_file_system = file_system_builder.file_system

        test_engine = TestEngine(
            {"/volume1": first_file_system, "/volume2": second_file_system}
        )
        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)

        file_system_path_specs = [
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/volume1"
            ),
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/volume2"
            ),
        ]

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        source_configurations = test_engine.PreprocessSource(
            file_system_path_specs, storage_writer
        )

        self.assertEqual(len(source_configurations), 2)
        self.assertEqual(source_configurations[0].operating_system, "Windows NT")
        self.assertEqual(source_configurations[1].operating_system, "Linux")

        # The knowledge base is filled from the first system configuration.
        expected_environment_variables = sorted(
            environment_variable.name
            for environment_variable in source_configurations[0].environment_variables
        )
        self.assertNotEqual(expected_environment_variables, [])

        environment_variables = sorted(
            environment_variable.name
            for environment_variable in (
                test_engine.knowledge_base.GetEnvironmentVariables()
            )
        )
        self.assertEqual(environment_variables, expected_environment_variables)

    def testSetPreferredVFSBackEnd(self):
        """Tests the SetPreferredVFSBackEnd function."""
        preferred_back_ends = {
            name: getattr(dfvfs_definitions, name)
            for name in self._PREFERRED_BACK_END_NAMES
        }
        for name, value in preferred_back_ends.items():
            self.addCleanup(setattr, dfvfs_definitions, name, value)

        engine.BaseEngine.SetPreferredVFSBackEnd("auto")

        for name, value in preferred_back_ends.items():
            self.assertEqual(getattr(dfvfs_definitions, name), value)

        engine.BaseEngine.SetPreferredVFSBackEnd("tsk")

        expected_back_ends = {
            "PREFERRED_EXT_BACK_END": dfvfs_definitions.TYPE_INDICATOR_TSK,
            "PREFERRED_FAT_BACK_END": dfvfs_definitions.TYPE_INDICATOR_TSK,
            "PREFERRED_GPT_BACK_END": dfvfs_definitions.TYPE_INDICATOR_TSK_PARTITION,
            "PREFERRED_HFS_BACK_END": dfvfs_definitions.TYPE_INDICATOR_TSK,
            "PREFERRED_NTFS_BACK_END": dfvfs_definitions.TYPE_INDICATOR_TSK,
        }
        for name, value in expected_back_ends.items():
            self.assertEqual(getattr(dfvfs_definitions, name), value)

        # Test that every other back-end only changes its own preferred back-end.
        for vfs_back_end, name, value in (
            ("fsext", "PREFERRED_EXT_BACK_END", dfvfs_definitions.TYPE_INDICATOR_EXT),
            ("fsfat", "PREFERRED_FAT_BACK_END", dfvfs_definitions.TYPE_INDICATOR_FAT),
            ("fshfs", "PREFERRED_HFS_BACK_END", dfvfs_definitions.TYPE_INDICATOR_HFS),
            (
                "fsntfs",
                "PREFERRED_NTFS_BACK_END",
                dfvfs_definitions.TYPE_INDICATOR_NTFS,
            ),
            ("vsgpt", "PREFERRED_GPT_BACK_END", dfvfs_definitions.TYPE_INDICATOR_GPT),
        ):
            engine.BaseEngine.SetPreferredVFSBackEnd(vfs_back_end)

            expected_back_ends[name] = value
            for expected_name, expected_value in expected_back_ends.items():
                self.assertEqual(
                    getattr(dfvfs_definitions, expected_name), expected_value
                )


if __name__ == "__main__":
    unittest.main()
