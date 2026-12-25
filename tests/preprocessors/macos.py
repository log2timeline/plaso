#!/usr/bin/env python3
"""Tests for the MacOS preprocessor plugins."""

import io
import unittest

from dfvfs.helpers import fake_file_system_builder
from dfvfs.helpers import file_system_searcher
from dfvfs.path import fake_path_spec

from plaso.lib import errors
from plaso.lib import plist
from plaso.preprocessors import macos
from plaso.preprocessors import mediator

from tests.preprocessors import test_lib


class _TestFailingUserAccountMediator(mediator.PreprocessMediator):
    """Preprocess mediator that raises KeyError when adding a user account."""

    def AddUserAccount(self, unused_user_account):
        """Raises KeyError to simulate a duplicate user account."""
        raise KeyError("dup")


class MacOSHostnamePluginTest(test_lib.ArtifactPreprocessorPluginTestCase):
    """Tests for the MacOS hostname plugin."""

    # Note that is only part of the normal preferences.plist file data.
    _FILE_DATA = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        b'"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        b'<plist version="1.0">\n'
        b"<dict>\n"
        b"\t<key>System</key>\n"
        b"\t<dict>\n"
        b"\t\t<key>Network</key>\n"
        b"\t\t<dict>\n"
        b"\t\t\t<key>HostNames</key>\n"
        b"\t\t\t<dict>\n"
        b"\t\t\t\t<key>LocalHostName</key>\n"
        b"\t\t\t\t<string>Plaso's Mac mini</string>\n"
        b"\t\t\t</dict>\n"
        b"\t\t</dict>\n"
        b"\t\t<key>System</key>\n"
        b"\t\t<dict>\n"
        b"\t\t\t<key>ComputerName</key>\n"
        b"\t\t\t<string>Plaso's Mac mini</string>\n"
        b"\t\t\t<key>ComputerNameEncoding</key>\n"
        b"\t\t\t<integer>0</integer>\n"
        b"\t\t</dict>\n"
        b"\t</dict>\n"
        b"</dict>\n"
        b"</plist>\n"
    )

    def testParsePlistKeyValue(self):
        """Tests the _ParsePlistKeyValue function."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(
            "/Library/Preferences/SystemConfiguration/preferences.plist",
            self._FILE_DATA,
        )
        mount_point = fake_path_spec.FakePathSpec(location="/")

        plugin = macos.MacOSHostnamePlugin()
        test_mediator = self._RunPreprocessorPluginOnFileSystem(
            file_system_builder.file_system, mount_point, None, plugin
        )
        self.assertEqual(test_mediator.hostname.name, "Plaso's Mac mini")

    def testParseFileDataErrors(self):
        """Tests PlistFileArtifactPreprocessorPlugin._ParseFileData error paths."""
        # pylint: disable=protected-access
        plugin = macos.MacOSHostnamePlugin()
        storage_writer = self._CreateTestStorageWriter()
        test_mediator = mediator.PreprocessMediator(storage_writer)

        # OSError while reading plist (invalid plist raises OSError from PlistFile).
        with self.assertRaises(errors.PreProcessFail):
            plugin._ParseFileData(test_mediator, io.BytesIO(b"not a plist"))

        # Empty plist (missing root_key).
        empty_plist = (
            b'<?xml version="1.0" encoding="UTF-8"?>\n'
            b'<plist version="1.0"><dict/></plist>\n'
        )
        with self.assertRaises(errors.PreProcessFail):
            plugin._ParseFileData(test_mediator, io.BytesIO(empty_plist))

        # Plist without matching keys.
        unrelated_plist = (
            b'<?xml version="1.0" encoding="UTF-8"?>\n'
            b'<plist version="1.0"><dict>'
            b"<key>OtherKey</key><string>val</string>"
            b"</dict></plist>\n"
        )
        with self.assertRaises(errors.PreProcessFail):
            plugin._ParseFileData(test_mediator, io.BytesIO(unrelated_plist))

        # Matching key whose value is None.
        def _FakeRead(plist_file_self, unused_file_object):
            """Sets a root key with a None value."""
            plist_file_self.root_key = {"ComputerName": None}

        original_read = plist.PlistFile.Read
        plist.PlistFile.Read = _FakeRead
        try:
            with self.assertRaises(errors.PreProcessFail):
                plugin._ParseFileData(test_mediator, io.BytesIO(b""))
        finally:
            plist.PlistFile.Read = original_read


class MacOSKeyboardLayoutPluginTest(test_lib.ArtifactPreprocessorPluginTestCase):
    """Tests for the MacOS keyboard layout plugin."""

    def testParsePlistKeyValue(self):
        """Tests the _ParsePlistKeyValue function."""
        test_file_path = self._GetTestFilePath(["plist", "com.apple.HIToolbox.plist"])
        self._SkipIfPathNotExists(test_file_path)

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFileReadData(
            "/Library/Preferences/com.apple.HIToolbox.plist", test_file_path
        )
        mount_point = fake_path_spec.FakePathSpec(location="/")

        plugin = macos.MacOSKeyboardLayoutPlugin()
        test_mediator = self._RunPreprocessorPluginOnFileSystem(
            file_system_builder.file_system, mount_point, None, plugin
        )
        keyboard_layout = test_mediator.GetValue("keyboard_layout")
        self.assertEqual(keyboard_layout, "US")

        # List/tuple value uses the first element.
        # pylint: disable=protected-access
        fresh_mediator = mediator.PreprocessMediator(None)
        plugin._ParsePlistKeyValue(
            fresh_mediator,
            "AppleCurrentKeyboardLayoutInputSourceID",
            ["com.apple.keylayout.British"],
        )
        self.assertEqual(fresh_mediator.GetValue("keyboard_layout"), "British")


class MacOSSystemVersionPluginTest(test_lib.ArtifactPreprocessorPluginTestCase):
    """Tests for the MacOS system version information plugin."""

    _FILE_DATA = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        b'"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        b'<plist version="1.0">\n'
        b"<dict>\n"
        b"\t<key>ProductBuildVersion</key>\n"
        b"\t<string>13C64</string>\n"
        b"\t<key>ProductCopyright</key>\n"
        b"\t<string>1983-2014 Apple Inc.</string>\n"
        b"\t<key>ProductName</key>\n"
        b"\t<string>Mac OS X</string>\n"
        b"\t<key>ProductUserVisibleVersion</key>\n"
        b"\t<string>10.9.2</string>\n"
        b"\t<key>ProductVersion</key>\n"
        b"\t<string>10.9.2</string>\n"
        b"</dict>\n"
        b"</plist>\n"
    )

    def testParsePlistKeyValue(self):
        """Tests the _ParsePlistKeyValue function."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(
            "/System/Library/CoreServices/SystemVersion.plist", self._FILE_DATA
        )
        mount_point = fake_path_spec.FakePathSpec(location="/")

        plugin = macos.MacOSSystemVersionPlugin()
        test_mediator = self._RunPreprocessorPluginOnFileSystem(
            file_system_builder.file_system, mount_point, None, plugin
        )
        build = test_mediator.GetValue("operating_system_version")
        self.assertEqual(build, "10.9.2")


