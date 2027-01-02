#!/usr/bin/env python3
"""Tests for the psort CLI tool."""

import argparse
import contextlib
import io
import os
import shutil
import sys
import unittest

try:
    import resource
except ImportError:
    resource = None

from plaso.analysis import virustotal
from plaso.cli import psort_tool
from plaso.cli import views
from plaso.cli.helpers import interface as helpers_interface
from plaso.cli.helpers import manager as helpers_manager
from plaso.lib import errors
from plaso.lib import loggers
from plaso.output import dynamic
from plaso.output import manager as output_manager
from plaso.storage import factory as storage_factory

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
        """Returns zero containers."""
        return 0


class _InterruptingOutputEngine:
    """Output engine whose ExportEvents method raises KeyboardInterrupt."""

    def SetStatusUpdateInterval(self, unused_interval):
        """Accepts status update interval."""
        return

    def ExportEvents(self, *unused_args, **unused_kwargs):
        """Raises KeyboardInterrupt."""
        raise KeyboardInterrupt()


class _FailingStorageFile:
    """Storage file stub whose Open method raises OSError."""

    def Open(self, **unused_kwargs):
        """Raises OSError when opened.

        Raises:
          OSError: always raised to simulate an open failure.
        """
        raise OSError("cannot open")


class TestInputReader:
    """Test input reader."""

    def __init__(self):
        """Initialize the reader."""
        super().__init__()
        self.read_called = False

    def Read(self):
        """Reads test input."""
        self.read_called = True
        return "foobar"


class TestOutputModuleArgumentHelper(helpers_interface.ArgumentsHelper):
    """Test argument helper for the test output module."""

    NAME = "test_missing"

    @classmethod
    def AddArguments(cls, argument_group):
        """Adds arguments for testing."""
        return

    @classmethod
    def ParseOptions(cls, options, output_module):  # pylint: disable=arguments-renamed
        """Provide a test parse options section."""
        if not isinstance(output_module, TestOutputModuleMissingParameters):
            raise errors.BadConfigObject(
                (
                    "Output module is not an instance of "
                    "TestOutputModuleMissingParameters"
                )
            )

        missing = getattr(options, "missing", None)
        if missing:
            output_module.SetMissingValue("missing", missing)

        parameters = getattr(options, "parameters", None)
        if parameters:
            output_module.SetMissingValue("parameters", parameters)


class TestOutputModuleMissingParameters(dynamic.DynamicOutputModule):
    """Test output module that is missing some parameters."""

    NAME = "test_missing"

    # For test purpose assign these as class attributes.
    missing = None
    parameters = None

    def GetMissingArguments(self):
        """Return a list of missing parameters."""
        missing_parameters = []
        if self.missing is None:
            missing_parameters.append("missing")

        if self.parameters is None:
            missing_parameters.append("parameters")

        return missing_parameters

    @classmethod
    def SetMissingValue(cls, attribute, value):
        """Set missing value."""
        setattr(cls, attribute, value)


