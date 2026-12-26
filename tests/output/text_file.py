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

    def testWriteFieldValuesWithFullHeap(self):
        """Tests the WriteFieldValues function with a full heap."""
        output_module = TestSortedTextFileOutputModule(None)
        output_module._sorted_strings_heap = TestSortedStringHeap()

        output = self._WriteFieldValues(
            output_module,
            [
                {"time": "9", "name": "a"},
                {"time": "9", "name": "b"},
                {"time": "9", "name": "c"},
                {"time": "10", "name": "a"},
            ],
        )

        self.assertEqual(output, "9,a\n9,b\n9,c\n10,a\n")


if __name__ == "__main__":
    unittest.main()
