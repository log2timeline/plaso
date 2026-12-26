#!/usr/bin/env python3
"""Tests for the shared functionality for text file based output modules."""

import io
import os
import unittest

from plaso.output import text_file

from tests import test_lib as shared_test_lib
from tests.output import test_lib


class TestSortedStringHeap(text_file.SortedStringHeap):
    """Sorted string heap with a small maximum number of strings for testing."""

    _MAXIMUM_NUMBER_OF_STRINGS = 2


class TestSortedTextFileOutputModule(text_file.SortedTextFileOutputModule):
    """Sorted text file output module for testing."""

    _SORT_KEY_FIELD_NAMES = ["time", "name"]

    def _GetString(self, output_mediator, field_values):
        """Retrieves an output string.

        Args:
          output_mediator (OutputMediator): mediates interactions between output
              modules and other components, such as storage and dfVFS.
          field_values (dict[str, str]): output field values per name.

        Returns:
          str: output string.
        """
        output_text = ",".join(field_values.values())
        return "".join([output_text, "\n"])


class TextFileOutputModuleTest(test_lib.OutputModuleTestCase):
    """Tests for the shared functionality for text file based output modules."""

    # pylint: disable=protected-access

    def testWriteHeader(self):
        """Tests the WriteHeader function."""
        test_file_object = io.StringIO()

        output_mediator = self._CreateOutputMediator()
        output_module = text_file.TextFileOutputModule()
        output_module._file_object = test_file_object

        output_module.WriteHeader(output_mediator)

        header = test_file_object.getvalue()
        self.assertEqual(header, "")

    def testWriteFooter(self):
        """Tests the WriteFooter function."""
        test_file_object = io.StringIO()

        output_module = text_file.TextFileOutputModule()
        output_module._file_object = test_file_object

        output_module.WriteFooter()

        footer = test_file_object.getvalue()
        self.assertEqual(footer, "")

    def testWriteLineWithUnpairedSurrogate(self):
        """Tests the WriteLine function with an unpaired surrogate."""
        # Values read from Windows Registry REG_SZ data can contain an unpaired
        # UTF-16 surrogate, which cannot be encoded as UTF-8. Such a value must
        # not cause the output file to be truncated.
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "text_file.out")

            output_module = text_file.TextFileOutputModule()
            output_module.Open(path=test_path)

            try:
                output_module.WriteLine("x\udab3")
            finally:
                output_module.Close()

            with open(test_path, "rt", encoding="utf-8") as file_object:
                output = file_object.read()

        self.assertEqual(output, "x\\udab3\n")


