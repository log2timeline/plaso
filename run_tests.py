#!/usr/bin/env python3
"""Script to run the tests."""

import sys
import unittest

import pytest

# Change PYTHONPATH to include dependencies.
sys.path.insert(0, ".")

import utils.dependencies  # pylint: disable=wrong-import-position

if __name__ == "__main__":
    print(f"Using Python version {sys.version!s}")
    fail_unless_has_test_file = "--fail-unless-has-test-file" in sys.argv
    setattr(unittest, "fail_unless_has_test_file", fail_unless_has_test_file)
    if fail_unless_has_test_file:
        # Remove --fail-unless-has-test-file otherwise it will conflict with
        # the pytest arguments and the argparse tests.
        sys.argv.remove("--fail-unless-has-test-file")

    dependency_helper = utils.dependencies.DependencyHelper()

    if not dependency_helper.CheckTestDependencies():
        sys.exit(1)

    # The pytest-benchmark plugin loads cProfile, which makes the worker processes
    # start profiling, and is not needed to run the unit tests.
    sys.exit(pytest.main(["-p", "no:benchmark", *sys.argv[1:]]))
