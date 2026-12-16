#!/usr/bin/env python3
"""Tests for the YAML-based formatters file."""

import io
import os
import unittest

from plaso.formatters import interface
from plaso.formatters import yaml_formatters_file
from plaso.lib import errors

from tests import test_lib as shared_test_lib


class YAMLFormattersFileTest(shared_test_lib.BaseTestCase):
    """Tests for the YAML-based formatters file."""

    # pylint: disable=protected-access

    _FORMATTERS_YAML = {
        "type": "conditional",
        "data_type": "test:fs:stat",
        "message": ["{display_name}", "Type: {file_entry_type}", "({unallocated})"],
        "short_message": ["{filename}"],
        "short_source": "SOURCE",
        "source": "My Custom Log Source",
    }

    def testReadFormatterDefinition(self):
        """Tests the _ReadFormatterDefinition function."""
        test_formatters_file = yaml_formatters_file.YAMLFormattersFile()

        formatter = test_formatters_file._ReadFormatterDefinition(self._FORMATTERS_YAML)

        self.assertIsNotNone(formatter)
        self.assertEqual(formatter.data_type, "test:fs:stat")

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition({})

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition({"type": "bogus"})

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition({"type": "conditional"})

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(
                {"type": "conditional", "data_type": "test:fs:stat"}
            )

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(
                {
                    "type": "conditional",
                    "data_type": "test:fs:stat",
                    "message": [
                        "{display_name}",
                        "Type: {file_entry_type}",
                        "({unallocated})",
                    ],
                }
            )

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(
                {
                    "type": "conditional",
                    "data_type": "test:fs:stat",
                    "message": [
                        "{display_name}",
                        "Type: {file_entry_type}",
                        "({unallocated})",
                    ],
                }
            )

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition({"bogus": "error"})

    def testReadFromFileObject(self):
        """Tests the _ReadFromFileObject function."""
        test_file_path = self._GetTestFilePath(["formatters", "format_test.yaml"])
        self._SkipIfPathNotExists(test_file_path)

        test_formatters_file = yaml_formatters_file.YAMLFormattersFile()

        with io.open(test_file_path, "r", encoding="utf-8") as file_object:
            formatters = list(test_formatters_file._ReadFromFileObject(file_object))

        self.assertEqual(len(formatters), 2)

    def testReadFromFile(self):
        """Tests the ReadFromFile function."""
        test_file_path = self._GetTestFilePath(["formatters", "format_test.yaml"])
        self._SkipIfPathNotExists(test_file_path)

        test_formatters_file = yaml_formatters_file.YAMLFormattersFile()

        formatters = list(test_formatters_file.ReadFromFile(test_file_path))

        self.assertEqual(len(formatters), 2)

        self.assertEqual(formatters[0].data_type, "test:event")
        self.assertEqual(formatters[1].data_type, "test:fs:stat")

    def testReadFromFileWithDataFormatters(self):
        """Tests the ReadFromFile function with the formatters in the data path.

        The format string maps of a conditional formatter are created on first
        use, so an invalid format string piece is only detected when the first
        event of its data type is formatted. Every format string piece of every
        formatter that ships with plaso is checked here, and all invalid pieces
        are reported at once.
        """
        formatters_path = self._GetDataFilePath(["formatters"])
        self._SkipIfPathNotExists(formatters_path)

        test_formatters_file = yaml_formatters_file.YAMLFormattersFile()

        error_messages = []
        for filename in sorted(os.listdir(formatters_path)):
            if not filename.endswith(".yaml"):
                continue

            path = os.path.join(formatters_path, filename)
            for formatter in test_formatters_file.ReadFromFile(path):
                if not isinstance(formatter, interface.ConditionalEventFormatter):
                    continue

                format_string_pieces = (
                    formatter._format_string_pieces
                    + formatter._format_string_short_pieces
                )
                for format_string_piece in format_string_pieces:
                    try:
                        formatter._CreateFormatStringMap([format_string_piece], [])
                    except RuntimeError as exception:
                        error_messages.append(
                            f"{filename:s}: {formatter.data_type:s}: {exception!s}"
                        )

        if error_messages:
            self.fail(
                f"{len(error_messages):d} invalid format string pieces:\n"
                + "\n".join(error_messages)
            )


if __name__ == "__main__":
    unittest.main()
