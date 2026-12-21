#!/usr/bin/env python3
"""Tests for the psteal console script."""

import io
import unittest
from unittest import mock

from plaso.lib import errors
from plaso.scripts import psteal

from tests import test_lib as shared_test_lib


class PstealScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the psteal console script."""

    def _CreateMockTool(self):
        """Creates a mock PstealTool instance.

        Returns:
          unittest.mock.MagicMock: mock tool configured with default values.
        """
        mock_tool = mock.MagicMock()
        mock_tool.ParseArguments.return_value = True
        mock_tool.show_troubleshooting = False
        mock_tool.list_archive_types = False
        mock_tool.list_hashers = False
        mock_tool.list_language_tags = False
        mock_tool.list_output_modules = False
        mock_tool.list_parsers_and_plugins = False
        mock_tool.list_time_zones = False
        mock_tool.dependencies_check = False
        mock_tool.GetVersionInformation.return_value = "psteal test version"
        return mock_tool

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        mock_tool = self._CreateMockTool()
        mock_tool.ParseArguments.return_value = False

        with (
            mock.patch.object(psteal.psteal_tool, "PstealTool", return_value=mock_tool),
            mock.patch.object(psteal.sys, "argv", ["psteal.py", "--bad"]),
        ):
            exit_code = psteal.Main()

        self.assertEqual(exit_code, 1)
        mock_tool.ParseArguments.assert_called_once_with(["--bad"])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        mock_tool = self._CreateMockTool()
        mock_tool.show_troubleshooting = True

        with (
            mock.patch.object(psteal.psteal_tool, "PstealTool", return_value=mock_tool),
            mock.patch.object(
                psteal.dependencies, "CheckDependencies"
            ) as mock_check_deps,
            mock.patch.object(psteal.sys, "argv", ["psteal.py"]),
            mock.patch("sys.stdout", new_callable=io.StringIO) as stdout,
        ):
            exit_code = psteal.Main()

        self.assertEqual(exit_code, 0)
        mock_check_deps.assert_called_once_with(verbose_output=True)
        self.assertIn("psteal test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        mock_tool = self._CreateMockTool()
        mock_tool.CheckOutDated.side_effect = KeyboardInterrupt

        with (
            mock.patch.object(psteal.psteal_tool, "PstealTool", return_value=mock_tool),
            mock.patch.object(psteal.sys, "argv", ["psteal.py"]),
        ):
            exit_code = psteal.Main()

        self.assertEqual(exit_code, 1)

    def testMainListOptions(self):
        """Tests Main with each list option enabled."""
        list_options = [
            ("list_archive_types", "ListArchiveTypes"),
            ("list_hashers", "ListHashers"),
            ("list_language_tags", "ListLanguageTags"),
            ("list_output_modules", "ListOutputModules"),
            ("list_parsers_and_plugins", "ListParsersAndPlugins"),
            ("list_time_zones", "ListTimeZones"),
        ]

        for attribute_name, method_name in list_options:
            mock_tool = self._CreateMockTool()
            setattr(mock_tool, attribute_name, True)

            with (
                mock.patch.object(
                    psteal.psteal_tool, "PstealTool", return_value=mock_tool
                ),
                mock.patch.object(psteal.sys, "argv", ["psteal.py"]),
            ):
                exit_code = psteal.Main()

            self.assertEqual(exit_code, 0)
            getattr(mock_tool, method_name).assert_called_once_with()
            mock_tool.ExtractEventsFromSources.assert_not_called()

    def testMainDependenciesCheck(self):
        """Tests Main with dependencies_check enabled."""
        mock_tool = self._CreateMockTool()
        mock_tool.dependencies_check = True

        with (
            mock.patch.object(psteal.psteal_tool, "PstealTool", return_value=mock_tool),
            mock.patch.object(
                psteal.dependencies, "CheckDependencies", return_value=False
            ) as mock_check_deps,
            mock.patch.object(psteal.sys, "argv", ["psteal.py"]),
        ):
            exit_code = psteal.Main()

        self.assertEqual(exit_code, 1)
        mock_check_deps.assert_called_once_with(verbose_output=False)
        mock_tool.ExtractEventsFromSources.assert_not_called()

        with (
            mock.patch.object(psteal.psteal_tool, "PstealTool", return_value=mock_tool),
            mock.patch.object(
                psteal.dependencies, "CheckDependencies", return_value=True
            ),
            mock.patch.object(psteal.sys, "argv", ["psteal.py"]),
        ):
            exit_code = psteal.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.ExtractEventsFromSources.assert_called_once_with()
        mock_tool.ProcessStorage.assert_called_once_with()

    def testMainProcess(self):
        """Tests Main extracting events and processing storage."""
        mock_tool = self._CreateMockTool()

        with (
            mock.patch.object(psteal.psteal_tool, "PstealTool", return_value=mock_tool),
            mock.patch.object(psteal.sys, "argv", ["psteal.py"]),
        ):
            exit_code = psteal.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.ExtractEventsFromSources.assert_called_once_with()
        mock_tool.ProcessStorage.assert_called_once_with()

    def testMainProcessExceptions(self):
        """Tests Main handling exceptions during extraction and processing."""
        exception_cases = [
            (BrokenPipeError(), 0, False),
            (KeyboardInterrupt(), 1, True),
            (errors.UserAbort(), 1, True),
            (errors.SourceScannerError("scan error"), 1, True),
        ]

        for exception, expected_code, expect_warning in exception_cases:
            mock_tool = self._CreateMockTool()
            mock_tool.ExtractEventsFromSources.side_effect = exception

            with (
                mock.patch.object(
                    psteal.psteal_tool, "PstealTool", return_value=mock_tool
                ),
                mock.patch.object(psteal.sys, "argv", ["psteal.py"]),
                mock.patch.object(psteal.logging, "warning") as mock_warning,
            ):
                exit_code = psteal.Main()

            self.assertEqual(exit_code, expected_code)
            if expect_warning:
                mock_warning.assert_called_once()
            else:
                mock_warning.assert_not_called()


if __name__ == "__main__":
    unittest.main()
