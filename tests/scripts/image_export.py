#!/usr/bin/env python3
"""Tests for the image_export console script."""

import io
import unittest
from unittest import mock

from plaso.lib import errors
from plaso.scripts import image_export

from tests import test_lib as shared_test_lib


class ImageExportScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the image_export console script."""

    def _CreateMockTool(self):
        """Creates a mock ImageExportTool instance.

        Returns:
          unittest.mock.MagicMock: mock tool configured with default values.
        """
        mock_tool = mock.MagicMock()
        mock_tool.ParseArguments.return_value = True
        mock_tool.show_troubleshooting = False
        mock_tool.list_signature_identifiers = False
        mock_tool.has_filters = True
        mock_tool.GetVersionInformation.return_value = "image_export test version"
        return mock_tool

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        mock_tool = self._CreateMockTool()
        mock_tool.ParseArguments.return_value = False

        with (
            mock.patch.object(
                image_export.image_export_tool,
                "ImageExportTool",
                return_value=mock_tool,
            ),
            mock.patch.object(image_export.sys, "argv", ["image_export.py", "--bad"]),
        ):
            exit_code = image_export.Main()

        self.assertEqual(exit_code, 1)
        mock_tool.ParseArguments.assert_called_once_with(["--bad"])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        mock_tool = self._CreateMockTool()
        mock_tool.show_troubleshooting = True

        with (
            mock.patch.object(
                image_export.image_export_tool,
                "ImageExportTool",
                return_value=mock_tool,
            ),
            mock.patch.object(
                image_export.dependencies, "CheckDependencies"
            ) as mock_check_deps,
            mock.patch.object(image_export.sys, "argv", ["image_export.py"]),
            mock.patch("sys.stdout", new_callable=io.StringIO) as stdout,
        ):
            exit_code = image_export.Main()

        self.assertEqual(exit_code, 0)
        mock_check_deps.assert_called_once_with(verbose_output=True)
        self.assertIn("image_export test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        mock_tool = self._CreateMockTool()
        mock_tool.CheckOutDated.side_effect = KeyboardInterrupt

        with (
            mock.patch.object(
                image_export.image_export_tool,
                "ImageExportTool",
                return_value=mock_tool,
            ),
            mock.patch.object(image_export.sys, "argv", ["image_export.py"]),
        ):
            exit_code = image_export.Main()

        self.assertEqual(exit_code, 1)

    def testMainListSignatureIdentifiers(self):
        """Tests Main with list_signature_identifiers enabled."""
        mock_tool = self._CreateMockTool()
        mock_tool.list_signature_identifiers = True

        with (
            mock.patch.object(
                image_export.image_export_tool,
                "ImageExportTool",
                return_value=mock_tool,
            ),
            mock.patch.object(image_export.sys, "argv", ["image_export.py"]),
        ):
            exit_code = image_export.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.ListSignatureIdentifiers.assert_called_once_with()

        mock_tool.ListSignatureIdentifiers.side_effect = errors.BadConfigOption(
            "missing signatures.conf"
        )
        with (
            mock.patch.object(
                image_export.image_export_tool,
                "ImageExportTool",
                return_value=mock_tool,
            ),
            mock.patch.object(image_export.sys, "argv", ["image_export.py"]),
            mock.patch.object(image_export.logging, "warning") as mock_warning,
        ):
            exit_code = image_export.Main()

        self.assertEqual(exit_code, 1)
        mock_warning.assert_called_once()

    def testMainProcessSource(self):
        """Tests Main processing a source with and without filters."""
        mock_tool = self._CreateMockTool()
        mock_tool.has_filters = True

        with (
            mock.patch.object(
                image_export.image_export_tool,
                "ImageExportTool",
                return_value=mock_tool,
            ),
            mock.patch.object(image_export.sys, "argv", ["image_export.py"]),
            mock.patch.object(image_export.logging, "warning") as mock_warning,
        ):
            exit_code = image_export.Main()

        self.assertEqual(exit_code, 0)
        mock_warning.assert_not_called()
        mock_tool.PrintFilterCollection.assert_called_once_with()
        mock_tool.ProcessSource.assert_called_once_with()

        mock_tool = self._CreateMockTool()
        mock_tool.has_filters = False

        with (
            mock.patch.object(
                image_export.image_export_tool,
                "ImageExportTool",
                return_value=mock_tool,
            ),
            mock.patch.object(image_export.sys, "argv", ["image_export.py"]),
            mock.patch.object(image_export.logging, "warning") as mock_warning,
        ):
            exit_code = image_export.Main()

        self.assertEqual(exit_code, 0)
        mock_warning.assert_called_once_with("No filter defined exporting all files.")
        mock_tool.ProcessSource.assert_called_once_with()

    def testMainProcessSourceExceptions(self):
        """Tests Main handling exceptions raised by ProcessSource."""
        exception_cases = [
            (BrokenPipeError(), 0, False),
            (KeyboardInterrupt(), 1, True),
            (errors.UserAbort(), 1, True),
            (errors.BadConfigOption("bad config"), 1, True),
            (errors.SourceScannerError("scan error"), 1, True),
        ]

        for exception, expected_code, expect_warning in exception_cases:
            mock_tool = self._CreateMockTool()
            mock_tool.ProcessSource.side_effect = exception

            with (
                mock.patch.object(
                    image_export.image_export_tool,
                    "ImageExportTool",
                    return_value=mock_tool,
                ),
                mock.patch.object(image_export.sys, "argv", ["image_export.py"]),
                mock.patch.object(image_export.logging, "warning") as mock_warning,
            ):
                exit_code = image_export.Main()

            self.assertEqual(exit_code, expected_code)
            if expect_warning:
                mock_warning.assert_called_once()
            else:
                mock_warning.assert_not_called()


if __name__ == "__main__":
    unittest.main()
