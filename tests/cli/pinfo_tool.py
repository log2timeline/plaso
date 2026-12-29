#!/usr/bin/env python3
"""Tests for the pinfo CLI tool."""

import argparse
import collections
import json
import os
import shutil
import sqlite3
import unittest
import uuid

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

from plaso.cli import pinfo_tool
from plaso.containers import analysis_results
from plaso.containers import artifacts
from plaso.containers import counts
from plaso.containers import event_sources
from plaso.containers import events
from plaso.containers import reports
from plaso.containers import sessions
from plaso.containers import warnings
from plaso.engine import path_helper
from plaso.lib import definitions
from plaso.lib import errors
from plaso.storage import factory as storage_factory

from tests import test_lib as shared_test_lib
from tests.cli import test_lib


class _FailingFile:
    """File-like object whose close method raises OSError."""

    def __init__(self):
        """Initializes a failing file."""
        super().__init__()
        self.close_count = 0

    def close(self):  # pylint: disable=invalid-name
        """Raises OSError on close."""
        self.close_count += 1
        raise OSError("file close failed")


class _FailingReader:
    """Storage reader whose Close method raises OSError."""

    def __init__(self):
        """Initializes a failing storage reader."""
        super().__init__()
        self.close_count = 0

    def Close(self):
        """Raises OSError on close."""
        self.close_count += 1
        raise OSError("reader close failed")


class _InterruptingPinfoTool(pinfo_tool.PinfoTool):
    """PinfoTool that raises KeyboardInterrupt during _CompareStores."""

    def __init__(self, test_readers):
        """Initializes an interrupting pinfo tool.

        Args:
          test_readers (list[object]): storage readers to return sequentially.
        """
        super().__init__()
        self._test_readers = iter(test_readers)

    def _GetStorageReader(self, unused_path):
        """Returns the next configured storage reader."""
        return next(self._test_readers)

    def _CompareStores(self, unused_reader1, unused_reader2):
        """Raises KeyboardInterrupt."""
        raise KeyboardInterrupt()


class TestPinfoTool(pinfo_tool.PinfoTool):
    """PinfoTool for testing."""

    def __init__(self, output_writer=None):
        """Initializes a CLI tool.

        Args:
          output_writer (Optional[CLIOutputWriter]): output writer, where None
              indicates that the stdout output writer should be used.
        """
        super().__init__(output_writer=output_writer)
        self.analysis_reports_counter = None
        self.analysis_reports_reader = None

    def _CalculateStorageCounters(self, storage_reader):
        """Calculates the counters of the entire storage.

        Args:
          storage_reader (StorageReader): storage reader.

        Returns:
          dict[str, collections.Counter]: storage counters.
        """
        storage_counters = super()._CalculateStorageCounters(storage_reader)
        if (
            self.analysis_reports_reader is not None
            and storage_reader is self.analysis_reports_reader
        ):
            storage_counters["analysis_reports"] = self.analysis_reports_counter
        return storage_counters


