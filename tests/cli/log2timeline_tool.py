#!/usr/bin/env python3
"""Tests for the log2timeline CLI tool."""

import argparse
import collections
import contextlib
import io
import os
import platform
import sys
import unittest

from dfvfs.resolver import resolver as dfvfs_resolver

try:
    import yara
except ModuleNotFoundError:
    yara = None

from plaso.cli import log2timeline_tool
from plaso.cli import views
from plaso.containers import events
from plaso.lib import definitions
from plaso.lib import errors
from plaso.lib import loggers
from plaso.storage.sqlite import sqlite_file

from tests import test_lib as shared_test_lib
from tests.cli import test_lib


class TestLog2TimelineTool(log2timeline_tool.Log2TimelineTool):
    """Log2TimelineTool for testing."""

    def __init__(self, output_writer=None):
        """Initializes a CLI tool.

        Args:
          output_writer (Optional[CLIOutputWriter]): output writer, where None
              indicates that the stdout output writer should be used.
        """
        super().__init__(output_writer=output_writer)
        self.generate_storage_file_name_override = None
        self.print_user_warning_calls = []
        self.wait_user_warning_calls = 0

    def _GenerateStorageFileName(self):
        """Generates a name for the storage file.

        Returns:
          str: path of the storage file.
        """
        if self.generate_storage_file_name_override is not None:
            return self.generate_storage_file_name_override
        return super()._GenerateStorageFileName()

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


