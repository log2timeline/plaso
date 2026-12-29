#!/usr/bin/env python3
"""Tests for the CLI tool options mix-ins."""

import io
import os
import sys
import unittest

from plaso.cli import tool_options
from plaso.cli import tools
from plaso.lib import errors
from plaso.output import manager as output_manager

from tests import test_lib as shared_test_lib
from tests.cli import test_lib


class TestToolWithAnalysisPluginOptions(
    tools.CLITool, tool_options.AnalysisPluginOptions
):
    """Tool to test the analysis plugin options."""

    def __init__(self, input_reader=None, output_writer=None):
        """Initializes the CLI tool object.

        Args:
          input_reader (Optional[InputReader]): input reader, where None indicates
              that the stdin input reader should be used.
          output_writer (Optional[OutputWriter]): output writer, where None
              indicates that the stdout output writer should be used.
        """
        super().__init__(input_reader=input_reader, output_writer=output_writer)
        self._analysis_plugins = None


class AnalysisPluginOptionsTest(test_lib.CLIToolTestCase):
    """Tests for the analysis plugin options."""

    # pylint: disable=protected-access

    def testCreateAnalysisPlugins(self):
        """Tests the _CreateAnalysisPlugins function."""
        test_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_file_path)

        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = TestToolWithAnalysisPluginOptions(output_writer=output_writer)

        options = test_lib.TestOptions()
        options.tagging_file = test_file_path

        test_tool._analysis_plugins = "tagging"
        plugins = test_tool._CreateAnalysisPlugins(options)
        self.assertIn("tagging", plugins.keys())

        test_tool._analysis_plugins = "bogus"
        plugins = test_tool._CreateAnalysisPlugins(options)
        self.assertEqual(plugins, {})

        test_tool._analysis_plugins = ""
        plugins = test_tool._CreateAnalysisPlugins(options)
        self.assertEqual(plugins, {})

    def testListAnalysisPlugins(self):
        """Tests the ListAnalysisPlugins function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = TestToolWithAnalysisPluginOptions(output_writer=output_writer)

        test_tool.ListAnalysisPlugins()

        output = output_writer.ReadOutput()

        number_of_tables = 0
        lines = []
        for line in output.split("\n"):
            line = line.strip()
            lines.append(line)

            if line.startswith("*****") and line.endswith("*****"):
                number_of_tables += 1

        self.assertIn("Analysis Plugins", lines[1])

        lines = frozenset(lines)

        self.assertEqual(number_of_tables, 1)

        expected_line = "browser_search : Analyze browser search entries from events."
        self.assertIn(expected_line, lines)


class TestToolWithHashersOptions(tools.CLITool, tool_options.HashersOptions):
    """Tool to test the hashers options."""


class HashersOptionsTest(test_lib.CLIToolTestCase):
    """Tests for the hashers options."""

    def testListHashers(self):
        """Tests the ListHashers function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = TestToolWithHashersOptions(output_writer=output_writer)

        test_tool.ListHashers()

        output = output_writer.ReadOutput()

        number_of_tables = 0
        lines = []
        for line in output.split("\n"):
            line = line.strip()
            lines.append(line)

            if line.startswith("*****") and line.endswith("*****"):
                number_of_tables += 1

        self.assertIn("Hashers", lines[1])

        lines = frozenset(lines)

        self.assertEqual(number_of_tables, 1)

        expected_line = "md5 : Calculates an MD5 digest hash over input data."
        self.assertIn(expected_line, lines)


class TestToolWithOutputModuleOptions(tools.CLITool, tool_options.OutputModuleOptions):
    """Tool to test the output module options."""


class TestToolWithRecordedWarnings(TestToolWithOutputModuleOptions):
    """Tool to test output module options while recording user warnings."""

    def __init__(self, input_reader=None, output_writer=None):
        """Initializes the CLI tool object.

        Args:
          input_reader (Optional[InputReader]): input reader, where None indicates
              that the stdin input reader should be used.
          output_writer (Optional[OutputWriter]): output writer, where None
              indicates that the stdout output writer should be used.
        """
        super().__init__(input_reader=input_reader, output_writer=output_writer)
        self.warnings = []

    def _PrintUserWarning(self, warning_text):
        """Records a user warning.

        Args:
          warning_text (str): text used to warn the user.
        """
        self.warnings.append(warning_text)
        self._has_user_warning = True