class MacOSTimeZonePluginTest(test_lib.ArtifactPreprocessorPluginTestCase):
    """Tests for the MacOS time zone plugin."""

    def testParseFileEntryWithLink(self):
        """Tests the _ParseFileEntry function on a symbolic link."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddSymbolicLink(
            "/private/etc/localtime", "/usr/share/zoneinfo/Europe/Amsterdam"
        )
        mount_point = fake_path_spec.FakePathSpec(location="/")

        storage_writer = self._CreateTestStorageWriter()

        plugin = macos.MacOSTimeZonePlugin()
        test_mediator = self._RunPreprocessorPluginOnFileSystem(
            file_system_builder.file_system, mount_point, storage_writer, plugin
        )
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        self.assertEqual(test_mediator.time_zone.zone, "Europe/Amsterdam")

    def testParseFileEntryWithBogusLink(self):
        """Tests the _ParseFileEntry function a bogus symbolic link."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddSymbolicLink(
            "/private/etc/localtime", "/usr/share/zoneinfo/Bogus"
        )
        mount_point = fake_path_spec.FakePathSpec(location="/")

        storage_writer = self._CreateTestStorageWriter()

        plugin = macos.MacOSTimeZonePlugin()
        test_mediator = self._RunPreprocessorPluginOnFileSystem(
            file_system_builder.file_system, mount_point, storage_writer, plugin
        )
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        self.assertIsNone(test_mediator.time_zone)

    def testParseFileEntryNotSymbolicLink(self):
        """Tests _ParseFileEntry raises PreProcessFail for a regular file."""
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/private/etc/localtime", b"not a link")
        mount_point = fake_path_spec.FakePathSpec(location="/")

        storage_writer = self._CreateTestStorageWriter()
        plugin = macos.MacOSTimeZonePlugin()

        with self.assertRaises(errors.PreProcessFail):
            self._RunPreprocessorPluginOnFileSystem(
                file_system_builder.file_system, mount_point, storage_writer, plugin
            )


