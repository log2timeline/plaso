#!/usr/bin/env python3
"""Tests for the image_export console script."""

import contextlib
import io
import unittest

from plaso.lib import errors
from plaso.scripts import image_export

from tests import test_lib as shared_test_lib


class TestImageExportTool:
    """ImageExportTool test double.

    Attributes:
      check_outdated_exception (Optional[BaseException]): exception raised by
          CheckOutDated.
      has_filters (bool): True if filters are defined.
      list_signature_identifiers (bool): True if signature identifiers should
          be listed.
      list_signature_identifiers_calls (int): number of calls to
          ListSignatureIdentifiers.
      list_signature_identifiers_exception (Optional[BaseException]): exception
          raised by ListSignatureIdentifiers.
      parse_arguments_calls (list[list[str]]): arguments passed to
          ParseArguments.
      parse_arguments_result (bool): return value of ParseArguments.
      print_filter_collection_calls (int): number of calls to
          PrintFilterCollection.
      process_source_calls (int): number of calls to ProcessSource.
      process_source_exception (Optional[BaseException]): exception raised by
          ProcessSource.
      show_troubleshooting (bool): True if troubleshooting information should
          be shown.
      version_information (str): version information string returned by
          GetVersionInformation.
    """

    def __init__(self):
        """Initializes an ImageExportTool test double."""
        super().__init__()
        self.check_outdated_exception = None
        self.has_filters = True
        self.list_signature_identifiers = False
        self.list_signature_identifiers_calls = 0
        self.list_signature_identifiers_exception = None
        self.parse_arguments_calls = []
        self.parse_arguments_result = True
        self.print_filter_collection_calls = 0
        self.process_source_calls = 0
        self.process_source_exception = None
        self.show_troubleshooting = False
        self.version_information = "image_export test version"

    def CheckOutDated(self):
        """Checks if the tool is outdated or raises a configured exception."""
        if self.check_outdated_exception is not None:
            raise self.check_outdated_exception

    def GetVersionInformation(self):
        """Retrieves version information.

        Returns:
          str: version information string.
        """
        return self.version_information

    def ListSignatureIdentifiers(self):
        """Records a call to ListSignatureIdentifiers or raises an exception."""
        self.list_signature_identifiers_calls += 1
        if self.list_signature_identifiers_exception is not None:
            raise self.list_signature_identifiers_exception

    def ParseArguments(self, arguments):
        """Records arguments passed to ParseArguments.

        Args:
          arguments (list[str]): command line arguments.

        Returns:
          bool: configured parse result.
        """
        self.parse_arguments_calls.append(list(arguments))
        return self.parse_arguments_result

    def PrintFilterCollection(self):
        """Records a call to PrintFilterCollection."""
        self.print_filter_collection_calls += 1

    def ProcessSource(self):
        """Records a call to ProcessSource or raises a configured exception."""
        self.process_source_calls += 1
        if self.process_source_exception is not None:
            raise self.process_source_exception


class ImageExportScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the image_export console script."""

    def _RunMain(
        self,
        tool,
        argv=None,
        check_dependencies_calls=None,
        stdout=None,
    ):
        """Runs image_export.Main with patched script dependencies.

        Args:
          tool (TestImageExportTool): test tool instance to return.
          argv (Optional[list[str]]): values to assign to sys.argv.
          check_dependencies_calls (Optional[list[bool]]): list to record
              verbose_output values passed to CheckDependencies.
          stdout (Optional[io.StringIO]): stream to capture standard output.

        Returns:
          int: exit code returned by image_export.Main.
        """
        original_tool_class = image_export.image_export_tool.ImageExportTool
        original_check_dependencies = image_export.dependencies.CheckDependencies
        original_argv = image_export.sys.argv

        def _CreateTool():
            return tool

        def _CheckDependencies(verbose_output=False):
            if check_dependencies_calls is not None:
                check_dependencies_calls.append(verbose_output)
            return True

        image_export.image_export_tool.ImageExportTool = _CreateTool
        image_export.dependencies.CheckDependencies = _CheckDependencies
        image_export.sys.argv = argv if argv is not None else ["image_export.py"]
        try:
            if stdout is not None:
                with contextlib.redirect_stdout(stdout):
                    return image_export.Main()
            return image_export.Main()
        finally:
            image_export.image_export_tool.ImageExportTool = original_tool_class
            image_export.dependencies.CheckDependencies = original_check_dependencies
            image_export.sys.argv = original_argv

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        test_tool = TestImageExportTool()
        test_tool.parse_arguments_result = False

        exit_code = self._RunMain(test_tool, argv=["image_export.py", "--bad"])

        self.assertEqual(exit_code, 1)
        self.assertEqual(test_tool.parse_arguments_calls, [["--bad"]])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        test_tool = TestImageExportTool()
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
        self.assertIn("image_export test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        test_tool = TestImageExportTool()
        test_tool.check_outdated_exception = KeyboardInterrupt()

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)

    def testMainListSignatureIdentifiers(self):
        """Tests Main with list_signature_identifiers enabled."""
        test_tool = TestImageExportTool()
        test_tool.list_signature_identifiers = True

        exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.list_signature_identifiers_calls, 1)

        test_tool.list_signature_identifiers_exception = errors.BadConfigOption(
            "missing signatures.conf"
        )
        with self.assertLogs(level="WARNING") as log_context:
            exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 1)
        self.assertEqual(len(log_context.records), 1)

    def testMainProcessSource(self):
        """Tests Main processing a source with and without filters."""
        test_tool = TestImageExportTool()
        test_tool.has_filters = True

        with self.assertNoLogs(level="WARNING"):
            exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(test_tool.print_filter_collection_calls, 1)
        self.assertEqual(test_tool.process_source_calls, 1)

        test_tool = TestImageExportTool()
        test_tool.has_filters = False

        with self.assertLogs(level="WARNING") as log_context:
            exit_code = self._RunMain(test_tool)

        self.assertEqual(exit_code, 0)
        self.assertEqual(len(log_context.records), 1)
        self.assertEqual(
            log_context.records[0].getMessage(),
            "No filter defined exporting all files.",
        )
        self.assertEqual(test_tool.process_source_calls, 1)

    def testMainProcessSourceExceptions(self):
        """Tests Main handling exceptions raised by ProcessSource."""
        exception_cases = [
            (BrokenPipeError(), 0, None),
            (KeyboardInterrupt(), 1, "Aborted by user."),
            (errors.UserAbort(), 1, "Aborted by user."),
            (errors.BadConfigOption("bad config"), 1, "bad config"),
            (
                errors.SourceScannerError("scan error"),
                1,
                "Unable to scan for a supported file system with error: scan error",
            ),
        ]

        for exception, expected_code, expected_warning in exception_cases:
            test_tool = TestImageExportTool()
            test_tool.process_source_exception = exception

            if expected_warning:
                with self.assertLogs(level="WARNING") as log_context:
                    exit_code = self._RunMain(test_tool)
                self.assertEqual(len(log_context.records), 1)
                self.assertEqual(log_context.records[0].getMessage(), expected_warning)
            else:
                with self.assertNoLogs(level="WARNING"):
                    exit_code = self._RunMain(test_tool)

            self.assertEqual(exit_code, expected_code)


if __name__ == "__main__":
    unittest.main()
