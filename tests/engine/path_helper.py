#!/usr/bin/env python3
"""Tests for the path helper."""

import os
import unittest

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

from plaso.containers import artifacts
from plaso.engine import path_helper
from plaso.serializer import json_serializer

from tests import test_lib as shared_test_lib


class PathHelperTest(shared_test_lib.BaseTestCase):
    """Tests for the path helper."""

    # pylint: disable=protected-access

    def testExpandUsersHomeDirectoryPathSegments(self):
        """Tests the _ExpandUsersHomeDirectoryPathSegments function."""
        user_account_artifact1 = artifacts.UserAccountArtifact(
            user_directory="/home/Test1", username="Test1"
        )
        user_account_artifact2 = artifacts.UserAccountArtifact(
            user_directory="/Users/Test2", username="Test2"
        )
        user_account_artifact3 = artifacts.UserAccountArtifact(username="Test3")

        user_accounts = [
            user_account_artifact1,
            user_account_artifact2,
            user_account_artifact3,
        ]

        path_segments = ["%%users.homedir%%", ".bashrc"]
        expanded_paths = path_helper.PathHelper._ExpandUsersHomeDirectoryPathSegments(
            path_segments, "/", user_accounts
        )

        expected_expanded_paths = ["/home/Test1/.bashrc", "/Users/Test2/.bashrc"]
        self.assertEqual(expanded_paths, expected_expanded_paths)

        user_account_artifact1 = artifacts.UserAccountArtifact(
            path_separator="\\", user_directory="C:\\Users\\Test1", username="Test1"
        )
        user_account_artifact2 = artifacts.UserAccountArtifact(
            path_separator="\\",
            user_directory="%SystemDrive%\\Users\\Test2",
            username="Test2",
        )

        user_accounts = [user_account_artifact1, user_account_artifact2]

        path_segments = ["%%users.userprofile%%", "Profile"]
        expanded_paths = path_helper.PathHelper._ExpandUsersHomeDirectoryPathSegments(
            path_segments, "\\", user_accounts
        )

        expected_expanded_paths = ["\\Users\\Test1\\Profile", "\\Users\\Test2\\Profile"]
        self.assertEqual(expanded_paths, expected_expanded_paths)

        path_segments = ["C:", "Temp"]
        expanded_paths = path_helper.PathHelper._ExpandUsersHomeDirectoryPathSegments(
            path_segments, "\\", user_accounts
        )

        expected_expanded_paths = ["\\Temp"]
        self.assertEqual(expanded_paths, expected_expanded_paths)

        path_segments = ["C:", "Temp", "%%users.userprofile%%"]
        expanded_paths = path_helper.PathHelper._ExpandUsersHomeDirectoryPathSegments(
            path_segments, "\\", user_accounts
        )

        expected_expanded_paths = ["\\Temp\\%%users.userprofile%%"]
        self.assertEqual(expanded_paths, expected_expanded_paths)

    def testExpandUsersVariablePathSegments(self):
        """Tests the _ExpandUsersVariablePathSegments function."""
        user_account_artifact1 = artifacts.UserAccountArtifact(
            identifier="1000",
            path_separator="\\",
            user_directory="C:\\Users\\Test1",
            username="Test1",
        )
        user_account_artifact2 = artifacts.UserAccountArtifact(
            identifier="1001",
            path_separator="\\",
            user_directory="%SystemDrive%\\Users\\Test2",
            username="Test2",
        )

        user_accounts = [user_account_artifact1, user_account_artifact2]

        path_segments = ["%%users.appdata%%", "Microsoft", "Windows", "Recent"]
        expanded_paths = path_helper.PathHelper._ExpandUsersVariablePathSegments(
            path_segments, "\\", user_accounts
        )

        expected_expanded_paths = [
            "\\Users\\Test1\\AppData\\Roaming\\Microsoft\\Windows\\Recent",
            "\\Users\\Test1\\Application Data\\Microsoft\\Windows\\Recent",
            "\\Users\\Test2\\AppData\\Roaming\\Microsoft\\Windows\\Recent",
            "\\Users\\Test2\\Application Data\\Microsoft\\Windows\\Recent",
        ]
        self.assertEqual(sorted(expanded_paths), expected_expanded_paths)

        path_segments = ["C:", "Windows"]
        expanded_paths = path_helper.PathHelper._ExpandUsersVariablePathSegments(
            path_segments, "\\", user_accounts
        )

        expected_expanded_paths = ["\\Windows"]
        self.assertEqual(sorted(expanded_paths), expected_expanded_paths)

        # Test expansion of the username variable as a path segment.
        path_segments = ["C:", "Users", "%%users.username%%", "NTUSER.DAT"]
        expanded_paths = path_helper.PathHelper._ExpandUsersVariablePathSegments(
            path_segments, "\\", user_accounts
        )

        expected_expanded_paths = [
            "\\Users\\Test1\\NTUSER.DAT",
            "\\Users\\Test2\\NTUSER.DAT",
        ]
        self.assertEqual(sorted(expanded_paths), expected_expanded_paths)

        # Test expansion of the username variable as part of a path segment
        # together with a users variable that expands to the profile directory.
        path_segments = [
            "%%users.localappdata%%",
            "ConnectedDevicesPlatform",
            "L.%%users.username%%",
            "ActivitiesCache.db",
        ]
        expanded_paths = path_helper.PathHelper._ExpandUsersVariablePathSegments(
            path_segments, "\\", user_accounts
        )

        expected_expanded_paths = [
            (
                "\\Users\\Test1\\AppData\\Local\\ConnectedDevicesPlatform\\L.Test1\\"
                "ActivitiesCache.db"
            ),
            (
                "\\Users\\Test1\\Local Settings\\Application Data\\"
                "ConnectedDevicesPlatform\\L.Test1\\ActivitiesCache.db"
            ),
            (
                "\\Users\\Test2\\AppData\\Local\\ConnectedDevicesPlatform\\L.Test2\\"
                "ActivitiesCache.db"
            ),
            (
                "\\Users\\Test2\\Local Settings\\Application Data\\"
                "ConnectedDevicesPlatform\\L.Test2\\ActivitiesCache.db"
            ),
        ]
        self.assertEqual(sorted(expanded_paths), expected_expanded_paths)

    def testExpandUsersUsernamePathSegments(self):
        """Tests the _ExpandUsersUsernamePathSegments function."""
        user_account_artifact = artifacts.UserAccountArtifact(
            user_directory="/home/test1", username="test1"
        )

        path_segments = ["", "home", "%%users.username%%", ".bashrc"]
        expanded_path_segments = (
            path_helper.PathHelper._ExpandUsersUsernamePathSegments(
                path_segments, user_account_artifact
            )
        )
        self.assertEqual(expanded_path_segments, ["", "home", "test1", ".bashrc"])

        # Test that the username variable is case insensitive.
        path_segments = ["", "home", "%%USERS.USERNAME%%", ".bashrc"]
        expanded_path_segments = (
            path_helper.PathHelper._ExpandUsersUsernamePathSegments(
                path_segments, user_account_artifact
            )
        )
        self.assertEqual(expanded_path_segments, ["", "home", "test1", ".bashrc"])

        # Test that similar variables are not expanded.
        path_segments = ["", "home", "%%users.user%%", "%users.username%", "username"]
        expanded_path_segments = (
            path_helper.PathHelper._ExpandUsersUsernamePathSegments(
                path_segments, user_account_artifact
            )
        )
        self.assertEqual(expanded_path_segments, path_segments)

        # Test a user account without username.
        user_account_artifact = artifacts.UserAccountArtifact(
            user_directory="/home/test2"
        )

        path_segments = ["", "home", "%%users.username%%", ".bashrc"]
        expanded_path_segments = (
            path_helper.PathHelper._ExpandUsersUsernamePathSegments(
                path_segments, user_account_artifact
            )
        )
        self.assertIsNone(expanded_path_segments)

        path_segments = ["", "etc", "passwd"]
        expanded_path_segments = (
            path_helper.PathHelper._ExpandUsersUsernamePathSegments(
                path_segments, user_account_artifact
            )
        )
        self.assertEqual(expanded_path_segments, path_segments)

    def testIsWindowsDrivePathSegment(self):
        """Tests the _IsWindowsDrivePathSegment function."""
        result = path_helper.PathHelper._IsWindowsDrivePathSegment("C:")
        self.assertTrue(result)

        result = path_helper.PathHelper._IsWindowsDrivePathSegment("%SystemDrive%")
        self.assertTrue(result)

        result = path_helper.PathHelper._IsWindowsDrivePathSegment(
            "%%environ_systemdrive%%"
        )
        self.assertTrue(result)

        result = path_helper.PathHelper._IsWindowsDrivePathSegment("Windows")
        self.assertFalse(result)

    def testGetContainingMountPoints(self):
        """Tests the _GetContainingMountPoints function."""
        root_path = os.path.abspath(os.path.sep)
        mount_points = [
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS,
                location=os.path.join(root_path, *path_segments),
            )
            for path_segments in ((), ("source",), ("source", "sub"))
        ]

        for path_segments, expected_mount_points in (
            (("source",), mount_points[:2]),
            (("source", "a_file"), mount_points[:2]),
            (("source", "sub", "a_file"), mount_points),
            (("source2", "a_file"), mount_points[:1]),
        ):
            with self.subTest(path_segments=path_segments):
                path_spec = path_spec_factory.Factory.NewPathSpec(
                    dfvfs_definitions.TYPE_INDICATOR_OS,
                    location=os.path.join(root_path, *path_segments),
                )
                self.assertEqual(
                    path_helper.PathHelper._GetContainingMountPoints(
                        path_spec, mount_points
                    ),
                    expected_mount_points,
                )

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/source/a_file"
        )
        self.assertEqual(
            path_helper.PathHelper._GetContainingMountPoints(path_spec, mount_points),
            [],
        )

    def testExpandGlobStars(self):
        """Tests the ExpandGlobStars function."""
        paths = path_helper.PathHelper.ExpandGlobStars("/etc/sysconfig/**", "/")

        self.assertEqual(len(paths), 10)

        expected_paths = sorted(
            [
                "/etc/sysconfig/*",
                "/etc/sysconfig/*/*",
                "/etc/sysconfig/*/*/*",
                "/etc/sysconfig/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*/*/*/*/*",
            ]
        )
        self.assertEqual(sorted(paths), expected_paths)

        # Test globstar with recursion depth of 4.
        paths = path_helper.PathHelper.ExpandGlobStars("/etc/sysconfig/**4", "/")

        self.assertEqual(len(paths), 4)

        # Test globstar with a trailing segment and multiple globstars.
        multi_paths = path_helper.PathHelper.ExpandGlobStars("/etc/**2/conf/**2", "/")
        self.assertEqual(
            sorted(multi_paths),
            sorted(
                [
                    "/etc/*/conf/*",
                    "/etc/*/conf/*/*",
                    "/etc/*/*/conf/*",
                    "/etc/*/*/conf/*/*",
                ]
            ),
        )

        expected_paths = sorted(
            [
                "/etc/sysconfig/*",
                "/etc/sysconfig/*/*",
                "/etc/sysconfig/*/*/*",
                "/etc/sysconfig/*/*/*/*",
            ]
        )
        self.assertEqual(sorted(paths), expected_paths)

        # Test globstar with unsupported recursion depth of 99.
        paths = path_helper.PathHelper.ExpandGlobStars("/etc/sysconfig/**99", "/")

        self.assertEqual(len(paths), 10)

        expected_paths = sorted(
            [
                "/etc/sysconfig/*",
                "/etc/sysconfig/*/*",
                "/etc/sysconfig/*/*/*",
                "/etc/sysconfig/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*/*/*/*",
                "/etc/sysconfig/*/*/*/*/*/*/*/*/*/*",
            ]
        )
        self.assertEqual(sorted(paths), expected_paths)

        # Test globstar with prefix.
        paths = path_helper.PathHelper.ExpandGlobStars("/etc/sysconfig/my**", "/")

        self.assertEqual(len(paths), 1)

        self.assertEqual(paths, ["/etc/sysconfig/my**"])

        # Test globstar with suffix.
        paths = path_helper.PathHelper.ExpandGlobStars("/etc/sysconfig/**.exe", "/")

        self.assertEqual(len(paths), 1)

        self.assertEqual(paths, ["/etc/sysconfig/**.exe"])

    def testExpandUsersVariablePath(self):
        """Tests the ExpandUsersVariablePath function."""
        user_account_artifact1 = artifacts.UserAccountArtifact(
            path_separator="\\", user_directory="C:\\Users\\Test1", username="Test1"
        )
        user_account_artifact2 = artifacts.UserAccountArtifact(
            path_separator="\\",
            user_directory="%SystemDrive%\\Users\\Test2",
            username="Test2",
        )

        user_accounts = [user_account_artifact1, user_account_artifact2]

        path = "%%users.appdata%%\\Microsoft\\Windows\\Recent"
        expanded_paths = path_helper.PathHelper.ExpandUsersVariablePath(
            path, "\\", user_accounts
        )

        expected_expanded_paths = [
            "\\Users\\Test1\\AppData\\Roaming\\Microsoft\\Windows\\Recent",
            "\\Users\\Test1\\Application Data\\Microsoft\\Windows\\Recent",
            "\\Users\\Test2\\AppData\\Roaming\\Microsoft\\Windows\\Recent",
            "\\Users\\Test2\\Application Data\\Microsoft\\Windows\\Recent",
        ]
        self.assertEqual(sorted(expanded_paths), expected_expanded_paths)

        # Test user accounts read back from storage, which do not preserve the
        # path segment separator.
        serializer = json_serializer.JSONAttributeContainerSerializer
        user_accounts = [
            serializer.ReadSerializedDict(serializer.WriteSerializedDict(user_account))
            for user_account in user_accounts
        ]

        path = "%%users.localappdata%%\\Microsoft\\Windows\\WebCache\\WebCacheV*.dat"
        expanded_paths = path_helper.PathHelper.ExpandUsersVariablePath(
            path, "\\", user_accounts
        )

        expected_expanded_paths = [
            (
                "\\Users\\Test1\\AppData\\Local\\Microsoft\\Windows\\WebCache\\"
                "WebCacheV*.dat"
            ),
            (
                "\\Users\\Test1\\Local Settings\\Application Data\\Microsoft\\"
                "Windows\\WebCache\\WebCacheV*.dat"
            ),
            (
                "\\Users\\Test2\\AppData\\Local\\Microsoft\\Windows\\WebCache\\"
                "WebCacheV*.dat"
            ),
            (
                "\\Users\\Test2\\Local Settings\\Application Data\\Microsoft\\"
                "Windows\\WebCache\\WebCacheV*.dat"
            ),
        ]
        self.assertEqual(sorted(expanded_paths), expected_expanded_paths)

        # Test a POSIX user account read back from storage.
        user_account_artifact = artifacts.UserAccountArtifact(
            user_directory="/home/test3", username="test3"
        )
        user_account_artifact = serializer.ReadSerializedDict(
            serializer.WriteSerializedDict(user_account_artifact)
        )
        expanded_paths = path_helper.PathHelper.ExpandUsersVariablePath(
            "%%users.homedir%%/.bashrc", "/", [user_account_artifact]
        )
        self.assertEqual(expanded_paths, ["/home/test3/.bashrc"])

        # Test that the username variable is expanded with the username of the
        # same user account as the home directory and that user accounts without
        # username are skipped.
        user_account_artifact1 = artifacts.UserAccountArtifact(
            user_directory="/home/test1", username="test1"
        )
        user_account_artifact2 = artifacts.UserAccountArtifact(
            user_directory="/home/test2"
        )
        user_account_artifact3 = artifacts.UserAccountArtifact(
            user_directory="/var/lib/test3", username="test3"
        )

        user_accounts = [
            user_account_artifact1,
            user_account_artifact2,
            user_account_artifact3,
        ]

        path = "%%users.homedir%%/.cache/%%users.username%%.log"
        expanded_paths = path_helper.PathHelper.ExpandUsersVariablePath(
            path, "/", user_accounts
        )

        expected_expanded_paths = [
            "/home/test1/.cache/test1.log",
            "/var/lib/test3/.cache/test3.log",
        ]
        self.assertEqual(expanded_paths, expected_expanded_paths)

        # Test the username variable without user accounts.
        path = "/home/%%users.username%%/.bashrc"
        expanded_paths = path_helper.PathHelper.ExpandUsersVariablePath(path, "/", [])
        self.assertEqual(expanded_paths, [])

    def testExpandWindowsPath(self):
        """Tests the ExpandWindowsPath function."""
        environment_variables = []

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="SystemRoot", value="C:\\Windows"
        )
        environment_variables.append(environment_variable)

        expanded_path = path_helper.PathHelper.ExpandWindowsPath(
            "%SystemRoot%\\System32", environment_variables
        )
        self.assertEqual(expanded_path, "\\Windows\\System32")

    def testExpandWindowsPathSegments(self):
        """Tests the ExpandWindowsPathSegments function."""
        environment_variables = []

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False,
            name="allusersappdata",
            value="C:\\Documents and Settings\\All Users\\Application Data",
        )
        environment_variables.append(environment_variable)

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False,
            name="allusersprofile",
            value="C:\\Documents and Settings\\All Users",
        )
        environment_variables.append(environment_variable)

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="SystemRoot", value="C:\\Windows"
        )
        environment_variables.append(environment_variable)

        expected_expanded_path_segment = [
            "",
            "Documents and Settings",
            "All Users",
            "Application Data",
            "Apache Software Foundation",
        ]

        expanded_path_segment = path_helper.PathHelper.ExpandWindowsPathSegments(
            ["%AllUsersAppData%", "Apache Software Foundation"], environment_variables
        )
        self.assertEqual(expanded_path_segment, expected_expanded_path_segment)

        expected_expanded_path_segment = [
            "",
            "Documents and Settings",
            "All Users",
            "Start Menu",
            "Programs",
            "Startup",
        ]

        expanded_path_segment = path_helper.PathHelper.ExpandWindowsPathSegments(
            ["%AllUsersProfile%", "Start Menu", "Programs", "Startup"],
            environment_variables,
        )
        self.assertEqual(expanded_path_segment, expected_expanded_path_segment)

        expanded_path_segment = path_helper.PathHelper.ExpandWindowsPathSegments(
            ["%SystemRoot%", "System32"], environment_variables
        )
        self.assertEqual(expanded_path_segment, ["", "Windows", "System32"])

        expanded_path_segment = path_helper.PathHelper.ExpandWindowsPathSegments(
            ["C:", "Windows", "System32"], environment_variables
        )
        self.assertEqual(expanded_path_segment, ["", "Windows", "System32"])

        expanded_path_segment = path_helper.PathHelper.ExpandWindowsPathSegments(
            ["%SystemRoot%", "System32"], None
        )
        self.assertEqual(expanded_path_segment, ["%SystemRoot%", "System32"])

        expanded_path_segment = path_helper.PathHelper.ExpandWindowsPathSegments(
            ["%Bogus%", "System32"], environment_variables
        )
        self.assertEqual(expanded_path_segment, ["%Bogus%", "System32"])

        expanded_path_segment = path_helper.PathHelper.ExpandWindowsPathSegments(
            ["%%environ_systemroot%%", "System32"], environment_variables
        )
        self.assertEqual(expanded_path_segment, ["", "Windows", "System32"])

        # Test non-string environment variable.
        environment_variables = []

        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="SystemRoot", value=("bogus", 0)
        )
        environment_variables.append(environment_variable)

        expanded_path_segment = path_helper.PathHelper.ExpandWindowsPathSegments(
            ["%SystemRoot%", "System32"], environment_variables
        )
        self.assertEqual(expanded_path_segment, ["%SystemRoot%", "System32"])

        # Test escaping regular expression special characters in values.
        environment_variable = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="UserProfile", value="C:\\Users\\a.b (1)"
        )

        expanded_path_segment = path_helper.PathHelper.ExpandWindowsPathSegments(
            ["%UserProfile%", "x[.]txt"], [environment_variable], escape_values=True
        )
        self.assertEqual(
            expanded_path_segment, ["", "Users", "a\\.b \\(1\\)", "x[.]txt"]
        )

    def testGetDisplayNameForPathSpec(self):
        """Tests the GetDisplayNameForPathSpec function."""
        test_path = self._GetTestFilePath(["syslog.gz"])
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_path
        )

        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(os_path_spec)
        self.assertEqual(display_name, f"OS:{test_path:s}")

        gzip_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_GZIP, parent=os_path_spec
        )

        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(gzip_path_spec)
        self.assertEqual(display_name, f"GZIP:{test_path:s}")

        test_path = self._GetTestFilePath(["syslog.bz2"])
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_path
        )

        compressed_stream_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_COMPRESSED_STREAM,
            compression_method=dfvfs_definitions.COMPRESSION_METHOD_BZIP2,
            parent=os_path_spec,
        )

        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(
            compressed_stream_path_spec
        )
        self.assertEqual(display_name, f"BZIP2:{test_path:s}")

        test_path = self._GetTestFilePath(["syslog.xz"])
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_path
        )

        compressed_stream_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_COMPRESSED_STREAM,
            compression_method=dfvfs_definitions.COMPRESSION_METHOD_XZ,
            parent=os_path_spec,
        )

        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(
            compressed_stream_path_spec
        )
        self.assertEqual(display_name, f"XZ:{test_path:s}")

        test_path = self._GetTestFilePath(["vsstest.qcow2"])
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_path
        )
        qcow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=os_path_spec
        )
        vshadow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_VSHADOW,
            location="/vss2",
            store_index=1,
            parent=qcow_path_spec,
        )
        tsk_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            inode=35,
            location="/syslog.gz",
            parent=vshadow_path_spec,
        )

        expected_display_name = "VSS2:TSK:/syslog.gz"
        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(tsk_path_spec)
        self.assertEqual(display_name, expected_display_name)

        test_path = self._GetTestFilePath(["vsstest.qcow2"])
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_path
        )
        qcow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=os_path_spec
        )
        vshadow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_VSHADOW,
            location="/vss2",
            store_index=1,
            parent=qcow_path_spec,
        )
        ntfs_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_NTFS,
            mft_entry=35,
            location="\\syslog.gz",
            parent=vshadow_path_spec,
        )

        expected_display_name = "VSS2:NTFS:\\syslog.gz"
        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(ntfs_path_spec)
        self.assertEqual(display_name, expected_display_name)

        # Test a path specification with a location with Unicode surrogates.
        tar_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TAR,
            location="/ustar/umlauts-\udcc4\udcd6\udcdc\udce4\udcf6\udcfc\udcdf",
            parent=os_path_spec,
        )

        expected_display_name = (
            "TAR:/ustar/umlauts-\\U0000dcc4\\U0000dcd6\\U0000dcdc\\U0000dce4"
            "\\U0000dcf6\\U0000dcfc\\U0000dcdf"
        )
        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(tar_path_spec)
        self.assertEqual(display_name, expected_display_name)

        # Test without path specification.
        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(None)
        self.assertIsNone(display_name)

        # Test path specification without location
        os_path_spec.location = None
        qcow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=os_path_spec
        )
        self.assertIsNone(display_name)

    def testGetRelativePathForPathSpec(self):
        """Tests the GetRelativePathForPathSpec function."""
        test_path = self._GetTestFilePath(["syslog.gz"])
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_path
        )

        relative_path = path_helper.PathHelper.GetRelativePathForPathSpec(os_path_spec)
        self.assertEqual(relative_path, test_path)

        # Test path specification with data stream.
        os_path_spec.data_stream = "MYDATA"

        relative_path = path_helper.PathHelper.GetRelativePathForPathSpec(os_path_spec)
        self.assertEqual(relative_path, f"{test_path:s}:MYDATA")

        # Test without path specification.
        display_name = path_helper.PathHelper.GetRelativePathForPathSpec(None)
        self.assertIsNone(display_name)

        # Test path specification without location.
        os_path_spec.location = None
        qcow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=os_path_spec
        )

        display_name = path_helper.PathHelper.GetRelativePathForPathSpec(qcow_path_spec)
        self.assertIsNone(display_name)

    def testIsMetadataFile(self):
        """Tests the IsMetadataFile function."""
        test_file_path = self._GetTestFilePath(["vsstest.qcow2"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        qcow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=os_path_spec
        )

        # Test with NTFS file system metadata files.
        for location in ("\\$MFT", "\\$Secure", "\\$Extend\\$RmMetadata\\$Repair"):
            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_NTFS,
                location=location,
                parent=qcow_path_spec,
            )
            self.assertTrue(path_helper.PathHelper.IsMetadataFile(path_spec))

        # Test with NTFS files that are not file system metadata files.
        for location in (
            "\\password.txt",
            "\\$Extend",
            "\\$Extend\\$RmMetadata\\$TxfLog\\$TxfLog.blf",
            "\\System Volume Information",
            "/$MFT",
        ):
            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_NTFS,
                location=location,
                parent=qcow_path_spec,
            )
            self.assertFalse(path_helper.PathHelper.IsMetadataFile(path_spec))

        # Test with TSK file system metadata files.
        for location in ("/$MFT", "/$Secure", "/$Extend/$RmMetadata/$Repair"):
            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_TSK,
                location=location,
                parent=qcow_path_spec,
            )
            self.assertTrue(path_helper.PathHelper.IsMetadataFile(path_spec))

        # Test with TSK files that are not file system metadata files.
        for location in ("/password.txt", "/$Extend", "\\$MFT"):
            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_TSK,
                location=location,
                parent=qcow_path_spec,
            )
            self.assertFalse(path_helper.PathHelper.IsMetadataFile(path_spec))

        # Test with a file named like a file system metadata file in another
        # type of file system.
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/$MFT"
        )
        self.assertFalse(path_helper.PathHelper.IsMetadataFile(path_spec))

        # Test without a path specification.
        self.assertFalse(path_helper.PathHelper.IsMetadataFile(None))

    def testSanitizePathSegments(self):
        """Tests the SanitizePathSegments function."""
        # Test with an empty list of path segments.
        sanitized_path_segments = path_helper.PathHelper.SanitizePathSegments([])
        self.assertEqual(sanitized_path_segments, [])

        # Test with clean path segments.
        path_segments = ["test", "directory", "file.txt"]
        expected_sanitized_segments = ["test", "directory", "file.txt"]
        sanitized_path_segments = path_helper.PathHelper.SanitizePathSegments(
            path_segments
        )
        self.assertEqual(sanitized_path_segments, expected_sanitized_segments)

        # Test with dirty path segments.
        path_segments = ["test\x00dir", "fi:le?.txt", "temp\x1ffile"]
        expected_sanitized_segments = ["test_dir", "fi_le_.txt", "temp_file"]
        sanitized_path_segments = path_helper.PathHelper.SanitizePathSegments(
            path_segments
        )
        self.assertEqual(sanitized_path_segments, expected_sanitized_segments)

        # Test with a path segment containing the path separator.
        path_segments = [f"test{os.path.sep:s}dir", "file.txt"]
        expected_sanitized_segments = ["test_dir", "file.txt"]
        sanitized_path_segments = path_helper.PathHelper.SanitizePathSegments(
            path_segments
        )
        self.assertEqual(sanitized_path_segments, expected_sanitized_segments)

        # Test with mixed clean and dirty path segments.
        path_segments = ["clean", "dir\x00ty", "fi:le?.txt"]
        expected_sanitized_segments = ["clean", "dir_ty", "fi_le_.txt"]
        sanitized_path_segments = path_helper.PathHelper.SanitizePathSegments(
            path_segments
        )
        self.assertEqual(sanitized_path_segments, expected_sanitized_segments)

        # Test with path segments containing only dirty characters.
        path_segments = ["\x00\x01\x02", "::::", "!!!!"]
        expected_sanitized_segments = ["___", "____", "____"]
        sanitized_path_segments = path_helper.PathHelper.SanitizePathSegments(
            path_segments
        )
        self.assertEqual(sanitized_path_segments, expected_sanitized_segments)

    def testGetRelativePath(self):
        """Tests the GetRelativePath function."""
        # Test with normal paths.
        target_directory = "/home/user/output".replace("/", os.path.sep)
        target_filename = "file.txt"
        destination_path = "/home/user/output/".replace("/", os.path.sep)
        expected_relative_path = "file.txt"
        relative_path = path_helper.PathHelper.GetRelativePath(
            target_directory, target_filename, destination_path
        )
        self.assertEqual(relative_path, expected_relative_path)

        # Test with subdirectory.
        target_directory = "/home/user/output/subdir".replace("/", os.path.sep)
        target_filename = "image.dd"
        destination_path = "/home/user/output/".replace("/", os.path.sep)
        expected_relative_path = os.path.join("subdir", "image.dd")
        relative_path = path_helper.PathHelper.GetRelativePath(
            target_directory, target_filename, destination_path
        )
        self.assertEqual(relative_path, expected_relative_path)

        # Test with a relative destination path.
        target_directory = "output/subdir".replace("/", os.path.sep)
        target_filename = "file.txt"
        destination_path = "output" + os.path.sep
        expected_relative_path = os.path.join("subdir", "file.txt")
        relative_path = path_helper.PathHelper.GetRelativePath(
            target_directory, target_filename, destination_path
        )
        self.assertEqual(relative_path, expected_relative_path)

        # Test with no match.
        target_directory = "/home/user/output/subdir".replace("/", os.path.sep)
        target_filename = "image.E01"
        destination_path = "/another/directory/".replace("/", os.path.sep)
        relative_path = path_helper.PathHelper.GetRelativePath(
            target_directory, target_filename, destination_path
        )
        self.assertIsNone(relative_path)

        # Test with empty inputs.
        relative_path = path_helper.PathHelper.GetRelativePath("", "", "")
        self.assertIsNone(relative_path)

        # Test with only destination path ending with separator.
        target_directory = "/home/user/output/subdir".replace("/", os.path.sep)
        target_filename = "data.txt"
        destination_path = "/home/user/output/".replace("/", os.path.sep)
        expected_relative_path = os.path.join("subdir", "data.txt")
        relative_path = path_helper.PathHelper.GetRelativePath(
            target_directory, target_filename, destination_path
        )
        self.assertEqual(relative_path, expected_relative_path)

        # Test with only destination path not ending with separator.
        target_directory = "/home/user/output/subdir".replace("/", os.path.sep)
        target_filename = "file.txt"
        destination_path = "/home/user/output".replace("/", os.path.sep)
        expected_relative_path = os.path.join("subdir", "file.txt")
        relative_path = path_helper.PathHelper.GetRelativePath(
            target_directory, target_filename, destination_path
        )
        self.assertEqual(relative_path, expected_relative_path)

        # Test with target directory being root.
        target_directory = "/".replace("/", os.path.sep)
        target_filename = "file.txt"
        destination_path = "/".replace("/", os.path.sep)
        expected_relative_path = "file.txt"
        relative_path = path_helper.PathHelper.GetRelativePath(
            target_directory, target_filename, destination_path
        )
        self.assertEqual(relative_path, expected_relative_path)


if __name__ == "__main__":
    unittest.main()
