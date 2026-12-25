#!/usr/bin/env python3
"""Tests for the in-memory file-like object."""

import os
import unittest

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import context
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.engine import memory_file_io

from tests import test_lib as shared_test_lib


class MemoryFileIOTest(shared_test_lib.BaseTestCase):
    """Tests for the in-memory file-like object."""

    # pylint: disable=protected-access

    def _CreateFileObjects(self):
        """Creates a dfVFS and an in-memory file-like object of the same file.

        Returns:
          tuple[dfvfs.FileIO, MemoryFileIO]: file-like objects.
        """
        test_file_path = self._GetTestFilePath(["syslog", "syslog"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_object = path_spec_resolver.Resolver.OpenFileObject(
            path_spec, resolver_context=context.Context()
        )
        data = file_object.read()

        file_object.seek(0, os.SEEK_SET)
        return file_object, memory_file_io.MemoryFileIO(file_object, data)

    def testClose(self):
        """Tests the close function."""
        file_object, test_file_object = self._CreateFileObjects()

        # Closing a dfVFS file-like object has no effect.
        file_object.close()
        test_file_object.close()

        self.assertEqual(test_file_object.read(16), file_object.read(16))

    def testRead(self):
        """Tests the read function."""
        file_object, test_file_object = self._CreateFileObjects()

        for size in (0, 16, 5, None, 16):
            self.assertEqual(test_file_object.read(size), file_object.read(size))
            self.assertEqual(test_file_object.get_offset(), file_object.get_offset())
            self.assertEqual(test_file_object.tell(), file_object.tell())

        file_object.seek(8, os.SEEK_SET)
        test_file_object.seek(8, os.SEEK_SET)

        self.assertEqual(test_file_object.read(-1), file_object.read(-1))

    def testSeek(self):
        """Tests the seek function."""
        file_object, test_file_object = self._CreateFileObjects()

        file_size = file_object.get_size()
        for offset, whence in (
            (16, os.SEEK_SET),
            (8, os.SEEK_CUR),
            (-4, os.SEEK_CUR),
            (-32, os.SEEK_END),
            (file_size + 100, os.SEEK_SET),
        ):
            file_object.seek(offset, whence)
            test_file_object.seek(offset, whence)

            self.assertEqual(test_file_object.get_offset(), file_object.get_offset())
            self.assertEqual(test_file_object.read(16), file_object.read(16))

        for offset, whence in (
            (-10, os.SEEK_SET),
            (-10 - file_size, os.SEEK_END),
            (10, 128),
        ):
            with self.assertRaises(OSError):
                file_object.seek(offset, whence)
            with self.assertRaises(OSError):
                test_file_object.seek(offset, whence)

    def testGetSize(self):
        """Tests the get_size function."""
        file_object, test_file_object = self._CreateFileObjects()

        self.assertEqual(test_file_object.get_size(), file_object.get_size())


if __name__ == "__main__":
    unittest.main()