class PsortToolTest(test_lib.CLIToolTestCase):
    """Tests for the psort tool."""

    # pylint: disable=protected-access
    _PYTHON3_13_OR_LATER = sys.version_info[0:2] >= (3, 13)

    if resource is None:
        if _PYTHON3_13_OR_LATER:
            _EXPECTED_PROCESSING_OPTIONS = f"""\
usage: psort_test.py [--temporary_directory DIRECTORY]
                     [--worker_memory_limit SIZE] [--worker_timeout MINUTES]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --temporary_directory, --temporary-directory DIRECTORY
                        Path to the directory that should be used to store
                        temporary files created during processing.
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
"""
        else:
            _EXPECTED_PROCESSING_OPTIONS = f"""\
usage: psort_test.py [--temporary_directory DIRECTORY]
                     [--worker_memory_limit SIZE] [--worker_timeout MINUTES]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --temporary_directory DIRECTORY, --temporary-directory DIRECTORY
                        Path to the directory that should be used to store
                        temporary files created during processing.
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
"""
    else:
        if _PYTHON3_13_OR_LATER:
            _EXPECTED_PROCESSING_OPTIONS = f"""\
usage: psort_test.py [--process_memory_limit SIZE]
                     [--temporary_directory DIRECTORY]
                     [--worker_memory_limit SIZE] [--worker_timeout MINUTES]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --process_memory_limit, --process-memory-limit SIZE
                        Maximum amount of memory (data segment) a process is
                        allowed to allocate in bytes, where 0 represents no
                        limit. The default limit is 4294967296 (4 GiB). This
                        applies to both the main (foreman) process and the
                        worker processes. This limit is enforced by the
                        operating system and will supersede the worker memory
                        limit (--worker_memory_limit).
  --temporary_directory, --temporary-directory DIRECTORY
                        Path to the directory that should be used to store
                        temporary files created during processing.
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
"""
        else:
            _EXPECTED_PROCESSING_OPTIONS = f"""\
usage: psort_test.py [--process_memory_limit SIZE]
                     [--temporary_directory DIRECTORY]
                     [--worker_memory_limit SIZE] [--worker_timeout MINUTES]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --process_memory_limit SIZE, --process-memory-limit SIZE
                        Maximum amount of memory (data segment) a process is
                        allowed to allocate in bytes, where 0 represents no
                        limit. The default limit is 4294967296 (4 GiB). This
                        applies to both the main (foreman) process and the
                        worker processes. This limit is enforced by the
                        operating system and will supersede the worker memory
                        limit (--worker_memory_limit).
  --temporary_directory DIRECTORY, --temporary-directory DIRECTORY
                        Path to the directory that should be used to store
                        temporary files created during processing.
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
"""

    def testCreateOutputModule(self):
        """Tests the _CreateOutputModule function."""
        test_tool = psort_tool.PsortTool()

        options = test_lib.TestOptions()

        test_tool._output_format = "null"
        output_module = test_tool._CreateOutputModule(options)
        self.assertIsNotNone(output_module)
        self.assertEqual(output_module.NAME, "null")

        test_tool._output_format = "bogus"
        with self.assertRaises(RuntimeError):
            test_tool._CreateOutputModule(options)

        test_tool._output_format = "dynamic"
        with self.assertRaises(errors.BadConfigOption):
            test_tool._CreateOutputModule(options)

        test_tool._output_filename = self._GetTestFilePath(["psort_test.plaso"])
        with self.assertRaises(errors.BadConfigOption):
            test_tool._CreateOutputModule(options)

    def testParseInformationalOptions(self):
        """Tests the _ParseInformationalOptions function."""
        test_tool = psort_tool.PsortTool()

        options = test_lib.TestOptions()
        options.quiet = True
        options.status_view_interval = 2.0
        options.status_view_mode = "linear"

        test_tool._ParseInformationalOptions(options)
        self.assertTrue(test_tool._quiet_mode)
        self.assertEqual(test_tool._status_view_interval, 2.0)
        self.assertEqual(test_tool._status_view_mode, "linear")

        options.status_view_interval = 0.0

        with self.assertRaises(errors.BadConfigOption):
            test_tool._ParseInformationalOptions(options)

    def testParseProcessingOptions(self):
        """Tests the _ParseProcessingOptions function."""
        test_tool = psort_tool.PsortTool()

        options = test_lib.TestOptions()

        test_tool._ParseProcessingOptions(options)
        self.assertIsNone(test_tool._worker_memory_limit)
        self.assertIsNone(test_tool._worker_timeout)

        options.worker_memory_limit = 1024
        options.worker_timeout = 2.5

        test_tool._ParseProcessingOptions(options)
        self.assertEqual(test_tool._worker_memory_limit, 1024)
        self.assertEqual(test_tool._worker_timeout, 2.5)

        options.worker_memory_limit = -1

        with self.assertRaises(errors.BadConfigOption):
            test_tool._ParseProcessingOptions(options)

        options.worker_memory_limit = 0
        options.worker_timeout = 0.0

        with self.assertRaises(errors.BadConfigOption):
            test_tool._ParseProcessingOptions(options)

    def testAddProcessingOptions(self):
        """Tests the AddProcessingOptions function."""
        argument_parser = self._GetTestArgumentParser("psort_test.py")

        test_tool = psort_tool.PsortTool()
        test_tool.AddProcessingOptions(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_PROCESSING_OPTIONS)

    def testListLanguageTags(self):
        """Tests the ListLanguageTags function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psort_tool.PsortTool(output_writer=output_writer)

        test_tool.ListLanguageTags()

        output = output_writer.ReadOutput()

        number_of_tables = 0
        lines = []
        for line in output.split("\n"):
            line = line.strip()
            lines.append(line)

            if line.startswith("*****") and line.endswith("*****"):
                number_of_tables += 1

        self.assertIn("Language tags", lines[1])

        lines = frozenset(lines)

        self.assertEqual(number_of_tables, 1)

        expected_line = "en : English"
        self.assertIn(expected_line, lines)

    def testParseArguments(self):
        """Tests the ParseArguments function."""
        # Disable terminal colors otherwise the test fails due argparse using colors.
        os.environ["NO_COLOR"] = "1"

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psort_tool.PsortTool(output_writer=output_writer)

        result = test_tool.ParseArguments([])
        self.assertFalse(result)

        output = output_writer.ReadOutput()
        self.assertTrue(output.startswith("ERROR: Missing storage file option.\n"))

        result = test_tool.ParseArguments(["-o", "null"])
        self.assertFalse(result)

        output = output_writer.ReadOutput()
        self.assertTrue(output.startswith("ERROR: Missing storage file option.\n"))

        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        result = test_tool.ParseArguments([test_file_path])
        self.assertFalse(result)

        output = output_writer.ReadOutput()
        self.assertTrue(
            output.startswith(
                "ERROR: Output format: dynamic requires an output file\n\nusage: "
            )
        )

        result = test_tool.ParseArguments(
            ["-o", "null", "--worker_timeout", "0", test_file_path]
        )
        self.assertFalse(result)

        output = output_writer.ReadOutput()
        self.assertTrue(output.startswith("ERROR: Invalid worker timeout: 0.000000"))

        # Test UnicodeEncodeError while parsing arguments.
        def _RaiseUnicodeEncodeError(unused_self, unused_args=None):
            raise UnicodeEncodeError("ascii", "", 0, 1, "encoding error")

        with _AttributeOverride(
            argparse.ArgumentParser, "parse_args", _RaiseUnicodeEncodeError
        ):
            result = test_tool.ParseArguments(["--help"])
        self.assertFalse(result)
        output = output_writer.ReadOutput()
        self.assertIn("usage:", output)

        # Test successful ParseArguments with ASCII preferred encoding warning.
        test_tool = psort_tool.PsortTool(output_writer=output_writer)
        test_tool.preferred_encoding = "ascii"
        warnings_printed = []
        wait_calls = []

        with (
            _AttributeOverride(test_tool, "_PrintUserWarning", warnings_printed.append),
            _AttributeOverride(
                test_tool, "_WaitUserWarning", lambda: wait_calls.append(True)
            ),
        ):
            result = test_tool.ParseArguments(["--analysis", "list", "--use-markdown"])
        self.assertTrue(result)
        self.assertTrue(test_tool.list_analysis_plugins)
        self.assertEqual(
            test_tool._views_format_type, views.ViewsFactory.FORMAT_TYPE_MARKDOWN
        )
        self.assertEqual(len(warnings_printed), 1)
        self.assertEqual(len(wait_calls), 1)

    def testParseArgumentsWithRedactedSecrets(self):
        """Tests the ParseArguments function with redacted secrets."""
        # pylint: disable=protected-access
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        for redact_arguments, api_key, in_log_file in (
            ([], "secret1", False),
            (["--redact_secrets"], "<redacted>", True),
            (["--redact_secrets", "--quiet"], "<redacted>", False),
        ):
            output_writer = test_lib.TestOutputWriter(encoding="utf-8")
            test_tool = psort_tool.PsortTool(output_writer=output_writer)

            with shared_test_lib.TempDirectory() as temp_directory:
                log_file_path = os.path.join(temp_directory, "psort.log")
                arguments = redact_arguments + [
                    "--logfile",
                    log_file_path,
                    "-o",
                    "null",
                    "--analysis",
                    "virustotal",
                    "--virustotal_api_key",
                    "secret1",
                    test_file_path,
                ]
                error_output = io.StringIO()

                original_argv = sys.argv
                sys.argv = ["psort.py"] + arguments
                try:
                    with (
                        contextlib.redirect_stderr(error_output),
                        _AttributeOverride(
                            virustotal.VirusTotalAnalysisPlugin,
                            "TestConnection",
                            lambda unused_self: True,
                        ),
                    ):
                        result = test_tool.ParseArguments(arguments)
                finally:
                    sys.argv = original_argv
                    # Close the log file before the directory is removed.
                    loggers.ConfigureLogging()

                with open(log_file_path, encoding="utf-8") as file_object:
                    log_data = file_object.read()

            self.assertTrue(result)

            arguments[arguments.index("secret1")] = api_key
            self.assertEqual(
                test_tool._command_line_arguments, " ".join(["psort.py"] + arguments)
            )
            self.assertEqual("Redacted the values" in log_data, in_log_file)
            self.assertNotIn("Redacted the values", error_output.getvalue())

    def testCheckStorageFile(self):
        """Tests the _CheckStorageFile function."""
        test_tool = psort_tool.PsortTool()
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        with shared_test_lib.TempDirectory() as temp_directory:
            with self.assertRaises(errors.BadConfigOption):
                test_tool._CheckStorageFile(temp_directory)

        with _AttributeOverride(os, "access", lambda unused_path, unused_mode: False):
            with self.assertRaises(errors.BadConfigOption):
                test_tool._CheckStorageFile(test_file_path, check_readable_only=False)

        with _AttributeOverride(
            storage_factory.StorageFactory,
            "CreateStorageFile",
            staticmethod(lambda unused_format: None),
        ):
            with self.assertRaises(errors.BadConfigOption):
                test_tool._CheckStorageFile(test_file_path, check_readable_only=True)

        failing_storage_file = _FailingStorageFile()
        with _AttributeOverride(
            storage_factory.StorageFactory,
            "CreateStorageFile",
            staticmethod(lambda unused_format: failing_storage_file),
        ):
            with self.assertRaises(errors.BadConfigOption):
                test_tool._CheckStorageFile(test_file_path, check_readable_only=True)

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        output_writer = test_lib.TestBinaryOutputWriter(encoding="utf-8")
        test_tool = psort_tool.PsortTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.output_format = "null"
        options.status_view_interval = 0.5
        options.storage_file = self._GetTestFilePath(["psort_test.plaso"])

        test_tool.ParseOptions(options)

        options = test_lib.TestOptions()
        options.status_view_interval = 0.5

        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

        options = test_lib.TestOptions()
        options.status_view_interval = 0.5
        options.storage_file = self._GetTestFilePath(["psort_test.plaso"])

        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

        options = test_lib.TestOptions()
        options.analysis_plugins = "list"

        test_tool.ParseOptions(options)
        self.assertTrue(test_tool.list_analysis_plugins)
        self.assertFalse(test_tool.list_output_modules)

        options = test_lib.TestOptions()
        options.output_format = "list"

        test_tool.ParseOptions(options)
        self.assertFalse(test_tool.list_analysis_plugins)
        self.assertTrue(test_tool.list_output_modules)

        options = test_lib.TestOptions()
        options.output_format = "null"
        options.status_view_interval = 0.5
        options.storage_file = self._GetTestFilePath(["bogus.plaso"])

        with self.assertRaises(errors.BadConfigOption):
            test_tool.ParseOptions(options)

        # Test warning when data_location is not determined.
        test_tool = psort_tool.PsortTool(output_writer=output_writer)
        options = test_lib.TestOptions()
        options.output_format = "null"
        options.status_view_interval = 0.5
        options.storage_file = self._GetTestFilePath(["psort_test.plaso"])
        orig_parse = helpers_manager.ArgumentHelperManager.ParseOptions

        def _ParseOptionsWithoutDataLocation(opts, config_obj, names=None):
            if names == ["data_location"]:
                config_obj._data_location = None
                return
            orig_parse(opts, config_obj, names=names)

        with (
            _AttributeOverride(
                helpers_manager.ArgumentHelperManager,
                "ParseOptions",
                staticmethod(_ParseOptionsWithoutDataLocation),
            ),
            self.assertLogs("cli", level="WARNING") as log_context,
        ):
            test_tool.ParseOptions(options)
        self.assertTrue(
            any("data location" in message for message in log_context.output)
        )

    def testProcessStorageErrorsAnalysisAndQuiet(self):
        """Tests ProcessStorage error handling, analysis plugins, and quiet mode."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psort_tool.PsortTool(output_writer=output_writer)
        test_tool._storage_file_path = test_file_path

        with _AttributeOverride(
            storage_factory.StorageFactory,
            "CreateStorageReaderForFile",
            staticmethod(lambda unused_path: None),
        ):
            with self.assertRaises(errors.BadConfigOption):
                test_tool.ProcessStorage()

        test_tool._output_format = "null"
        test_tool._quiet_mode = True
        test_tool._analysis_plugins = {"tagging": object()}
        analyze_calls = []

        def _RecordAnalyzeEvents(session, configuration, status_update_callback=None):
            analyze_calls.append((session, configuration, status_update_callback))

        with _AttributeOverride(test_tool, "_AnalyzeEvents", _RecordAnalyzeEvents):
            test_tool.ProcessStorage()
        self.assertEqual(len(analyze_calls), 1)
        self.assertEqual(output_writer.ReadOutput(), "")

    def testProcessStorageWithUnsupportedStorageFile(self):
        """Tests the ProcessStorage function with an unsupported storage file."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = psort_tool.PsortTool(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.data_location = shared_test_lib.DATA_PATH
        options.output_format = "null"
        options.status_view_interval = 0.5

        with shared_test_lib.TempDirectory() as temp_directory:
            options.storage_file = os.path.join(temp_directory, "psort_test.plaso")
            shutil.copyfile(test_file_path, options.storage_file)

            test_tool.ParseOptions(options)

            with open(options.storage_file, "wb") as file_object:
                file_object.write(b"This is not a storage file.")

            with self.assertRaises(errors.BadConfigOption):
                test_tool.ProcessStorage()

    def testProcessStorageWithMissingParameters(self):
        """Tests the ProcessStorage function with parameters missing."""
        encoding = "utf-8"
        input_reader = TestInputReader()
        output_writer = test_lib.TestOutputWriter(encoding=encoding)
        test_tool = psort_tool.PsortTool(
            input_reader=input_reader, output_writer=output_writer
        )

        options = test_lib.TestOptions()
        options.data_location = shared_test_lib.DATA_PATH
        options.dynamic_time = True
        options.status_view_interval = 0.5
        options.storage_file = self._GetTestFilePath(["psort_test.plaso"])
        options.output_format = "test_missing"

        output_manager.OutputManager.RegisterOutput(TestOutputModuleMissingParameters)
        helpers_manager.ArgumentHelperManager.RegisterHelper(
            TestOutputModuleArgumentHelper
        )

        lines = []
        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file_name = os.path.join(temp_directory, "output.txt")
            options.write = temp_file_name

            test_tool.ParseOptions(options)
            test_tool.ProcessStorage()

            with io.open(temp_file_name, "rt", encoding=encoding) as file_object:
                lines = [line.strip() for line in file_object]

        self.assertTrue(input_reader.read_called)
        self.assertEqual(TestOutputModuleMissingParameters.missing, "foobar")
        self.assertEqual(TestOutputModuleMissingParameters.parameters, "foobar")

        expected_line = ",".join(
            [
                "2013-12-31T17:54:32+00:00",
                "Content Modification Time",
                "LOG",
                "Log File",
                "[/sbin/anacron  pid: 1234] Another one just like this (124 job run)",
                "text/syslog_traditional",
                "OS:/tmp/test/test_data/syslog/syslog",
                "-",
            ]
        )
        self.assertIn(expected_line, lines)

        output_manager.OutputManager.DeregisterOutput(TestOutputModuleMissingParameters)
        helpers_manager.ArgumentHelperManager.DeregisterHelper(
            TestOutputModuleArgumentHelper
        )

    def testCloseAndProcessStorageAbortCleanup(self):
        """Tests Close and ProcessStorage cleanup when interrupted."""
        test_tool = psort_tool.PsortTool()
        output_module = _FailingOutputModule()
        test_tool._output_module = output_module

        with self.assertRaises(OSError):
            test_tool.Close()
        self.assertIsNone(test_tool._output_module)
        self.assertEqual(output_module.close_count, 1)

        # ProcessStorage closes both reader and output module and preserves
        # KeyboardInterrupt even if both Close calls raise.
        test_tool = psort_tool.PsortTool()
        test_tool._output_format = "dynamic"
        test_tool._status_view_mode = "none"
        output_module = _FailingOutputModule()
        test_tool._output_module = output_module
        failing_reader = _FailingReader(fail_close=True)
        readers = iter([_FailingReader(fail_close=False), failing_reader])

        with (
            _AttributeOverride(
                test_tool,
                "_GetStorageReader",
                lambda: next(readers),
            ),
            _AttributeOverride(
                psort_tool.multi_output_engine,
                "OutputAndFormattingMultiProcessEngine",
                _InterruptingOutputEngine,
            ),
            self.assertLogs("cli", level="ERROR") as log_context,
        ):
            with self.assertRaises(KeyboardInterrupt):
                test_tool.ProcessStorage()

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
