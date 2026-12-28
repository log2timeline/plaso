#!/usr/bin/env python3
"""Tests for the line-based JSON (JSON-L) log format parser."""

import os
import unittest

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

from plaso.lib import errors
from plaso.parsers import jsonl_parser
from plaso.parsers import jsonl_plugins  # pylint: disable=unused-import
from plaso.parsers.jsonl_plugins import interface

from tests import test_lib as shared_test_lib
from tests.parsers import test_lib


class FailingFormatCheckPlugin(interface.JSONLPlugin):
    """JSON-L plugin that fails its format check for testing."""

    NAME = "failing_format_check"
    DATA_FORMAT = "Test JSON-L file"

    def CheckRequiredFormat(self, json_dict):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          json_dict (dict): JSON dictionary of the log record.

        Raises:
          RuntimeError: always.
        """
        raise RuntimeError("format check failed")

    # pylint: disable=arguments-differ,unused-argument
    def _ParseRecord(self, parser_mediator, json_dict):
        """Extracts entries for testing.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          json_dict (dict): JSON dictionary of the log record.
        """


class FailingParseRecordPlugin(interface.JSONLPlugin):
    """JSON-L plugin that fails its parse record for testing."""

    NAME = "failing_parse_record"
    DATA_FORMAT = "Test JSON-L file"

    def CheckRequiredFormat(self, json_dict):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          json_dict (dict): JSON dictionary of the log record.

        Returns:
          bool: True if this is the correct parser, False otherwise.
        """
        return True

    # pylint: disable=arguments-differ,unused-argument
    def _ParseRecord(self, parser_mediator, json_dict):
        """Extracts entries for testing.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          json_dict (dict): JSON dictionary of the log record.

        Raises:
          ParseError: always.
        """
        raise errors.ParseError("parse record failed")


class JSONLParserTest(test_lib.ParserTestCase):
    """Tests for the line-based JSON (JSON-L) log format parser."""

    # pylint: disable=protected-access

    def testEnablePlugins(self):
        """Tests the EnablePlugins function."""
        parser = jsonl_parser.JSONLParser()

        number_of_plugins = len(parser._plugin_classes)

        parser.EnablePlugins([])
        self.assertEqual(len(parser._plugins_per_name), 0)

        parser.EnablePlugins(parser.ALL_PLUGINS)
        self.assertEqual(len(parser._plugins_per_name), number_of_plugins)

        parser.EnablePlugins(["gcp_log"])
        self.assertEqual(len(parser._plugins_per_name), 1)

    def testParse(self):
        """Tests the Parse function."""
        parser = jsonl_parser.JSONLParser()
        storage_writer = self._ParseFile(["jsonl", "gcp_logging.jsonl"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 11)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseWithCorruptedLines(self):
        """Tests the Parse function on a file with corrupted lines."""
        parser = jsonl_parser.JSONLParser()
        storage_writer = self._ParseFile(["jsonl", "corrupted_lines.jsonl"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 3)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        extraction_warnings = list(
            storage_writer.GetAttributeContainers("extraction_warning")
        )
        self.assertEqual(len(extraction_warnings), 3)

        expected_message = (
            'unable to parse log line: 2 "{"insertId": "corrupted_1", '
            '"logName": "projects/fake-project/logs/testlog", ..."'
        )
        self.assertEqual(extraction_warnings[0].message, expected_message)

        expected_message = (
            'unable to parse log line: 5 ""corrupted log line not a json object""'
        )
        self.assertEqual(extraction_warnings[1].message, expected_message)

        expected_message = (
            'unable to parse log line: 7 "\x00\x00\x00\x00\x00\x00\x00\x00"'
        )
        self.assertEqual(extraction_warnings[2].message, expected_message)

    def testParseWithLeadingEmptyLine(self):
        """Tests the Parse function on a file that starts with an empty line."""
        parser = jsonl_parser.JSONLParser()

        test_file_path = self._GetTestFilePath(["jsonl", "kunai.jsonl"])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            test_data = file_object.read()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file_path = os.path.join(temp_directory, "empty_line.jsonl")

            with open(temp_file_path, "wb") as file_object:
                file_object.write(b"\n" + test_data)

            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=temp_file_path
            )
            storage_writer = self._ParseFileByPathSpec(path_spec, parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 30)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseWithLeadingEmptyLinesLimit(self):
        """Tests the Parse function on the limit of leading empty lines."""
        parser = jsonl_parser.JSONLParser()
        maximum_size = parser._MAXIMUM_LEADING_EMPTY_SIZE

        test_file_path = self._GetTestFilePath(["jsonl", "gcp_logging.jsonl"])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            test_data = file_object.read()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file_path = os.path.join(temp_directory, "empty_lines.jsonl")

            with open(temp_file_path, "wb") as file_object:
                file_object.write(b"\n" * maximum_size + test_data)

            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=temp_file_path
            )
            storage_writer = self._ParseFileByPathSpec(path_spec, parser)

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 11)

            with open(temp_file_path, "wb") as file_object:
                file_object.write(b"\n" * (maximum_size + 1) + test_data)

            with self.assertRaises(errors.WrongParser):
                self._ParseFileByPathSpec(path_spec, parser)

    def testParseWithConsecutiveFailures(self):
        """Tests the Parse function on a file exceeding consecutive line failures."""
        parser = jsonl_parser.JSONLParser()
        parser.EnablePlugins(["gcp_log"])
        plugin = parser._plugins_per_name["gcp_log"]
        plugin._MAXIMUM_CONSECUTIVE_LINE_FAILURES = 0

        storage_writer = self._ParseFile(["jsonl", "corrupted_lines.jsonl"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

        extraction_warnings = list(
            storage_writer.GetAttributeContainers("extraction_warning")
        )
        self.assertEqual(len(extraction_warnings), 2)
        self.assertEqual(
            extraction_warnings[1].message,
            "more than 0 consecutive failures to parse lines.",
        )

    def testParseWithNonJSONLFile(self):
        """Tests the Parse function on a file that is not JSON-L."""
        parser = jsonl_parser.JSONLParser()

        with self.assertRaises(errors.WrongParser):
            self._ParseFile(["password.csv"], parser)

    def testParseWithPluginFormatCheckError(self):
        """Tests the Parse function with a plugin that fails its format check."""
        parser = jsonl_parser.JSONLParser()
        parser._plugins_per_name = {
            FailingFormatCheckPlugin.NAME: FailingFormatCheckPlugin()
        }
        storage_writer = self._ParseFile(["jsonl", "gcp_logging.jsonl"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseWithPluginParseRecordError(self):
        """Tests the Parse function with a plugin that fails to parse a record."""
        parser = jsonl_parser.JSONLParser()
        parser._plugins_per_name = {
            FailingParseRecordPlugin.NAME: FailingParseRecordPlugin()
        }
        storage_writer = self._ParseFile(["jsonl", "gcp_logging.jsonl"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 11)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseDeeplyNestedJSONRaisesWrongParser(self):
        """Tests deeply nested JSON raises WrongParser instead of RecursionError."""
        parser = jsonl_parser.JSONLParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        def _RaiseRecursionError(unused_line):
            raise RecursionError("maximum recursion depth exceeded")

        file_object = self._CreateFileObject("nested.jsonl", b'{"a": 1}\n')
        original_loads = jsonl_parser.json.loads
        jsonl_parser.json.loads = _RaiseRecursionError
        try:
            with self.assertRaises(errors.WrongParser):
                parser.ParseFileObject(parser_mediator, file_object)
        finally:
            jsonl_parser.json.loads = original_loads


if __name__ == "__main__":
    unittest.main()
