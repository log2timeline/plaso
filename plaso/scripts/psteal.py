#!/usr/bin/env python3
"""Psteal (Plaso SýndarheimsTímalína sem Er ALgjörlega sjálfvirk).

Psteal combines the log2timeline and psort tools into a single tool.
Currently supports only a limited subset of the two tools flags.

Sample Usage:
  psteal.py --source=/tmp/mystorage.dump --write=/tmp/mystorage_timeline.csv

See additional details here:
  https://plaso.readthedocs.io/en/latest/sources/user/Creating-a-timeline.html#using-psteal
"""

import logging
import multiprocessing
import os
import sys

from plaso import dependencies
from plaso.cli import psteal_tool
from plaso.lib import errors


def Main():
    """Entry point of console script to extract and output events.

    Returns:
      int: exit code that is provided to sys.exit().
    """
    tool = psteal_tool.PstealTool()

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

    if tool.list_archive_types:
        tool.ListArchiveTypes()
        have_list_option = True

    if tool.list_hashers:
        tool.ListHashers()
        have_list_option = True

    if tool.list_language_tags:
        tool.ListLanguageTags()
        have_list_option = True

    if tool.list_output_modules:
        tool.ListOutputModules()
        have_list_option = True

    if tool.list_parsers_and_plugins:
        tool.ListParsersAndPlugins()
        have_list_option = True

    if tool.list_time_zones:
        tool.ListTimeZones()
        have_list_option = True

    if have_list_option:
        return 0

    if tool.dependencies_check and not dependencies.CheckDependencies(
        verbose_output=False
    ):
        tool.Close()
        return 1

    tool_closed = False
    try:
        tool.ExtractEventsFromSources()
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

    except (
        OSError,
        RuntimeError,
        errors.BadConfigOption,
        errors.SourceScannerError,
    ) as exception:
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
