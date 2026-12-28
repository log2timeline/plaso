#!/usr/bin/env python3
"""Tests for the YAML-based formatters file."""

import io
import unittest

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

        # Missing type.
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition({"data_type": "test:fs:stat"})

        # Missing short_source.
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(
                {
                    "type": "conditional",
                    "data_type": "test:fs:stat",
                    "message": ["{display_name}"],
                    "short_message": ["{filename}"],
                }
            )

        # Missing source.
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(
                {
                    "type": "conditional",
                    "data_type": "test:fs:stat",
                    "message": ["{display_name}"],
                    "short_message": ["{filename}"],
                    "short_source": "SOURCE",
                }
            )

        # Conditional formatter with a short message that is not a list.
        definition_values = dict(self._FORMATTERS_YAML)
        definition_values["short_message"] = "System event"

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(definition_values)

        # Basic formatter with all helper types.
        basic_definition = {
            "type": "basic",
            "data_type": "test:basic",
            "message": "{display_name}",
            "short_message": "{filename}",
            "short_source": "SRC",
            "source": "Test Source",
            "boolean_helpers": [
                {
                    "input_attribute": "flag",
                    "output_attribute": "flag_str",
                    "value_if_true": "yes",
                    "value_if_false": "no",
                }
            ],
            "custom_helpers": [
                {
                    "identifier": "custom_helper",
                    "input_attribute": "in_attr",
                    "output_attribute": "out_attr",
                }
            ],
            "enumeration_helpers": [
                {
                    "input_attribute": "enum_in",
                    "output_attribute": "enum_out",
                    "default_value": "unknown",
                    "values": {1: "one"},
                }
            ],
            "flags_helpers": [
                {
                    "input_attribute": "flags_in",
                    "output_attribute": "flags_out",
                    "values": {1: "flag1"},
                }
            ],
        }
        formatter = test_formatters_file._ReadFormatterDefinition(basic_definition)
        self.assertEqual(formatter.data_type, "test:basic")
        self.assertEqual(len(formatter.helpers), 3)
        self.assertEqual(formatter.custom_helpers, ["custom_helper"])

        # Basic formatter with a short message that is not a string.
        definition_values = dict(basic_definition)
        definition_values["short_message"] = ["{display_name}"]

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(definition_values)

    def testReadRangeHelpers(self):
        """Tests reading and using range helpers from YAML."""
        test_formatters_file = yaml_formatters_file.YAMLFormattersFile()
        file_object = io.StringIO(
            "type: conditional\n"
            "data_type: test:signal\n"
            "message:\n"
            "- 'Signal strength: {rssi}'\n"
            "- 'Signal category: {rssi_label}'\n"
            "short_message:\n"
            "- '{rssi}'\n"
            "short_source: TEST\n"
            "source: Test signal\n"
            "range_helpers:\n"
            "- input_attribute: rssi\n"
            "  output_attribute: rssi_label\n"
            "  default_value: UNKNOWN\n"
            "  ranges:\n"
            "  - minimum: -79\n"
            "    value: high\n"
            "  - maximum: -100\n"
            "    value: low\n"
            "  - minimum: -99\n"
            "    maximum: -80\n"
            "    value: medium\n"
        )
        formatters = list(test_formatters_file._ReadFromFileObject(file_object))
        self.assertEqual(len(formatters), 1)
        self.assertEqual(len(formatters[0].helpers), 1)

        event_values = {"rssi": -97}
        formatters[0].FormatEventValues(None, event_values)
        self.assertEqual(event_values, {"rssi": -97, "rssi_label": "medium"})
        self.assertEqual(
            formatters[0].GetMessage(event_values),
            "Signal strength: -97 Signal category: medium",
        )
        self.assertEqual(formatters[0].GetMessageShort(event_values), "-97")

    def testReadRangeHelpersErrors(self):
        """Tests validation of invalid range helpers."""
        test_formatters_file = yaml_formatters_file.YAMLFormattersFile()
        formatter = test_formatters_file._ReadFormatterDefinition(self._FORMATTERS_YAML)

        valid_range = {"minimum": -99, "maximum": -80, "value": "medium"}
        valid_helper = {
            "input_attribute": "rssi",
            "output_attribute": "rssi_label",
            "ranges": [valid_range],
        }

        for invalid_helpers in (
            {},
            [None],
            [{**valid_helper, "input_attribute": ""}],
            [{**valid_helper, "output_attribute": ""}],
            [{**valid_helper, "default_value": 5}],
            [{**valid_helper, "ranges": []}],
            [{**valid_helper, "ranges": {"minimum": 0}}],
            [{**valid_helper, "ranges": [None]}],
            [{**valid_helper, "ranges": [{"value": "all"}]}],
            [{**valid_helper, "ranges": [{**valid_range, "minimum": True}]}],
            [{**valid_helper, "ranges": [{**valid_range, "maximum": "-80"}]}],
            [{**valid_helper, "ranges": [{**valid_range, "maximum": -100}]}],
            [{**valid_helper, "ranges": [{**valid_range, "value": None}]}],
            [
                {
                    **valid_helper,
                    "ranges": [valid_range, {"minimum": -80, "value": "high"}],
                }
            ],
            [
                {
                    **valid_helper,
                    "ranges": [
                        {"minimum": 0, "value": "one"},
                        {"minimum": 1, "value": "two"},
                    ],
                }
            ],
        ):
            with self.subTest(invalid_helpers=invalid_helpers):
                with self.assertRaises(errors.ParseError):
                    test_formatters_file._ReadRangeHelpers(formatter, invalid_helpers)

    def testReadHelpersErrors(self):
        """Tests error handling in helper reader methods."""
        test_formatters_file = yaml_formatters_file.YAMLFormattersFile()
        formatter = test_formatters_file._ReadFormatterDefinition(self._FORMATTERS_YAML)

        # Boolean helpers validation errors.
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadBooleanHelpers(
                formatter, [{"output_attribute": "out"}]
            )
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadBooleanHelpers(
                formatter, [{"input_attribute": "in"}]
            )

        # Custom helpers validation errors.
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadCustomHelpers(formatter, [{}])

        # Enumeration helpers validation errors.
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadEnumerationHelpers(
                formatter, [{"output_attribute": "out", "values": {1: "a"}}]
            )
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadEnumerationHelpers(
                formatter, [{"input_attribute": "in", "values": {1: "a"}}]
            )
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadEnumerationHelpers(
                formatter, [{"input_attribute": "in", "output_attribute": "out"}]
            )

        # Flags helpers validation errors.
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFlagsHelpers(
                formatter, [{"output_attribute": "out", "values": {1: "a"}}]
            )
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFlagsHelpers(
                formatter, [{"input_attribute": "in", "values": {1: "a"}}]
            )
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFlagsHelpers(
                formatter, [{"input_attribute": "in", "output_attribute": "out"}]
            )

        # Malformed formatter definitions raise ParseError instead of AttributeError.
        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(["not", "a", "dict"])

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(
                {
                    "type": "basic",
                    "data_type": "test:type",
                    "message": ["not", "a", "string"],
                    "short_message": "ok",
                    "short_source": "TST",
                    "source": "Test",
                }
            )

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(
                {
                    "type": "conditional",
                    "data_type": "test:type",
                    "message": "not a list",
                    "short_message": ["ok"],
                    "short_source": "TST",
                    "source": "Test",
                }
            )

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadFormatterDefinition(
                {
                    "type": "basic",
                    "data_type": "test:type",
                    "message": "ok",
                    "short_message": "ok",
                    "short_source": "TST",
                    "source": "Test",
                    "boolean_helpers": "not a list",
                }
            )

        with self.assertRaises(errors.ParseError):
            test_formatters_file._ReadBooleanHelpers(formatter, ["not a dict"])

        # Empty (None) helper sections are ignored gracefully.
        formatter_with_none_helpers = test_formatters_file._ReadFormatterDefinition(
            {
                "type": "basic",
                "data_type": "test:type",
                "message": "ok",
                "short_message": "ok",
                "short_source": "TST",
                "source": "Test",
                "custom_helpers": None,
            }
        )
        self.assertIsNotNone(formatter_with_none_helpers)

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

    def testIOSHealthFormattersFormatWithoutRuntimeError(self):
        """Tests that all iOS health conditional formatters format cleanly."""
        ios_yaml_path = self._GetDataFilePath(["formatters", "ios.yaml"])
        self._SkipIfPathNotExists(ios_yaml_path)

        test_formatters_file = yaml_formatters_file.YAMLFormattersFile()
        for formatter in test_formatters_file.ReadFromFile(ios_yaml_path):
            if formatter.data_type.startswith("ios:health:"):
                message = formatter.GetMessage({})
                short_message = formatter.GetMessageShort({})
                self.assertIsInstance(message, str)
                self.assertIsInstance(short_message, str)


if __name__ == "__main__":
    unittest.main()