class PinfoToolTest(test_lib.CLIToolTestCase):
    """Tests for the pinfo CLI tool."""

    # pylint: disable=protected-access

    _EXPECTED_OUTPUT_COMPARE_STORES = """\

************************ Events generated per data type ************************
      Data type name : Number of events
--------------------------------------------------------------------------------
             fs:stat : 3 (6)
syslog:cron:task_run : 0 (6)
         syslog:line : 0 (26)
               total : 3 (38)
--------------------------------------------------------------------------------


************************* Events generated per parser **************************
Parser (plugin) name : Number of events
--------------------------------------------------------------------------------
            filestat : 3 (6)
  syslog_traditional : 0 (32)
               total : 3 (38)
--------------------------------------------------------------------------------


******************* Extraction warnings generated per parser *******************
   Parser (plugin) name : Number of warnings
--------------------------------------------------------------------------------
text/syslog_traditional : 0 (2)
--------------------------------------------------------------------------------


******************* Pathspecs with most extraction warnings ********************
Number of warnings : Pathspec
--------------------------------------------------------------------------------
             0 (2) : type: OS, location: /tmp/test/test_data/syslog/syslog
--------------------------------------------------------------------------------


************************ Event tags generated per label ************************
   Label : Number of event tags
--------------------------------------------------------------------------------
   exit1 : 0 (2)
   exit2 : 0 (2)
repeated : 0 (4)
   total : 0 (8)
--------------------------------------------------------------------------------

Storage files are different.
"""

    _EXPECTED_OUTPUT_COMPARE_STORES_REVERSED = """\

************************ Events generated per data type ************************
      Data type name : Number of events
--------------------------------------------------------------------------------
             fs:stat : 6 (3)
syslog:cron:task_run : 6 (0)
         syslog:line : 26 (0)
               total : 38 (3)
--------------------------------------------------------------------------------


************************* Events generated per parser **************************
Parser (plugin) name : Number of events
--------------------------------------------------------------------------------
            filestat : 6 (3)
  syslog_traditional : 32 (0)
               total : 38 (3)
--------------------------------------------------------------------------------


******************* Extraction warnings generated per parser *******************
   Parser (plugin) name : Number of warnings
--------------------------------------------------------------------------------
text/syslog_traditional : 2 (0)
--------------------------------------------------------------------------------


******************* Pathspecs with most extraction warnings ********************
Number of warnings : Pathspec
--------------------------------------------------------------------------------
             2 (0) : type: OS, location: /tmp/test/test_data/syslog/syslog
--------------------------------------------------------------------------------


************************ Event tags generated per label ************************
   Label : Number of event tags
--------------------------------------------------------------------------------
   exit1 : 2 (0)
   exit2 : 2 (0)
repeated : 4 (0)
   total : 8 (0)
--------------------------------------------------------------------------------

Storage files are different.
"""

    def testCalculateStorageCounters(self):
        """Tests the _CalculateStorageCounters function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tool = pinfo_tool.PinfoTool()

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            storage_counters = test_tool._CalculateStorageCounters(storage_reader)
        finally:
            storage_reader.Close()

        self.assertEqual(
            sorted(storage_counters.keys()),
            [
                "analysis_reports",
                "data_types",
                "event_labels",
                "extraction_warnings_by_parser_chain",
                "extraction_warnings_by_path_spec",
                "parsers",
                "preprocessing_warnings_by_parser_chain",
                "preprocessing_warnings_by_path_spec",
                "recovery_warnings_by_parser_chain",
                "recovery_warnings_by_path_spec",
                "timelining_warnings_by_parser_chain",
                "timelining_warnings_by_path_spec",
            ],
        )

        parsers_counter = storage_counters["parsers"]
        self.assertEqual(parsers_counter["filestat"].number_of_events, 6)
        self.assertEqual(parsers_counter["total"].number_of_events, 38)

        warnings_counter = storage_counters["extraction_warnings_by_parser_chain"]
        self.assertEqual(
            {key: value.number_of_events for key, value in warnings_counter.items()},
            {"text/syslog_traditional": 2},
        )

        self.assertEqual(storage_counters["recovery_warnings_by_path_spec"], {})

        # Test preprocessing warnings are counted by parser chain and path spec.
        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "preprocessing.plaso")
            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)
            try:
                path_spec = path_spec_factory.Factory.NewPathSpec(
                    dfvfs_definitions.TYPE_INDICATOR_OS, location="/Windows/System32"
                )
                storage_writer.AddAttributeContainer(
                    warnings.PreprocessingWarning(
                        message="Unable to parse value",
                        path_spec=path_spec,
                        plugin_name="windows_timezone",
                    )
                )
            finally:
                storage_writer.Close()

            storage_reader = test_tool._GetStorageReader(temp_file)
            try:
                storage_counters = test_tool._CalculateStorageCounters(storage_reader)
            finally:
                storage_reader.Close()

        preprocessing_by_plugin = storage_counters[
            "preprocessing_warnings_by_parser_chain"
        ]
        self.assertEqual(
            {
                key: value.number_of_events
                for key, value in preprocessing_by_plugin.items()
            },
            {"windows_timezone": 1},
        )
        preprocessing_by_path_spec = storage_counters[
            "preprocessing_warnings_by_path_spec"
        ]
        self.assertEqual(len(preprocessing_by_path_spec), 1)

    def testCompareStoresWithStorageReaders(self):
        """Tests the _CompareStores function."""
        test_file_path1 = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path1)

        test_file_path2 = self._GetTestFilePath(["pinfo_test.plaso"])
        self._SkipIfPathNotExists(test_file_path2)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        storage_reader = test_tool._GetStorageReader(test_file_path1)
        compare_storage_reader = test_tool._GetStorageReader(test_file_path2)
        try:
            result = test_tool._CompareStores(storage_reader, storage_reader)
            self.assertTrue(result)

            output = output_writer.ReadOutput()
            self.assertEqual(output, "")

            result = test_tool._CompareStores(storage_reader, compare_storage_reader)
            self.assertFalse(result)

        finally:
            compare_storage_reader.Close()
            storage_reader.Close()

        output = output_writer.ReadOutput()
        self.assertIn("Events generated per data type", output)
        self.assertIn("syslog:line : 26 (0)", output)

    def testGenerateAnalysisResultsReportAsJSON(self):
        """Tests the _GenerateAnalysisResultsReport function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            column_titles = ["Search engine", "Search term", "Number of queries"]
            attribute_names = ["search_engine", "search_term", "number_of_queries"]
            attribute_mappings = {}
            test_tool._GenerateAnalysisResultsReport(
                storage_reader,
                "browser_searches",
                column_titles,
                "browser_search_analysis_result",
                attribute_names,
                attribute_mappings,
            )

        finally:
            storage_reader.Close()

        expected_output = ['{"browser_searches": [', "", "]}", ""]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateAnalysisResultsReportAsJSONWithQuotedValue(self):
        """Tests the _GenerateAnalysisResultsReport function with a quoted value."""
        image_path = '"C:\\Program Files\\Foo\\svc.exe" -k netsvcs'

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)
            try:
                service_configuration = artifacts.WindowsServiceConfigurationArtifact(
                    name="Foo", service_type=0x10, start_type=2
                )
                service_configuration.image_path = image_path
                storage_writer.AddAttributeContainer(service_configuration)

            finally:
                storage_writer.Close()

            storage_reader = test_tool._GetStorageReader(temp_file)
            try:
                column_titles = ["Name", "Service type", "Start type", "Image path"]
                attribute_names = ["name", "service_type", "start_type", "image_path"]
                attribute_mappings = {}
                test_tool._GenerateAnalysisResultsReport(
                    storage_reader,
                    "windows_services",
                    column_titles,
                    "windows_service_configuration",
                    attribute_names,
                    attribute_mappings,
                )

            finally:
                storage_reader.Close()

        output = output_writer.ReadOutput()

        json_dict = json.loads(output)
        self.assertEqual(json_dict["windows_services"][0]["image_path"], image_path)

    def testGenerateAnalysisResultsReportAsMarkdown(self):
        """Tests the _GenerateAnalysisResultsReport function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "markdown"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            column_titles = ["Search engine", "Search term", "Number of queries"]
            attribute_names = ["search_engine", "search_term", "number_of_queries"]
            attribute_mappings = {}
            test_tool._GenerateAnalysisResultsReport(
                storage_reader,
                "browser_searches",
                column_titles,
                "browser_search_analysis_result",
                attribute_names,
                attribute_mappings,
            )

        finally:
            storage_reader.Close()

        expected_output = [
            "Search engine | Search term | Number of queries",
            "--- | --- | ---",
            "",
        ]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateAnalysisResultsReportAsText(self):
        """Tests the _GenerateAnalysisResultsReport function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            column_titles = ["Search engine", "Search term", "Number of queries"]
            attribute_names = ["search_engine", "search_term", "number_of_queries"]
            attribute_mappings = {}
            test_tool._GenerateAnalysisResultsReport(
                storage_reader,
                "browser_searches",
                column_titles,
                "browser_search_analysis_result",
                attribute_names,
                attribute_mappings,
            )

        finally:
            storage_reader.Close()

        expected_output = ["Search engine\tSearch term\tNumber of queries", ""]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateFileHashesReportAsJSON(self):
        """Tests the _GenerateFileHashesReport function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            test_tool._GenerateFileHashesReport(storage_reader)

        finally:
            storage_reader.Close()

        test_file_path = self._GetTestFilePath(["psort_test.plaso.file_hashes.json"])
        with open(test_file_path, encoding="utf-8") as file_object:
            expected_output = file_object.read()

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output.split("\n"))

    def testGenerateFileHashesReportAsJSONWithQuotedDisplayName(self):
        """Tests the _GenerateFileHashesReport function with a quoted name."""
        location = '/tmp/a"b\\c'
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=location
        )
        # The OS display name is platform dependent, for example it gains
        # a drive letter on Windows.
        expected_display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(
            path_spec
        )

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)
            try:
                event_data_stream = events.EventDataStream()
                event_data_stream.path_spec = path_spec
                event_data_stream.sha256_hash = "0" * 64
                storage_writer.AddAttributeContainer(event_data_stream)

            finally:
                storage_writer.Close()

            storage_reader = test_tool._GetStorageReader(temp_file)
            try:
                test_tool._GenerateFileHashesReport(storage_reader)

            finally:
                storage_reader.Close()

        output = output_writer.ReadOutput()

        json_dict = json.loads(output)
        self.assertIn('a"b', expected_display_name)
        self.assertEqual(
            json_dict["file_hashes"][0]["display_name"], expected_display_name
        )

    def testGenerateFileHashesReportAsMarkdown(self):
        """Tests the _GenerateFileHashesReport function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "markdown"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            test_tool._GenerateFileHashesReport(storage_reader)

        finally:
            storage_reader.Close()

        test_file_path = self._GetTestFilePath(["psort_test.plaso.file_hashes.md"])
        with open(test_file_path, encoding="utf-8") as file_object:
            expected_output = file_object.read()

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output.split("\n"))

    def testGenerateFileHashesReportAsText(self):
        """Tests the _GenerateFileHashesReport function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            test_tool._GenerateFileHashesReport(storage_reader)

        finally:
            storage_reader.Close()

        test_file_path = self._GetTestFilePath(["psort_test.plaso.file_hashes.txt"])
        with open(test_file_path, encoding="utf-8") as file_object:
            expected_output = file_object.read()

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output.split("\n"))

    def testGenerateReportEntryFormatStringAsJSON(self):
        """Tests the _GenerateReportEntryFormatString function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        attribute_names = ["search_engine", "search_term", "number_of_queries"]

        expected_entry_format_string = (
            '    {{"search_engine": "{search_engine!s}", "search_term": '
            '"{search_term!s}", "number_of_queries": "{number_of_queries!s}"}}'
        )

        entry_format_string = test_tool._GenerateReportEntryFormatString(
            attribute_names
        )
        self.assertEqual(entry_format_string, expected_entry_format_string)

    def testGenerateReportEntryFormatStringAsMarkdown(self):
        """Tests the _GenerateReportEntryFormatString function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "markdown"

        attribute_names = ["search_engine", "search_term", "number_of_queries"]

        expected_entry_format_string = (
            "{search_engine!s} | {search_term!s} | {number_of_queries!s}\n"
        )

        entry_format_string = test_tool._GenerateReportEntryFormatString(
            attribute_names
        )
        self.assertEqual(entry_format_string, expected_entry_format_string)

    def testGenerateReportEntryFormatStringAsText(self):
        """Tests the _GenerateReportEntryFormatString function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        attribute_names = ["search_engine", "search_term", "number_of_queries"]

        expected_entry_format_string = (
            "{search_engine!s}	{search_term!s}	{number_of_queries!s}\n"
        )

        entry_format_string = test_tool._GenerateReportEntryFormatString(
            attribute_names
        )
        self.assertEqual(entry_format_string, expected_entry_format_string)

    def testGenerateReportFooterAsJSON(self):
        """Tests the _GenerateReportFooter function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        test_tool._GenerateReportFooter()

        expected_output = ["", "]}", ""]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateReportFooterAsMarkdown(self):
        """Tests the _GenerateReportFooter function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "markdown"

        test_tool._GenerateReportFooter()

        expected_output = [""]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateReportFooterAsText(self):
        """Tests the _GenerateReportFooter function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        test_tool._GenerateReportFooter()

        expected_output = [""]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateReportHeaderAsJSON(self):
        """Tests the _GenerateReportHeader function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        column_titles = ["Search engine", "Search term", "Number of queries"]
        test_tool._GenerateReportHeader("browser_searches", column_titles)

        expected_output = ['{"browser_searches": [', ""]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateReportHeaderAsMarkdown(self):
        """Tests the _GenerateReportHeader function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "markdown"

        column_titles = ["Search engine", "Search term", "Number of queries"]
        test_tool._GenerateReportHeader("browser_searches", column_titles)

        expected_output = [
            "Search engine | Search term | Number of queries",
            "--- | --- | ---",
            "",
        ]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateReportHeaderAsText(self):
        """Tests the _GenerateReportHeader function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        column_titles = ["Search engine", "Search term", "Number of queries"]
        test_tool._GenerateReportHeader("browser_searches", column_titles)

        expected_output = ["Search engine\tSearch term\tNumber of queries", ""]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateWinEvtProvidersReportAsJSON(self):
        """Tests the _GenerateWinEvtProvidersReport function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            test_tool._GenerateWinEvtProvidersReport(storage_reader)

        finally:
            storage_reader.Close()

        expected_output = ['{"winevt_providers": [', "", "]}", ""]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateWinEvtProvidersReportAsMarkdown(self):
        """Tests the _GenerateWinEvtProvidersReport function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "markdown"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            test_tool._GenerateWinEvtProvidersReport(storage_reader)

        finally:
            storage_reader.Close()

        expected_output = [
            (
                "Identifier | Log source(s) | Log type(s) | Event message file(s) | "
                "Parameter message file(s)"
            ),
            "--- | --- | --- | --- | ---",
            "",
        ]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGenerateWinEvtProvidersReportAsText(self):
        """Tests the _GenerateWinEvtProvidersReport function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            test_tool._GenerateWinEvtProvidersReport(storage_reader)

        finally:
            storage_reader.Close()

        expected_output = [
            (
                "Identifier\tLog source(s)\tLog type(s)\tEvent message file(s)\t"
                "Parameter message file(s)"
            ),
            "",
        ]

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output)

    def testGetStorageReader(self):
        """Tests the _GetStorageReader function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            self.assertIsNotNone(storage_reader)
        finally:
            storage_reader.Close()

        with self.assertRaises(errors.BadConfigOption):
            test_tool._GetStorageReader("bogus.plaso")

    def _CreateCounter(self, container_class, number_of_events_per_key):
        """Creates a counter for testing.

        Args:
          container_class (type): count attribute container class.
          number_of_events_per_key (dict[str, int]): number of events per key.

        Returns:
          collections.Counter: counter with a count container per key.
        """
        counter = collections.Counter()
        for key, number_of_events in number_of_events_per_key.items():
            counter[key] = container_class(number_of_events=number_of_events)

        return counter

    def testPrintAnalysisReportCounter(self):
        """Tests the _PrintAnalysisReportCounter function."""
        analysis_reports_counter = self._CreateCounter(
            counts.WarningCount, {"tagging": 2, "total": 2}
        )

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        test_tool._output_format = "json"
        test_tool._PrintAnalysisReportCounter(analysis_reports_counter)

        output = output_writer.ReadOutput()
        json_dict = json.loads(f"{{{output:s}}}")
        self.assertEqual(json_dict, {"analysis_reports": {"tagging": 2, "total": 2}})

        test_tool._output_format = "text"
        test_tool._PrintAnalysisReportCounter(
            analysis_reports_counter, session_identifier="session1"
        )

        output = output_writer.ReadOutput()
        self.assertIn("Reports generated per plugin: session1", output)
        self.assertIn("tagging : 2", output)
        self.assertIn("  Total : 2", output)

        test_tool._PrintAnalysisReportCounter(collections.Counter())

        output = output_writer.ReadOutput()
        self.assertEqual(output, "")

    def testPrintAnalysisReportsDetails(self):
        """Tests the _PrintAnalysisReportsDetails function."""
        test_file_path1 = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path1)

        test_file_path2 = self._GetTestFilePath(["pinfo_test.plaso"])
        self._SkipIfPathNotExists(test_file_path2)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        storage_reader = test_tool._GetStorageReader(test_file_path1)
        try:
            test_tool._PrintAnalysisReportsDetails(storage_reader)
        finally:
            storage_reader.Close()

        output = output_writer.ReadOutput()
        self.assertIn("Analysis report: 0", output)
        self.assertIn("Analysis report: 1", output)
        self.assertIn("  Name plugin : tagging", output)
        self.assertIn(" Event filter : N/A", output)
        self.assertIn("     repeated : 2", output)

        storage_reader = test_tool._GetStorageReader(test_file_path2)
        try:
            test_tool._PrintAnalysisReportsDetails(storage_reader)
        finally:
            storage_reader.Close()

        output = output_writer.ReadOutput()
        self.assertEqual(output, "\nNo analysis reports stored.\n")

    def testPrintEventLabelsCounter(self):
        """Tests the _PrintEventLabelsCounter function."""
        event_labels_counter = self._CreateCounter(
            counts.EventLabelCount, {"exit1": 2, "total": 2}
        )

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        test_tool._output_format = "json"
        test_tool._PrintEventLabelsCounter(event_labels_counter)

        output = output_writer.ReadOutput()
        json_dict = json.loads(f"{{{output:s}}}")
        self.assertEqual(json_dict, {"event_labels": {"exit1": 2, "total": 2}})

        test_tool._output_format = "text"
        test_tool._PrintEventLabelsCounter(event_labels_counter)

        output = output_writer.ReadOutput()
        self.assertIn("Event tags generated per label", output)
        self.assertIn("exit1 : 2", output)
        self.assertIn("Total : 2", output)

        test_tool._PrintEventLabelsCounter(collections.Counter())

        output = output_writer.ReadOutput()
        self.assertEqual(output, "\nNo events labels stored.\n")

        test_tool._PrintEventLabelsCounter(
            collections.Counter(), session_identifier="session1"
        )

        output = output_writer.ReadOutput()
        self.assertEqual(output, "")

        test_tool._output_format = "markdown"
        test_tool._PrintEventLabelsCounter(collections.Counter())

        output = output_writer.ReadOutput()
        self.assertEqual(output, "## Event tags generated per label\n\nN/A\n\n")

    def testPrintParsersCounter(self):
        """Tests the _PrintParsersCounter function."""
        parsers_counter = self._CreateCounter(
            counts.ParserCount, {"filestat": 3, "total": 3}
        )

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        test_tool._output_format = "json"
        test_tool._PrintParsersCounter(parsers_counter)

        output = output_writer.ReadOutput()
        json_dict = json.loads(f"{{{output:s}}}")
        self.assertEqual(json_dict, {"parsers": {"filestat": 3, "total": 3}})

        # A session identifier prefixes the JSON output with a separator.
        test_tool._PrintParsersCounter(parsers_counter, session_identifier="session1")

        output = output_writer.ReadOutput()
        self.assertTrue(output.startswith(', "parsers": {'))

        test_tool._output_format = "text"
        test_tool._PrintParsersCounter(parsers_counter, session_identifier="session1")

        output = output_writer.ReadOutput()
        self.assertIn("Events generated per parser: session1", output)
        self.assertIn("filestat : 3", output)

        test_tool._PrintParsersCounter(collections.Counter())

        output = output_writer.ReadOutput()
        self.assertEqual(output, "\nNo events stored.\n")

        test_tool._output_format = "markdown"
        test_tool._PrintParsersCounter(collections.Counter())

        output = output_writer.ReadOutput()
        self.assertEqual(output, "## Events generated per parser\n\nN/A\n\n")

    # TODO: add test for _PrintSessionsDetails.

    def testPrintSessionsOverview(self):
        """Tests the _PrintSessionsOverview function."""
        test_file_path = self._GetTestFilePath(["pinfo_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            test_tool._PrintSessionsOverview(storage_reader)
        finally:
            storage_reader.Close()

        output = output_writer.ReadOutput()
        self.assertIn(
            (
                "bf263ca6-f352-4480-b06b-d5849ba95d17 : "
                "2026-07-02T17:48:14.943433+00:00"
            ),
            output,
        )

    def testPrintCounterDifferences(self):
        """Tests the _PrintCounterDifferences function."""
        path_spec_key = (
            "type: OS, location: /cases/image.raw\ntype: TSK, location: /etc/passwd\n"
        )
        differences = {path_spec_key: (1, 3)}

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        test_tool._PrintCounterDifferences(
            differences,
            column_names=["Number of warnings", "Pathspec"],
            reverse=True,
            title="Pathspecs with most extraction warnings",
        )

        expected_output = "\n".join(
            [
                "",
                (
                    "******************* Pathspecs with most extraction warnings "
                    "********************"
                ),
                "Number of warnings : Pathspec",
                "-" * 80,
                "             1 (3) : type: OS, location: /cases/image.raw",
                "                   : type: TSK, location: /etc/passwd",
                "-" * 80,
                "",
                "",
            ]
        )

        output = output_writer.ReadOutput()
        self.assertEqual(output, expected_output)

    # TODO: add test for _PrintAnalysisReportCounter.
    # TODO: add test for _PrintAnalysisReportsDetails.
    # TODO: add test for _PrintExtractionWarningsDetails.
    # TODO: add test for _PrintEventLabelsCounter.
    # TODO: add test for _PrintParsersCounter.
    # TODO: add test for _PrintPreprocessingInformation.
    # TODO: add test for _PrintRecoveryWarningsDetails.

    def testPrintSessionsDetailsAsJSON(self):
        """Tests the _PrintSessionsDetails function with JSON output."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            test_tool._PrintSessionsDetails(storage_reader)
        finally:
            storage_reader.Close()

        output = output_writer.ReadOutput()

        json_dict = json.loads(f"{{{output:s}}}")
        json_sessions = json_dict["sessions"]
        self.assertEqual(len(json_sessions), 4)

        for session in json_sessions.values():
            self.assertEqual(session["__container_type__"], "session")

    # TODO: add test for _PrintSessionsOverview.

    def testPrintSourcesOverviewAsJSON(self):
        """Tests the _PrintSourcesOverview function with JSON output."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:
            test_tool._PrintSourcesOverview(storage_reader)
        finally:
            storage_reader.Close()

        output = output_writer.ReadOutput()

        json_dict = json.loads(f"{{{output:s}}}")
        json_event_sources = json_dict["event_sources"]
        self.assertEqual(len(json_event_sources), 2)

        for event_source in json_event_sources.values():
            self.assertEqual(event_source["__container_type__"], "event_source")

    def testPrintSourcesOverviewNonVerboseDoesNotIterateContainers(self):
        """Tests non-verbose _PrintSourcesOverview uses O(1) container count."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"
        test_tool._verbose = False

        storage_reader = test_tool._GetStorageReader(test_file_path)
        try:

            def _FailGetAttributeContainers(unused_container_type):
                raise AssertionError("Should not iterate event_source containers")

            setattr(
                storage_reader, "GetAttributeContainers", _FailGetAttributeContainers
            )
            test_tool._PrintSourcesOverview(storage_reader)
        finally:
            storage_reader.Close()

        output = output_writer.ReadOutput()
        self.assertIn("Total : 2", output)

    # TODO: add test for _PrintTasksInformation.

    def testPrintSessionsDetailsAsJSONWithSystemConfiguration(self):
        """Tests the _PrintSessionsDetails function with a system configuration."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"
        test_tool._verbose = True

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)
            try:
                session = sessions.Session()
                storage_writer.AddAttributeContainer(session)

                system_configuration = artifacts.SystemConfigurationArtifact(
                    code_page="cp1252"
                )
                system_configuration.hostname = artifacts.HostnameArtifact(
                    name="WKS-TEST"
                )
                storage_writer.AddAttributeContainer(system_configuration)

            finally:
                storage_writer.Close()

            storage_reader = test_tool._GetStorageReader(temp_file)
            try:
                test_tool._PrintSessionsDetails(storage_reader)

            finally:
                storage_reader.Close()

        output = output_writer.ReadOutput()

        json_dict = json.loads(f"{{{output:s}}}")
        session_identifier = str(uuid.UUID(hex=session.identifier))
        self.assertEqual(
            json_dict["sessions"][session_identifier]["identifier"], session.identifier
        )

        system_configuration_dict = json_dict["sessions"]["system_configurations"][
            "system_configuration"
        ]
        self.assertEqual(system_configuration_dict["code_page"], "cp1252")
        self.assertEqual(system_configuration_dict["hostname"]["name"], "WKS-TEST")

    def testPrintStorageInformationWithAnalysisWarnings(self):
        """Tests the PrintStorageInformation function with analysis warnings."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options = test_lib.TestOptions()
            options.output_format = "text"
            options.sections = "warnings"
            options.storage_file = os.path.join(temp_directory, "storage.plaso")

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=options.storage_file)
            try:
                storage_writer.AddAttributeContainer(sessions.Session())
                storage_writer.AddAttributeContainer(
                    warnings.AnalysisWarning(
                        message="Unable to examine event", plugin_name="tagging"
                    )
                )
            finally:
                storage_writer.Close()

            test_tool.ParseOptions(options)
            test_tool.PrintStorageInformation()

        output = output_writer.ReadOutput()
        self.assertNotIn("No warnings stored.", output)
        self.assertIn("Analysis warnings generated per plugin", output)
        self.assertIn("tagging : 1", output)
        self.assertIn("Message : Unable to examine event", output)

    def testPrintWarningCountersJSON(self):
        """Tests the _PrintWarningCountersJSON function."""
        path_spec_key = (
            'type: OS, location: C:\\image"1.raw\ntype: NTFS, '
            "location: \\Windows\\System32\n"
        )
        warnings_by_path_spec = {path_spec_key: counts.WarningCount(number_of_events=2)}
        warnings_by_parser_chain = {"winreg": counts.WarningCount(number_of_events=2)}

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool._output_format = "json"

        test_tool._PrintWarningCountersJSON(
            warnings_by_path_spec, warnings_by_parser_chain
        )

        output = output_writer.ReadOutput()

        json_dict = json.loads(f"{{{output:s}}}")
        self.assertEqual(json_dict["warnings_by_parser"], {"winreg": 2})
        self.assertEqual(json_dict["warnings_by_path_spec"], {path_spec_key: 2})

    def testCompareStores(self):
        """Tests the CompareStores function."""
        test_file_path1 = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path1)

        test_file_path2 = self._GetTestFilePath(["pinfo_test.plaso"])
        self._SkipIfPathNotExists(test_file_path2)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.compare_storage_file = test_file_path1
        options.storage_file = test_file_path1

        test_tool.ParseOptions(options)

        self.assertTrue(test_tool.CompareStores())

        output = output_writer.ReadOutput()
        self.assertEqual(output, "Storage files are identical.\n")

        options = test_lib.TestOptions()
        options.compare_storage_file = test_file_path1
        options.storage_file = test_file_path2

        test_tool.ParseOptions(options)

        self.assertFalse(test_tool.CompareStores())

        output = output_writer.ReadOutput()
        self.assertEqual(output, self._EXPECTED_OUTPUT_COMPARE_STORES)

        options = test_lib.TestOptions()
        options.compare_storage_file = test_file_path2
        options.storage_file = test_file_path1

        test_tool.ParseOptions(options)

        self.assertFalse(test_tool.CompareStores())

        output = output_writer.ReadOutput()
        self.assertEqual(output, self._EXPECTED_OUTPUT_COMPARE_STORES_REVERSED)

    def testParseArguments(self):
        """Tests the ParseArguments function."""
        # Disable terminal colors otherwise the test fails due argparse using colors.
        os.environ["NO_COLOR"] = "1"

        output_writer = test_lib.TestBinaryOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        result = test_tool.ParseArguments([])
        self.assertFalse(result)

        output = output_writer.ReadOutput()
        self.assertTrue(
            output.startswith(b"ERROR: Missing storage file option.\n\nusage: ")
        )
        test_file_path = self._GetTestFilePath(["bogus.plaso"])
        result = test_tool.ParseArguments([test_file_path])
        self.assertFalse(result)

        output = output_writer.ReadOutput()
        self.assertTrue(output.startswith(b"ERROR: No such storage file: "))

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        test_file_path = self._GetTestFilePath(["pinfo_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.storage_file = test_file_path

        test_tool.ParseOptions(options)

        options = test_lib.TestOptions()

        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

        options = test_lib.TestOptions()
        options.sections = "list"

        test_tool.ParseOptions(options)
        self.assertTrue(test_tool.list_sections)

        # Test that the log file is only checked when it is used.
        with shared_test_lib.TempDirectory() as temp_directory:
            options = test_lib.TestOptions()
            options.log_file = os.path.join(temp_directory, "bogus", "file.log")
            options.storage_file = test_file_path

            with self.assertRaises(errors.BadConfigOption):
                test_tool.ParseOptions(options)

            options.show_troubleshooting = True

            test_tool.ParseOptions(options)
            self.assertTrue(test_tool.show_troubleshooting)

        options = test_lib.TestOptions()
        options.report = "bogus"
        options.storage_file = test_file_path

        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

        options = test_lib.TestOptions()
        options.compare_storage_file = self._GetTestFilePath(["bogus.plaso"])
        options.storage_file = test_file_path

        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

        options = test_lib.TestOptions()
        options.storage_file = test_file_path
        options.write = test_file_path

        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

    def testParseOptionsWithUnsupportedStorageFile(self):
        """Tests the ParseOptions function with an unsupported storage file."""
        test_file_path = self._GetTestFilePath(["pinfo_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        with shared_test_lib.TempDirectory() as temp_directory:
            old_format_path = os.path.join(temp_directory, "old_format.plaso")
            shutil.copyfile(test_file_path, old_format_path)

            connection = sqlite3.connect(old_format_path)
            try:
                connection.execute(
                    "UPDATE metadata SET value = '20200101' "
                    "WHERE key = 'format_version'"
                )
                connection.commit()
            finally:
                connection.close()

            text_file_path = os.path.join(temp_directory, "text.plaso")
            with open(text_file_path, "wb") as file_object:
                file_object.write(b"This is not a storage file.")

            for storage_file, compare_storage_file, expected_error in (
                (old_format_path, None, "Format version: 20200101 is too old"),
                (text_file_path, None, "file is not a database"),
                (test_file_path, text_file_path, "file is not a database"),
            ):
                with self.subTest(
                    storage_file=storage_file, compare_storage_file=compare_storage_file
                ):
                    test_tool = pinfo_tool.PinfoTool()

                    options = test_lib.TestOptions()
                    options.compare_storage_file = compare_storage_file
                    options.storage_file = storage_file
                    options.write = os.path.join(temp_directory, "output.txt")

                    with self.assertRaisesRegex(errors.BadConfigOption, expected_error):
                        test_tool.ParseOptions(options)

                    self.assertFalse(os.path.exists(options.write))

    def testPrintStorageInformation(self):
        """Tests the PrintStorageInformation function."""
        test_file_path = self._GetTestFilePath(["pinfo_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.storage_file = test_file_path
        options.output_format = "text"
        options.sections = "events,reports,sessions,warnings"

        test_tool.ParseOptions(options)

        test_tool.PrintStorageInformation()

        test_file_path = self._GetTestFilePath(["pinfo_test.plaso.output.txt"])
        with open(test_file_path, encoding="utf-8") as file_object:
            expected_output = file_object.read()

        output = output_writer.ReadOutput()

        # Compare the output as list of lines which makes it easier to spot
        # differences.
        self.assertEqual(output.split("\n"), expected_output.split("\n"))

    def _CreateRichStorageFile(self, storage_path, include_none_parser_chain=True):
        """Creates a SQLite storage file populated with diverse containers.

        Args:
          storage_path (str): path to create the storage file at.
          include_none_parser_chain (Optional[bool]): True to include an extraction
              warning with parser_chain set to None.
        """
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/cases/image.dd"
        )
        tsk_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            inode=12,
            location="/etc/passwd",
            parent=os_path_spec,
        )

        storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
            definitions.DEFAULT_STORAGE_FORMAT
        )
        storage_writer.Open(path=storage_path)
        try:
            session1 = sessions.Session()
            session1.artifact_filters = ["FilterA", "FilterB"]
            session1.enabled_parser_names = ["filestat", "syslog"]
            session1.completion_time = session1.start_time + 1000000
            storage_writer.AddAttributeContainer(session1)

            session2 = sessions.Session()
            storage_writer.AddAttributeContainer(session2)

            storage_writer.AddAttributeContainer(
                event_sources.EventSource(path_spec=tsk_path_spec)
            )
            storage_writer.AddAttributeContainer(
                event_sources.EventSource(path_spec=os_path_spec)
            )

            for _ in range(2):
                storage_writer.AddAttributeContainer(
                    warnings.ExtractionWarning(
                        message="ext warn",
                        parser_chain="syslog",
                        path_spec=tsk_path_spec,
                    )
                )
                storage_writer.AddAttributeContainer(
                    warnings.RecoveryWarning(
                        message="rec warn",
                        parser_chain="winreg",
                        path_spec=tsk_path_spec,
                    )
                )
                storage_writer.AddAttributeContainer(
                    warnings.TimeliningWarning(
                        message="tl warn",
                        parser_chain="filestat",
                        path_spec=tsk_path_spec,
                    )
                )

            if include_none_parser_chain:
                storage_writer.AddAttributeContainer(
                    warnings.ExtractionWarning(
                        message="no parser warn",
                        parser_chain=None,
                        path_spec=os_path_spec,
                    )
                )
            storage_writer.AddAttributeContainer(
                warnings.PreprocessingWarning(
                    message="prep warn 1",
                    path_spec=tsk_path_spec,
                    plugin_name="hostname",
                )
            )
            storage_writer.AddAttributeContainer(
                warnings.PreprocessingWarning(
                    message="prep warn 2", path_spec=None, plugin_name="timezone"
                )
            )

            text_report = reports.AnalysisReport(
                plugin_name="text_plugin", text="Plain report text"
            )
            storage_writer.AddAttributeContainer(text_report)

            sys_config = artifacts.SystemConfigurationArtifact(
                code_page="cp1252", language="en-US", time_zone="UTC"
            )
            sys_config.hostname = artifacts.HostnameArtifact(name="testhost")
            sys_config.operating_system = "Windows"
            sys_config.operating_system_product = "Windows 10"
            sys_config.operating_system_version = "10.0"
            storage_writer.AddAttributeContainer(sys_config)

            storage_writer.AddAttributeContainer(
                artifacts.TimeZoneArtifact(name="UTC+2", offset=-120)
            )
            storage_writer.AddAttributeContainer(
                artifacts.TimeZoneArtifact(name="UTC-5", offset=300)
            )
            storage_writer.AddAttributeContainer(
                artifacts.UserAccountArtifact(
                    username="alice", user_directory="/home/alice"
                )
            )

            storage_writer.AddAttributeContainer(
                analysis_results.BrowserSearchAnalysisResult(
                    number_of_queries=3, search_engine="Google", search_term="plaso"
                )
            )
            storage_writer.AddAttributeContainer(
                analysis_results.BrowserSearchAnalysisResult(
                    number_of_queries=1, search_engine="Bing", search_term=None
                )
            )
            storage_writer.AddAttributeContainer(
                analysis_results.ChromeExtensionAnalysisResult(
                    extension="uBlock",
                    extension_identifier="cjpalhdlnbpafiamejdnhcphjbkeiagm",
                    username="alice",
                )
            )
            storage_writer.AddAttributeContainer(
                artifacts.EnvironmentVariableArtifact(name="PATH", value="/usr/bin")
            )
            service = artifacts.WindowsServiceConfigurationArtifact(
                name="WinDefend", service_type=0x10, start_type=2
            )
            service.image_path = "C:\\Program Files\\Windows Defender\\MsMpEng.exe"
            storage_writer.AddAttributeContainer(service)

            storage_writer.AddAttributeContainer(
                artifacts.WindowsEventLogProviderArtifact(
                    event_message_files=["%SystemRoot%\\evt.dll"],
                    identifier="{11111111-1111-1111-1111-111111111111}",
                    log_source="System",
                    log_type="Application",
                    parameter_message_files=["%SystemRoot%\\param.dll"],
                )
            )
            storage_writer.AddAttributeContainer(
                artifacts.WindowsEventLogProviderArtifact(
                    identifier="{22222222-2222-2222-2222-222222222222}",
                    log_source="Security",
                )
            )

            stream1 = events.EventDataStream()
            stream1.path_spec = os_path_spec
            stream1.sha256_hash = "a" * 64
            storage_writer.AddAttributeContainer(stream1)
        finally:
            storage_writer.Close()

    def testCompareStoresWarningsAndReports(self):
        """Tests _CompareStores with recovery, timelining, and report differences."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = TestPinfoTool(output_writer=output_writer)
        test_tool._output_format = "text"

        with shared_test_lib.TempDirectory() as temp_directory:
            rich_path = os.path.join(temp_directory, "rich.plaso")
            empty_path = os.path.join(temp_directory, "empty.plaso")
            self._CreateRichStorageFile(rich_path, include_none_parser_chain=False)

            empty_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            empty_writer.Open(path=empty_path)
            empty_writer.Close()

            reader1 = test_tool._GetStorageReader(rich_path)
            reader2 = test_tool._GetStorageReader(empty_path)
            try:
                test_tool.analysis_reports_reader = reader1
                test_tool.analysis_reports_counter = self._CreateCounter(
                    counts.WarningCount, {"tagging": 1}
                )
                identical = test_tool._CompareStores(reader1, reader2)
            finally:
                reader2.Close()
                reader1.Close()

        self.assertFalse(identical)
        output = output_writer.ReadOutput()
        self.assertIn("Recovery warnings generated per parser", output)
        self.assertIn("Pathspecs with most recovery warnings", output)
        self.assertIn("Timelining warnings generated per parser", output)
        self.assertIn("Pathspecs with most timelining warnings", output)
        self.assertIn("Reports generated per plugin", output)

    def testCountersAndFormatEdgeCases(self):
        """Tests counter printing edge cases and unknown format strings."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)

        # Unknown format returns empty string.
        test_tool._output_format = "unknown"
        self.assertEqual(test_tool._GenerateReportEntryFormatString(["a"]), "")

        # _PrintAnalysisReportCounter without "total" key.
        test_tool._output_format = "text"
        no_total_counter = {"tagging": counts.WarningCount(number_of_events=1)}
        test_tool._PrintAnalysisReportCounter(no_total_counter)
        self.assertIn("Total : N/A", output_writer.ReadOutput())

        # _PrintDataTypesCounter across JSON, text, markdown, and missing total.
        dt_counter = {
            "fs:stat": counts.DataTypeCount(number_of_events=2),
            "syslog:line": counts.DataTypeCount(number_of_events=5),
        }
        test_tool._output_format = "json"
        test_tool._PrintDataTypesCounter(dt_counter, session_identifier="s1")
        output = output_writer.ReadOutput()
        self.assertTrue(output.startswith(', "data_types": {'))
        self.assertIn('"fs:stat": 2, "syslog:line": 5', output)

        test_tool._output_format = "text"
        test_tool._PrintDataTypesCounter(collections.Counter())
        self.assertEqual(output_writer.ReadOutput(), "\nNo events stored.\n")

        test_tool._PrintDataTypesCounter(collections.Counter(), session_identifier="s1")
        self.assertEqual(output_writer.ReadOutput(), "")

        test_tool._PrintDataTypesCounter(dt_counter, session_identifier="s1")
        output = output_writer.ReadOutput()
        self.assertIn("Events generated per data type: s1", output)
        self.assertIn("Total : N/A", output)

        test_tool._output_format = "markdown"
        test_tool._PrintDataTypesCounter(collections.Counter())
        self.assertEqual(
            output_writer.ReadOutput(),
            "## Events generated per data type\n\nN/A\n\n",
        )

        # _PrintEventLabelsCounter JSON multiple keys and missing total.
        labels_counter = {
            "a": counts.EventLabelCount(number_of_events=1),
            "b": counts.EventLabelCount(number_of_events=2),
        }
        test_tool._output_format = "json"
        test_tool._PrintEventLabelsCounter(labels_counter)
        self.assertIn('"a": 1, "b": 2', output_writer.ReadOutput())

        test_tool._output_format = "text"
        test_tool._PrintEventLabelsCounter(labels_counter, session_identifier="s1")
        output = output_writer.ReadOutput()
        self.assertIn("Event tags generated per label: s1", output)
        self.assertIn("Total : N/A", output)

        # _PrintParsersCounter missing total.
        parsers_counter = {"filestat": counts.ParserCount(number_of_events=3)}
        test_tool._PrintParsersCounter(parsers_counter)
        self.assertIn("Total : N/A", output_writer.ReadOutput())

        # _PrintWarningCountersJSON with multiple parser chains and path specs.
        test_tool._output_format = "json"
        test_tool._PrintWarningCountersJSON(
            {
                "path1": counts.WarningCount(number_of_events=1),
                "path2": counts.WarningCount(number_of_events=2),
            },
            {
                "parser1": counts.WarningCount(number_of_events=1),
                "parser2": counts.WarningCount(number_of_events=2),
            },
        )
        output = output_writer.ReadOutput()
        json_dict = json.loads(f"{{{output:s}}}")
        self.assertEqual(json_dict["warnings_by_parser"], {"parser1": 1, "parser2": 2})
        self.assertEqual(json_dict["warnings_by_path_spec"], {"path1": 1, "path2": 2})

        # _PrintSystemConfiguration(reader, None) and JSON _PrintSystemConfigurations.
        test_tool._PrintSystemConfiguration(None, None)
        sys_config = artifacts.SystemConfigurationArtifact(
            code_page="utf-8", language="en-US", time_zone="UTC"
        )
        test_tool._output_format = "json"
        test_tool._PrintSystemConfigurations(None, [sys_config, sys_config])
        output = output_writer.ReadOutput()
        self.assertTrue(output.startswith(', "system_configurations": {'))
        parsed_sys_configs = json.loads(f"{{{output[2:]:s}}}")
        self.assertIn(
            "system_configuration", parsed_sys_configs["system_configurations"]
        )
        self.assertIn(
            "system_configuration_1", parsed_sys_configs["system_configurations"]
        )

    def testRichStoragePrintingAndReports(self):
        """Tests PrintStorageInformation, GenerateReport, ListReports, ListSections."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")

        with shared_test_lib.TempDirectory() as temp_directory:
            rich_path = os.path.join(temp_directory, "rich.plaso")
            self._CreateRichStorageFile(rich_path)

            # PrintStorageInformation in JSON, markdown, text verbose, text non-verbose.
            for output_format, verbose, sections_str in (
                ("json", False, "all"),
                ("markdown", True, "all"),
                ("text", True, "all"),
                ("text", False, "sources"),
                ("text", False, "all"),
            ):
                test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
                options = test_lib.TestOptions()
                options.storage_file = rich_path
                options.output_format = output_format
                options.sections = sections_str
                options.verbose = verbose
                test_tool.ParseOptions(options)
                test_tool.PrintStorageInformation()
                output = output_writer.ReadOutput()
                self.assertTrue(len(output) > 0)
                if output_format == "text" and verbose:
                    self.assertIn("FilterA, FilterB", output)
                    self.assertIn("testhost", output)
                    self.assertIn("+02:00", output)
                    self.assertIn("-05:00", output)
                    self.assertIn("alice", output)
                    self.assertIn("Plain report text", output)
                    self.assertIn("<No parser>", output)
                    self.assertIn("Preprocessing warning: 0", output)
                    self.assertIn("Recovery warning: 0", output)
                    self.assertIn("Timelining warning: 0", output)

            # GenerateReport for all 6 report types in JSON and text.
            for report_type in (
                "browser_search",
                "chrome_extension",
                "environment_variables",
                "file_hashes",
                "windows_services",
                "winevt_providers",
            ):
                for output_format in ("json", "text"):
                    test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
                    options = test_lib.TestOptions()
                    options.storage_file = rich_path
                    options.output_format = output_format
                    options.report = report_type
                    test_tool.ParseOptions(options)
                    self.assertTrue(test_tool.generate_report)
                    test_tool.GenerateReport()
                    output = output_writer.ReadOutput()
                    self.assertTrue(len(output) > 0)

            # ParseOptions with -w output file.
            write_path = os.path.join(temp_directory, "pinfo_out.txt")
            test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
            options = test_lib.TestOptions()
            options.storage_file = rich_path
            options.output_format = "text"
            options.sections = "sessions"
            options.write = write_path
            test_tool.ParseOptions(options)
            try:
                test_tool.PrintStorageInformation()
            finally:
                test_tool._output_writer._file_object.close()
            self.assertTrue(os.path.isfile(write_path))

        # ListReports and ListSections.
        test_tool = pinfo_tool.PinfoTool(output_writer=output_writer)
        test_tool.ListReports()
        self.assertIn("file_hashes", output_writer.ReadOutput())

        test_tool.ListSections()
        self.assertIn("warnings", output_writer.ReadOutput())

        # ParseArguments UnicodeEncodeError and success path.
        def _RaiseUnicodeEncodeError(*unused_args, **unused_kwargs):
            raise UnicodeEncodeError("ascii", "", 0, 1, "encoding error")

        original_parse_args = argparse.ArgumentParser.parse_args
        argparse.ArgumentParser.parse_args = _RaiseUnicodeEncodeError
        try:
            self.assertFalse(test_tool.ParseArguments(["--help"]))
        finally:
            argparse.ArgumentParser.parse_args = original_parse_args

        self.assertTrue(test_tool.ParseArguments(["--sections", "list"]))
        self.assertTrue(test_tool.list_sections)

    def testCloseAndCompareStoresAbortCleanup(self):
        """Tests Close and CompareStores cleanup when interrupted."""
        test_tool = pinfo_tool.PinfoTool()
        failing_file = _FailingFile()
        test_tool._output_file_object = failing_file

        with self.assertRaises(OSError):
            test_tool.Close()
        self.assertIsNone(test_tool._output_file_object)
        self.assertEqual(failing_file.close_count, 1)

        reader1 = _FailingReader()
        reader2 = _FailingReader()

        test_tool = _InterruptingPinfoTool([reader1, reader2])
        test_tool._storage_file_path = "a.plaso"
        test_tool._compare_storage_file_path = "b.plaso"

        with self.assertLogs("cli", level="ERROR") as log_context:
            with self.assertRaises(KeyboardInterrupt):
                test_tool.CompareStores()

        self.assertEqual(reader1.close_count, 1)
        self.assertEqual(reader2.close_count, 1)
        self.assertEqual(len(log_context.output), 2)


if __name__ == "__main__":
    unittest.main()
