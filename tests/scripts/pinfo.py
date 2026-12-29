#!/usr/bin/env python3
"""Tests for the pinfo console script."""

import contextlib
import io
import unittest

from plaso.lib import errors
from plaso.scripts import pinfo

from tests import test_lib as shared_test_lib


class TestPinfoTool:
    """PinfoTool test double.

    Attributes:
      called_list_methods (list[str]): names of list methods invoked.
      check_outdated_exception (Optional[BaseException]): exception raised by
          CheckOutDated.
      compare_storage_information (bool): True if stores should be compared.
      compare_stores_calls (int): number of calls to CompareStores.
      compare_stores_result (bool): return value of CompareStores.
      generate_report (bool): True if a report should be generated.
      generate_report_calls (int): number of calls to GenerateReport.
      list_reports (bool): True if reports should be listed.
      list_sections (bool): True if sections should be listed.
      parse_arguments_calls (list[list[str]]): arguments passed to
          ParseArguments.
      parse_arguments_result (bool): return value of ParseArguments.
      print_storage_information_calls (int): number of calls to
          PrintStorageInformation.
      print_storage_information_exception (Optional[BaseException]): exception
          raised by PrintStorageInformation.
      show_troubleshooting (bool): True if troubleshooting information should
          be shown.
      version_information (str): version information string returned by
          GetVersionInformation.
    """

    def __init__(self):
        """Initializes a PinfoTool test double."""
        super().__init__()
        self.called_list_methods = []
        self.check_outdated_exception = None
        self.close_exception = None
        self.compare_storage_information = False
        self.compare_stores_calls = 0
        self.compare_stores_result = True
        self.generate_report = False
        self.generate_report_calls = 0
        self.list_reports = False
        self.list_sections = False
        self.parse_arguments_calls = []
        self.parse_arguments_result = True
        self.print_storage_information_calls = 0
        self.print_storage_information_exception = None
        self.show_troubleshooting = False
        self.version_information = "pinfo test version"

    def CheckOutDated(self):
        """Checks if the tool is outdated or raises a configured exception."""
        if self.check_outdated_exception is not None:
            raise self.check_outdated_exception

    def Close(self):
        """Closes any open resources."""
        if self.close_exception is not None:
            raise self.close_exception

    def CompareStores(self):
        """Records a call to CompareStores.

        Returns:
          bool: configured comparison result.
        """
        self.compare_stores_calls += 1
        return self.compare_stores_result

    def GenerateReport(self):
        """Records a call to GenerateReport."""
        self.generate_report_calls += 1

    def GetVersionInformation(self):
        """Retrieves version information.

        Returns:
          str: version information string.
        """
        return self.version_information

    def ListReports(self):
        """Records a call to ListReports."""
        self.called_list_methods.append("ListReports")

    def ListSections(self):
        """Records a call to ListSections."""
        self.called_list_methods.append("ListSections")

    def ParseArguments(self, arguments):
        """Records arguments passed to ParseArguments.

        Args:
          arguments (list[str]): command line arguments.

        Returns:
          bool: configured parse result.
        """
        self.parse_arguments_calls.append(list(arguments))
        return self.parse_arguments_result

    def PrintStorageInformation(self):
        """Records a call to PrintStorageInformation or raises an exception."""
        self.print_storage_information_calls += 1
        if self.print_storage_information_exception is not None:
            raise self.print_storage_information_exception


class PinfoScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the pinfo console script."""

    def _RunMain(
        self,
        tool,
        argv=None,
        check_dependencies_calls=None,
        stdout=None,
    ):
        """Runs pinfo.Main with patched script dependencies.

        Args:
          tool (TestPinfoTool): test tool instance to return.
          argv (Optional[list[str]]): values to assign to sys.argv.
          check_dependencies_calls (Optional[list[bool]]): list to record
              verbose_output values passed to CheckDependencies.
          stdout (Optional[io.StringIO]): stream to capture standard output.

        Returns:
          int: exit code returned by pinfo.Main.
        """
        original_tool_class = pinfo.pinfo_tool.PinfoTool
        original_check_dependencies = pinfo.dependencies.CheckDependencies
        original_argv = pinfo.sys.argv

        def _CreateTool():
            return tool

        def _CheckDependencies(verbose_output=False):
            if check_dependencies_calls is not None:
                check_dependencies_calls.append(verbose_output)
            return True

        pinfo.pinfo_tool.PinfoTool = _CreateTool
        pinfo.dependencies.CheckDependencies = _CheckDependencies
        pinfo.sys.argv = argv if argv is not None else ["pinfo.py"]
        try:
            if stdout is not None:
                with contextlib.redirect_stdout(stdout):
                    return pinfo.Main()
            return pinfo.Main()
        finally:
            pinfo.pinfo_tool.PinfoTool = original_tool_class
            pinfo.dependencies.CheckDependencies = original_check_dependencies
            pinfo.sys.argv = original_argv

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        test_tool = TestPinfoTool()
        test_tool.parse_arguments_result = False

        exit_code = self._RunMain(test_tool, argv=["pinfo.py", "--bad"])

        self.assertEqual(exit_code, 1)
        self.assertEqual(test_tool.parse_arguments_calls, [["--bad"]])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        test_tool = TestPinfoTool()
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
        self.assertIn("pinfo test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        test_tool = TestPinfoTool()
        test_tool.check_outdated_exception = KeyboardInterrupt()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)

    def testMainListOptions(self):
        """Tests Main with list_reports and list_sections enabled."""
        list_options = [
            ("list_reports", "ListReports"),
            ("list_sections", "ListSections"),
        ]

        for attribute_name, method_name in list_options:
            test_tool = TestPinfoTool()
            setattr(test_tool, attribute_name, True)

            exit_code = self._RunMain(test_tool)

            self.assertEqual(exit_code, 0)
            self.assertEqual(test_tool.called_list_methods, [method_name])
            self.assertEqual(test_tool.print_storage_information_calls, 0)

    def testMainPrintStorageInformation(self):
        """Tests Main printing storage information."""
        test_tool = TestPinfoTool()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.print_storage_information_calls, 1)

    def testMainGenerateReport(self):
        """Tests Main generating a report."""
        test_tool = TestPinfoTool()
        test_tool.generate_report = True

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.generate_report_calls, 1)

    def testMainCompareStores(self):
        """Tests Main comparing storage files."""
        test_tool = TestPinfoTool()
        test_tool.compare_storage_information = True
        test_tool.compare_stores_result = True

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.compare_stores_calls, 1)

        test_tool.compare_stores_result = False
        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)
        self.assertEqual(test_tool.compare_stores_calls, 2)

    def testMainExceptions(self):
        """Tests Main handling exceptions during storage processing."""
        exception_cases = [
            (BrokenPipeError(), 0, False, ""),
            (KeyboardInterrupt(), 1, True, ""),
            (errors.UserAbort(), 1, True, ""),
            (errors.BadConfigOption("bad config"), 1, True, "bad config\n"),
        ]

        for (
            exception,
            expected_code,
            expect_warning,
            expected_output,
        ) in exception_cases:
            test_tool = TestPinfoTool()
            test_tool.print_storage_information_exception = exception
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
        test_tool = TestPinfoTool()
        test_tool.print_storage_information_exception = KeyboardInterrupt()
        test_tool.close_exception = OSError("close failed")

        with self.assertLogs(level="WARNING") as log_context:
            exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)
        self.assertTrue(
            any("Unable to close tool" in msg for msg in log_context.output)
        )


if __name__ == "__main__":
    unittest.main()