class _TestDisabledOutputModule:
    """Test disabled output module."""

    NAME = "fake_disabled"
    DESCRIPTION = "Fake disabled output module."


class _TestMissingParametersOutputModule:
    """Test output module that reports missing parameters."""

    NAME = "test_missing_parameters"
    DESCRIPTION = "Test output module with missing parameters."
    WRITES_OUTPUT_FILE = False

    def GetMissingArguments(self):
        """Retrieves missing output module arguments.

        Returns:
          list[str]: names of missing arguments.
        """
        return ["param1", "param2"]

    def Open(self, **unused_kwargs):
        """Opens the output module."""
        return


class _TestFailingOpenOutputModule:
    """Test output module whose Open method raises OSError."""

    NAME = "test_failing_open"
    DESCRIPTION = "Test output module that fails to open."
    SUPPORTS_ADDITIONAL_FIELDS = False
    SUPPORTS_CUSTOM_FIELDS = False
    WRITES_OUTPUT_FILE = True

    def GetMissingArguments(self):
        """Retrieves missing output module arguments.

        Returns:
          list[str]: names of missing arguments.
        """
        return []

    def Open(self, **unused_kwargs):
        """Opens the output module.

        Raises:
          OSError: always.
        """
        raise OSError("Unable to open output path.")