class SortedTextFileOutputModuleTest(test_lib.OutputModuleTestCase):
    """Tests for the shared functionality for sorted text file output modules."""

    # pylint: disable=protected-access

    def _WriteFieldValues(self, output_module, field_values_list):
        """Writes field values to a test output module.

        Args:
          output_module (TestSortedTextFileOutputModule): output module.
          field_values_list (list[dict[str, str]]): output field values per name.

        Returns:
          str: output written by the output module.
        """
        test_file_object = io.StringIO()
        output_module._file_object = test_file_object

        output_mediator = self._CreateOutputMediator()

        for field_values in field_values_list:
            output_module.WriteFieldValues(output_mediator, field_values)

        output_module.WriteFooter()

        return test_file_object.getvalue()

    def testCloseFlushesHeap(self):
        """Tests Close flushes buffered strings."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "sorted.out")
            output_module = TestSortedTextFileOutputModule(None)
            output_module.Open(path=test_path)
            output_module.WriteFieldValues(None, {"time": "10:00:00", "name": "row1"})
            # Closing without calling WriteFooter must still flush buffered lines.
            output_module.Close()

            with open(test_path, "rt", encoding="utf-8") as file_object:
                output = file_object.read()

        self.assertEqual(output, "10:00:00,row1\n")

    def testWriteFieldValues(self):
        """Tests the WriteFieldValues function."""
        # Field values with different primary sort keys must be written in
        # the order they were provided and not in the order of the sort key,
        # where "10" sorts before "9".
        output_module = TestSortedTextFileOutputModule(None)

        output = self._WriteFieldValues(
            output_module,
            [
                {"time": "8", "name": "a"},
                {"time": "9", "name": "a"},
                {"time": "10", "name": "a"},
                {"time": "11", "name": "a"},
            ],
        )

        self.assertEqual(output, "8,a\n9,a\n10,a\n11,a\n")

        # Field values with the same primary sort key must be written in
        # the order of the sort key.
        output_module = TestSortedTextFileOutputModule(None)

        output = self._WriteFieldValues(
            output_module,
            [
                {"time": "9", "name": "b"},
                {"time": "9", "name": "a"},
                {"time": "10", "name": "b"},
                {"time": "10", "name": "a"},
            ],
        )

        self.assertEqual(output, "9,a\n9,b\n10,a\n10,b\n")

        # Verify _last_primary_sort_key is preserved across key-change flushes.
        test_file_object = io.StringIO()
        output_module = TestSortedTextFileOutputModule(None)
        output_module._file_object = test_file_object

        output_module.WriteFieldValues(None, {"time": "01:59:58", "name": "row1"})
        output_module.WriteFieldValues(None, {"time": "01:59:59", "name": "row2"})
        self.assertEqual(output_module._last_primary_sort_key, "01:59:59")

        output_module.WriteFieldValues(None, {"time": "01:00:00", "name": "row3"})
        self.assertEqual(output_module._last_primary_sort_key, "01:00:00")
        output_module.WriteFooter()

        expected_output = "01:59:58,row1\n01:59:59,row2\n01:00:00,row3\n"
        self.assertEqual(test_file_object.getvalue(), expected_output)

    def testWriteFieldValuesTupleSortKey(self):
        """Tests tuple sort keys avoid space-delimited field collisions."""

        class _MultiFieldSortedOutputModule(TestSortedTextFileOutputModule):
            """Test output module with three sort key fields."""

            _SORT_KEY_FIELD_NAMES = ["time", "filename", "inode"]

        output_module = _MultiFieldSortedOutputModule(None)

        output = self._WriteFieldValues(
            output_module,
            [
                {"time": "10:00:00", "filename": "a b", "inode": "1"},
                {"time": "10:00:00", "filename": "a", "inode": "z"},
            ],
        )

        self.assertEqual(output, "10:00:00,a,z\n10:00:00,a b,1\n")

    def testWriteFieldValuesWithFullHeap(self):
        """Tests the WriteFieldValues function with a full heap."""
        test_file_object = io.StringIO()
        output_module = TestSortedTextFileOutputModule(None)
        output_module._file_object = test_file_object
        output_module._sorted_strings_heap = TestSortedStringHeap()

        output_module.WriteFieldValues(None, {"time": "9", "name": "b"})
        output_module.WriteFieldValues(None, {"time": "9", "name": "a"})
        # Third row with the same key triggers an IsFull() flush and must retain
        # the primary sort key for the newly buffered row.
        output_module.WriteFieldValues(None, {"time": "9", "name": "c"})
        self.assertEqual(output_module._last_primary_sort_key, "9")

        output_module.WriteFieldValues(None, {"time": "10", "name": "a"})
        output_module.WriteFooter()

        self.assertEqual(test_file_object.getvalue(), "9,a\n9,b\n9,c\n10,a\n")

    def testWriteFieldValuesWithoutPrimarySortKey(self):
        """Tests rows missing the primary sort key preserve input order."""
        output_module = TestSortedTextFileOutputModule(None)

        output = self._WriteFieldValues(
            output_module,
            [
                {"name": "z"},
                {"name": "a"},
            ],
        )

        self.assertEqual(output, "z\na\n")

        output_module = TestSortedTextFileOutputModule(None)

        output = self._WriteFieldValues(
            output_module,
            [
                {"time": "9", "name": "b"},
                {"name": "z"},
                {"time": "10", "name": "a"},
            ],
        )

        self.assertEqual(output, "9,b\nz\n10,a\n")


if __name__ == "__main__":
    unittest.main()
