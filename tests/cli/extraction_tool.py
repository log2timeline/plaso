#!/usr/bin/env python3
"""Tests for the extraction tool object."""

import contextlib
import io
import os
import sys
import unittest

try:
    import resource
except ImportError:
    resource = None

from dfvfs.analyzer import analyzer as dfvfs_analyzer
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.lib import errors as dfvfs_errors
from dfvfs.path import factory as path_spec_factory

from plaso.cli import extraction_tool
from plaso.containers import artifacts
from plaso.containers import sessions
from plaso.engine import knowledge_base
from plaso.engine import processing_status
from plaso.filters import parser_filter
from plaso.lib import definitions
from plaso.lib import errors
from plaso.storage import factory as storage_factory
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib
from tests.cli import test_lib


class _AttributeOverride:
    """Context manager to temporarily override an attribute on an object."""

    def __init__(self, target_object, attribute_name, replacement_value):
        """Initializes an attribute override context manager.

        Args:
          target_object (object): object on which to override the attribute.
          attribute_name (str): name of the attribute to override.
          replacement_value (object): temporary value for the attribute.
        """
        super().__init__()
        self._attribute_name = attribute_name
        self._has_own_attribute = False
        self._original_value = None
        self._replacement_value = replacement_value
        self._target_object = target_object

    def __enter__(self):
        """Overrides the target attribute."""
        object_dict = getattr(self._target_object, "__dict__", None)
        self._has_own_attribute = (
            object_dict is not None and self._attribute_name in object_dict
        )
        if self._has_own_attribute:
            self._original_value = object_dict[self._attribute_name]
        else:
            self._original_value = getattr(self._target_object, self._attribute_name)

        setattr(self._target_object, self._attribute_name, self._replacement_value)

    def __exit__(self, unused_exception_type, unused_value, unused_traceback):
        """Restores the original attribute."""
        object_dict = getattr(self._target_object, "__dict__", None)
        if self._has_own_attribute or object_dict is None:
            setattr(self._target_object, self._attribute_name, self._original_value)
        else:
            delattr(self._target_object, self._attribute_name)


class _TestExtractionEngine:
    """Fake extraction engine for testing."""

    def __init__(
        self,
        build_collection_filters_error=None,
        preprocess_error=None,
        preprocess_result=None,
        process_source_error=None,
        process_source_result=None,
    ):
        """Initializes a test extraction engine.

        Args:
          build_collection_filters_error (Optional[Exception]): exception to
              raise from BuildCollectionFilters.
          preprocess_error (Optional[Exception]): exception to raise from
              PreprocessSource.
          preprocess_result (Optional[list[SystemConfigurationArtifact]]):
              system configurations to return from PreprocessSource.
          process_source_error (Optional[BaseException]): exception to raise
              from ProcessSource.
          process_source_result (Optional[ProcessingStatus]): processing status
              to return from ProcessSource.
        """
        super().__init__()
        self._build_collection_filters_error = build_collection_filters_error
        self._preprocess_error = preprocess_error
        self._preprocess_result = preprocess_result or []
        self._process_source_error = process_source_error
        self._process_source_result = process_source_result
        self.build_artifacts_registry_count = 0
        self.knowledge_base = knowledge_base.KnowledgeBase()
        self.processing_configuration = None

    def BuildArtifactsRegistry(
        self, unused_artifact_definitions_path, unused_custom_artifacts_path
    ):
        """Records that BuildArtifactsRegistry was called."""
        self.build_artifacts_registry_count += 1

    def BuildCollectionFilters(self, *unused_args, **unused_kwargs):
        """Optionally raises a configured filter error.

        Raises:
          InvalidFilter: if configured with a filter error.
        """
        if self._build_collection_filters_error:
            raise self._build_collection_filters_error

    def PreprocessSource(self, *unused_args, **unused_kwargs):
        """Returns configured system configurations or raises an error.

        Returns:
          list[SystemConfigurationArtifact]: system configurations.

        Raises:
          OSError: if configured with a preprocessing error.
        """
        if self._preprocess_error:
            raise self._preprocess_error
        return list(self._preprocess_result)

    def ProcessSource(
        self,
        unused_storage_writer,
        unused_resolver_context,
        processing_configuration,
        unused_system_configurations,
        unused_file_system_path_specs,
    ):
        """Records the processing configuration and returns configured status.

        Args:
          processing_configuration (ProcessingConfiguration): processing
              configuration.

        Returns:
          ProcessingStatus: configured processing status.
        """
        self.processing_configuration = processing_configuration
        if self._process_source_error:
            raise self._process_source_error
        return self._process_source_result


class _TestStorageWriter(fake_writer.FakeStorageWriter):
    """Fake storage writer that tracks close calls and supports errors."""

    def __init__(self, close_error=None, open_error=None, update_error=None):
        """Initializes a test storage writer.

        Args:
          close_error (Optional[Exception]): exception to raise from Close.
          open_error (Optional[Exception]): exception to raise from Open.
          update_error (Optional[Exception]): exception to raise from
              UpdateAttributeContainer.
        """
        super().__init__()
        self._close_error = close_error
        self._open_error = open_error
        self._update_error = update_error
        self.close_count = 0

    def Close(self):
        """Closes the storage writer and records the call.

        Raises:
          Exception: if configured with a close error.
        """
        self.close_count += 1
        super().Close()
        if self._close_error:
            raise self._close_error

    # pylint: disable=arguments-differ
    def Open(self, **unused_kwargs):
        """Opens the storage writer or raises the configured error.

        Raises:
          OSError: if configured with an open error.
        """
        if self._open_error:
            raise self._open_error
        super().Open()

    def UpdateAttributeContainer(self, container):
        """Updates an attribute container or raises the configured error.

        Args:
          container (AttributeContainer): attribute container.

        Raises:
          Exception: if configured with an update error.
        """
        if self._update_error:
            raise self._update_error
        super().UpdateAttributeContainer(container)


