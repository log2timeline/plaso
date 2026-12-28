#!/usr/bin/env python3
"""Tests for the analysis plugins CLI arguments helper."""

import sys
import unittest

from plaso.cli import tools
from plaso.cli.helpers import analysis_plugins
from plaso.lib import errors

from tests.cli import test_lib as cli_test_lib


class AnalysisPluginsArgumentsHelperTest(cli_test_lib.CLIToolTestCase):
    """Tests for the analysis plugins CLI arguments helper."""

    # pylint: disable=no-member,protected-access

    _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--analysis PLUGIN_LIST]

Test argument parser.

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --analysis PLUGIN_LIST
                        A comma separated list of analysis plugin names to be
                        loaded or "--analysis list" to see a list of available
                        plugins.
"""

    def testAddArguments(self):
        """Tests the AddArguments function."""
        argument_parser = self._GetTestArgumentParser("cli_helper.py")

        analysis_plugins.AnalysisPluginsArgumentsHelper.AddArguments(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_OUTPUT)

        # --analysis <names> and --analysis=<names> register plugin arguments.
        original_argv = sys.argv
        try:
            for argv in (
                ["cli_helper.py", "--analysis", "tagging"],
                ["cli_helper.py", "--analysis=tagging"],
            ):
                sys.argv = argv
                parser = self._GetTestArgumentParser("cli_helper.py")
                analysis_plugins.AnalysisPluginsArgumentsHelper.AddArguments(parser)
                help_output = self._RunArgparseFormatHelp(parser)
                self.assertIn("--tagging-file", help_output)
        finally:
            sys.argv = original_argv

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        options = cli_test_lib.TestOptions()
        options.analysis_plugins = "tagging"

        test_tool = tools.CLITool()
        analysis_plugins.AnalysisPluginsArgumentsHelper.ParseOptions(options, test_tool)

        self.assertEqual(test_tool._analysis_plugins, ["tagging"])

        with self.assertRaises(errors.BadConfigObject):
            analysis_plugins.AnalysisPluginsArgumentsHelper.ParseOptions(options, None)

        options.analysis_plugins = "bogus"

        with self.assertRaises(errors.BadConfigOption):
            analysis_plugins.AnalysisPluginsArgumentsHelper.ParseOptions(
                options, test_tool
            )

        options.analysis_plugins = "tagging,bogus"

        with self.assertRaises(errors.BadConfigOption):
            analysis_plugins.AnalysisPluginsArgumentsHelper.ParseOptions(
                options, test_tool
            )

        options.analysis_plugins = "tagging, sessionize"

        analysis_plugins.AnalysisPluginsArgumentsHelper.ParseOptions(options, test_tool)

        self.assertEqual(test_tool._analysis_plugins, ["tagging", "sessionize"])

        # The "list" value is passed through as a string so that the tool can
        # list the available plugins.
        options.analysis_plugins = "list"

        analysis_plugins.AnalysisPluginsArgumentsHelper.ParseOptions(options, test_tool)

        self.assertEqual(test_tool._analysis_plugins, "list")

        options.analysis_plugins = "LIST"

        analysis_plugins.AnalysisPluginsArgumentsHelper.ParseOptions(options, test_tool)

        self.assertEqual(test_tool._analysis_plugins, "list")

        options = cli_test_lib.TestOptions()

        analysis_plugins.AnalysisPluginsArgumentsHelper.ParseOptions(options, test_tool)

        self.assertIsNone(test_tool._analysis_plugins)


if __name__ == "__main__":
    unittest.main()
