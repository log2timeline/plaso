#!/usr/bin/env python3
"""Psort (Plaso Síar Og Raðar Þessu) - Makes output from Plaso Storage files.

Sample Usage:
  psort.py /tmp/mystorage.dump "date > '01-06-2012'"

See additional details here:
  https://plaso.readthedocs.io/en/latest/sources/user/Using-psort.html
"""

import logging
import multiprocessing
import os
import sys

from plaso import dependencies
from plaso.cli import psort_tool
from plaso.cli import tools as cli_tools
from plaso.lib import errors


def Main():
    """Entry point of console script to analyze and output events.

    Returns:
      int: exit code that is provided to sys.exit().
    """
    input_reader = cli_tools.StdinInputReader()
    tool = psort_tool.PsortTool(input_reader=input_reader)

    if not tool.ParseArguments(sys.argv[1:]):
        return 1

    if tool.show_troubleshooting:
        path = os.path.abspath(__file__)

        print(f"Using Python version {sys.version!s}")
        print()
        print(f"Path: {path!s}")
        print()
        print(tool.GetVersionInformation())
        print()
        dependencies.CheckDependencies(verbose_output=True)

        print(
            "Also see: https://plaso.readthedocs.io/en/latest/sources/user/"
            "Troubleshooting.html"
        )
        return 0

    try:
        tool.CheckOutDated()
    except KeyboardInterrupt:
        return 1

    have_list_option = False
    if tool.list_analysis_plugins:
        tool.ListAnalysisPlugins()
        have_list_option = True

    if tool.list_language_tags:
        tool.ListLanguageTags()
        have_list_option = True

    if tool.list_output_modules:
        tool.ListOutputModules()
        have_list_option = True

    if tool.list_profilers:
        tool.ListProfilers()
        have_list_option = True

    if tool.list_time_zones:
        tool.ListTimeZones()
        have_list_option = True

    if have_list_option:
        return 0

    tool_closed = False
    try:
        tool.ProcessStorage()
        try:
            tool.Close()
        finally:
            tool_closed = True

    # Writing to stdout and stderr will raise BrokenPipeError if it
    # receives a SIGPIPE.
    except BrokenPipeError:
        pass

    except (KeyboardInterrupt, errors.UserAbort):
        logging.warning("Aborted by user.")
        return 1

    except RuntimeError as exception:
        print(exception)
        return 1

    except errors.BadConfigOption as exception:
        # Display message on stdout as well as the log file.
        print(exception)
        logging.warning(exception)
        return 1

    finally:
        if not tool_closed:
            try:
                tool.Close()
            except Exception as exception:  # pylint: disable=broad-except
                logging.error(f"Unable to close tool with error: {exception!s}")

    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()

    sys.exit(Main())