class OutputModuleOptionsTest(test_lib.CLIToolTestCase):
    """Tests for the output module options."""

    # pylint: disable=protected-access

    _PYTHON3_13_OR_LATER = sys.version_info[0:2] >= (3, 13)

    if _PYTHON3_13_OR_LATER:
        _EXPECTED_OUTPUT_TIME_ZONE_OPTION = f"""\
usage: tool_options.py [--additional_fields ADDITIONAL_FIELDS]
                       [--custom_fields CUSTOM_FIELDS]
                       [--custom_formatter_definitions PATH] [--dynamic_time]
                       [--output_fallback_hostname] [--output_fallback_path]
                       [--output_time_zone TIME_ZONE]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --additional_fields, --additional-fields ADDITIONAL_FIELDS
                        Defines additional fields to be included in the output
                        besides the default fields. Multiple additional field
                        names can be defined as a list of comma separated
                        values. Output formats that support additional fields
                        are: dynamic, opensearch and xlsx.
  --custom_fields, --custom-fields CUSTOM_FIELDS
                        Defines custom fields to be included in the output
                        besides the default fields. A custom field is defined
                        as "name:value". Multiple custom field names can be
                        defined as list of comma separated values. Note that
                        regular fields will are favored above custom fields
                        with same name. Output formats that support this are:
                        dynamic, opensearch and xlsx.
  --custom_formatter_definitions, --custom-formatter-definitions PATH
                        Path to a file containing custom event formatter
                        definitions, which is a .yaml file. Custom event
                        formatter definitions can be used to customize event
                        messages and override the built-in event formatter
                        definitions.
  --dynamic_time, --dynamic-time
                        Indicate that the output should use dynamic time.
                        Output formats that support dynamic time are: dynamic
  --output_fallback_hostname, --output-fallback-hostname
                        Indicate that the output should use the hostname value
                        derived by pre-processing as fallback for the hostname
                        output field
  --output_fallback_path, --output-fallback-path
                        Indicate that the output should use the event data
                        stream path specification value as fallback for the
                        filename and inode output fields
  --output_time_zone, --output-time-zone TIME_ZONE
                        time zone of date and time values written to the
                        output, if supported by the output format. Use "list"
                        to see a list of available time zones. Output formats
                        that support an output time zone are: dynamic, l2tcsv,
                        l2ttln, tln and xlsx.
"""
    else:
        _EXPECTED_OUTPUT_TIME_ZONE_OPTION = f"""\
usage: tool_options.py [--additional_fields ADDITIONAL_FIELDS]
                       [--custom_fields CUSTOM_FIELDS]
                       [--custom_formatter_definitions PATH] [--dynamic_time]
                       [--output_fallback_hostname] [--output_fallback_path]
                       [--output_time_zone TIME_ZONE]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --additional_fields ADDITIONAL_FIELDS, --additional-fields ADDITIONAL_FIELDS
                        Defines additional fields to be included in the output
                        besides the default fields. Multiple additional field
                        names can be defined as a list of comma separated
                        values. Output formats that support additional fields
                        are: dynamic, opensearch and xlsx.
  --custom_fields CUSTOM_FIELDS, --custom-fields CUSTOM_FIELDS
                        Defines custom fields to be included in the output
                        besides the default fields. A custom field is defined
                        as "name:value". Multiple custom field names can be
                        defined as list of comma separated values. Note that
                        regular fields will are favored above custom fields
                        with same name. Output formats that support this are:
                        dynamic, opensearch and xlsx.
  --custom_formatter_definitions PATH, --custom-formatter-definitions PATH
                        Path to a file containing custom event formatter
                        definitions, which is a .yaml file. Custom event
                        formatter definitions can be used to customize event
                        messages and override the built-in event formatter
                        definitions.
  --dynamic_time, --dynamic-time
                        Indicate that the output should use dynamic time.
                        Output formats that support dynamic time are: dynamic
  --output_fallback_hostname, --output-fallback-hostname
                        Indicate that the output should use the hostname value
                        derived by pre-processing as fallback for the hostname
                        output field
  --output_fallback_path, --output-fallback-path
                        Indicate that the output should use the event data
                        stream path specification value as fallback for the
                        filename and inode output fields
  --output_time_zone TIME_ZONE, --output-time-zone TIME_ZONE
                        time zone of date and time values written to the
                        output, if supported by the output format. Use "list"
                        to see a list of available time zones. Output formats
                        that support an output time zone are: dynamic, l2tcsv,
                        l2ttln, tln and xlsx.
"""

    def testGetOutputModulesInformation(self):
        """Tests the _GetOutputModulesInformation function."""
        test_tool = TestToolWithOutputModuleOptions()
        modules_info = test_tool._GetOutputModulesInformation()

        self.assertIsNotNone(modules_info)

        available_module_names = [name for name, _ in modules_info]
        self.assertIn("dynamic", available_module_names)
        self.assertIn("json", available_module_names)

    def testCreateOutputModuleWarningsAndUnattended(self):
        """Tests _CreateOutputModule warnings and unattended missing parameters."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = TestToolWithRecordedWarnings(output_writer=output_writer)

        # Deprecated output format warning.
        test_tool._output_format = "l2tcsv"
        with shared_test_lib.TempDirectory() as temp_directory:
            test_tool._output_filename = os.path.join(temp_directory, "out.csv")
            options = test_lib.TestOptions()
            output_module = test_tool._CreateOutputModule(options)
            output_module.Close()
            self.assertEqual(len(test_tool.warnings), 1)

        # Unsupported additional and custom fields warnings on null output module.
        test_tool = TestToolWithRecordedWarnings(output_writer=output_writer)
        test_tool._output_format = "null"
        test_tool._output_additional_fields = ["extra_field"]
        test_tool._output_custom_fields = [("custom_key", "custom_value")]
        output_module = test_tool._CreateOutputModule(test_lib.TestOptions())
        output_module.Close()
        self.assertEqual(len(test_tool.warnings), 2)

        # Missing parameters in unattended mode raises BadConfigOption.
        test_tool = TestToolWithOutputModuleOptions(output_writer=output_writer)
        test_tool._output_format = _TestMissingParametersOutputModule.NAME
        test_tool._unattended_mode = True
        output_manager.OutputManager.RegisterOutput(_TestMissingParametersOutputModule)
        try:
            with self.assertRaisesRegex(
                errors.BadConfigOption, "missing parameters: param1, param2"
            ):
                test_tool._CreateOutputModule(test_lib.TestOptions())
        finally:
            output_manager.OutputManager.DeregisterOutput(
                _TestMissingParametersOutputModule
            )

        # OSError from Open() raises BadConfigOption.
        test_tool = TestToolWithOutputModuleOptions(output_writer=output_writer)
        test_tool._output_format = _TestFailingOpenOutputModule.NAME
        test_tool._output_filename = "/nonexistent/output.txt"
        output_manager.OutputManager.RegisterOutput(_TestFailingOpenOutputModule)
        try:
            with self.assertRaisesRegex(
                errors.BadConfigOption, "Unable to open output module"
            ):
                test_tool._CreateOutputModule(test_lib.TestOptions())
        finally:
            output_manager.OutputManager.DeregisterOutput(_TestFailingOpenOutputModule)

    def testParseOutputOptions(self):
        """Tests the _ParseOutputOptions function."""
        test_tool = TestToolWithOutputModuleOptions()

        options = test_lib.TestOptions()

        test_tool._ParseOutputOptions(options)
        self.assertFalse(test_tool._output_dynamic_time)
        self.assertIsNone(test_tool._output_time_zone)

        options.output_time_zone = "list"
        test_tool._ParseOutputOptions(options)
        self.assertFalse(test_tool._output_dynamic_time)
        self.assertIsNone(test_tool._output_time_zone)

        options.output_time_zone = "CET"
        test_tool._ParseOutputOptions(options)
        self.assertFalse(test_tool._output_dynamic_time)
        self.assertEqual(test_tool._output_time_zone, "CET")

        # Unknown time zone raises BadConfigOption.
        options.output_time_zone = "Bogus/Timezone"
        with self.assertRaises(errors.BadConfigOption):
            test_tool._ParseOutputOptions(options)

        # Additional and custom fields.
        options = test_lib.TestOptions()
        options.additional_fields = "field1,field2"
        options.custom_fields = "key1:val1,key2:val2"
        test_tool = TestToolWithOutputModuleOptions()
        test_tool._ParseOutputOptions(options)
        self.assertEqual(test_tool._output_additional_fields, ["field1", "field2"])
        self.assertEqual(
            test_tool._output_custom_fields, [("key1", "val1"), ("key2", "val2")]
        )

        # Invalid custom field format raises BadConfigOption.
        options = test_lib.TestOptions()
        options.custom_fields = "invalid_field"
        with self.assertRaises(errors.BadConfigOption):
            test_tool._ParseOutputOptions(options)

        # Non-existent custom formatter definitions path raises BadConfigOption.
        options = test_lib.TestOptions()
        options.custom_formatter_definitions_path = "/nonexistent/formatters.yaml"
        with self.assertRaises(errors.BadConfigOption):
            test_tool._ParseOutputOptions(options)

        # Valid custom formatter definitions file.
        formatter_yaml = (
            "type: 'conditional'\n"
            "data_type: 'test:custom:event'\n"
            "message:\n"
            "- '{display_name}'\n"
            "short_message:\n"
            "- '{filename}'\n"
            "short_source: 'TEST'\n"
            "source: 'Test Source'\n"
        )
        with shared_test_lib.TempDirectory() as temp_directory:
            formatter_path = os.path.join(temp_directory, "formatters.yaml")
            with open(formatter_path, "w", encoding="utf-8") as file_object:
                file_object.write(formatter_yaml)

            options = test_lib.TestOptions()
            options.custom_formatter_definitions_path = formatter_path
            test_tool = TestToolWithOutputModuleOptions()
            test_tool._ParseOutputOptions(options)
            self.assertEqual(test_tool._output_custom_formatters_path, formatter_path)

            bad_formatter_path = os.path.join(temp_directory, "bad_formatters.yaml")
            with open(bad_formatter_path, "wt", encoding="utf-8") as file_object:
                file_object.write("type: bogus\ndata_type: test:bad\n")

            bad_options = test_lib.TestOptions()
            bad_options.custom_formatter_definitions_path = bad_formatter_path
            with self.assertRaises(errors.BadConfigOption):
                test_tool._ParseOutputOptions(bad_options)

    def testAddOutputOptions(self):
        """Tests the AddOutputOptions function."""
        argument_parser = self._GetTestArgumentParser("tool_options.py")

        test_tool = TestToolWithOutputModuleOptions()
        test_tool.AddOutputOptions(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_OUTPUT_TIME_ZONE_OPTION)

    def testListOutputModules(self):
        """Tests the ListOutputModules function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = TestToolWithOutputModuleOptions(output_writer=output_writer)

        test_tool.ListOutputModules()

        output = output_writer.ReadOutput()

        number_of_tables = 0
        lines = []
        for line in output.split("\n"):
            line = line.strip()
            lines.append(line)

            if line.startswith("*****") and line.endswith("*****"):
                number_of_tables += 1

        self.assertIn("Output Modules", lines[1])

        lines = frozenset(lines)
        disabled_outputs = list(output_manager.OutputManager.GetDisabledOutputClasses())
        enabled_outputs = list(output_manager.OutputManager.GetOutputClasses())

        expected_number_of_tables = 0
        if disabled_outputs:
            expected_number_of_tables += 1
        if enabled_outputs:
            expected_number_of_tables += 1

        self.assertEqual(number_of_tables, expected_number_of_tables)
        expected_line = 'rawpy : native (or "raw") Python output.'
        self.assertIn(expected_line, lines)

        # Test ListOutputModules when disabled output classes are present.
        output_manager.OutputManager.RegisterOutput(
            _TestDisabledOutputModule, disabled=True
        )
        try:
            test_tool.ListOutputModules()
        finally:
            output_manager.OutputManager.DeregisterOutput(_TestDisabledOutputModule)

        output = output_writer.ReadOutput()
        self.assertIn("Disabled Output Modules", output)
        self.assertIn("fake_disabled : Fake disabled output module.", output)

    def testPromptUserForMissingOutputModuleParametersEOFAndStrip(self):
        """Tests _PromptUserForMissingOutputModuleParameters EOF and stripping."""
        eof_reader = tools.FileObjectInputReader(io.BytesIO(b""))
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = TestToolWithOutputModuleOptions(
            input_reader=eof_reader, output_writer=output_writer
        )
        options = test_lib.TestOptions()
        with self.assertRaises(errors.UserAbort):
            test_tool._PromptUserForMissingOutputModuleParameters(
                options, ["index_name"]
            )

        value_reader = tools.FileObjectInputReader(io.BytesIO(b"  my_index \n"))
        test_tool = TestToolWithOutputModuleOptions(
            input_reader=value_reader, output_writer=output_writer
        )
        test_tool._PromptUserForMissingOutputModuleParameters(options, ["index_name"])
        self.assertEqual(getattr(options, "index_name", None), "my_index")