class Log2TimelineToolTest(test_lib.CLIToolTestCase):
    """Tests for the log2timeline CLI tool."""

    # pylint: disable=protected-access

    _BDE_PASSWORD = "bde-TEST"
    _OUTPUT_ENCODING = "utf-8"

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

    def _CreateExtractionOptions(self, source_path, password=None):
        """Create options for testing extraction.

        Args:
          source_path (str): path of the source (test) data.
          password (Optional[str]): password to unlock test data.

        Returns:
          TestOptions: options for testing extraction.
        """
        options = test_lib.TestOptions()
        options.artifact_definitions_path = self._GetTestFilePath(["artifacts"])
        options.data_location = shared_test_lib.DATA_PATH
        options.quiet = True
        options.single_process = True
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.source = source_path

        if password:
            options.credentials = [f"password:{password:s}"]

        return options

    def testCheckStorageFile(self):
        """Tests the _CheckStorageFile function."""
        test_tool = log2timeline_tool.Log2TimelineTool()

        with shared_test_lib.TempDirectory() as temp_directory:
            storage_file_path = os.path.join(temp_directory, "storage.plaso")
            test_tool._CheckStorageFile(storage_file_path)

            with open(storage_file_path, "wb") as file_object:
                file_object.write(b"")

            with self.assertLogs("cli", level="WARNING") as log_context:
                test_tool._CheckStorageFile(storage_file_path, warn_about_existing=True)

            self.assertEqual(len(log_context.output), 1)
            self.assertIn("already existing storage file", log_context.output[0])

            with self.assertRaises(errors.BadConfigOption):
                test_tool._CheckStorageFile(temp_directory)

    def testGetPluginData(self):
        """Tests the _GetPluginData function."""
        test_tool = log2timeline_tool.Log2TimelineTool()
        test_tool._data_location = self._GetTestFilePath([])

        plugin_info = test_tool._GetPluginData()

        self.assertIn("Hashers", plugin_info)

        available_hasher_names = [name for name, _ in plugin_info["Hashers"]]
        self.assertIn("sha256", available_hasher_names)
        self.assertIn("sha1", available_hasher_names)

        self.assertIn("Parsers", plugin_info)
        self.assertIsNotNone(plugin_info["Parsers"])

        self.assertIn("Parser Plugins", plugin_info)
        self.assertIsNotNone(plugin_info["Parser Plugins"])

    def CheckEventCounters(self, storage_file, expected_event_counters):
        """Asserts that the number of events per data type matches.

        Args:
          storage_file (StorageFile): storage file.
          expected_event_counters (dict[str, int|list[int]]): expected event
              counters per event data type.
        """
        event_counters = collections.Counter()
        for event in storage_file.GetSortedEvents():
            event_data_identifier = event.GetEventDataIdentifier()
            event_data = storage_file.GetAttributeContainerByIdentifier(
                events.EventData.CONTAINER_TYPE, event_data_identifier
            )

            event_counters[event_data.data_type] += 1

        for data_type, expected_event_count in expected_event_counters.items():
            event_count = event_counters.pop(data_type, 0)
            if isinstance(expected_event_count, list):
                self.assertIn(event_count, expected_event_count)
            else:
                self.assertEqual(event_count, expected_event_count)

        # Ensure there are no events left unaccounted for.
        self.assertEqual(event_counters, collections.Counter())

    def testParseArguments(self):
        """Tests the ParseArguments function."""
        # Disable terminal colors otherwise the test fails due argparse using colors.
        os.environ["NO_COLOR"] = "1"

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        result = test_tool.ParseArguments([])
        self.assertFalse(result)

        output = output_writer.ReadOutput()
        self.assertTrue(output.startswith("ERROR: Missing source path.\n\nusage: "))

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

        # Test successful ParseArguments with ASCII preferred encoding warning.
        test_tool = TestLog2TimelineTool(output_writer=output_writer)
        test_tool.preferred_encoding = "ascii"
        result = test_tool.ParseArguments(["--info"])
        self.assertTrue(result)
        self.assertTrue(test_tool.show_info)
        self.assertEqual(len(test_tool.print_user_warning_calls), 1)
        self.assertEqual(test_tool.wait_user_warning_calls, 1)

    def testParseArgumentsWithRedactedSecrets(self):
        """Tests the ParseArguments function with redacted secrets."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        for redact_arguments, credential, in_log_file in (
            ([], "password:secret1", False),
            (["--redact_secrets"], "password:<redacted>", True),
        ):
            output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
            test_tool = TestLog2TimelineTool(output_writer=output_writer)

            with shared_test_lib.TempDirectory() as temp_directory:
                log_file_path = os.path.join(temp_directory, "log2timeline.log")
                arguments = redact_arguments + [
                    "--logfile",
                    log_file_path,
                    "--artifact_definitions",
                    test_artifacts_path,
                    "--data",
                    shared_test_lib.DATA_PATH,
                    "--credential",
                    "password:secret1",
                    "--storage_file",
                    os.path.join(temp_directory, "storage.plaso"),
                    test_file_path,
                ]
                error_output = io.StringIO()

                original_argv = sys.argv
                sys.argv = ["log2timeline.py"] + arguments
                try:
                    with contextlib.redirect_stderr(error_output):
                        result = test_tool.ParseArguments(arguments)
                finally:
                    sys.argv = original_argv
                    # Close the log file before the directory is removed.
                    loggers.ConfigureLogging()

                with open(log_file_path, encoding="utf-8") as file_object:
                    log_data = file_object.read()

            self.assertTrue(result)

            arguments[arguments.index("password:secret1")] = credential
            self.assertEqual(
                test_tool._command_line_arguments,
                " ".join(["log2timeline.py"] + arguments),
            )
            self.assertEqual("Redacted the values" in log_data, in_log_file)
            self.assertNotIn("Redacted the values", error_output.getvalue())

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        yara_rules_path = self._GetTestFilePath(["rules.yara"])
        self._SkipIfPathNotExists(yara_rules_path)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.source = test_file_path
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.storage_file = "storage.plaso"
        options.storage_format = definitions.STORAGE_FORMAT_SQLITE
        options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE
        options.yara_rules_path = yara_rules_path

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)
        test_tool.ParseOptions(options)

        if yara:
            self.assertIsNotNone(test_tool._yara_rules_string)
        else:
            self.assertIsNone(test_tool._yara_rules_string)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path

        # ParseOptions will raise if source is not set.
        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.source = test_file_path

        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

        # Test use_markdown with list option.
        options = test_lib.TestOptions()
        options.show_info = True
        options.use_markdown = True
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)
        test_tool.ParseOptions(options)
        self.assertEqual(
            test_tool._views_format_type, views.ViewsFactory.FORMAT_TYPE_MARKDOWN
        )

        # Test generated storage filename when storage_file is omitted.
        options = test_lib.TestOptions()
        options.artifact_definitions_path = test_artifacts_path
        options.source = test_file_path
        options.status_view_interval = 0.5
        options.status_view_mode = "none"
        options.storage_format = definitions.STORAGE_FORMAT_SQLITE
        options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)
        test_tool.ParseOptions(options)
        self.assertTrue(test_tool._storage_file_path.endswith("-testdir.plaso"))

        # Test empty generated storage filename raises BadConfigOption.
        test_tool = TestLog2TimelineTool(output_writer=output_writer)
        test_tool.generate_storage_file_name_override = ""
        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

        # Test unsupported serializer format raises BadConfigOption.
        options.storage_file = "storage.plaso"
        options.serializer_format = "bogus"
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)
        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

    def testExtractEventsFromSourcesOnDirectory(self):
        """Tests the ExtractEventsFromSources function on a directory."""
        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        options = self._CreateExtractionOptions(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    def testExtractEventsFromSourcesWithProcessingSettings(self):
        """Tests the ExtractEventsFromSources function shows processing settings."""
        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        options = self._CreateExtractionOptions(test_file_path)
        options.quiet = False
        options.use_markdown = True

        with shared_test_lib.TempDirectory() as temp_directory:
            # Use a path that contains a space and does not fit on a single line.
            temp_directory = os.path.join(temp_directory, f"{'a' * 60:s} b")
            os.mkdir(temp_directory)

            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

            for status_view_mode in ("none", "window"):
                options.status_view_mode = status_view_mode

                output_writer = test_lib.TestOutputWriter(
                    encoding=self._OUTPUT_ENCODING
                )
                test_tool = log2timeline_tool.Log2TimelineTool(
                    output_writer=output_writer
                )
                test_tool.ParseOptions(options)

                with self.assertLogs("cli", level="INFO") as log_context:
                    test_tool.ExtractEventsFromSources()

                output = output_writer.ReadOutput()
                header, _, output = output.partition(" Processing settings ")
                self.assertNotIn("Source path", header)
                self.assertNotIn("Processing started.", header)

                # Ignore whitespace since the table view wraps long values.
                expected_output = [
                    "*" * 30,
                    f"Storage file : {options.storage_file:s}",
                    "Storage format : sqlite",
                    "Processing mode : single process",
                    "Parser filter expression : N/A",
                    "Hashers : sha256",
                    "-" * 80,
                    f"Source path : {options.source:s}",
                    "Source type : directory",
                    "Processing time : 00:00:00",
                    "Processing started.",
                ]
                output_words = output.split()
                expected_words = " ".join(expected_output).split()
                self.assertEqual(output_words[: len(expected_words)], expected_words)

                # The window status view shows the settings in every update,
                # above Source path.
                _, _, output = output.partition("Processing started.\n")
                self.assertEqual(
                    output.count(" Processing settings "), output.count("plaso - ")
                )
                if status_view_mode == "window":
                    self.assertIn(" Processing settings ", output)
                    before_settings, _, after_settings = output.partition(
                        " Processing settings "
                    )
                    self.assertNotIn("Source path", before_settings)
                    self.assertIn(
                        f"Source path\t\t: {options.source:s}\n", after_settings
                    )

                self.assertIn(
                    f"INFO:cli:Processing setting: Storage file: "
                    f"{options.storage_file:s}",
                    log_context.output,
                )
                self.assertIn(
                    "INFO:cli:Processing setting: Hashers: sha256", log_context.output
                )

    def testGetProcessingSettings(self):
        """Tests the _GetProcessingSettings function."""
        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        test_tool._archive_types_string = "zip"
        test_tool._hasher_names_string = "sha256"
        test_tool._number_of_extraction_workers = 2
        test_tool._preferred_codepage = "cp1252"
        test_tool._preferred_language = "en-US"
        test_tool._preferred_time_zone = "UTC"
        test_tool._preferred_year = 2025
        test_tool._storage_file_path = "storage.plaso"
        test_tool._storage_format = definitions.STORAGE_FORMAT_SQLITE
        test_tool._yara_rules_string = "rule test { condition: true }"

        expected_settings = [
            ("Storage file", "storage.plaso"),
            ("Storage format", "sqlite"),
            ("Processing mode", "multi process (2 workers)"),
            ("Parser filter expression", "N/A"),
            ("Hashers", "sha256"),
            ("Archive types", "zip"),
            ("YARA rules", "enabled"),
            ("Time zone", "UTC"),
            ("Codepage", "cp1252"),
            ("Language", "en-US"),
            ("Year", "2025"),
        ]
        self.assertEqual(test_tool._GetProcessingSettings(), expected_settings)

        test_tool._number_of_extraction_workers = 0

        settings = test_tool._GetProcessingSettings()
        self.assertIn(("Processing mode", "multi process"), settings)

    def testExtractEventsFromSourcesOnAPFSImage(self):
        """Tests the ExtractEventsFromSources function on APFS image."""
        test_file_path = self._GetTestFilePath(["apfs.dmg"])
        self._SkipIfPathNotExists(test_file_path)

        options = self._CreateExtractionOptions(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    def testExtractEventsFromSourcesOnBDEImage(self):
        """Tests the ExtractEventsFromSources function on BDE image."""
        test_file_path = self._GetTestFilePath(["bdetogo.raw"])
        self._SkipIfPathNotExists(test_file_path)

        dfvfs_resolver.Resolver.key_chain.Empty()

        options = self._CreateExtractionOptions(
            test_file_path, password=self._BDE_PASSWORD
        )

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    def testExtractEventsFromSourcesOnCompressedDMGImage(self):
        """Tests the ExtractEventsFromSources function on a compressed DMG image."""
        test_file_path = self._GetTestFilePath(["hfsplus_zlib.dmg"])
        self._SkipIfPathNotExists(test_file_path)

        options = self._CreateExtractionOptions(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    def testExtractEventsFromSourcesImage(self):
        """Tests the ExtractEventsFromSources function on single partition image."""
        test_file_path = self._GetTestFilePath(["ímynd.dd"])
        self._SkipIfPathNotExists(test_file_path)

        options = self._CreateExtractionOptions(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    def testExtractEventsFromSourcesPartitionedImage(self):
        """Tests the ExtractEventsFromSources function on multi partition image."""
        # Note that the source file is a RAW (VMDK flat) image.
        test_file_path = self._GetTestFilePath(["multi_partition_image.vmdk"])
        self._SkipIfPathNotExists(test_file_path)

        options = self._CreateExtractionOptions(test_file_path)
        options.partitions = "all"

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    def testExtractEventsFromSourcesOnVSSImage(self):
        """Tests the ExtractEventsFromSources function on VSS image."""
        test_file_path = self._GetTestFilePath(["vsstest.qcow2"])
        self._SkipIfPathNotExists(test_file_path)

        options = self._CreateExtractionOptions(test_file_path)
        options.unattended = True
        options.vss_stores = "all"

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    def testExtractEventsFromSourcesOnFile(self):
        """Tests the ExtractEventsFromSources function on a file."""
        test_file_path = self._GetTestFilePath(["evtx", "System.evtx"])
        self._SkipIfPathNotExists(test_file_path)

        options = self._CreateExtractionOptions(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    @unittest.skipIf(platform.system() == "Windows", "not supported on Windows")
    @unittest.skipIf(
        platform.release().endswith("Microsoft"),
        "not supported on Windows Subsystem for Linux",
    )
    def testExtractEventsFromSourcesOnLinkToDirectory(self):
        """Tests the ExtractEventsFromSources function on a symlink to directory."""
        test_file_path = self._GetTestFilePath(["link_to_testdir"])
        self._SkipIfPathNotExists(test_file_path)

        options = self._CreateExtractionOptions(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    @unittest.skipIf(platform.system() == "Windows", "not supported on Windows")
    @unittest.skipIf(
        platform.release().endswith("Microsoft"),
        "not supported on Windows Subsystem for Linux",
    )
    def testExtractEventsFromSourcesOnLinkToFile(self):
        """Tests the ExtractEventsFromSources function on a symlink to file."""
        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        source_path = self._GetTestFilePath(["link_to_System.evtx"])
        options = self._CreateExtractionOptions(source_path)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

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

    def testExtractEventsFromSourcesWithFilestat(self):
        """Tests the ExtractEventsFromSources function with filestat parser."""
        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        source_path = self._GetTestFilePath(["test_pe.exe"])
        options = self._CreateExtractionOptions(source_path)
        options.parsers = "filestat,pe"

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "storage.plaso")
            options.storage_format = definitions.STORAGE_FORMAT_SQLITE
            options.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

            test_tool.ParseOptions(options)

            test_tool.ExtractEventsFromSources()

            storage_file = sqlite_file.SQLiteStorageFile()
            try:
                storage_file.Open(path=options.storage_file, read_only=True)
            except OSError as exception:
                self.fail(
                    f"Unable to open storage file after processing with error: "
                    f"{exception!s}"
                )

            # There should be 3 filestat and 3 pe parser generated events.
            # Typically there are 3 filestat events, but there can be 4 on platforms
            # that support os.stat_result st_birthtime.
            expected_event_counters = {
                "fs:stat": [3, 4],
                "pe_coff:dll_import": 2,
                "pe_coff:file": 1,
            }

            self.CheckEventCounters(storage_file, expected_event_counters)

    def testShowInfo(self):
        """Tests the output of the tool in info mode."""
        output_writer = test_lib.TestOutputWriter(encoding=self._OUTPUT_ENCODING)
        test_tool = log2timeline_tool.Log2TimelineTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.artifact_definitions_path = self._GetTestFilePath(["artifacts"])
        options.show_info = True

        test_tool.ParseOptions(options)
        test_tool.ShowInfo()

        output = output_writer.ReadOutput()

        section_headings = [
            "Hashers",
            "Parsers",
            "Parser Plugins",
            "Parser Presets",
            "Versions",
        ]
        for heading in section_headings:
            self.assertIn(heading, output)

        self.assertNotIn("<class", output)


if __name__ == "__main__":
    unittest.main()
