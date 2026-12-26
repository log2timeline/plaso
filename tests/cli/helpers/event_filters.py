#!/usr/bin/env python3
"""Tests for the event filters CLI arguments helper."""

import sys
import unittest

from dfdatetime import time_elements as dfdatetime_time_elements

from plaso.cli import tools
from plaso.cli.helpers import event_filters
from plaso.lib import errors

from tests.cli import test_lib as cli_test_lib


class EventFiltersArgumentsHelperTest(cli_test_lib.CLIToolTestCase):
    """Tests for the event filters CLI arguments helper."""

    # pylint: disable=no-member,protected-access

    _PYTHON3_13_OR_LATER = sys.version_info[0:2] >= (3, 13)

    if _PYTHON3_13_OR_LATER:
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--slice DATE_TIME] [--slice_size SLICE_SIZE] [--slicer]
                     [FILTER]

Test argument parser.

positional arguments:
  FILTER                A filter that can be used to filter the dataset before
                        it is written to the output. More information about
                        the filters and how to use them can be found here: htt
                        ps://plaso.readthedocs.io/en/latest/sources/user/Event
                        -filters.html

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --slice DATE_TIME     Date and time to create a time slice around. This
                        parameter, if defined, will display all events that
                        happened X minutes before and after the defined date,
                        where X is controlled by the --slice_size option,
                        which is 5 minutes by default. The date and time must
                        be specified in ISO 8601 format, for example:
                        2020-06-19T20:09:23+02:00. The time zone offset is
                        optional and defaults to UTC.
  --slice_size, --slice-size SLICE_SIZE
                        Defines the slice size. In the case of a regular time
                        slice it defines the number of minutes the slice size
                        should be. In the case of the --slicer it determines
                        the number of events before and after a filter match
                        has been made that will be included in the result set.
                        The default value is 5. See --slice or --slicer for
                        more details about this option.
  --slicer              Create a time slice around every filter match. This
                        parameter, if defined will save all X events before
                        and after a filter match has been made. X is defined
                        by the --slice_size parameter.
"""

    else:
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--slice DATE_TIME] [--slice_size SLICE_SIZE] [--slicer]
                     [FILTER]

Test argument parser.

positional arguments:
  FILTER                A filter that can be used to filter the dataset before
                        it is written to the output. More information about
                        the filters and how to use them can be found here: htt
                        ps://plaso.readthedocs.io/en/latest/sources/user/Event
                        -filters.html

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --slice DATE_TIME     Date and time to create a time slice around. This
                        parameter, if defined, will display all events that
                        happened X minutes before and after the defined date,
                        where X is controlled by the --slice_size option,
                        which is 5 minutes by default. The date and time must
                        be specified in ISO 8601 format, for example:
                        2020-06-19T20:09:23+02:00. The time zone offset is
                        optional and defaults to UTC.
  --slice_size SLICE_SIZE, --slice-size SLICE_SIZE
                        Defines the slice size. In the case of a regular time
                        slice it defines the number of minutes the slice size
                        should be. In the case of the --slicer it determines
                        the number of events before and after a filter match
                        has been made that will be included in the result set.
                        The default value is 5. See --slice or --slicer for
                        more details about this option.
  --slicer              Create a time slice around every filter match. This
                        parameter, if defined will save all X events before
                        and after a filter match has been made. X is defined
                        by the --slice_size parameter.
"""

    def testAddArguments(self):
        """Tests the AddArguments function."""
        argument_parser = self._GetTestArgumentParser("cli_helper.py")

        event_filters.EventFiltersArgumentsHelper.AddArguments(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)

        self.assertEqual(output, self._EXPECTED_OUTPUT)

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        options = cli_test_lib.TestOptions()
        options.filter = "event.timestamp == 0"
        options.slice = "2020-06-13T06:33:10"
        options.slicer = False

        test_tool = tools.CLITool()
        event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        self.assertEqual(test_tool._event_filter_expression, options.filter)
        self.assertIsNotNone(test_tool._event_filter)

        with self.assertRaises(errors.BadConfigObject):
            event_filters.EventFiltersArgumentsHelper.ParseOptions(options, None)

        options.filter = "BOGUS"

        with self.assertRaises(errors.BadConfigOption):
            event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        options.filter = "event.timestamp == 0"
        options.slice = "2020-06-13 06:33:10"

        with self.assertRaises(errors.BadConfigOption):
            event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        options.slice = "YEAR-06-13T06:33:10"

        with self.assertRaises(errors.BadConfigOption):
            event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        options.slice = "2020-06-13T06:33:10"
        options.slicer = True

        with self.assertRaises(errors.BadConfigOption):
            event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        # Time slice with a custom duration.
        options = cli_test_lib.TestOptions()
        options.slice = "2020-06-13T06:33:10"
        options.slice_size = 10

        test_tool = tools.CLITool()
        event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        date_time = dfdatetime_time_elements.TimeElements()
        date_time.CopyFromStringISO8601("2020-06-13T06:33:10")
        expected_timestamp = date_time.GetPlasoTimestamp()

        self.assertIsNone(test_tool._event_filter_expression)
        self.assertFalse(hasattr(test_tool, "_event_filter"))
        self.assertFalse(test_tool._use_time_slicer)
        self.assertEqual(test_tool._time_slice.event_timestamp, expected_timestamp)
        self.assertEqual(test_tool._time_slice.duration, 10)

        # Time slicer without a time slice.
        options = cli_test_lib.TestOptions()
        options.slicer = True

        test_tool = tools.CLITool()
        event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        self.assertTrue(test_tool._use_time_slicer)
        self.assertIsNone(test_tool._time_slice.event_timestamp)
        self.assertEqual(test_tool._time_slice.duration, 5)

        # No filter, time slice or time slicer.
        options = cli_test_lib.TestOptions()

        test_tool = tools.CLITool()
        event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        self.assertIsNone(test_tool._event_filter_expression)
        self.assertFalse(hasattr(test_tool, "_event_filter"))
        self.assertFalse(test_tool._use_time_slicer)
        self.assertFalse(hasattr(test_tool, "_time_slice"))

    def testParseOptionsWithDateOnlyTimeSlice(self):
        """Tests the ParseOptions function with a date only time slice."""
        options = cli_test_lib.TestOptions()
        options.slice = "2020-06-13"
        options.slicer = False

        test_tool = tools.CLITool()

        with self.assertLogs("cli", level="WARNING") as log_context:
            event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        self.assertEqual(len(log_context.output), 1)
        self.assertIn("does not define a time of day", log_context.output[0])

        # The date only time slice is interpreted as midnight.
        self.assertEqual(test_tool._time_slice.start_timestamp, 1592006100000000)
        self.assertEqual(test_tool._time_slice.end_timestamp, 1592006700000000)

        # A date and time must not trigger the warning.
        options.slice = "2020-06-13T00:00:00"

        with self.assertNoLogs("cli", level="WARNING"):
            event_filters.EventFiltersArgumentsHelper.ParseOptions(options, test_tool)

        # Non-positive slice_size values must be rejected.
        for invalid_slice_size in (0, -5):
            options.slice_size = invalid_slice_size
            with self.assertRaises(errors.BadConfigOption):
                event_filters.EventFiltersArgumentsHelper.ParseOptions(
                    options, test_tool
                )


if __name__ == "__main__":
    unittest.main()