class MacOSUserAccountsPluginTest(test_lib.ArtifactPreprocessorPluginTestCase):
    """Tests for the MacOS user accounts plugin."""

    # pylint: disable=protected-access

    def testRun(self):
        """Tests the Run function."""
        test_file_path = self._GetTestFilePath(["plist", "nobody.plist"])
        self._SkipIfPathNotExists(test_file_path)

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFileReadData(
            "/private/var/db/dslocal/nodes/Default/users/nobody.plist", test_file_path
        )
        mount_point = fake_path_spec.FakePathSpec(location="/")

        storage_writer = self._CreateTestStorageWriter()

        plugin = macos.MacOSUserAccountsPlugin()
        self._RunPreprocessorPluginOnFileSystem(
            file_system_builder.file_system, mount_point, storage_writer, plugin
        )
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_artifacts = storage_writer.GetNumberOfAttributeContainers(
            "user_account"
        )
        self.assertEqual(number_of_artifacts, 1)

        user_account = storage_writer.GetAttributeContainerByIndex("user_account", 0)

        self.assertEqual(user_account.identifier, "-2")
        self.assertEqual(user_account.full_name, "Unprivileged User")
        self.assertEqual(user_account.user_directory, "/var/empty")
        self.assertEqual(user_account.username, "nobody")

    def testRunWithTruncatedFile(self):
        """Tests the Run function on a truncated plist file."""
        test_file_path = self._GetTestFilePath(["plist", "truncated.plist"])
        self._SkipIfPathNotExists(test_file_path)

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFileReadData(
            "/private/var/db/dslocal/nodes/Default/users/nobody.plist", test_file_path
        )
        mount_point = fake_path_spec.FakePathSpec(location="/")

        storage_writer = self._CreateTestStorageWriter()

        plugin = macos.MacOSUserAccountsPlugin()
        self._RunPreprocessorPluginOnFileSystem(
            file_system_builder.file_system, mount_point, storage_writer, plugin
        )
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "preprocessing_warning"
        )
        self.assertEqual(number_of_warnings, 1)

    def testRunMissingFieldsAndDuplicateUser(self):
        """Tests missing name/uid warning and duplicate user account warning."""
        missing_fields_plist = (
            b'<?xml version="1.0" encoding="UTF-8"?>\n'
            b'<plist version="1.0"><dict>'
            b"<key>realname</key><array><string>Only Realname</string></array>"
            b"</dict></plist>\n"
        )
        valid_user_plist = (
            b'<?xml version="1.0" encoding="UTF-8"?>\n'
            b'<plist version="1.0"><dict>'
            b"<key>name</key><array><string>alice</string></array>"
            b"<key>uid</key><array><string>501</string></array>"
            b"</dict></plist>\n"
        )

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(
            "/private/var/db/dslocal/nodes/Default/users/missing.plist",
            missing_fields_plist,
        )
        file_system_builder.AddFile(
            "/private/var/db/dslocal/nodes/Default/users/alice.plist",
            valid_user_plist,
        )
        mount_point = fake_path_spec.FakePathSpec(location="/")

        storage_writer = self._CreateTestStorageWriter()
        plugin = macos.MacOSUserAccountsPlugin()
        artifact_definition = self._artifacts_registry.GetDefinitionByName(
            plugin.ARTIFACT_DEFINITION_NAME
        )
        self.assertIsNotNone(artifact_definition)

        test_mediator = _TestFailingUserAccountMediator(storage_writer)
        searcher = file_system_searcher.FileSystemSearcher(
            file_system_builder.file_system, mount_point
        )
        plugin.Collect(
            test_mediator,
            artifact_definition,
            searcher,
            file_system_builder.file_system,
        )

        warnings = list(storage_writer.GetAttributeContainers("preprocessing_warning"))
        self.assertEqual(len(warnings), 2)
        warning_messages = [warning.message for warning in warnings]
        self.assertTrue(
            any("Missing name or user identifier" in msg for msg in warning_messages)
        )
        self.assertTrue(
            any("Unable to add user account: alice" in msg for msg in warning_messages)
        )


if __name__ == "__main__":
    unittest.main()
