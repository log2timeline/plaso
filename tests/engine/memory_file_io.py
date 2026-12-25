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
    """Tests for the in-memory file-like object.

    The behavior is compared to that of a dfVFS file-like object.
    """

    def _CreateFileObjects(self):
        """Creates a dfVFS and an in-memory file-like object of the same file.

        Returns:
          tuple[dfvfs.FileIO, MemoryFileIO]: file-like objects.
        """
        test_file_path = self._GetTestFilePath(["ext4.raw"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            location="/passwords.txt",
            parent=path_spec,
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

    def testInterface(self):
        """Tests the file-like object has the same interface as that of dfVFS."""
        file_object, test_file_object = self._CreateFileObjects()

        self.assertTrue(test_file_object.seekable())

        # Functions that a dfVFS file-like object does not have change how Python
        # modules, such as zipfile, use a file-like object.
        for name in (
            "closed",
            "getvalue",
            "readinto",
            "readline",
            "truncate",
            "write",
            "__iter__",
        ):
            self.assertFalse(hasattr(file_object, name))
            self.assertFalse(hasattr(test_file_object, name))

    def testRead(self):
        """Tests the read function."""
        file_object, test_file_object = self._CreateFileObjects()

        file_size = file_object.get_size()
        for size in (None, 0, 1, 16, file_size, file_size + 1, 2**63, 2**64):
            for offset in (0, 2, file_size - 1, file_size, file_size + 100):
                file_object.seek(offset, os.SEEK_SET)
                test_file_object.seek(offset, os.SEEK_SET)

                self.assertEqual(test_file_object.read(size), file_object.read(size))
                self.assertEqual(
                    test_file_object.get_offset(), file_object.get_offset()
                )

        # Note that older versions of dfVFS do not support a negative size for every
        # back-end.
        file_object.seek(2, os.SEEK_SET)
        expected_data = file_object.read()

        for size in (-1, -5):
            test_file_object.seek(2, os.SEEK_SET)
            self.assertEqual(test_file_object.read(size), expected_data)
            self.assertEqual(test_file_object.get_offset(), file_size)

    def testSeek(self):
        """Tests the seek function."""
        file_object, test_file_object = self._CreateFileObjects()

        file_size = file_object.get_size()
        for whence in (os.SEEK_SET, os.SEEK_CUR, os.SEEK_END):
            for offset in (
                0,
                1,
                file_size,
                file_size + 100,
                2**31,
                2**32,
                2**63 - 1,
                2**63,
                2**64 - 1,
            ):
                file_object.seek(8, os.SEEK_SET)
                file_object.seek(offset, whence)
                test_file_object.seek(8, os.SEEK_SET)
                test_file_object.seek(offset, whence)

                expected_offset = file_object.get_offset()
                self.assertEqual(test_file_object.get_offset(), expected_offset)
                self.assertEqual(test_file_object.tell(), expected_offset)
                self.assertEqual(test_file_object.read(16), file_object.read(16))
                self.assertEqual(
                    test_file_object.get_offset(), file_object.get_offset()
                )

        for offset, whence in (
            (-1, os.SEEK_SET),
            (-(2**63), os.SEEK_SET),
            (-9, os.SEEK_CUR),
            (-1 - file_size, os.SEEK_END),
            (0, 3),
        ):
            for test_object in (file_object, test_file_object):
                test_object.seek(8, os.SEEK_SET)
                with self.assertRaises(OSError):
                    test_object.seek(offset, whence)

                # A failed seek should not change the offset.
                self.assertEqual(test_object.get_offset(), 8)

        # A read past the end of the file is not an error.
        test_file_object.seek(2**64 - 1, os.SEEK_SET)
        self.assertEqual(test_file_object.get_offset(), 2**64 - 1)
        self.assertEqual(test_file_object.read(16), b"")
        self.assertEqual(test_file_object.get_offset(), 2**64 - 1)

    def testGetSize(self):
        """Tests the get_size function."""
        file_object, test_file_object = self._CreateFileObjects()

        self.assertEqual(test_file_object.get_size(), file_object.get_size())


if __name__ == "__main__":
    unittest.main()
