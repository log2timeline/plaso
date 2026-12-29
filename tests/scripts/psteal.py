#!/usr/bin/env python3
"""Tests for the psteal console script."""

import contextlib
import io
import unittest

from plaso.lib import errors
from plaso.scripts import psteal

from tests import test_lib as shared_test_lib


class TestPstealTool:
    """PstealTool test double.

    Attributes:
      called_list_methods (list[str]): names of list methods invoked.
      check_outdated_exception (Optional[BaseException]): exception raised by
          CheckOutDated.
      close_calls (int): number of calls to Close.
      dependencies_check (bool): True if dependencies should be checked.
      extract_events_calls (int): number of calls to ExtractEventsFromSources.
      extract_events_exception (Optional[BaseException]): exception raised by
          ExtractEventsFromSources.
      list_analysis_plugins (bool): True if analysis plugins should be listed.
      list_archive_types (bool): True if archive types should be listed.
      list_hashers (bool): True if hashers should be listed.
      list_language_tags (bool): True if language tags should be listed.
      list_output_modules (bool): True if output modules should be listed.
      list_parsers_and_plugins (bool): True if parsers and plugins should be
          listed.
      list_time_zones (bool): True if time zones should be listed.
      parse_arguments_calls (list[list[str]]): arguments passed to
          ParseArguments.
      parse_arguments_result (bool): return value of ParseArguments.
      process_storage_calls (int): number of calls to ProcessStorage.
      show_troubleshooting (bool): True if troubleshooting information should
          be shown.
      version_information (str): version information string returned by
          GetVersionInformation.
    """

    def __init__(self):
        """Initializes a PstealTool test double."""
        super().__init__()
        self.called_list_methods = []
        self.check_outdated_exception = None
        self.close_calls = 0
        self.close_exception = None
        self.dependencies_check = False
        self.extract_events_calls = 0
        self.extract_events_exception = None
        self.list_analysis_plugins = False
        self.list_archive_types = False
        self.list_hashers = False
        self.list_language_tags = False
        self.list_output_modules = False
        self.list_parsers_and_plugins = False
        self.list_time_zones = False
        self.parse_arguments_calls = []
        self.parse_arguments_result = True
        self.process_storage_calls = 0
        self.show_troubleshooting = False
        self.version_information = "psteal test version"

    def CheckOutDated(self):
        """Checks if the tool is outdated or raises a configured exception."""
        if self.check_outdated_exception is not None:
            raise self.check_outdated_exception

    def Close(self):
        """Closes any output module opened by the tool."""
        self.close_calls += 1
        if self.close_exception is not None:
            raise self.close_exception

    def ExtractEventsFromSources(self):
        """Records a call to ExtractEventsFromSources or raises an exception."""
        self.extract_events_calls += 1
        if self.extract_events_exception is not None:
            raise self.extract_events_exception

    def GetVersionInformation(self):
        """Retrieves version information.

        Returns:
          str: version information string.
        """
        return self.version_information

    def ListAnalysisPlugins(self):
        """Records a call to ListAnalysisPlugins."""
        self.called_list_methods.append("ListAnalysisPlugins")

    def ListArchiveTypes(self):
        """Records a call to ListArchiveTypes."""
        self.called_list_methods.append("ListArchiveTypes")

    def ListHashers(self):
        """Records a call to ListHashers."""
        self.called_list_methods.append("ListHashers")

    def ListLanguageTags(self):
        """Records a call to ListLanguageTags."""
        self.called_list_methods.append("ListLanguageTags")

    def ListOutputModules(self):
        """Records a call to ListOutputModules."""
        self.called_list_methods.append("ListOutputModules")

    def ListParsersAndPlugins(self):
        """Records a call to ListParsersAndPlugins."""
        self.called_list_methods.append("ListParsersAndPlugins")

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
        """Records a call to ProcessStorage."""
        self.process_storage_calls += 1


class PstealScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the psteal console script."""

    def _RunMain(
        self,
        tool,
        argv=None,
        check_dependencies_calls=None,
        check_dependencies_result=True,
        stdout=None,
    ):
        """Runs psteal.Main with patched script dependencies.

        Args:
          tool (TestPstealTool): test tool instance to return.
          argv (Optional[list[str]]): values to assign to sys.argv.
          check_dependencies_calls (Optional[list[bool]]): list to record
              verbose_output values passed to CheckDependencies.
          check_dependencies_result (Optional[bool]): return value for
              CheckDependencies.
          stdout (Optional[io.StringIO]): stream to capture standard output.

        Returns:
          int: exit code returned by psteal.Main.
        """
        original_tool_class = psteal.psteal_tool.PstealTool
        original_check_dependencies = psteal.dependencies.CheckDependencies
        original_argv = psteal.sys.argv

        def _CreateTool():
            return tool

        def _CheckDependencies(verbose_output=False):
            if check_dependencies_calls is not None:
                check_dependencies_calls.append(verbose_output)
            return check_dependencies_result

        psteal.psteal_tool.PstealTool = _CreateTool
        psteal.dependencies.CheckDependencies = _CheckDependencies
        psteal.sys.argv = argv if argv is not None else ["psteal.py"]
        try:
            if stdout is not None:
                with contextlib.redirect_stdout(stdout):
                    return psteal.Main()
            return psteal.Main()
        finally:
            psteal.psteal_tool.PstealTool = original_tool_class
            psteal.dependencies.CheckDependencies = original_check_dependencies
            psteal.sys.argv = original_argv

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        test_tool = TestPstealTool()
        test_tool.parse_arguments_result = False

        exit_code = self._RunMain(test_tool, argv=["psteal.py", "--bad"])

        self.assertEqual(exit_code, 1)
        self.assertEqual(test_tool.parse_arguments_calls, [["--bad"]])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        test_tool = TestPstealTool()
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
        self.assertIn("psteal test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        test_tool = TestPstealTool()
        test_tool.check_outdated_exception = KeyboardInterrupt()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)

    def testMainListOptions(self):
        """Tests Main with each list option enabled."""
        list_options = [
            ("list_analysis_plugins", "ListAnalysisPlugins"),
            ("list_archive_types", "ListArchiveTypes"),
            ("list_hashers", "ListHashers"),
            ("list_language_tags", "ListLanguageTags"),
            ("list_output_modules", "ListOutputModules"),
            ("list_parsers_and_plugins", "ListParsersAndPlugins"),
            ("list_time_zones", "ListTimeZones"),
        ]

        for attribute_name, method_name in list_options:
            test_tool = TestPstealTool()
            setattr(test_tool, attribute_name, True)

            exit_code = self._RunMain(test_tool)

            self.assertEqual(exit_code, 0)
            self.assertEqual(test_tool.called_list_methods, [method_name])
            self.assertEqual(test_tool.extract_events_calls, 0)

    def testMainDependenciesCheck(self):
        """Tests Main with dependencies_check enabled."""
        test_tool = TestPstealTool()
        test_tool.dependencies_check = True
        check_dependencies_calls = []

        exit_code = self._RunMain(
            test_tool,
            check_dependencies_calls=check_dependencies_calls,
            check_dependencies_result=False,
        )

        self.assertEqual(exit_code, 1)
        self.assertEqual(check_dependencies_calls, [False])
        self.assertEqual(test_tool.extract_events_calls, 0)
        self.assertEqual(test_tool.close_calls, 1)

        exit_code = self._RunMain(test_tool, check_dependencies_result=True)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.extract_events_calls, 1)
        self.assertEqual(test_tool.process_storage_calls, 1)

    def testMainProcess(self):
        """Tests Main extracting events and processing storage."""
        test_tool = TestPstealTool()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.extract_events_calls, 1)
        self.assertEqual(test_tool.process_storage_calls, 1)

    def testMainProcessExceptions(self):
        """Tests Main handling exceptions during extraction and processing."""
        exception_cases = [
            (BrokenPipeError(), 0, False, ""),
            (KeyboardInterrupt(), 1, True, ""),
            (errors.UserAbort(), 1, True, ""),
            (OSError("write error"), 1, True, "write error\n"),
            (RuntimeError("runtime error"), 1, True, "runtime error\n"),
            (errors.BadConfigOption("open error"), 1, True, "open error\n"),
            (errors.SourceScannerError("scan error"), 1, True, "scan error\n"),
        ]

        for (
            exception,
            expected_code,
            expect_warning,
            expected_output,
        ) in exception_cases:
            test_tool = TestPstealTool()
            test_tool.extract_events_exception = exception
            stdout = io.StringIO()

            if expect_warning:
                with self.assertLogs(level="WARNING") as log_context:
                    exit_code = self._RunMain(test_tool, stdout=stdout)
                self.assertEqual(len(log_context.records), 1)
            else:
                with self.assertNoLogs(level="WARNING"):
                    exit_code = self._RunMain(test_tool, stdout=stdout)

            self.assertEqual(exit_code, expected_code)
            self.assertEqual(stdout.getvalue(), expected_output)

        # Secondary Close error after KeyboardInterrupt must not crash Main.
        test_tool = TestPstealTool()
        test_tool.extract_events_exception = KeyboardInterrupt()
        test_tool.close_exception = OSError("close failed")

        with self.assertLogs(level="WARNING") as log_context:
            exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)
        self.assertTrue(
            any("Unable to close tool" in msg for msg in log_context.output)
        )


if __name__ == "__main__":
    unittest.main()