class ExtractionToolTest(test_lib.CLIToolTestCase):
    """Tests for the extraction tool object."""

    # pylint: disable=protected-access

    _PYTHON3_13_OR_LATER = sys.version_info[0:2] >= (3, 13)

    if _PYTHON3_13_OR_LATER:
        _EXPECTED_PERFORMANCE_OPTIONS = f"""\
usage: extraction_tool_test.py [--buffer_size BUFFER_SIZE]
                               [--queue_size QUEUE_SIZE]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --buffer_size, --buffer-size, --bs BUFFER_SIZE
                        WARNING: this option is deprecated and has no effect.
  --queue_size, --queue-size QUEUE_SIZE
                        WARNING: this option is deprecated and has no effect.
"""
    else:
        _EXPECTED_PERFORMANCE_OPTIONS = f"""\
usage: extraction_tool_test.py [--buffer_size BUFFER_SIZE]
                               [--queue_size QUEUE_SIZE]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --buffer_size BUFFER_SIZE, --buffer-size BUFFER_SIZE, --bs BUFFER_SIZE
                        WARNING: this option is deprecated and has no effect.
  --queue_size QUEUE_SIZE, --queue-size QUEUE_SIZE
                        WARNING: this option is deprecated and has no effect.
"""

    if resource is None:
        if _PYTHON3_13_OR_LATER:
            _EXPECTED_PROCESSING_OPTIONS = f"""\
usage: extraction_tool_test.py [--single_process]
                               [--temporary_directory DIRECTORY]
                               [--vfs_back_end TYPE] [--no_worker_replacement]
                               [--worker_memory_limit SIZE]
                               [--worker_timeout MINUTES] [--workers WORKERS]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --no_worker_replacement, --no-worker-replacement
                        Do not replace a worker process that is killed or not
                        functioning correctly, for example when debugging a
                        worker process. Processing is aborted if no worker
                        processes are left.
  --single_process, --single-process
                        Indicate that the tool should run in a single process.
  --temporary_directory, --temporary-directory DIRECTORY
                        Path to the directory that should be used to store
                        temporary files created during processing.
  --vfs_back_end, --vfs-back-end TYPE
                        The preferred dfVFS back-end: "auto", "fsext",
                        "fsfat", "fshfs", "fsntfs", "tsk" or "vsgpt".
  --worker_memory_limit, --worker-memory-limit SIZE
                        Maximum amount of memory (data segment and shared
                        memory) a worker process is allowed to consume in
                        bytes, where 0 represents no limit. The default limit
                        is 2147483648 (2 GiB). If a worker process exceeds
                        this limit it is killed by the main (foreman) process.
  --worker_timeout, --worker-timeout MINUTES
                        Number of minutes before a worker process that is not
                        providing status updates is considered inactive. The
                        default timeout is 15.0 minutes. If a worker process
                        exceeds this timeout it is killed by the main
                        (foreman) process.
  --workers WORKERS     Number of worker processes. The default is the number
                        of available system CPUs minus one, for the main
                        (foreman) process.
"""
        else:
            _EXPECTED_PROCESSING_OPTIONS = f"""\
usage: extraction_tool_test.py [--single_process]
                               [--temporary_directory DIRECTORY]
                               [--vfs_back_end TYPE] [--no_worker_replacement]
                               [--worker_memory_limit SIZE]
                               [--worker_timeout MINUTES] [--workers WORKERS]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --no_worker_replacement, --no-worker-replacement
                        Do not replace a worker process that is killed or not
                        functioning correctly, for example when debugging a
                        worker process. Processing is aborted if no worker
                        processes are left.
  --single_process, --single-process
                        Indicate that the tool should run in a single process.
  --temporary_directory DIRECTORY, --temporary-directory DIRECTORY
                        Path to the directory that should be used to store
                        temporary files created during processing.
  --vfs_back_end TYPE, --vfs-back-end TYPE
                        The preferred dfVFS back-end: "auto", "fsext",
                        "fsfat", "fshfs", "fsntfs", "tsk" or "vsgpt".
  --worker_memory_limit SIZE, --worker-memory-limit SIZE
                        Maximum amount of memory (data segment and shared
                        memory) a worker process is allowed to consume in
                        bytes, where 0 represents no limit. The default limit
                        is 2147483648 (2 GiB). If a worker process exceeds
                        this limit it is killed by the main (foreman) process.
  --worker_timeout MINUTES, --worker-timeout MINUTES
                        Number of minutes before a worker process that is not
                        providing status updates is considered inactive. The
                        default timeout is 15.0 minutes. If a worker process
                        exceeds this timeout it is killed by the main
                        (foreman) process.
  --workers WORKERS     Number of worker processes. The default is the number
                        of available system CPUs minus one, for the main
                        (foreman) process.
"""
    else:
        if _PYTHON3_13_OR_LATER:
            _EXPECTED_PROCESSING_OPTIONS = f"""\
usage: extraction_tool_test.py [--single_process]
                               [--process_memory_limit SIZE]
                               [--temporary_directory DIRECTORY]
                               [--vfs_back_end TYPE] [--no_worker_replacement]
                               [--worker_memory_limit SIZE]
                               [--worker_timeout MINUTES] [--workers WORKERS]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --no_worker_replacement, --no-worker-replacement
                        Do not replace a worker process that is killed or not
                        functioning correctly, for example when debugging a
                        worker process. Processing is aborted if no worker
                        processes are left.
  --process_memory_limit, --process-memory-limit SIZE
                        Maximum amount of memory (data segment) a process is
                        allowed to allocate in bytes, where 0 represents no
                        limit. The default limit is 4294967296 (4 GiB). This
                        applies to both the main (foreman) process and the
                        worker processes. This limit is enforced by the
                        operating system and will supersede the worker memory
                        limit (--worker_memory_limit).
  --single_process, --single-process
                        Indicate that the tool should run in a single process.
  --temporary_directory, --temporary-directory DIRECTORY
                        Path to the directory that should be used to store
                        temporary files created during processing.
  --vfs_back_end, --vfs-back-end TYPE
                        The preferred dfVFS back-end: "auto", "fsext",
                        "fsfat", "fshfs", "fsntfs", "tsk" or "vsgpt".
  --worker_memory_limit, --worker-memory-limit SIZE
                        Maximum amount of memory (data segment and shared
                        memory) a worker process is allowed to consume in
                        bytes, where 0 represents no limit. The default limit
                        is 2147483648 (2 GiB). If a worker process exceeds
                        this limit it is killed by the main (foreman) process.
  --worker_timeout, --worker-timeout MINUTES
                        Number of minutes before a worker process that is not
                        providing status updates is considered inactive. The
                        default timeout is 15.0 minutes. If a worker process
                        exceeds this timeout it is killed by the main
                        (foreman) process.
  --workers WORKERS     Number of worker processes. The default is the number
                        of available system CPUs minus one, for the main
                        (foreman) process.
"""
        else:
            _EXPECTED_PROCESSING_OPTIONS = f"""\
usage: extraction_tool_test.py [--single_process]
                               [--process_memory_limit SIZE]
                               [--temporary_directory DIRECTORY]
                               [--vfs_back_end TYPE] [--no_worker_replacement]
                               [--worker_memory_limit SIZE]
                               [--worker_timeout MINUTES] [--workers WORKERS]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --no_worker_replacement, --no-worker-replacement
                        Do not replace a worker process that is killed or not
                        functioning correctly, for example when debugging a
                        worker process. Processing is aborted if no worker
                        processes are left.
  --process_memory_limit SIZE, --process-memory-limit SIZE
                        Maximum amount of memory (data segment) a process is
                        allowed to allocate in bytes, where 0 represents no
                        limit. The default limit is 4294967296 (4 GiB). This
                        applies to both the main (foreman) process and the
                        worker processes. This limit is enforced by the
                        operating system and will supersede the worker memory
                        limit (--worker_memory_limit).
  --single_process, --single-process
                        Indicate that the tool should run in a single process.
  --temporary_directory DIRECTORY, --temporary-directory DIRECTORY
                        Path to the directory that should be used to store
                        temporary files created during processing.
  --vfs_back_end TYPE, --vfs-back-end TYPE
                        The preferred dfVFS back-end: "auto", "fsext",
                        "fsfat", "fshfs", "fsntfs", "tsk" or "vsgpt".
  --worker_memory_limit SIZE, --worker-memory-limit SIZE
                        Maximum amount of memory (data segment and shared
                        memory) a worker process is allowed to consume in
                        bytes, where 0 represents no limit. The default limit
                        is 2147483648 (2 GiB). If a worker process exceeds
                        this limit it is killed by the main (foreman) process.
  --worker_timeout MINUTES, --worker-timeout MINUTES
                        Number of minutes before a worker process that is not
                        providing status updates is considered inactive. The
                        default timeout is 15.0 minutes. If a worker process
                        exceeds this timeout it is killed by the main
                        (foreman) process.
  --workers WORKERS     Number of worker processes. The default is the number
                        of available system CPUs minus one, for the main
                        (foreman) process.
"""

    if _PYTHON3_13_OR_LATER:
        _EXPECTED_TIME_ZONE_OPTION = f"""\
usage: extraction_tool_test.py [--codepage CODEPAGE] [--language LANGUAGE_TAG]
                               [--no_extract_winevt_resources] [-z TIME_ZONE]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --codepage CODEPAGE   The preferred codepage, which is used for decoding
                        single-byte or multi-byte character extracted strings.
  --language LANGUAGE_TAG
                        The preferred language, which is used for extracting
                        and formatting Windows EventLog message strings. Use "
                        --language list" to see a list of supported language
                        tags. The en-US (LCID 0x0409) language is used as
                        fallback if preprocessing could not determine the
                        system language or no language information is
                        available in the winevt-rc.db database.
  --no_extract_winevt_resources, --no-extract-winevt-resources
                        Do not extract Windows EventLog resources such as
                        event message template strings. By default Windows
                        EventLog resources will be extracted when a Windows
                        EventLog parser is enabled.
  -z, --zone, --timezone TIME_ZONE
                        preferred time zone of extracted date and time values
                        that are stored without a time zone indicator. The
                        time zone is determined based on the source data where
                        possible otherwise it will default to UTC. Use "list"
                        to see a list of available time zones.
"""
    else:
        _EXPECTED_TIME_ZONE_OPTION = f"""\
usage: extraction_tool_test.py [--codepage CODEPAGE] [--language LANGUAGE_TAG]
                               [--no_extract_winevt_resources] [-z TIME_ZONE]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --codepage CODEPAGE   The preferred codepage, which is used for decoding
                        single-byte or multi-byte character extracted strings.
  --language LANGUAGE_TAG
                        The preferred language, which is used for extracting
                        and formatting Windows EventLog message strings. Use "
                        --language list" to see a list of supported language
                        tags. The en-US (LCID 0x0409) language is used as
                        fallback if preprocessing could not determine the
                        system language or no language information is
                        available in the winevt-rc.db database.
  --no_extract_winevt_resources, --no-extract-winevt-resources
                        Do not extract Windows EventLog resources such as
                        event message template strings. By default Windows
                        EventLog resources will be extracted when a Windows
                        EventLog parser is enabled.
  -z TIME_ZONE, --zone TIME_ZONE, --timezone TIME_ZONE
                        preferred time zone of extracted date and time values
                        that are stored without a time zone indicator. The
                        time zone is determined based on the source data where
                        possible otherwise it will default to UTC. Use "list"
                        to see a list of available time zones.
"""

    _STORAGE_FILENAME_TEMPLATE = r"\d{{8}}T\d{{6}}-{filename}.plaso"

    def testCreateExtractionProcessingConfiguration(self):
        """Tests the _CreateExtractionProcessingConfiguration function."""
        test_tool = extraction_tool.ExtractionTool()
        test_tool._artifact_filters = ["WindowsEventLogSystem"]
        test_tool._data_location = shared_test_lib.DATA_PATH
        test_tool._hasher_names_string = "sha256"
        test_tool._preferred_time_zone = "CET"
        test_tool._preferred_year = 2012
        test_tool._vfs_back_end = "tsk"

        configuration = test_tool._CreateExtractionProcessingConfiguration()
        self.assertIsNotNone(configuration)
        self.assertEqual(configuration.artifact_filters, ["WindowsEventLogSystem"])
        self.assertEqual(configuration.data_location, shared_test_lib.DATA_PATH)
        self.assertEqual(configuration.extraction.hasher_names_string, "sha256")
        self.assertEqual(configuration.preferred_time_zone, "CET")
        self.assertEqual(configuration.preferred_year, 2012)
        self.assertEqual(configuration.vfs_back_end, "tsk")

    def testGenerateStorageFileName(self):
        """Tests the _GenerateStorageFileName function."""
        test_tool = extraction_tool.ExtractionTool()

        test_tool._source_path = "/test/storage/path"
        storage_filename = test_tool._GenerateStorageFileName()
        expected_storage_filename = self._STORAGE_FILENAME_TEMPLATE.format(
            filename="path"
        )
        self.assertRegex(storage_filename, expected_storage_filename)

        test_tool._source_path = "/test/storage/path/"
        storage_filename = test_tool._GenerateStorageFileName()
        expected_storage_filename = self._STORAGE_FILENAME_TEMPLATE.format(
            filename="path"
        )
        self.assertRegex(storage_filename, expected_storage_filename)

        test_tool._source_path = "/"
        storage_filename = test_tool._GenerateStorageFileName()
        expected_storage_filename = self._STORAGE_FILENAME_TEMPLATE.format(
            filename="ROOT"
        )
        self.assertRegex(storage_filename, expected_storage_filename)

        test_tool._source_path = "/foo/.."
        storage_filename = test_tool._GenerateStorageFileName()
        expected_storage_filename = self._STORAGE_FILENAME_TEMPLATE.format(
            filename="ROOT"
        )
        self.assertRegex(storage_filename, expected_storage_filename)

        test_tool._source_path = "foo/../bar"
        storage_filename = test_tool._GenerateStorageFileName()
        expected_storage_filename = self._STORAGE_FILENAME_TEMPLATE.format(
            filename="bar"
        )
        self.assertRegex(storage_filename, expected_storage_filename)

    def testParseExtractionOptions(self):
        """Tests the _ParseExtractionOptions function."""
        test_tool = extraction_tool.ExtractionTool()

        options = test_lib.TestOptions()

        test_tool._ParseExtractionOptions(options)
        self.assertIsNone(test_tool._preferred_time_zone)

        options.timezone = "list"
        test_tool._ParseExtractionOptions(options)
        self.assertIsNone(test_tool._preferred_time_zone)

        options.timezone = "CET"
        test_tool._ParseExtractionOptions(options)
        self.assertEqual(test_tool._preferred_time_zone, "CET")

    def testParsePerformanceOptions(self):
        """Tests the _ParsePerformanceOptions function."""
        test_tool = extraction_tool.ExtractionTool()

        options = test_lib.TestOptions()

        test_tool._ParsePerformanceOptions(options)
        self.assertFalse(test_tool._has_user_warning)

        for name in ("buffer_size", "queue_size"):
            test_tool = extraction_tool.ExtractionTool()

            options = test_lib.TestOptions()
            setattr(options, name, "300")

            error_output = io.StringIO()
            with contextlib.redirect_stderr(error_output):
                test_tool._ParsePerformanceOptions(options)

            self.assertTrue(test_tool._has_user_warning)
            self.assertIn(
                f"The --{name:s} option is deprecated", error_output.getvalue()
            )

    def testParseProcessingOptions(self):
        """Tests the _ParseProcessingOptions function."""
        test_tool = extraction_tool.ExtractionTool()

        options = test_lib.TestOptions()

        test_tool._ParseProcessingOptions(options)

    def testReadParserPresetsFromFile(self):
        """Tests the _ReadParserPresetsFromFile function."""
        test_tool = extraction_tool.ExtractionTool()
        test_tool._data_location = shared_test_lib.DATA_PATH

        test_tool._ReadParserPresetsFromFile()

        parser_preset = test_tool._presets_manager.GetPresetByName("win7")
        self.assertIsNotNone(parser_preset)

        test_tool._data_location = self._GetTestFilePath(["bogus"])

        with self.assertRaises(errors.BadConfigOption):
            test_tool._ReadParserPresetsFromFile()

    def testAddExtractionOptions(self):
        """Tests the AddExtractionOptions function."""
        argument_parser = self._GetTestArgumentParser("extraction_tool_test.py")

        test_tool = extraction_tool.ExtractionTool()
        test_tool.AddExtractionOptions(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_TIME_ZONE_OPTION)

    def testAddPerformanceOptions(self):
        """Tests the AddPerformanceOptions function."""
        argument_parser = self._GetTestArgumentParser("extraction_tool_test.py")

        test_tool = extraction_tool.ExtractionTool()
        test_tool.AddPerformanceOptions(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_PERFORMANCE_OPTIONS)

        options = argument_parser.parse_args([])
        self.assertIsNone(options.buffer_size)
        self.assertIsNone(options.queue_size)

        options = argument_parser.parse_args(["--bs", "300", "--queue-size", "10"])
        self.assertEqual(options.buffer_size, "300")
        self.assertEqual(options.queue_size, "10")

    def testAddProcessingOptions(self):
        """Tests the AddProcessingOptions function."""
        argument_parser = self._GetTestArgumentParser("extraction_tool_test.py")

        test_tool = extraction_tool.ExtractionTool()
        test_tool.AddProcessingOptions(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_PROCESSING_OPTIONS)

    def testListParsersAndPlugins(self):
        """Tests the ListParsersAndPlugins function."""
        presets_file = self._GetTestFilePath(["presets.yaml"])
        self._SkipIfPathNotExists(presets_file)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = extraction_tool.ExtractionTool(output_writer=output_writer)
        test_tool._presets_manager.ReadFromFile(presets_file)

        test_tool.ListParsersAndPlugins()

        output = output_writer.ReadOutput()

        number_of_tables = 0
        lines = []
        for line in output.split("\n"):
            line = line.strip()
            lines.append(line)

            if line.startswith("*****") and line.endswith("*****"):
                number_of_tables += 1

        self.assertIn("Parsers", lines[1])

        lines = frozenset(lines)

        self.assertEqual(number_of_tables, 11)

        expected_line = "filestat : Parser for file system stat information."
        self.assertIn(expected_line, lines)

        expected_line = "bencode_utorrent : Parser for uTorrent active torrent files."
        self.assertIn(expected_line, lines)

        expected_line = (
            "msie_webcache : Parser for Internet Explorer WebCache ESE database"
        )
        self.assertIn(expected_line, lines)

        expected_line = "olecf_default : Parser for Generic OLE compound item."
        self.assertIn(expected_line, lines)

        expected_line = "plist_default : Parser for plist files."
        self.assertIn(expected_line, lines)

        # Note that the expected line is truncated by the cell wrapping in
        # the table.
        expected_line = "chrome_27_history : Parser for Google Chrome 27 and later"
        self.assertIn(expected_line, lines)

        expected_line = "winreg_default : Parser for Windows Registry data."
        self.assertIn(expected_line, lines)

        # Test ListParsersAndPlugins when _presets_file is set.
        test_tool._presets_file = presets_file
        test_tool.ListParsersAndPlugins()
        output = output_writer.ReadOutput()
        self.assertIn("Parser presets (", output)

        # Test ListParsersAndPlugins when _presets_file is outside source_path
        # and longer than 63 characters (must not raise RuntimeError).
        test_tool._presets_file = (
            "/opt/forensics/environments/plaso-2026-long-path/share/plaso/presets.yaml"
        )
        test_tool.ListParsersAndPlugins()
        output = output_writer.ReadOutput()
        self.assertIn("Parser presets (presets.yaml)", output)

    def testCheckStorageFile(self):
        """Tests the _CheckStorageFile function."""
        test_tool = extraction_tool.ExtractionTool()

        with _AttributeOverride(os, "access", lambda unused_path, unused_mode: True):
            test_tool._CheckStorageFile("relative_storage.plaso")

        with _AttributeOverride(os, "access", lambda unused_path, unused_mode: False):
            with self.assertRaises(errors.BadConfigOption):
                test_tool._CheckStorageFile("relative_storage.plaso")

    def testGenerateStorageFileNameMissingSource(self):
        """Tests _GenerateStorageFileName without source path."""
        test_tool = extraction_tool.ExtractionTool()
        with self.assertRaises(errors.BadConfigOption):
            test_tool._GenerateStorageFileName()

    def testGetExpandedParserFilterExpression(self):
        """Tests the _GetExpandedParserFilterExpression function."""
        test_tool = extraction_tool.ExtractionTool()
        test_tool._data_location = shared_test_lib.DATA_PATH
        test_tool._ReadParserPresetsFromFile()

        system_configuration = artifacts.SystemConfigurationArtifact()
        system_configuration.operating_system = (
            definitions.OPERATING_SYSTEM_FAMILY_LINUX
        )

        expanded = test_tool._GetExpandedParserFilterExpression(system_configuration)
        self.assertIn("syslog", expanded)
        self.assertIsNotNone(test_tool._parser_filter_expression)

        # Invalid parser name raises BadConfigOption.
        test_tool._parser_filter_expression = "bogus_parser_name"
        with self.assertRaises(errors.BadConfigOption):
            test_tool._GetExpandedParserFilterExpression(None)

        # RuntimeError from ExpandPresets raises BadConfigOption.
        def _RaisePresetFailure(unused_self, unused_presets_manager, unused_expression):
            raise RuntimeError("preset failure")

        test_tool._parser_filter_expression = "filestat"
        with _AttributeOverride(
            parser_filter.ParserFilterExpressionHelper,
            "ExpandPresets",
            _RaisePresetFailure,
        ):
            with self.assertRaises(errors.BadConfigOption):
                test_tool._GetExpandedParserFilterExpression(None)

    def testParseExtractionAndProcessingOptions(self):
        """Tests error and branch paths in extraction and processing options."""
        test_tool = extraction_tool.ExtractionTool()

        # Unknown timezone in _ParseExtractionOptions.
        options = test_lib.TestOptions()
        options.timezone = "Bogus/Zone"
        with self.assertRaises(errors.BadConfigOption):
            test_tool._ParseExtractionOptions(options)

        # _ParseProcessingOptions with all vfs_back_end values.
        saved_backends = (
            dfvfs_definitions.PREFERRED_EXT_BACK_END,
            dfvfs_definitions.PREFERRED_FAT_BACK_END,
            dfvfs_definitions.PREFERRED_GPT_BACK_END,
            dfvfs_definitions.PREFERRED_HFS_BACK_END,
            dfvfs_definitions.PREFERRED_NTFS_BACK_END,
        )
        try:
            for backend in ("fsext", "fsfat", "fshfs", "fsntfs", "tsk", "vsgpt"):
                options = test_lib.TestOptions()
                options.vfs_back_end = backend
                test_tool._ParseProcessingOptions(options)
                self.assertEqual(test_tool._vfs_back_end, backend)
        finally:
            (
                dfvfs_definitions.PREFERRED_EXT_BACK_END,
                dfvfs_definitions.PREFERRED_FAT_BACK_END,
                dfvfs_definitions.PREFERRED_GPT_BACK_END,
                dfvfs_definitions.PREFERRED_HFS_BACK_END,
                dfvfs_definitions.PREFERRED_NTFS_BACK_END,
            ) = saved_backends

    def testProcessSourceEdgeCases(self):
        """Tests _ProcessSource edge cases with a fake extraction engine."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = extraction_tool.ExtractionTool(output_writer=output_writer)
        test_tool._data_location = shared_test_lib.DATA_PATH
        test_tool._ReadParserPresetsFromFile()
        test_tool._single_process_mode = True
        test_tool._source_path = "/tmp/test"
        test_tool._source_type = dfvfs_definitions.SOURCE_TYPE_DIRECTORY
        test_tool._parser_filter_expression = "winevt"
        test_tool._extract_winevt_resources = True

        sys_config = artifacts.SystemConfigurationArtifact()
        expected_status = processing_status.ProcessingStatus()
        expected_status.aborted = False
        test_engine = _TestExtractionEngine(
            preprocess_result=[sys_config],
            process_source_result=expected_status,
        )

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            session = sessions.Session()
            with (
                _AttributeOverride(
                    test_tool,
                    "_CreateExtractionEngine",
                    lambda unused_single_process: test_engine,
                ),
                self.assertLogs("cli", level="WARNING") as log_context,
            ):
                result = test_tool._ProcessSource(session, storage_writer)
            self.assertIs(result, expected_status)
            self.assertFalse(test_tool._extract_winevt_resources)
            self.assertEqual(test_engine.build_artifacts_registry_count, 1)
            self.assertTrue(
                any("Portable Executable" in msg for msg in log_context.output)
            )
        finally:
            storage_writer.Close()

        # Test the processing settings if the operating system determines the presets.
        sys_config.operating_system = definitions.OPERATING_SYSTEM_FAMILY_LINUX
        test_engine = _TestExtractionEngine(
            preprocess_result=[sys_config],
            process_source_result=expected_status,
        )

        for quiet_mode in (False, True):
            test_tool._parser_filter_expression = None
            test_tool._quiet_mode = quiet_mode
            test_tool._status_view.SetProcessingSettings([])

            storage_writer = fake_writer.FakeStorageWriter()
            storage_writer.Open()
            try:
                with (
                    self.subTest(quiet_mode=quiet_mode),
                    _AttributeOverride(
                        test_tool,
                        "_CreateExtractionEngine",
                        lambda unused_single_process: test_engine,
                    ),
                    self.assertLogs("cli", level="INFO") as log_context,
                ):
                    test_tool._ProcessSource(sessions.Session(), storage_writer)

                    self.assertIn(
                        "INFO:cli:Processing setting: Parser filter expression: linux",
                        log_context.output,
                    )

                    expected_settings = []
                    if not quiet_mode:
                        expected_settings = test_tool._GetProcessingSettings()
                        self.assertIn(
                            ("Parser filter expression", "linux"), expected_settings
                        )

                    self.assertEqual(
                        test_tool._status_view._processing_settings, expected_settings
                    )
            finally:
                storage_writer.Close()

        # Test PreprocessSource OSError and BuildCollectionFilters InvalidFilter.
        test_engine = _TestExtractionEngine(
            build_collection_filters_error=errors.InvalidFilter("bad filter"),
            preprocess_error=OSError("preprocess error"),
        )

        test_tool._parser_filter_expression = "filestat"
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            session = sessions.Session()
            with (
                _AttributeOverride(
                    test_tool,
                    "_CreateExtractionEngine",
                    lambda unused_single_process: test_engine,
                ),
                self.assertLogs("cli", level="ERROR"),
            ):
                with self.assertRaises(errors.BadConfigOption):
                    test_tool._ProcessSource(session, storage_writer)
        finally:
            storage_writer.Close()

        # Test single file with single parser sets force_parser=True.
        test_tool._source_type = dfvfs_definitions.SOURCE_TYPE_FILE
        test_tool._parser_filter_expression = "filestat"
        test_engine = _TestExtractionEngine(process_source_result=expected_status)
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            session = sessions.Session()
            with _AttributeOverride(
                test_tool,
                "_CreateExtractionEngine",
                lambda unused_single_process: test_engine,
            ):
                test_tool._ProcessSource(session, storage_writer)
            self.assertTrue(test_engine.processing_configuration.force_parser)
        finally:
            storage_writer.Close()

        # Test KeyboardInterrupt is not masked by session update failure.
        test_engine = _TestExtractionEngine(process_source_error=KeyboardInterrupt())
        storage_writer = _TestStorageWriter(update_error=OSError("update failed"))
        storage_writer.Open()
        try:
            session = sessions.Session()
            with (
                _AttributeOverride(
                    test_tool,
                    "_CreateExtractionEngine",
                    lambda unused_single_process: test_engine,
                ),
                self.assertLogs("cli", level="ERROR") as log_context,
            ):
                with self.assertRaises(KeyboardInterrupt):
                    test_tool._ProcessSource(session, storage_writer)
            self.assertTrue(session.aborted)
            self.assertTrue(
                any("Unable to update session" in msg for msg in log_context.output)
            )
        finally:
            storage_writer.Close()

    def testReadParserPresetsMalformed(self):
        """Tests _ReadParserPresetsFromFile with malformed presets file."""
        test_tool = extraction_tool.ExtractionTool()
        with shared_test_lib.TempDirectory() as temp_directory:
            presets_path = os.path.join(temp_directory, "presets.yaml")
            with open(presets_path, "w", encoding="utf-8") as file_object:
                file_object.write("parsers:\n  - filestat\n")

            test_tool._data_location = temp_directory
            with self.assertRaises(errors.BadConfigOption):
                test_tool._ReadParserPresetsFromFile()

    def testScanSourceForArchive(self):
        """Tests the _ScanSourceForArchive function."""
        test_tool = extraction_tool.ExtractionTool()
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/tmp/archive"
        )

        def _RaiseIOError(unused_path_spec, **unused_kwargs):
            raise OSError("io error")

        # Compressed stream OSError and archive OSError -> None.
        with (
            _AttributeOverride(
                dfvfs_analyzer.Analyzer,
                "GetCompressedStreamTypeIndicators",
                staticmethod(_RaiseIOError),
            ),
            _AttributeOverride(
                dfvfs_analyzer.Analyzer,
                "GetArchiveTypeIndicators",
                staticmethod(_RaiseIOError),
            ),
        ):
            self.assertIsNone(test_tool._ScanSourceForArchive(path_spec))

        # Multiple compressed stream indicators -> False.
        with _AttributeOverride(
            dfvfs_analyzer.Analyzer,
            "GetCompressedStreamTypeIndicators",
            staticmethod(
                lambda unused_path_spec, **unused_kwargs: [
                    dfvfs_definitions.TYPE_INDICATOR_GZIP,
                    dfvfs_definitions.TYPE_INDICATOR_BZIP2,
                ]
            ),
        ):
            self.assertFalse(test_tool._ScanSourceForArchive(path_spec))

        # BZIP2, GZIP, XZ compressed streams with TAR archive inside.
        for comp_indicator in (
            dfvfs_definitions.TYPE_INDICATOR_BZIP2,
            dfvfs_definitions.TYPE_INDICATOR_GZIP,
            dfvfs_definitions.TYPE_INDICATOR_XZ,
        ):

            def _GetCompressedIndicators(
                unused_path_spec, indicator=comp_indicator, **unused_kwargs
            ):
                return [indicator]

            with (
                _AttributeOverride(
                    dfvfs_analyzer.Analyzer,
                    "GetCompressedStreamTypeIndicators",
                    staticmethod(_GetCompressedIndicators),
                ),
                _AttributeOverride(
                    dfvfs_analyzer.Analyzer,
                    "GetArchiveTypeIndicators",
                    staticmethod(
                        lambda unused_path_spec, **unused_kwargs: [
                            dfvfs_definitions.TYPE_INDICATOR_TAR
                        ]
                    ),
                ),
            ):
                archive_spec = test_tool._ScanSourceForArchive(path_spec)
                self.assertIsNotNone(archive_spec)
                self.assertEqual(
                    archive_spec.type_indicator, dfvfs_definitions.TYPE_INDICATOR_TAR
                )

    def testExtractEventsFromSourcesErrorAndArchivePaths(self):
        """Tests ExtractEventsFromSources error and archive handling paths."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = extraction_tool.ExtractionTool(output_writer=output_writer)
        test_tool._source_path = "/tmp/source.tar.gz"
        test_tool._storage_file_path = "storage.plaso"
        test_tool._status_view_mode = "none"

        def _NoOp(*unused_args, **unused_kwargs):
            return None

        def _RaiseUserAbort(unused_source_path):
            raise dfvfs_errors.UserAbort("aborted")

        # UserAbort from ScanSource.
        with (
            _AttributeOverride(test_tool, "_CheckStorageFile", _NoOp),
            _AttributeOverride(test_tool, "ScanSource", _RaiseUserAbort),
        ):
            with self.assertRaises(errors.UserAbort):
                test_tool.ExtractEventsFromSources()

        # Archive detected + unsupported storage format.
        archive_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/tmp/source.tar.gz"
        )
        test_tool._source_type = dfvfs_definitions.SOURCE_TYPE_FILE
        test_tool._file_system_path_specs = [archive_spec]

        with (
            _AttributeOverride(test_tool, "_CheckStorageFile", _NoOp),
            _AttributeOverride(test_tool, "ScanSource", _NoOp),
            _AttributeOverride(
                test_tool,
                "_ScanSourceForArchive",
                lambda unused_path_spec: archive_spec,
            ),
            _AttributeOverride(
                storage_factory.StorageFactory,
                "CreateStorageWriter",
                staticmethod(lambda unused_format: None),
            ),
        ):
            with self.assertRaises(errors.BadConfigOption):
                test_tool.ExtractEventsFromSources()
        self.assertEqual(test_tool._source_type, definitions.SOURCE_TYPE_ARCHIVE)

        # storage_writer.Open raises OSError.
        failing_writer = _TestStorageWriter(open_error=OSError("open failed"))
        with (
            _AttributeOverride(test_tool, "_CheckStorageFile", _NoOp),
            _AttributeOverride(test_tool, "ScanSource", _NoOp),
            _AttributeOverride(
                storage_factory.StorageFactory,
                "CreateStorageWriter",
                staticmethod(lambda unused_format: failing_writer),
            ),
        ):
            with self.assertRaisesRegex(
                errors.BadConfigOption,
                "Unable to open storage file: storage.plaso with error: open failed",
            ):
                test_tool.ExtractEventsFromSources()

        # _ProcessSource raises OSError.
        def _RaiseWriteError(unused_session, unused_storage_writer):
            raise OSError("write failed")

        storage_writer = _TestStorageWriter()
        with (
            _AttributeOverride(test_tool, "_CheckStorageFile", _NoOp),
            _AttributeOverride(test_tool, "ScanSource", _NoOp),
            _AttributeOverride(
                storage_factory.StorageFactory,
                "CreateStorageWriter",
                staticmethod(lambda unused_format: storage_writer),
            ),
            _AttributeOverride(test_tool, "_ProcessSource", _RaiseWriteError),
        ):
            with self.assertRaisesRegex(OSError, "Unable to write to storage"):
                test_tool.ExtractEventsFromSources()
        self.assertEqual(storage_writer.close_count, 1)

        # Secondary Close error must not mask the original storage write error.
        storage_writer = _TestStorageWriter(close_error=TypeError("memoryview found"))
        with (
            _AttributeOverride(test_tool, "_CheckStorageFile", _NoOp),
            _AttributeOverride(test_tool, "ScanSource", _NoOp),
            _AttributeOverride(
                storage_factory.StorageFactory,
                "CreateStorageWriter",
                staticmethod(lambda unused_format: storage_writer),
            ),
            _AttributeOverride(test_tool, "_ProcessSource", _RaiseWriteError),
            self.assertLogs("cli", level="ERROR") as log_context,
        ):
            with self.assertRaisesRegex(
                OSError, "Unable to write to storage with error: write failed"
            ):
                test_tool.ExtractEventsFromSources()
        self.assertEqual(storage_writer.close_count, 1)
        self.assertTrue(
            any("Unable to close storage writer" in msg for msg in log_context.output)
        )

        # Secondary Close error must not mask KeyboardInterrupt.
        def _RaiseKeyboardInterrupt(unused_session, unused_storage_writer):
            raise KeyboardInterrupt()

        storage_writer = _TestStorageWriter(close_error=OSError("close failed"))
        with (
            _AttributeOverride(test_tool, "_CheckStorageFile", _NoOp),
            _AttributeOverride(test_tool, "ScanSource", _NoOp),
            _AttributeOverride(
                storage_factory.StorageFactory,
                "CreateStorageWriter",
                staticmethod(lambda unused_format: storage_writer),
            ),
            _AttributeOverride(test_tool, "_ProcessSource", _RaiseKeyboardInterrupt),
            self.assertLogs("cli", level="ERROR") as log_context,
        ):
            with self.assertRaises(KeyboardInterrupt):
                test_tool.ExtractEventsFromSources()
        self.assertEqual(storage_writer.close_count, 1)
        self.assertTrue(
            any("Unable to close storage writer" in msg for msg in log_context.output)
        )

        # Close OSError on the normal path is wrapped as a storage write error.
        def _ReturnStatus(unused_session, unused_writer):
            return processing_status.ProcessingStatus()

        storage_writer = _TestStorageWriter(close_error=OSError("flush failed"))
        with (
            _AttributeOverride(test_tool, "_CheckStorageFile", _NoOp),
            _AttributeOverride(test_tool, "ScanSource", _NoOp),
            _AttributeOverride(
                storage_factory.StorageFactory,
                "CreateStorageWriter",
                staticmethod(lambda unused_format: storage_writer),
            ),
            _AttributeOverride(test_tool, "_ProcessSource", _ReturnStatus),
        ):
            with self.assertRaisesRegex(
                OSError, "Unable to write to storage with error: flush failed"
            ):
                test_tool.ExtractEventsFromSources()
        self.assertEqual(storage_writer.close_count, 1)

    def testListArchiveTypesAndLanguageTags(self):
        """Tests ListArchiveTypes and ListLanguageTags functions."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = extraction_tool.ExtractionTool(output_writer=output_writer)

        test_tool.ListArchiveTypes()
        output = output_writer.ReadOutput()
        self.assertIn("Archive and storage media image types", output)
        self.assertIn("zip", output)

        test_tool.ListLanguageTags()
        output = output_writer.ReadOutput()
        self.assertIn("Language tags", output)
        self.assertIn("en : English", output)


if __name__ == "__main__":
    unittest.main()
