"""The log file CLI arguments helper."""

import datetime
import os
import sys
import tempfile

from plaso.cli import tools
from plaso.cli.helpers import interface
from plaso.cli.helpers import manager
from plaso.lib import errors


class LogFileArgumentsHelper(interface.ArgumentsHelper):
    """Log file CLI arguments helper."""

    NAME = "log_file"
    DESCRIPTION = "Log file command line arguments."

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
            "--logfile",
            "--log_file",
            "--log-file",
            action="store",
            metavar="FILENAME",
            dest="log_file",
            type=str,
            default="",
            help=(
                "Path of the file in which to store log messages, by default this "
                "file will be named after the tool, such as: "
                '"log2timeline-YYYYMMDDThhmmss.log.gz". Note that the file will be '
                'gzip compressed if the extension is ".gz".'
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
          BadConfigOption: if the log file cannot be written.
        """
        if not isinstance(configuration_object, tools.CLITool):
            raise errors.BadConfigObject(
                "Configuration object is not an instance of CLITool"
            )

        log_file = cls._ParseStringOption(options, "log_file")
        if not log_file:
            local_date_time = datetime.datetime.now()
            log_file = (
                f"{configuration_object.NAME:s}-{local_date_time.year:04d}"
                f"{local_date_time.month:02d}{local_date_time.day:02d}T"
                f"{local_date_time.hour:02d}{local_date_time.minute:02d}"
                f"{local_date_time.second:02d}.log.gz"
            )

        # Note that the log file is only opened after the options have been
        # parsed, hence check upfront that it can be written.
        if not os.path.basename(log_file) or os.path.isdir(log_file):
            raise errors.BadConfigOption(
                f"Unable to write log file: {log_file:s}, path is a directory."
            )

        log_file_path = os.path.realpath(log_file)
        log_file_directory = os.path.dirname(log_file_path)
        if not os.path.isdir(log_file_directory):
            raise errors.BadConfigOption(
                f"Unable to write log file: {log_file:s}, no such "
                f"directory: {log_file_directory:s}."
            )

        if sys.platform == "win32":
            is_writable = True
            try:
                if os.path.exists(log_file_path):
                    file_descriptor = os.open(log_file_path, os.O_WRONLY | os.O_APPEND)
                    os.close(file_descriptor)
                else:
                    with tempfile.TemporaryFile(dir=log_file_directory):
                        pass
            except OSError:
                is_writable = False
        elif os.path.exists(log_file_path):
            is_writable = os.access(log_file_path, os.W_OK)
        else:
            is_writable = os.access(log_file_directory, os.W_OK)

        if not is_writable:
            raise errors.BadConfigOption(
                f"Unable to write log file: {log_file:s}, permission "
                f"denied or read-only file system. Use --logfile to specify "
                f"another location."
            )

        setattr(configuration_object, "_log_file", log_file)


manager.ArgumentHelperManager.RegisterHelper(LogFileArgumentsHelper)
