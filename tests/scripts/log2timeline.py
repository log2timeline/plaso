#!/usr/bin/env python3
"""Tests for the log2timeline console script."""

import io
import unittest
from unittest import mock

from plaso.lib import errors
from plaso.scripts import log2timeline

from tests import test_lib as shared_test_lib


class Log2TimelineScriptTest(shared_test_lib.BaseTestCase):
    """Tests for the log2timeline console script."""

    def _CreateMockTool(self):
        """Creates a mock Log2TimelineTool instance.

        Returns:
          unittest.mock.MagicMock: mock tool configured with default values.
        """
        mock_tool = mock.MagicMock()
        mock_tool.ParseArguments.return_value = True
        mock_tool.show_troubleshooting = False
        mock_tool.show_info = False
        mock_tool.list_archive_types = False
        mock_tool.list_hashers = False
        mock_tool.list_language_tags = False
        mock_tool.list_parsers_and_plugins = False
        mock_tool.list_profilers = False
        mock_tool.list_time_zones = False
        mock_tool.dependencies_check = False
        mock_tool.GetVersionInformation.return_value = "log2timeline test version"
        return mock_tool

    def testMainParseArgumentsFailure(self):
        """Tests Main when ParseArguments returns False."""
        mock_tool = self._CreateMockTool()
        mock_tool.ParseArguments.return_value = False

        with (
            mock.patch.object(
                log2timeline.log2timeline_tool,
                "Log2TimelineTool",
                return_value=mock_tool,
            ),
            mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py", "--bad"]),
        ):
            exit_code = log2timeline.Main()

        self.assertEqual(exit_code, 1)
        mock_tool.ParseArguments.assert_called_once_with(["--bad"])

    def testMainShowTroubleshooting(self):
        """Tests Main with show_troubleshooting enabled."""
        mock_tool = self._CreateMockTool()
        mock_tool.show_troubleshooting = True

        with (
            mock.patch.object(
                log2timeline.log2timeline_tool,
                "Log2TimelineTool",
                return_value=mock_tool,
            ),
            mock.patch.object(
                log2timeline.dependencies, "CheckDependencies"
            ) as mock_check_deps,
            mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
            mock.patch("sys.stdout", new_callable=io.StringIO) as stdout,
        ):
            exit_code = log2timeline.Main()

        self.assertEqual(exit_code, 0)
        mock_check_deps.assert_called_once_with(verbose_output=True)
        self.assertIn("log2timeline test version", stdout.getvalue())
        self.assertIn("Troubleshooting.html", stdout.getvalue())

    def testMainCheckOutDatedKeyboardInterrupt(self):
        """Tests Main when CheckOutDated raises KeyboardInterrupt."""
        mock_tool = self._CreateMockTool()
        mock_tool.CheckOutDated.side_effect = KeyboardInterrupt

        with (
            mock.patch.object(
                log2timeline.log2timeline_tool,
                "Log2TimelineTool",
                return_value=mock_tool,
            ),
            mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
        ):
            exit_code = log2timeline.Main()

        self.assertEqual(exit_code, 1)

    def testMainShowInfo(self):
        """Tests Main with show_info enabled."""
        mock_tool = self._CreateMockTool()
        mock_tool.show_info = True

        with (
            mock.patch.object(
                log2timeline.log2timeline_tool,
                "Log2TimelineTool",
                return_value=mock_tool,
            ),
            mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
        ):
            exit_code = log2timeline.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.ShowInfo.assert_called_once_with()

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
            mock_tool = self._CreateMockTool()
            setattr(mock_tool, attribute_name, True)

            with (
                mock.patch.object(
                    log2timeline.log2timeline_tool,
                    "Log2TimelineTool",
                    return_value=mock_tool,
                ),
                mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
            ):
                exit_code = log2timeline.Main()

            self.assertEqual(exit_code, 0)
            getattr(mock_tool, method_name).assert_called_once_with()
            mock_tool.ExtractEventsFromSources.assert_not_called()

    def testMainDependenciesCheck(self):
        """Tests Main with dependencies_check enabled."""
        mock_tool = self._CreateMockTool()
        mock_tool.dependencies_check = True

        with (
            mock.patch.object(
                log2timeline.log2timeline_tool,
                "Log2TimelineTool",
                return_value=mock_tool,
            ),
            mock.patch.object(
                log2timeline.dependencies, "CheckDependencies", return_value=False
            ) as mock_check_deps,
            mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
        ):
            exit_code = log2timeline.Main()

        self.assertEqual(exit_code, 1)
        mock_check_deps.assert_called_once_with(verbose_output=False)
        mock_tool.ExtractEventsFromSources.assert_not_called()

        with (
            mock.patch.object(
                log2timeline.log2timeline_tool,
                "Log2TimelineTool",
                return_value=mock_tool,
            ),
            mock.patch.object(
                log2timeline.dependencies, "CheckDependencies", return_value=True
            ),
            mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
        ):
            exit_code = log2timeline.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.ExtractEventsFromSources.assert_called_once_with()

    def testMainExtractEventsFromSources(self):
        """Tests Main extracting events successfully."""
        mock_tool = self._CreateMockTool()

        with (
            mock.patch.object(
                log2timeline.log2timeline_tool,
                "Log2TimelineTool",
                return_value=mock_tool,
            ),
            mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
        ):
            exit_code = log2timeline.Main()

        self.assertEqual(exit_code, 0)
        mock_tool.ExtractEventsFromSources.assert_called_once_with()

    def testMainExtractEventsFromSourcesExceptions(self):
        """Tests Main handling exceptions from ExtractEventsFromSources."""
        mock_tool = self._CreateMockTool()
        mock_tool.ExtractEventsFromSources.side_effect = BrokenPipeError()

        with (
            mock.patch.object(
                log2timeline.log2timeline_tool,
                "Log2TimelineTool",
                return_value=mock_tool,
            ),
            mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
        ):
            exit_code = log2timeline.Main()

        self.assertEqual(exit_code, 0)

        for exception in (KeyboardInterrupt(), errors.UserAbort()):
            mock_tool = self._CreateMockTool()
            mock_tool.ExtractEventsFromSources.side_effect = exception

            with (
                mock.patch.object(
                    log2timeline.log2timeline_tool,
                    "Log2TimelineTool",
                    return_value=mock_tool,
                ),
                mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
                mock.patch.object(log2timeline.logging, "warning") as mock_warning,
            ):
                exit_code = log2timeline.Main()

            self.assertEqual(exit_code, 1)
            mock_warning.assert_called_once_with("Aborted by user.")

        for exception in (
            OSError("os error"),
            errors.BadConfigOption("bad option"),
            errors.SourceScannerError("scan error"),
        ):
            mock_tool = self._CreateMockTool()
            mock_tool.ExtractEventsFromSources.side_effect = exception

            with (
                mock.patch.object(
                    log2timeline.log2timeline_tool,
                    "Log2TimelineTool",
                    return_value=mock_tool,
                ),
                mock.patch.object(log2timeline.sys, "argv", ["log2timeline.py"]),
                mock.patch.object(log2timeline.logging, "error") as mock_error,
                mock.patch("sys.stdout", new_callable=io.StringIO) as stdout,
            ):
                exit_code = log2timeline.Main()

            self.assertEqual(exit_code, 1)
            mock_error.assert_called_once_with(exception)
            self.assertIn(str(exception), stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
