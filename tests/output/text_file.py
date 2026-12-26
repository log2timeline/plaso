#!/usr/bin/env python3
"""Tests for the shared functionality for text file based output modules."""

import io
import os
import unittest

from plaso.output import text_file

from tests import test_lib as shared_test_lib
from tests.output import test_lib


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

    def testSortedTextFileOutputModuleCloseFlushesHeap(self):
        """Tests SortedTextFileOutputModule.Close flushes buffered strings."""

        class _TestSortedOutputModule(text_file.SortedTextFileOutputModule):
            """Minimal sorted text file output module for testing."""

            def _GetString(self, unused_output_mediator, field_values):
                """Returns a formatted line."""
                return f"{field_values['time']:s}|{field_values['value']:s}\n"

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "sorted.out")
            output_module = _TestSortedOutputModule(None)
            output_module.Open(path=test_path)
            output_module.WriteFieldValues(None, {"time": "10:00:00", "value": "row1"})
            # Closing without calling WriteFooter must still flush buffered lines.
            output_module.Close()

            with open(test_path, "rt", encoding="utf-8") as file_object:
                output = file_object.read()

        self.assertEqual(output, "10:00:00|row1\n")


if __name__ == "__main__":
    unittest.main()
