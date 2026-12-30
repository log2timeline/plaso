#!/usr/bin/env python3
"""Tests for the psteal CLI tool."""

import argparse
import os
import shutil
import sqlite3
import sys
import unittest

from dfvfs.resolver import resolver as dfvfs_resolver

from plaso.cli import psteal_tool
from plaso.cli import views
from plaso.lib import errors
from plaso.output import opensearch
from plaso.output import shared_opensearch

from tests import test_lib as shared_test_lib
from tests.cli import test_lib


class _FailingOutputModule:
    """Output module whose Close method raises OSError."""

    def __init__(self):
        """Initializes a failing output module."""
        super().__init__()
        self.close_count = 0

    def Close(self):
        """Raises OSError on close."""
        self.close_count += 1
        raise OSError("output close failed")


class _FailingReader:
    """Storage reader whose Close method optionally raises OSError."""

    def __init__(self, fail_close=True):
        """Initializes a failing storage reader.

        Args:
          fail_close (Optional[bool]): True if Close should raise OSError.
        """
        super().__init__()
        self._fail_close = fail_close
        self.close_count = 0

    def Close(self):
        """Closes the reader or raises OSError."""
        self.close_count += 1
        if self._fail_close:
            raise OSError("reader close failed")

    def GetNumberOfAttributeContainers(self, unused_container_type):
        """Retrieves the number of a specific type of attribute containers.

        Returns:
          int: number of attribute containers, which is always 0.
        """
        return 0


class _InterruptingOutputEngine:
    """Output engine whose ExportEvents method raises KeyboardInterrupt."""

    def ExportEvents(self, *unused_args, **unused_kwargs):
        """Raises KeyboardInterrupt."""
        raise KeyboardInterrupt()


class TestPstealTool(psteal_tool.PstealTool):
    """PstealTool for testing."""

    def __init__(self, output_writer=None):
        """Initializes a CLI tool.

        Args:
          output_writer (Optional[CLIOutputWriter]): output writer, where None
              indicates that the stdout output writer should be used.
        """
        super().__init__(output_writer=output_writer)
        self.print_user_warning_calls = []
        self.wait_user_warning_calls = 0

    def _PrintUserWarning(self, warning_text):
        """Records a user warning without writing to stderr.

        Args:
          warning_text (str): text used to warn the user.
        """
        self.print_user_warning_calls.append(warning_text)
        self._has_user_warning = True

    def _WaitUserWarning(self):
        """Records a wait user warning call without sleeping."""
        self.wait_user_warning_calls += 1


class _WithoutAnalysisPstealTool(psteal_tool.PstealTool):
    """Psteal tool that does not analyze events."""

    def _AnalyzeEvents(self, session, configuration, status_update_callback=None):
        """Analyzes events in a Plaso storage.

        Args:
          session (Session): session in which the events are analyzed.
          configuration (ProcessingConfiguration): processing configuration.
          status_update_callback (Optional[function]): callback function for status
              updates.
        """


