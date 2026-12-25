#!/usr/bin/env python3
"""Tests for the log2timeline console script."""

import contextlib
import io
import unittest

from plaso.lib import errors
from plaso.scripts import log2timeline

from tests import test_lib as shared_test_lib


class TestLog2TimelineTool:
    """Log2TimelineTool test double.

    Attributes:
      called_list_methods (list[str]): names of list methods invoked.
      check_outdated_exception (Optional[BaseException]): exception raised by
          CheckOutDated.
      dependencies_check (bool): True if dependencies should be checked.
      extract_events_calls (int): number of calls to ExtractEventsFromSources.
      extract_events_exception (Optional[BaseException]): exception raised by
          ExtractEventsFromSources.
      list_archive_types (bool): True if archive types should be listed.
      list_hashers (bool): True if hashers should be listed.
      list_language_tags (bool): True if language tags should be listed.
      list_parsers_and_plugins (bool): True if parsers and plugins should be
          listed.
      list_profilers (bool): True if profilers should be listed.
      list_time_zones (bool): True if time zones should be listed.
      parse_arguments_calls (list[list[str]]): arguments passed to
          ParseArguments.
      parse_arguments_result (bool): return value of ParseArguments.
      show_info (bool): True if tool info should be shown.
      show_info_calls (int): number of calls to ShowInfo.
      show_troubleshooting (bool): True if troubleshooting information should
          be shown.
      version_information (str): version information string returned by
          GetVersionInformation.
    """

    def __init__(self):
        """Initializes a Log2TimelineTool test double."""
        super().__init__()
        self.called_list_methods = []
        self.check_outdated_exception = None
        self.dependencies_check = False
        self.extract_events_calls = 0
        self.extract_events_exception = None
        self.list_archive_types = False
        self.list_hashers = False
        self.list_language_tags = False
        self.list_parsers_and_plugins = False
        self.list_profilers = False
        self.list_time_zones = False
        self.parse_arguments_calls = []
        self.parse_arguments_result = True
        self.show_info = False
        self.show_info_calls = 0
        self.show_troubleshooting = False
        self.version_information = "log2timeline test version"

    def CheckOutDated(self):
        """Checks if the tool is outdated or raises a configured exception."""
        if self.check_outdated_exception is not None:
            raise self.check_outdated_exception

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

    def ListArchiveTypes(self):
        """Records a call to ListArchiveTypes."""
        self.called_list_methods.append("ListArchiveTypes")

    def ListHashers(self):
        """Records a call to ListHashers."""
        self.called_list_methods.append("ListHashers")

    def ListLanguageTags(self):
        """Records a call to ListLanguageTags."""
        self.called_list_methods.append("ListLanguageTags")

    def ListParsersAndPlugins(self):
        """Records a call to ListParsersAndPlugins."""
        self.called_list_methods.append("ListParsersAndPlugins")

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

    def ShowInfo(self):
        """Records a call to ShowInfo."""
        self.show_info_calls += 1


