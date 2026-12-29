#!/usr/bin/env python3
"""A simple dump information gathered from a plaso storage container.

pinfo stands for Plaso INniheldurFleiriOrd or plaso contains more words.
"""

import logging
import multiprocessing
import os
import sys

from plaso import dependencies
from plaso.cli import pinfo_tool
from plaso.lib import errors


def Main():
    """Entry point of console script to provide information about extracted data.

    Returns:
      int: exit code that is provided to sys.exit().
    """
    tool = pinfo_tool.PinfoTool()

    if not tool.ParseArguments(sys.argv[1:]):
        return 1

    if tool.show_troubleshooting:
        print(f"Using Python version {sys.version!s}")
        print()
        script_path = os.path.abspath(__file__)
        print(f"Path: {script_path:s}")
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
    if tool.list_reports:
        tool.ListReports()
        have_list_option = True

    if tool.list_sections:
        tool.ListSections()
        have_list_option = True

    if have_list_option:
        return 0

    result = True
    tool_closed = False
    try:
        if tool.compare_storage_information:
            result = tool.CompareStores()
        elif tool.generate_report:
            tool.GenerateReport()
        else:
            tool.PrintStorageInformation()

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

    if not result:
        return 1

    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()

    sys.exit(Main())
