"""The filter file CLI arguments helper."""

import os

from plaso.cli import tools
from plaso.cli.helpers import interface
from plaso.cli.helpers import manager
from plaso.engine import yaml_filter_file
from plaso.lib import errors


class FilterFileArgumentsHelper(interface.ArgumentsHelper):
    """Filter file CLI arguments helper."""

    NAME = "filter_file"
    DESCRIPTION = "Filter file command line arguments."

    @classmethod
    def AddArguments(cls, argument_group):
        """Adds command line arguments to an argument group.

        This function takes an argument parser or an argument group object and adds
        to it all the command line arguments this helper supports.

        Args:
          argument_group (argparse._ArgumentGroup|argparse.ArgumentParser):
              argparse group.
        """
        argument_group.add_argument(
            "-f",
            "--filter-file",
            "--filter_file",
            "--file-filter",
            "--file_filter",
            dest="file_filter",
            action="store",
            type=str,
            default=None,
            help=(
                "Path to a YAML-based collection filter file that defines the "
                "paths of files and directories to include in or exclude from "
                "processing, where each path is defined as a regular expression. "
                "See the Collection Filters documentation for the file format."
            ),
        )

    @classmethod
    def ParseOptions(cls, options, configuration_object):
        """Parses and validates options.

        Args:
          options (argparse.Namespace): parser options.
          configuration_object (CLITool): object to be configured by the argument
              helper.

        Raises:
          BadConfigObject: when the configuration object is of the wrong type.
          BadConfigOption: if the collection file does not exist or is not
              a valid YAML-based filter file.
        """
        if not isinstance(configuration_object, tools.CLITool):
            raise errors.BadConfigObject(
                "Configuration object is not an instance of CLITool"
            )

        filter_file = cls._ParseStringOption(options, "file_filter")

        # Search the data location for the filter file.
        if filter_file and not os.path.isfile(filter_file):
            if configuration_object.data_location:
                filter_file_basename = os.path.basename(filter_file)
                filter_file_path = os.path.join(
                    configuration_object.data_location, filter_file_basename
                )
                if os.path.isfile(filter_file_path):
                    filter_file = filter_file_path

        if filter_file and not os.path.isfile(filter_file):
            raise errors.BadConfigOption(
                f"No such collection filter file: {filter_file:s}"
            )

        if filter_file:
            filter_file_object = yaml_filter_file.YAMLFilterFile()
            try:
                filter_file_object.ReadFromFile(filter_file)
            except (OSError, ValueError, errors.ParseError) as exception:
                raise errors.BadConfigOption(
                    f"Unable to read collection filter file: {filter_file:s} "
                    f"with error: {exception!s}"
                )

        setattr(configuration_object, "_filter_file", filter_file)


manager.ArgumentHelperManager.RegisterHelper(FilterFileArgumentsHelper)