class TestToolWithProfilingOptions(tools.CLITool, tool_options.ProfilingOptions):
    """Tool to test the profiling options."""


class ProfilingOptionsTest(test_lib.CLIToolTestCase):
    """Tests for the profiling options."""

    # pylint: disable=protected-access

    _EXPECTED_OUTPUT = """\

********************************** Profilers ***********************************
         Name : Description
--------------------------------------------------------------------------------
    analyzers : Profile CPU time of analyzers, like hashing
format_checks : Profile CPU time per format check
       memory : Profile memory usage over time
      parsers : Profile CPU time per parser
   processing : Profile CPU time of processing phases
  serializers : Profile CPU time of serialization
      storage : Profile storage reads and writes
   task_queue : Profile task queue status (multi-processing only)
        tasks : Profile the status of tasks (multi-processing only)
--------------------------------------------------------------------------------
"""

    def testListProfilers(self):
        """Tests the ListProfilers function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = TestToolWithProfilingOptions(output_writer=output_writer)

        test_tool.ListProfilers()

        output = output_writer.ReadOutput()
        self.assertEqual(output, self._EXPECTED_OUTPUT)


class TestToolWithStorageFileOptions(tools.CLITool, tool_options.StorageFileOptions):
    """Tool to test the storage file options."""


class StorageFileOptionsTest(test_lib.CLIToolTestCase):
    """Tests for the storage file options."""

    # pylint: disable=protected-access

    def testCheckExistingStorageFile(self):
        """Tests the _CheckExistingStorageFile function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tool = TestToolWithStorageFileOptions()
        test_tool._CheckExistingStorageFile(test_file_path, check_readable_only=True)

        with shared_test_lib.TempDirectory() as temp_directory:
            text_file_path = os.path.join(temp_directory, "text.plaso")
            with open(text_file_path, "wb") as file_object:
                file_object.write(b"This is not a storage file.")

            for storage_file_path, expected_error in (
                (None, "Missing storage file option"),
                (os.path.join(temp_directory, "bogus.plaso"), "No such storage file"),
                (temp_directory, "is not a file"),
                (text_file_path, "with error: .*file is not a database"),
            ):
                with self.subTest(storage_file_path=storage_file_path):
                    with self.assertRaisesRegex(errors.BadConfigOption, expected_error):
                        test_tool._CheckExistingStorageFile(
                            storage_file_path, check_readable_only=True
                        )


if __name__ == "__main__":
    unittest.main()
