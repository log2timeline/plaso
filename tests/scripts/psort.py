#!/usr/bin/env python3
"""Tests for the psort console script."""

import contextlib
import io
import unittest

from plaso.lib import errors
from plaso.scripts import psort

from tests import test_lib as shared_test_lib


class TestInputReader:
    """StdinInputReader test double."""


class TestPsortTool:
    """PsortTool test double.

    Attributes:
      called_list_methods (list[str]): names of list methods invoked.
      check_outdated_exception (Optional[BaseException]): exception raised by
          CheckOutDated.
      list_analysis_plugins (bool): True if analysis plugins should be listed.
      list_language_tags (bool): True if language tags should be listed.
      list_output_modules (bool): True if output modules should be listed.
      list_profilers (bool): True if profilers should be listed.
      list_time_zones (bool): True if time zones should be listed.
      parse_arguments_calls (list[list[str]]): arguments passed to
          ParseArguments.
      parse_arguments_result (bool): return value of ParseArguments.
      process_storage_calls (int): number of calls to ProcessStorage.
      process_storage_exception (Optional[BaseException]): exception raised by
          ProcessStorage.
      show_troubleshooting (bool): True if troubleshooting information should
          be shown.
      version_information (str): version information string returned by
          GetVersionInformation.
    """

    def __init__(self):
        """Initializes a PsortTool test double."""
        super().__init__()
        self.called_list_methods = []
        self.check_outdated_exception = None
        self.close_exception = None
        self.list_analysis_plugins = False
        self.list_language_tags = False
        self.list_output_modules = False
        self.list_profilers = False
        self.list_time_zones = False
        self.parse_arguments_calls = []
        self.parse_arguments_result = True
        self.process_storage_calls = 0
        self.process_storage_exception = None
        self.show_troubleshooting = False
        self.version_information = "psort test version"

    def CheckOutDated(self):
        """Checks if the tool is outdated or raises a configured exception."""
        if self.check_outdated_exception is not None:
            raise self.check_outdated_exception

    def Close(self):
        """Closes any output module opened by the tool."""
        if self.close_exception is not None:
            raise self.close_exception

    def GetVersionInformation(self):
        """Retrieves version information.

        Returns:
          str: version information string.
        """
        return self.version_information

    def ListAnalysisPlugins(self):
        """Records a call to ListAnalysisPlugins."""
        self.called_list_methods.append("ListAnalysisPlugins")

    def ListLanguageTags(self):
        """Records a call to ListLanguageTags."""
        self.called_list_methods.append("ListLanguageTags")

    def ListOutputModules(self):
        """Records a call to ListOutputModules."""
        self.called_list_methods.append("ListOutputModules")

    def ListProfilers(self):
        """Records a call to ListProfilers."""
        self.called_list_methods.append("ListProfilers")

    def ListTimeZones(self):
        """Records a call to ListTimeZones."""
        self.called_list_methods.append("ListTimeZones")

    def ParseArguments(self, arguments):
        """Records arguments passed to ParseArguments.

        Args:
          arguments (list[str]): command line arguments.

        Returns:
          bool: configured parse result.
        """
        self.parse_arguments_calls.append(list(arguments))
        return self.parse_arguments_result

    def ProcessStorage(self):
        """Records a call to ProcessStorage or raises a configured exception."""
        self.process_storage_calls += 1
        if self.process_storage_exception is not None:
            raise self.process_storage_exception


class PsortScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the psort console script."""

    def _RunMain(
        self,
        tool,
        argv=None,
        test_input_reader=None,
        tool_init_calls=None,
        check_dependencies_calls=None,
        stdout=None,
    ):
        """Runs psort.Main with patched script dependencies.

        Args:
          tool (TestPsortTool): test tool instance to return.
          argv (Optional[list[str]]): values to assign to sys.argv.
          test_input_reader (Optional[TestInputReader]): input reader instance
              to return from StdinInputReader.
          tool_init_calls (Optional[list[object]]): list to record input_reader
              arguments passed to PsortTool.
          check_dependencies_calls (Optional[list[bool]]): list to record
              verbose_output values passed to CheckDependencies.
          stdout (Optional[io.StringIO]): stream to capture standard output.

        Returns:
          int: exit code returned by psort.Main.
        """
        original_input_reader_class = psort.cli_tools.StdinInputReader
        original_tool_class = psort.psort_tool.PsortTool
        original_check_dependencies = psort.dependencies.CheckDependencies
        original_argv = psort.sys.argv
        configured_input_reader = (
            test_input_reader if test_input_reader is not None else TestInputReader()
        )

        def _CreateInputReader():
            return configured_input_reader

        def _CreateTool(input_reader=None):
            if tool_init_calls is not None:
                tool_init_calls.append(input_reader)
            return tool

        def _CheckDependencies(verbose_output=False):
            if check_dependencies_calls is not None:
                check_dependencies_calls.append(verbose_output)
            return True

        psort.cli_tools.StdinInputReader = _CreateInputReader
        psort.psort_tool.PsortTool = _CreateTool
        psort.dependencies.CheckDependencies = _CheckDependencies
        psort.sys.argv = argv if argv is not None else ["psort.py"]
        try:
            if stdout is not None:
                with contextlib.redirect_stdout(stdout):
                    return psort.Main()
            return psort.Main()
        finally:
            psort.cli_tools.StdinInputReader = original_input_reader_class
            psort.psort_tool.PsortTool = original_tool_class
            psort.dependencies.CheckDependencies = original_check_dependencies
            psort.sys.argv = original_argv

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        test_tool = TestPsortTool()
        test_tool.parse_arguments_result = False
        test_input_reader = TestInputReader()
        tool_init_calls = []

        exit_code = self._RunMain(
            test_tool,
            argv=["psort.py", "--bad"],
            test_input_reader=test_input_reader,
            tool_init_calls=tool_init_calls,
        )

        self.assertEqual(exit_code, 1)
        self.assertEqual(tool_init_calls, [test_input_reader])
        self.assertEqual(test_tool.parse_arguments_calls, [["--bad"]])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        test_tool = TestPsortTool()
        test_tool.show_troubleshooting = True
        check_dependencies_calls = []
        stdout = io.StringIO()

        exit_code = self._RunMain(
            test_tool,
            check_dependencies_calls=check_dependencies_calls,
            stdout=stdout,
        )

        self.assertEqual(exit_code, 0)
        self.assertEqual(check_dependencies_calls, [True])
        self.assertIn("psort test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        test_tool = TestPsortTool()
        test_tool.check_outdated_exception = KeyboardInterrupt()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)

    def testMainListOptions(self):
        """Tests Main with each list option enabled."""
        list_options = [
            ("list_analysis_plugins", "ListAnalysisPlugins"),
            ("list_language_tags", "ListLanguageTags"),
            ("list_output_modules", "ListOutputModules"),
            ("list_profilers", "ListProfilers"),
            ("list_time_zones", "ListTimeZones"),
        ]

        for attribute_name, method_name in list_options:
            test_tool = TestPsortTool()
            setattr(test_tool, attribute_name, True)

            exit_code = self._RunMain(test_tool)

            self.assertEqual(exit_code, 0)
            self.assertEqual(test_tool.called_list_methods, [method_name])
            self.assertEqual(test_tool.process_storage_calls, 0)

    def testMainProcessStorage(self):
        """Tests Main processing storage successfully."""
        test_tool = TestPsortTool()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.process_storage_calls, 1)

    def testMainProcessStorageExceptions(self):
        """Tests Main handling exceptions raised by ProcessStorage."""
        test_tool = TestPsortTool()
        test_tool.process_storage_exception = BrokenPipeError()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)

        for exception, expected_output in (
            (KeyboardInterrupt(), ""),
            (errors.UserAbort(), ""),
            (errors.BadConfigOption("bad config"), "bad config\n"),
        ):
            test_tool = TestPsortTool()
            test_tool.process_storage_exception = exception
            stdout = io.StringIO()

            with self.assertLogs(level="WARNING") as log_context:
                exit_code = self._RunMain(test_tool, stdout=stdout)

            self.assertEqual(exit_code, 1)
            self.assertEqual(len(log_context.records), 1)
            self.assertEqual(stdout.getvalue(), expected_output)

        test_tool = TestPsortTool()
        test_tool.process_storage_exception = RuntimeError("runtime failure")
        stdout = io.StringIO()

        exit_code = self._RunMain(test_tool, stdout=stdout)

        self.assertEqual(exit_code, 1)
        self.assertIn("runtime failure", stdout.getvalue())

        # Secondary Close error after KeyboardInterrupt must not crash Main.
        test_tool = TestPsortTool()
        test_tool.process_storage_exception = KeyboardInterrupt()
        test_tool.close_exception = BrokenPipeError()

        with self.assertLogs(level="WARNING") as log_context:
            exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)
        self.assertTrue(
            any("Unable to close tool" in msg for msg in log_context.output)
        )


if __name__ == "__main__":
    unittest.main()
