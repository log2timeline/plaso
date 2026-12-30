#!/usr/bin/env python3
"""Tests for the worker processes CLI arguments helper."""

import sys
import unittest

from plaso.cli import tools
from plaso.cli.helpers import workers
from plaso.lib import errors

from tests.cli import test_lib as cli_test_lib


class WorkersArgumentsHelperTest(cli_test_lib.CLIToolTestCase):
    """Tests for the worker processes CLI arguments helper."""

    # pylint: disable=no-member,protected-access

    _PYTHON3_13_OR_LATER = sys.version_info[0:2] >= (3, 13)

    if _PYTHON3_13_OR_LATER:
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--no_worker_replacement] [--worker_memory_limit SIZE]
                     [--worker_timeout MINUTES] [--workers WORKERS]

Test argument parser.

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --no_worker_replacement, --no-worker-replacement
                        Do not replace a worker process that is killed or not
                        functioning correctly, for example when debugging a
                        worker process. Processing is aborted if no worker
                        processes are left.
  --worker_memory_limit, --worker-memory-limit SIZE
                        Maximum amount of memory (data segment and shared
                        memory) a worker process is allowed to consume in
                        bytes, where 0 represents no limit. The default limit
                        is 2147483648 (2 GiB). If a worker process exceeds
                        this limit it is killed by the main (foreman) process.
  --worker_timeout, --worker-timeout MINUTES
                        Number of minutes before a worker process that is not
                        providing status updates is considered inactive. The
                        default timeout is 15.0 minutes. If a worker process
                        exceeds this timeout it is killed by the main
                        (foreman) process.
  --workers WORKERS     Number of worker processes. The default is the number
                        of available system CPUs minus one, for the main
                        (foreman) process.
"""

    else:
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--no_worker_replacement] [--worker_memory_limit SIZE]
                     [--worker_timeout MINUTES] [--workers WORKERS]

Test argument parser.

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --no_worker_replacement, --no-worker-replacement
                        Do not replace a worker process that is killed or not
                        functioning correctly, for example when debugging a
                        worker process. Processing is aborted if no worker
                        processes are left.
  --worker_memory_limit SIZE, --worker-memory-limit SIZE
                        Maximum amount of memory (data segment and shared
                        memory) a worker process is allowed to consume in
                        bytes, where 0 represents no limit. The default limit
                        is 2147483648 (2 GiB). If a worker process exceeds
                        this limit it is killed by the main (foreman) process.
  --worker_timeout MINUTES, --worker-timeout MINUTES
                        Number of minutes before a worker process that is not
                        providing status updates is considered inactive. The
                        default timeout is 15.0 minutes. If a worker process
                        exceeds this timeout it is killed by the main
                        (foreman) process.
  --workers WORKERS     Number of worker processes. The default is the number
                        of available system CPUs minus one, for the main
                        (foreman) process.
"""

    def testAddArguments(self):
        """Tests the AddArguments function."""
        argument_parser = self._GetTestArgumentParser("cli_helper.py")

        workers.WorkersArgumentsHelper.AddArguments(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_OUTPUT)

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        options = cli_test_lib.TestOptions()
        options.workers = 0

        test_tool = tools.CLITool()
        workers.WorkersArgumentsHelper.ParseOptions(options, test_tool)

        self.assertEqual(test_tool._number_of_extraction_workers, options.workers)
        self.assertTrue(test_tool._replace_worker_processes)

        options.no_worker_replacement = True
        workers.WorkersArgumentsHelper.ParseOptions(options, test_tool)

        self.assertFalse(test_tool._replace_worker_processes)

        with self.assertRaises(errors.BadConfigObject):
            workers.WorkersArgumentsHelper.ParseOptions(options, None)

        with self.assertRaises(errors.BadConfigOption):
            options.workers = "bogus"
            workers.WorkersArgumentsHelper.ParseOptions(options, test_tool)

        with self.assertRaises(errors.BadConfigOption):
            options.workers = -1
            workers.WorkersArgumentsHelper.ParseOptions(options, test_tool)

        with self.assertRaises(errors.BadConfigOption):
            options.worker_memory_limit = "bogus"
            workers.WorkersArgumentsHelper.ParseOptions(options, test_tool)

        with self.assertRaises(errors.BadConfigOption):
            options.worker_memory_limit = -1
            workers.WorkersArgumentsHelper.ParseOptions(options, test_tool)


if __name__ == "__main__":
    unittest.main()