class Log2TimelineScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the log2timeline console script."""

    def _RunMain(
        self,
        tool,
        argv=None,
        check_dependencies_calls=None,
        check_dependencies_result=True,
        stdout=None,
    ):
        """Runs log2timeline.Main with patched script dependencies.

        Args:
          tool (TestLog2TimelineTool): test tool instance to return.
          argv (Optional[list[str]]): values to assign to sys.argv.
          check_dependencies_calls (Optional[list[bool]]): list to record
              verbose_output values passed to CheckDependencies.
          check_dependencies_result (Optional[bool]): return value for
              CheckDependencies.
          stdout (Optional[io.StringIO]): stream to capture standard output.

        Returns:
          int: exit code returned by log2timeline.Main.
        """
        original_tool_class = log2timeline.log2timeline_tool.Log2TimelineTool
        original_check_dependencies = log2timeline.dependencies.CheckDependencies
        original_argv = log2timeline.sys.argv

        def _CreateTool():
            return tool

        def _CheckDependencies(verbose_output=False):
            if check_dependencies_calls is not None:
                check_dependencies_calls.append(verbose_output)
            return check_dependencies_result

        log2timeline.log2timeline_tool.Log2TimelineTool = _CreateTool
        log2timeline.dependencies.CheckDependencies = _CheckDependencies
        log2timeline.sys.argv = argv if argv is not None else ["log2timeline.py"]
        try:
            if stdout is not None:
                with contextlib.redirect_stdout(stdout):
                    return log2timeline.Main()
            return log2timeline.Main()
        finally:
            log2timeline.log2timeline_tool.Log2TimelineTool = original_tool_class
            log2timeline.dependencies.CheckDependencies = original_check_dependencies
            log2timeline.sys.argv = original_argv

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        test_tool = TestLog2TimelineTool()
        test_tool.parse_arguments_result = False

        exit_code = self._RunMain(test_tool, argv=["log2timeline.py", "--bad"])

        self.assertEqual(exit_code, 1)
        self.assertEqual(test_tool.parse_arguments_calls, [["--bad"]])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        test_tool = TestLog2TimelineTool()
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
        self.assertIn("log2timeline test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        test_tool = TestLog2TimelineTool()
        test_tool.check_outdated_exception = KeyboardInterrupt()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)

    def testMainShowInfo(self):
        """Tests Main with show_info enabled."""
        test_tool = TestLog2TimelineTool()
        test_tool.show_info = True

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.show_info_calls, 1)

    def testMainListOptions(self):
        """Tests Main with each list option enabled."""
        list_options = [
            ("list_archive_types", "ListArchiveTypes"),
            ("list_hashers", "ListHashers"),
            ("list_language_tags", "ListLanguageTags"),
            ("list_parsers_and_plugins", "ListParsersAndPlugins"),
            ("list_profilers", "ListProfilers"),
            ("list_time_zones", "ListTimeZones"),
        ]

        for attribute_name, method_name in list_options:
            test_tool = TestLog2TimelineTool()
            setattr(test_tool, attribute_name, True)

            exit_code = self._RunMain(test_tool)

            self.assertEqual(exit_code, 0)
            self.assertEqual(test_tool.called_list_methods, [method_name])
            self.assertEqual(test_tool.extract_events_calls, 0)

    def testMainDependenciesCheck(self):
        """Tests Main with dependencies_check enabled."""
        test_tool = TestLog2TimelineTool()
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

        exit_code = self._RunMain(test_tool, check_dependencies_result=True)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.extract_events_calls, 1)

    def testMainExtractEventsFromSources(self):
        """Tests Main extracting events successfully."""
        test_tool = TestLog2TimelineTool()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.extract_events_calls, 1)

    def testMainExtractEventsFromSourcesExceptions(self):
        """Tests Main handling exceptions from ExtractEventsFromSources."""
        test_tool = TestLog2TimelineTool()
        test_tool.extract_events_exception = BrokenPipeError()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)

        for exception in (KeyboardInterrupt(), errors.UserAbort()):
            test_tool = TestLog2TimelineTool()
            test_tool.extract_events_exception = exception

            with self.assertLogs(level="WARNING") as log_context:
                exit_code = self._RunMain(test_tool)

            self.assertEqual(exit_code, 1)
            self.assertEqual(len(log_context.records), 1)
            self.assertEqual(log_context.records[0].getMessage(), "Aborted by user.")

        for exception in (
            OSError("os error"),
            errors.BadConfigOption("bad option"),
            errors.SourceScannerError("scan error"),
        ):
            test_tool = TestLog2TimelineTool()
            test_tool.extract_events_exception = exception
            stdout = io.StringIO()

            with self.assertLogs(level="ERROR") as log_context:
                exit_code = self._RunMain(test_tool, stdout=stdout)

            self.assertEqual(exit_code, 1)
            self.assertEqual(len(log_context.records), 1)
            self.assertIs(log_context.records[0].msg, exception)
            self.assertIn(str(exception), stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