class PstealToolTest(test_lib.CLIToolTestCase):
    """Tests for the psteal CLI tool."""

    # pylint: disable=protected-access

    _BDE_PASSWORD = "bde-TEST"

    def _CheckOutput(self, output, expected_output):
        """Compares the output against the expected output.

        The actual processing time is ignored, since it can vary.

        Args:
          output (str): tool output.
          expected_output (list[str]): expected tool output.
        """
        output = output.split("\n")

        self.assertEqual(output[:3], expected_output[:3])
        self.assertTrue(output[3].startswith("Processing time\t\t: "))
        self.assertEqual(output[4:], expected_output[4:])

    def _ProcessStorageWithTagging(self, output_format):
        """Processes a storage file with the tagging analysis plugin.

        Args:
          output_format (str): output format.

        Returns:
          tuple[str, list[str]]: tool output and lines of the output file, which
              is empty if no output file was created.
        """
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.analysis_plugins = "tagging"
        options.artifact_definitions_path = test_artifacts_path
        options.output_format = output_format
        options.source = "unused_source"
        options.status_view_interval = 0.5
        options.status_view_mode = "none"

        output_lines = []
        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.tagging_file = os.path.join(temp_directory, "tagging.txt")
            options.write = os.path.join(temp_directory, "output.txt")

            shutil.copyfile(test_file_path, options.storage_file)

            with open(options.tagging_file, "wt", encoding="utf-8") as file_object:
                file_object.write("cron_task\n  data_type is 'syslog:cron:task_run'\n")

            test_tool.ParseOptions(options)
            test_tool.ProcessStorage()

            if os.path.exists(options.write):
                with open(options.write, "rt", encoding="utf-8") as file_object:
                    output_lines = file_object.read().splitlines()

        return output_writer.ReadOutput(), output_lines

    def testFailWhenOutputAlreadyExists(self):
        """Test to make sure the tool raises when the output file already exists."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.source = "unused_source"
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.storage_file = test_file_path

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.write = os.path.join(temp_directory, "output.txt")

            with open(options.write, "w", encoding="utf-8") as file_object:
                file_object.write("bogus")

            with self.assertRaises(errors.BadConfigOption):
                test_tool.ParseOptions(options)

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        # Test when the output file is missing.
        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.source = "source"
        options.status_view_interval = 0.5
        options.status_view_mode = "none"

        expected_error = "Output format: dynamic requires an output file"
        with self.assertRaisesRegex(errors.BadConfigOption, expected_error):
            test_tool.ParseOptions(options)

        # Test when the source is missing.
        options = test_lib.TestOptions()
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.write = "output.csv"

        expected_error = "Missing source path."
        with self.assertRaisesRegex(errors.BadConfigOption, expected_error):
            test_tool.ParseOptions(options)

        # Test when both source and output are specified.
        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.source = test_file_path
            options.write = os.path.join(temp_directory, "dynamic.out")

            test_tool.ParseOptions(options)

            with open(options.write, "w", encoding="utf-8") as file_object:
                file_object.write("bogus")

            with self.assertRaises(errors.BadConfigOption):
                test_tool.ParseOptions(options)

        # Test when the analysis plugins should be listed.
        options = test_lib.TestOptions()
        options.analysis_plugins = "list"

        test_tool = psteal_tool.PstealTool(output_writer=output_writer)
        test_tool.ParseOptions(options)
        self.assertTrue(test_tool.list_analysis_plugins)

        # Test when a non-existent analysis plugin is specified.
        options = test_lib.TestOptions()
        options.analysis_plugins = "bogus"
        options.source = test_file_path

        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        expected_error = "Non-existent analysis plugins specified: bogus"
        with self.assertRaisesRegex(errors.BadConfigOption, expected_error):
            test_tool.ParseOptions(options)

        # Test when the analysis plugin options are invalid.
        options = test_lib.TestOptions()
        options.analysis_plugins = "tagging"
        options.artifact_definitions_path = test_artifacts_path
        options.source = test_file_path
        options.status_view_interval = 0.5
        options.status_view_mode = "none"

        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.write = os.path.join(temp_directory, "dynamic.out")

            with self.assertRaises(errors.BadConfigOption):
                test_tool.ParseOptions(options)

            self.assertFalse(os.path.exists(options.write))

    def testParseOptionsWithOpenSearchOutput(self):
        """Tests the ParseOptions function with the OpenSearch output format.

        Raises:
          SkipTest: if opensearch-py is missing.
        """
        if shared_opensearch.opensearchpy is None:
            raise unittest.SkipTest("missing opensearch-py")

        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.output_format = "opensearch"
        options.source = test_file_path
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.unattended = True

        # Run outside of the source tree, so that the mappings file can only be found
        # with the data location that was determined by the tool.
        current_directory = os.getcwd()
        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")

            os.chdir(temp_directory)
            try:
                test_tool.ParseOptions(options)
            finally:
                os.chdir(current_directory)

        self.assertIsNotNone(test_tool.data_location)
        self.assertEqual(options.data_location, test_tool.data_location)
        self.assertIsInstance(
            test_tool._output_module, opensearch.OpenSearchOutputModule
        )

    def testParseArguments(self):
        """Tests the ParseArguments function."""
        # Disable terminal colors otherwise the test fails due argparse using colors.
        os.environ["NO_COLOR"] = "1"

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        # Test ParseArguments with no output file and no source.
        result = test_tool.ParseArguments([])
        self.assertFalse(result)

        output = output_writer.ReadOutput()
        self.assertIn("ERROR: Missing source path.", output)

        # Test ParseArguments with multiple output formats. The output modules
        # arguments helper reads the output format from sys.argv.
        test_file_path = self._GetTestFilePath(["syslog"])
        self._SkipIfPathNotExists(test_file_path)

        with shared_test_lib.TempDirectory() as temp_directory:
            arguments = [
                "--source",
                test_file_path,
                "-o",
                "dynamic,xlsx",
                "-w",
                os.path.join(temp_directory, "output.txt"),
            ]

            original_argv = sys.argv
            sys.argv = ["psteal.py"] + arguments
            try:
                result = test_tool.ParseArguments(arguments)
            finally:
                sys.argv = original_argv

        self.assertFalse(result)
        output = output_writer.ReadOutput()
        expected_error = "ERROR: Unsupported output format: dynamic,xlsx."
        self.assertIn(expected_error, output)

        # Test ParseArguments accepts --logfile.
        with shared_test_lib.TempDirectory() as temp_directory:
            log_file_path = os.path.join(temp_directory, "psteal.log.gz")
            result = test_tool.ParseArguments(["--logfile", log_file_path])

        self.assertFalse(result)
        self.assertEqual(test_tool._log_file, log_file_path)
        output = output_writer.ReadOutput()
        self.assertIn("ERROR: Missing source path.", output)

        # Test UnicodeEncodeError while parsing arguments.
        def _RaiseUnicodeEncodeError(*unused_args, **unused_kwargs):
            raise UnicodeEncodeError("ascii", "", 0, 1, "encoding error")

        original_parse_args = argparse.ArgumentParser.parse_args
        argparse.ArgumentParser.parse_args = _RaiseUnicodeEncodeError
        try:
            result = test_tool.ParseArguments(["--help"])
        finally:
            argparse.ArgumentParser.parse_args = original_parse_args
        self.assertFalse(result)
        output = output_writer.ReadOutput()
        self.assertIn("usage:", output)

        # Test successful ParseArguments with list option, markdown, and ASCII warning.
        test_tool = TestPstealTool(output_writer=output_writer)
        test_tool.preferred_encoding = "ascii"
        result = test_tool.ParseArguments(["--parsers", "list", "--use-markdown"])
        self.assertTrue(result)
        self.assertTrue(test_tool.list_parsers_and_plugins)
        self.assertEqual(
            test_tool._views_format_type, views.ViewsFactory.FORMAT_TYPE_MARKDOWN
        )
        self.assertEqual(len(test_tool.print_user_warning_calls), 1)
        self.assertEqual(test_tool.wait_user_warning_calls, 1)

        # Test ParseArguments with the analysis plugins list option.
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)
        result = test_tool.ParseArguments(["--analysis", "list"])
        self.assertTrue(result)
        self.assertTrue(test_tool.list_analysis_plugins)

        # Test list_output_modules early return.
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)
        options = test_lib.TestOptions()
        options.output_format = "list"
        test_tool.ParseOptions(options)
        self.assertTrue(test_tool.list_output_modules)

    def testExtractEventsFromSourceDirectory(self):
        """Tests the ExtractEventsFromSources function on a directory."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.quiet = True
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.source = test_file_path

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.write = os.path.join(temp_directory, "output.txt")

            test_tool.ParseOptions(options)

            test_tool.ExtractEventsFromSources()

            expected_output = [
                "",
                f"Source path\t\t: {options.source:s}",
                "Source type\t\t: directory",
                "Processing time\t\t: 00:00:00",
                "",
                "Processing started.",
                "Processing completed.",
                "",
                "",
            ]

            output = output_writer.ReadOutput()
            self._CheckOutput(output, expected_output)

    def testExtractEventsFromSourceWithProcessingSettings(self):
        """Tests the ExtractEventsFromSources function shows processing settings."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.single_process = True
        options.status_view_interval = 0.5
        options.status_view_mode = "window"
        options.source = test_file_path

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.write = os.path.join(temp_directory, "output.txt")

            test_tool.ParseOptions(options)

            test_tool.ExtractEventsFromSources()

            output = output_writer.ReadOutput()
            _, _, progress_output = output.partition("Processing started.\n")
            before_settings, _, after_settings = progress_output.partition(
                " Processing settings "
            )
            self.assertNotIn("Source path", before_settings)
            self.assertIn("Processing mode : single process\n", after_settings)
            self.assertIn(f"Source path\t\t: {options.source:s}\n", after_settings)

    def testExtractEventsFromSourceBDEImage(self):
        """Tests the ExtractEventsFromSources function on an image with BDE."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["bdetogo.raw"])
        self._SkipIfPathNotExists(test_file_path)

        dfvfs_resolver.Resolver.key_chain.Empty()

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.credentials = [f"password:{self._BDE_PASSWORD:s}"]
        options.quiet = True
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.source = test_file_path

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.write = os.path.join(temp_directory, "output.txt")

            test_tool.ParseOptions(options)

            test_tool.ExtractEventsFromSources()

            expected_output = [
                "",
                f"Source path\t\t: {options.source:s}",
                "Source type\t\t: storage media image",
                "Processing time\t\t: 00:00:00",
                "",
                "Processing started.",
                "Processing completed.",
                "",
                "Number of warnings generated while extracting events: 1.",
                "",
                "Use pinfo to inspect warnings in more detail.",
                "",
                "",
            ]
            output = output_writer.ReadOutput()
            self._CheckOutput(output, expected_output)

    def testExtractEventsFromSourcesImage(self):
        """Tests the ExtractEventsFromSources function on a single partition."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["ímynd.dd"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.quiet = True
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.source = test_file_path

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.write = os.path.join(temp_directory, "output.txt")

            test_tool.ParseOptions(options)

            test_tool.ExtractEventsFromSources()

            expected_output = [
                "",
                f"Source path\t\t: {options.source:s}",
                "Source type\t\t: storage media image",
                "Processing time\t\t: 00:00:00",
                "",
                "Processing started.",
                "Processing completed.",
                "",
                "",
            ]

            output = output_writer.ReadOutput()
            self._CheckOutput(output, expected_output)

    def testExtractEventsFromSourcePartitionedImage(self):
        """Tests the ExtractEventsFromSources function on a partitioned image."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        # Note that the source file is a RAW (VMDK flat) image.
        test_file_path = self._GetTestFilePath(["multi_partition_image.vmdk"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.partitions = "all"
        options.quiet = True
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.source = test_file_path

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.write = os.path.join(temp_directory, "output.txt")

            test_tool.ParseOptions(options)

            test_tool.ExtractEventsFromSources()

            expected_output = [
                "",
                f"Source path\t\t: {options.source:s}",
                "Source type\t\t: storage media image",
                "Processing time\t\t: 00:00:00",
                "",
                "Processing started.",
                "Processing completed.",
                "",
                "",
            ]
            output = output_writer.ReadOutput()
            self._CheckOutput(output, expected_output)

    def testExtractEventsFromSourceVSSImage(self):
        """Tests the ExtractEventsFromSources function on an image with VSS."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["vsstest.qcow2"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.quiet = True
        options.single_process = True
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.source = test_file_path
        options.unattended = True
        options.vss_stores = "all"

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.write = os.path.join(temp_directory, "output.txt")

            test_tool.ParseOptions(options)

            test_tool.ExtractEventsFromSources()

            expected_output = [
                "",
                f"Source path\t\t: {options.source:s}",
                "Source type\t\t: storage media image",
                "Processing time\t\t: 00:00:00",
                "",
                "Processing started.",
                "Processing completed.",
                "",
                "Number of warnings generated while extracting events: 3.",
                "",
                "Use pinfo to inspect warnings in more detail.",
                "",
                "",
            ]

            output = output_writer.ReadOutput()
            self._CheckOutput(output, expected_output)

    def testExtractEventsFromSourceSingleFile(self):
        """Tests the ExtractEventsFromSources function on a single file."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["evtx", "System.evtx"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.quiet = True
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.source = test_file_path

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.write = os.path.join(temp_directory, "output.txt")

            test_tool.ParseOptions(options)

            test_tool.ExtractEventsFromSources()

            expected_output = [
                "",
                f"Source path\t\t: {options.source:s}",
                "Source type\t\t: single file",
                "Processing time\t\t: 00:00:00",
                "",
                "Processing started.",
                "Processing completed.",
                "",
                "",
            ]

            output = output_writer.ReadOutput()
            self._CheckOutput(output, expected_output)

    def testExtractEventsFromSourcesWithUnsupportedStorageFormatVersion(self):
        """Tests ExtractEventsFromSources with an unsupported storage file."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["syslog"])
        self._SkipIfPathNotExists(test_file_path)

        test_storage_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_storage_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.output_format = "null"
        options.quiet = True
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.source = test_file_path

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.storage_file = os.path.join(temp_directory, "storage.plaso")

            shutil.copyfile(test_storage_file_path, options.storage_file)

            database_connection = sqlite3.connect(options.storage_file)
            try:
                database_connection.execute(
                    "UPDATE metadata SET value = '20200101' "
                    "WHERE key = 'format_version'"
                )
                database_connection.commit()
            finally:
                database_connection.close()

            test_tool.ParseOptions(options)

            with self.assertRaisesRegex(errors.BadConfigOption, "too old"):
                test_tool.ExtractEventsFromSources()

    def testProcessStorage(self):
        """Test the ProcessStorage function."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        expected_output_file_path = self._GetTestFilePath(["end_to_end", "dynamic.log"])
        self._SkipIfPathNotExists(expected_output_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.dynamic_time = True
        options.status_view_interval = 0.5
        options.storage_file = test_file_path
        options.source = "unused_source"

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "output.log")
            options.write = os.path.join(temp_directory, "output.txt")

            test_tool.ParseOptions(options)
            test_tool.ProcessStorage()

            with open(expected_output_file_path, "rt", encoding="utf-8") as file_object:
                expected_output = file_object.read()

            with open(options.write, "rt", encoding="utf-8") as file_object:
                result_output = file_object.read()

            result_output = sorted(result_output.split("\n"))
            expected_output = sorted(expected_output.split("\n"))
            self.assertEqual(result_output, expected_output)

        output = output_writer.ReadOutput()
        self.assertIn("Processing completed.", output)

    def testProcessStorageWithAnalysisPlugins(self):
        """Test the ProcessStorage function with analysis plugins."""
        output, _ = self._ProcessStorageWithTagging("null")
        self.assertIn("Processing completed.", output)
        self.assertIn("Analysis report: tagging", output)

        # Test that the tags are part of the output.
        output, output_lines = self._ProcessStorageWithTagging("dynamic")
        self.assertIn("Processing completed.", output)
        self.assertIn("Analysis report: tagging", output)

        tagged_lines = [line for line in output_lines if line.endswith(",cron_task")]
        self.assertEqual(len(tagged_lines), 3)
        for line in tagged_lines:
            self.assertIn("Cron ran: ", line)

    def testProcessStorageWithMissingStorageFileAfterAnalysis(self):
        """Tests ProcessStorage if the storage file cannot be read after analysis."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = _WithoutAnalysisPstealTool(output_writer=output_writer)
        test_tool._analysis_plugins = {"tagging": None}
        test_tool._output_format = "null"
        test_tool._status_view_mode = "none"
        test_tool._storage_file_path = "storage.plaso"

        readers = iter([_FailingReader(fail_close=False), None])

        original_factory = (
            psteal_tool.storage_factory.StorageFactory.CreateStorageReaderForFile
        )
        psteal_tool.storage_factory.StorageFactory.CreateStorageReaderForFile = (
            staticmethod(lambda unused_path: next(readers))
        )
        try:
            with self.assertRaises(errors.BadConfigOption):
                test_tool.ProcessStorage()
        finally:
            psteal_tool.storage_factory.StorageFactory.CreateStorageReaderForFile = (
                original_factory
            )

    def testProcessStorageUnsupportedAndQuiet(self):
        """Tests ProcessStorage with unsupported format and quiet mode."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psteal_tool.PstealTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            unsupported_path = os.path.join(temp_directory, "unsupported.plaso")
            with open(unsupported_path, "wb") as file_object:
                file_object.write(b"not a plaso storage file")

            test_tool._storage_file_path = unsupported_path
            with self.assertRaises(errors.BadConfigOption):
                test_tool.ProcessStorage()

        test_tool._storage_file_path = test_file_path
        test_tool._output_format = "null"
        test_tool._quiet_mode = True
        test_tool.ProcessStorage()
        self.assertEqual(output_writer.ReadOutput(), "")

    def testCloseAndProcessStorageAbortCleanup(self):
        """Tests Close and ProcessStorage cleanup when interrupted."""
        test_tool = psteal_tool.PstealTool()
        output_module = _FailingOutputModule()
        test_tool._output_module = output_module

        with self.assertRaises(OSError):
            test_tool.Close()
        self.assertIsNone(test_tool._output_module)
        self.assertEqual(output_module.close_count, 1)

        test_tool = psteal_tool.PstealTool()
        test_tool._storage_file_path = "storage.plaso"
        test_tool._output_format = "dynamic"
        test_tool._status_view_mode = "none"
        output_module = _FailingOutputModule()
        test_tool._output_module = output_module
        failing_reader = _FailingReader(fail_close=True)
        readers = iter([_FailingReader(fail_close=False), failing_reader])

        original_factory = (
            psteal_tool.storage_factory.StorageFactory.CreateStorageReaderForFile
        )
        original_engine = (
            psteal_tool.multi_output_engine.OutputAndFormattingMultiProcessEngine
        )
        psteal_tool.storage_factory.StorageFactory.CreateStorageReaderForFile = (
            staticmethod(lambda unused_path: next(readers))
        )
        psteal_tool.multi_output_engine.OutputAndFormattingMultiProcessEngine = (
            _InterruptingOutputEngine
        )
        try:
            with self.assertLogs("cli", level="ERROR") as log_context:
                with self.assertRaises(KeyboardInterrupt):
                    test_tool.ProcessStorage()
        finally:
            psteal_tool.storage_factory.StorageFactory.CreateStorageReaderForFile = (
                original_factory
            )
            psteal_tool.multi_output_engine.OutputAndFormattingMultiProcessEngine = (
                original_engine
            )

        self.assertEqual(failing_reader.close_count, 1)
        self.assertEqual(output_module.close_count, 1)
        self.assertIsNone(test_tool._output_module)
        self.assertTrue(
            any("Unable to close storage reader" in msg for msg in log_context.output)
        )
        self.assertTrue(
            any("Unable to close output module" in msg for msg in log_context.output)
        )


if __name__ == "__main__":
    unittest.main()
