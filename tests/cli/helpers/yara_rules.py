#!/usr/bin/env python3
"""Tests for the YARA rules CLI arguments helper."""

import sys
import unittest

try:
    import yara
    from plaso.cli.helpers import yara_rules
except ModuleNotFoundError:
    yara = None

from plaso.cli import tools
from plaso.lib import errors

from tests.cli import test_lib as cli_test_lib


@unittest.skipIf(yara is None, "missing yara support")
class YaraRulesArgumentsHelperTest(cli_test_lib.CLIToolTestCase):
    """Tests for the YARA rules CLI arguments helper."""

    # pylint: disable=no-member,protected-access

    _PYTHON3_13_OR_LATER = sys.version_info[0:2] >= (3, 13)

    if _PYTHON3_13_OR_LATER:
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--yara_rules PATH]

Test argument parser.

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --yara_rules, --yara-rules PATH
                        Path to a file containing Yara rules definitions.
"""

    else:
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--yara_rules PATH]

Test argument parser.

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --yara_rules PATH, --yara-rules PATH
                        Path to a file containing Yara rules definitions.
"""

    def testAddArguments(self):
        """Tests the AddArguments function."""
        argument_parser = self._GetTestArgumentParser("cli_helper.py")

        yara_rules.YaraRulesArgumentsHelper.AddArguments(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_OUTPUT)

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        test_file_path = self._GetTestFilePath(["rules.yara"])
        self._SkipIfPathNotExists(test_file_path)

        invalid_rules_path = self._GetTestFilePath(["another_file"])
        self._SkipIfPathNotExists(invalid_rules_path)

        unsupported_rules_path = self._GetTestFilePath(["unsupported_rules.yara"])
        self._SkipIfPathNotExists(unsupported_rules_path)

        options = cli_test_lib.TestOptions()
        options.yara_rules_path = test_file_path

        test_tool = tools.CLITool()
        yara_rules.YaraRulesArgumentsHelper.ParseOptions(options, test_tool)

        self.assertIsNotNone(test_tool._yara_rules_string)

        with self.assertRaises(errors.BadConfigObject):
            yara_rules.YaraRulesArgumentsHelper.ParseOptions(options, None)

        options.yara_rules_path = "/tmp/non_existant"
        with self.assertRaises(errors.BadConfigOption):
            yara_rules.YaraRulesArgumentsHelper.ParseOptions(options, test_tool)

        options.yara_rules_path = invalid_rules_path
        with self.assertRaises(errors.BadConfigOption):
            yara_rules.YaraRulesArgumentsHelper.ParseOptions(options, test_tool)

        options.yara_rules_path = unsupported_rules_path
        with self.assertRaises(errors.BadConfigOption):
            yara_rules.YaraRulesArgumentsHelper.ParseOptions(options, test_tool)


if __name__ == "__main__":
    unittest.main()
