#!/usr/bin/env python3
"""Tests for the pinfo console script."""

import io
import unittest
from unittest import mock

from plaso.lib import errors
from plaso.scripts import pinfo

from tests import test_lib as shared_test_lib


class PinfoScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the pinfo console script."""

    def _CreateMockTool(self):
        """Creates a mock PinfoTool instance.

        Returns:
          unittest.mock.MagicMock: mock tool configured with default values.
        """
        mock_tool = mock.MagicMock()
        mock_tool.ParseArguments.return_value = True
        mock_tool.show_troubleshooting = False
        mock_tool.list_reports = False
        mock_tool.list_sections = False
        mock_tool.compare_storage_information = False
        mock_tool.generate_report = False
        mock_tool.CompareStores.return_value = True
        mock_tool.GetVersionInformation.return_value = "pinfo test version"
        return mock_tool

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        mock_tool = self._CreateMockTool()
        mock_tool.ParseArguments.return_value = False

        with (
            mock.patch.object(pinfo.pinfo_tool, "PinfoTool", return_value=mock_tool),
            mock.patch.object(pinfo.sys, "argv", ["pinfo.py", "--bad"]),
        ):
            exit_code = pinfo.Main()

        self.assertEqual(exit_code, 1)
        mock_tool.ParseArguments.assert_called_once_with(["--bad"])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        mock_tool = self._CreateMockTool()
        mock_tool.show_troubleshooting = True

        with (
            mock.patch.object(pinfo.pinfo_tool, "PinfoTool", return_value=mock_tool),
            mock.patch.object(
                pinfo.dependencies, "CheckDependencies"
            ) as mock_check_deps,
            mock.patch.object(pinfo.sys, "argv", ["pinfo.py"]),
            mock.patch("sys.stdout", new_callable=io.StringIO) as stdout,
        ):
            exit_code = pinfo.Main()

        self.assertEqual(exit_code, 0)
        mock_check_deps.assert_called_once_with(verbose_output=True)
        self.assertIn("pinfo test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        mock_tool = self._CreateMockTool()
        mock_tool.CheckOutDated.side_effect = KeyboardInterrupt

        with (
            mock.patch.object(pinfo.pinfo_tool, "PinfoTool", return_value=mock_tool),
            mock.patch.object(pinfo.sys, "argv", ["pinfo.py"]),
        ):
            exit_code = pinfo.Main()

        self.assertEqual(exit_code, 1)

    def testMainListOptions(self):
        """Tests Main with list_reports and list_sections enabled."""
        list_options = [
            ("list_reports", "ListReports"),
            ("list_sections", "ListSections"),
        ]

        for attribute_name, method_name in list_options:
            mock_tool = self._CreateMockTool()
            setattr(mock_tool, attribute_name, True)

            with (
                mock.patch.object(
                    pinfo.pinfo_tool, "PinfoTool", return_value=mock_tool
                ),
                mock.patch.object(pinfo.sys, "argv", ["pinfo.py"]),
            ):
                exit_code = pinfo.Main()

            self.assertEqual(exit_code, 0)
            getattr(mock_tool, method_name).assert_called_once_with()
            mock_tool.PrintStorageInformation.assert_not_called()

    def testMainPrintStorageInformation(self):
        """Tests Main printing storage information."""
        mock_tool = self._CreateMockTool()

        with (
            mock.patch.object(pinfo.pinfo_tool, "PinfoTool", return_value=mock_tool),
            mock.patch.object(pinfo.sys, "argv", ["pinfo.py"]),
        ):
            exit_code = pinfo.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.PrintStorageInformation.assert_called_once_with()

    def testMainGenerateReport(self):
        """Tests Main generating a report."""
        mock_tool = self._CreateMockTool()
        mock_tool.generate_report = True

        with (
            mock.patch.object(pinfo.pinfo_tool, "PinfoTool", return_value=mock_tool),
            mock.patch.object(pinfo.sys, "argv", ["pinfo.py"]),
        ):
            exit_code = pinfo.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.GenerateReport.assert_called_once_with()

    def testMainCompareStores(self):
        """Tests Main comparing storage files."""
        mock_tool = self._CreateMockTool()
        mock_tool.compare_storage_information = True
        mock_tool.CompareStores.return_value = True

        with (
            mock.patch.object(pinfo.pinfo_tool, "PinfoTool", return_value=mock_tool),
            mock.patch.object(pinfo.sys, "argv", ["pinfo.py"]),
        ):
            exit_code = pinfo.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.CompareStores.assert_called_once_with()

        mock_tool.CompareStores.return_value = False
        with (
            mock.patch.object(pinfo.pinfo_tool, "PinfoTool", return_value=mock_tool),
            mock.patch.object(pinfo.sys, "argv", ["pinfo.py"]),
        ):
            exit_code = pinfo.Main()

        self.assertEqual(exit_code, 1)

    def testMainExceptions(self):
        """Tests Main handling exceptions during storage processing."""
        exception_cases = [
            (BrokenPipeError(), 0, False),
            (KeyboardInterrupt(), 1, True),
            (errors.UserAbort(), 1, True),
            (errors.BadConfigOption("bad config"), 1, True),
        ]

        for exception, expected_code, expect_warning in exception_cases:
            mock_tool = self._CreateMockTool()
            mock_tool.PrintStorageInformation.side_effect = exception

            with (
                mock.patch.object(
                    pinfo.pinfo_tool, "PinfoTool", return_value=mock_tool
                ),
                mock.patch.object(pinfo.sys, "argv", ["pinfo.py"]),
                mock.patch.object(pinfo.logging, "warning") as mock_warning,
            ):
                exit_code = pinfo.Main()

            self.assertEqual(exit_code, expected_code)
            if expect_warning:
                mock_warning.assert_called_once()
            else:
                mock_warning.assert_not_called()


if __name__ == "__main__":
    unittest.main()
