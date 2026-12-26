#!/usr/bin/env python3
"""Tests for the plist library functions."""

import io
import unittest

from plaso.lib import plist

from tests import test_lib as shared_test_lib


class PlistTests(shared_test_lib.BaseTestCase):
    """Class to test the plist file."""

    # pylint: disable=protected-access

    def testGetValueByPath(self):
        """Tests the GetValueByPath function."""
        test_file_path = self._GetTestFilePath(["plist", "com.apple.HIToolbox.plist"])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            plist_file = plist.PlistFile()
            plist_file.Read(file_object)

            path_segments = ["AppleEnabledInputSources", "0", "KeyboardLayout Name"]

            plist_value = plist_file.GetValueByPath(path_segments)
            self.assertEqual(plist_value, "U.S.")

            # Missing key, out-of-range index, non-integer index, non-container.
            self.assertIsNone(plist_file.GetValueByPath(["MissingKey"]))
            self.assertIsNone(
                plist_file.GetValueByPath(["AppleEnabledInputSources", "999"])
            )
            self.assertIsNone(
                plist_file.GetValueByPath(["AppleEnabledInputSources", "not_int"])
            )
            self.assertIsNone(
                plist_file.GetValueByPath(
                    ["AppleEnabledInputSources", "0", "KeyboardLayout Name", "sub"]
                )
            )

    def testReadBinary(self):
        """Tests the Read function on a binary plist file."""
        test_file_path = self._GetTestFilePath(["plist", "com.apple.HIToolbox.plist"])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            plist_file = plist.PlistFile()
            plist_file.Read(file_object)

            self.assertIsNotNone(plist_file.root_key)

    def testReadXML(self):
        """Tests the Read function on a XML plist file."""
        test_file_path = self._GetTestFilePath(["plist", "com.apple.iPod.plist"])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            plist_file = plist.PlistFile()
            plist_file.Read(file_object)

            self.assertIsNotNone(plist_file.root_key)

    def testReadErrorsAndSizeLimit(self):
        """Tests Read raises OSError on malformed or oversized plist inputs."""
        plist_file = plist.PlistFile()

        with self.assertRaises(OSError):
            plist_file.Read(io.BytesIO(b"not a valid plist"))

        with self.assertRaises(OSError):
            plist_file.Read(io.BytesIO(b"bplist00truncated"))

        class _OversizedFileObject:
            """File-like object reporting a size above _MAXIMUM_FILE_SIZE."""

            # pylint: disable=invalid-name
            def get_size(self):
                """Returns a size exceeding the plist limit."""
                return plist.PlistFile._MAXIMUM_FILE_SIZE + 1

            def read(self, unused_size=-1):
                """Should not be called when get_size exceeds limit."""
                raise AssertionError("read should not be called")

        with self.assertRaises(OSError):
            plist_file.Read(_OversizedFileObject())


if __name__ == "__main__":
    unittest.main()
