#!/usr/bin/env python3
"""Tests for the psort console script."""

import io
import unittest
from unittest import mock

from plaso.lib import errors
from plaso.scripts import psort

from tests import test_lib as shared_test_lib


class PsortScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the psort console script."""

    def _CreateMockTool(self):
        """Creates a mock PsortTool instance.

        Returns:
          unittest.mock.MagicMock: mock tool configured with default values.
        """
        mock_tool = mock.MagicMock()
        mock_tool.ParseArguments.return_value = True
        mock_tool.show_troubleshooting = False
        mock_tool.list_analysis_plugins = False
        mock_tool.list_language_tags = False
        mock_tool.list_output_modules = False
        mock_tool.list_profilers = False
        mock_tool.list_time_zones = False
        mock_tool.GetVersionInformation.return_value = "psort test version"
        return mock_tool

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        mock_tool = self._CreateMockTool()
        mock_tool.ParseArguments.return_value = False
        mock_input_reader = mock.MagicMock()

        with (
            mock.patch.object(
                psort.cli_tools, "StdinInputReader", return_value=mock_input_reader
            ),
            mock.patch.object(
                psort.psort_tool, "PsortTool", return_value=mock_tool
            ) as mock_tool_cls,
            mock.patch.object(psort.sys, "argv", ["psort.py", "--bad"]),
        ):
            exit_code = psort.Main()

        self.assertEqual(exit_code, 1)
        mock_tool_cls.assert_called_once_with(input_reader=mock_input_reader)
        mock_tool.ParseArguments.assert_called_once_with(["--bad"])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        mock_tool = self._CreateMockTool()
        mock_tool.show_troubleshooting = True

        with (
            mock.patch.object(psort.cli_tools, "StdinInputReader"),
            mock.patch.object(psort.psort_tool, "PsortTool", return_value=mock_tool),
            mock.patch.object(
                psort.dependencies, "CheckDependencies"
            ) as mock_check_deps,
            mock.patch.object(psort.sys, "argv", ["psort.py"]),
            mock.patch("sys.stdout", new_callable=io.StringIO) as stdout,
        ):
            exit_code = psort.Main()

        self.assertEqual(exit_code, 0)
        mock_check_deps.assert_called_once_with(verbose_output=True)
        self.assertIn("psort test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        mock_tool = self._CreateMockTool()
        mock_tool.CheckOutDated.side_effect = KeyboardInterrupt

        with (
            mock.patch.object(psort.cli_tools, "StdinInputReader"),
            mock.patch.object(psort.psort_tool, "PsortTool", return_value=mock_tool),
            mock.patch.object(psort.sys, "argv", ["psort.py"]),
        ):
            exit_code = psort.Main()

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
            mock_tool = self._CreateMockTool()
            setattr(mock_tool, attribute_name, True)

            with (
                mock.patch.object(psort.cli_tools, "StdinInputReader"),
                mock.patch.object(
                    psort.psort_tool, "PsortTool", return_value=mock_tool
                ),
                mock.patch.object(psort.sys, "argv", ["psort.py"]),
            ):
                exit_code = psort.Main()

            self.assertEqual(exit_code, 0)
            getattr(mock_tool, method_name).assert_called_once_with()
            mock_tool.ProcessStorage.assert_not_called()

    def testMainProcessStorage(self):
        """Tests Main processing storage successfully."""
        mock_tool = self._CreateMockTool()

        with (
            mock.patch.object(psort.cli_tools, "StdinInputReader"),
            mock.patch.object(psort.psort_tool, "PsortTool", return_value=mock_tool),
            mock.patch.object(psort.sys, "argv", ["psort.py"]),
        ):
            exit_code = psort.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.ProcessStorage.assert_called_once_with()

    def testMainProcessStorageExceptions(self):
        """Tests Main handling exceptions raised by ProcessStorage."""
        mock_tool = self._CreateMockTool()
        mock_tool.ProcessStorage.side_effect = BrokenPipeError()

        with (
            mock.patch.object(psort.cli_tools, "StdinInputReader"),
            mock.patch.object(psort.psort_tool, "PsortTool", return_value=mock_tool),
            mock.patch.object(psort.sys, "argv", ["psort.py"]),
        ):
            exit_code = psort.Main()

        self.assertEqual(exit_code, 0)

        for exception in (
            KeyboardInterrupt(),
            errors.UserAbort(),
            errors.BadConfigOption("bad config"),
        ):
            mock_tool = self._CreateMockTool()
            mock_tool.ProcessStorage.side_effect = exception

            with (
                mock.patch.object(psort.cli_tools, "StdinInputReader"),
                mock.patch.object(
                    psort.psort_tool, "PsortTool", return_value=mock_tool
                ),
                mock.patch.object(psort.sys, "argv", ["psort.py"]),
                mock.patch.object(psort.logging, "warning") as mock_warning,
            ):
                exit_code = psort.Main()

            self.assertEqual(exit_code, 1)
            mock_warning.assert_called_once()

        mock_tool = self._CreateMockTool()
        mock_tool.ProcessStorage.side_effect = RuntimeError("runtime failure")

        with (
            mock.patch.object(psort.cli_tools, "StdinInputReader"),
            mock.patch.object(psort.psort_tool, "PsortTool", return_value=mock_tool),
            mock.patch.object(psort.sys, "argv", ["psort.py"]),
            mock.patch("sys.stdout", new_callable=io.StringIO) as stdout,
        ):
            exit_code = psort.Main()

        self.assertEqual(exit_code, 1)
        self.assertIn("runtime failure", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
