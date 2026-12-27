"""Interface for JSON-L parser plugins."""

import abc
import json
import os

from json import decoder as json_decoder

from dfdatetime import time_elements as dfdatetime_time_elements

from dfvfs.helpers import text_file

from plaso.lib import errors
from plaso.parsers import logger
from plaso.parsers import plugins


class JSONLPlugin(plugins.BasePlugin):
    """This is an abstract class from which plugins should be based.

    The following are the attributes and methods expected to be overridden by a JSON-L
    parser plugin.
    """

    NAME = "jsonl_plugin"

    # The maximum number of consecutive lines that fail to parse before aborting
    # parsing.
    _MAXIMUM_CONSECUTIVE_LINE_FAILURES = 20

    def _GetJSONValue(self, json_dict, name, default_value=None):
        """Retrieves a value from a JSON dict.

        Args:
          json_dict (dict): JSON dictionary.
          name (str): name of the value to retrieve.
          default_value (Optional[object]): default value to return if the value
              is not set or empty.

        Returns:
          object: value of the JSON log entry or None if not set.
        """
        json_value = json_dict.get(name, default_value)
        if json_value in (None, ""):
            json_value = default_value
        return json_value

    def _ParseISO8601DateTimeString(self, parser_mediator, json_dict, name):
        """Parses an ISO8601 date and time string.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          json_dict (dict): JSON dictionary.
          name (str): name of the value to retrieve.

        Returns:
          tuple: containing:

              dfdatetime.TimeElementsInMicroseconds: date and time value or None if
                  not available.
              bool: value to indicate the date and time string was corrupted.
        """
        iso8601_string = self._GetJSONValue(json_dict, name)
        if iso8601_string is None:
            return None, False

        if not isinstance(iso8601_string, str):
            parser_mediator.ProduceWarning(
                f"Unable to parse value: {name:s} ISO8601 string: {iso8601_string!s} "
                f"with error: unsupported value type"
            )
            return None, True

        try:
            date_time = dfdatetime_time_elements.TimeElementsInMicroseconds()
            date_time.CopyFromStringISO8601(iso8601_string)
        except ValueError as exception:
            parser_mediator.ProduceWarning(
                f"Unable to parse value: {name:s} ISO8601 string: {iso8601_string!s} "
                f"with error: {exception!s}"
            )
            return None, True

        return date_time, False

    @abc.abstractmethod
    def _ParseRecord(self, parser_mediator, json_dict):
        """Parses a JSON-L log record structure and produces events.

        This function takes as an input a parsed JSON dictionary and produces
        events.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          json_dict (dict): JSON dictionary of the log record.
        """

    @abc.abstractmethod
    def CheckRequiredFormat(self, json_dict):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          json_dict (dict): JSON dictionary of the log record.

        Returns:
          bool: True if this is the correct parser, False otherwise.
        """

    # pylint: disable=arguments-differ
    def Process(self, parser_mediator, file_object=None, **kwargs):
        """Extracts events from a JSON-L log file.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          file_object (Optional[dfvfs.FileIO]): a file-like object.
        """
        # This will raise if unhandled keyword arguments are passed.
        super().Process(parser_mediator)

        file_object.seek(0, os.SEEK_SET)
        text_file_object = text_file.TextFile(file_object)

        consecutive_line_failures = 0
        line_number = 0

        while True:
            if parser_mediator.abort:
                break

            if consecutive_line_failures > self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:
                parser_mediator.ProduceWarning(
                    f"more than {self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:d} "
                    f"consecutive failures to parse lines."
                )
                break

            try:
                line = text_file_object.readline()
            except UnicodeDecodeError as exception:
                file_offset = text_file_object.get_offset()
                parser_mediator.ProduceWarning(
                    f"unable to read and decode log line at offset: "
                    f"{file_offset:d} with error: {exception!s}"
                )
                break

            if not line:
                break

            line_number += 1

            line = line.strip()
            if not line:
                continue

            try:
                json_dict = json.loads(line)
            except (
                RecursionError,
                json_decoder.JSONDecodeError,
                TypeError,
                ValueError,
            ) as exception:
                logger.debug(f"unable to parse json with error: {exception!s}")

                if len(line) > 80:
                    truncated_line = line[:77]
                    line = f"{truncated_line:s}..."

                parser_mediator.ProduceWarning(
                    f'unable to parse log line: {line_number:d} "{line:s}"'
                )
                consecutive_line_failures += 1
                continue

            if not isinstance(json_dict, dict):
                logger.debug("unable to parse json: not a JSON dictionary")

                if len(line) > 80:
                    truncated_line = line[:77]
                    line = f"{truncated_line:s}..."

                parser_mediator.ProduceWarning(
                    f'unable to parse log line: {line_number:d} "{line:s}"'
                )
                consecutive_line_failures += 1
                continue

            consecutive_line_failures = 0

            try:
                self._ParseRecord(parser_mediator, json_dict)
            except errors.ParseError as exception:
                parser_mediator.ProduceWarning(
                    f"unable to parse record: {line_number:d} with error: {exception!s}"
                )
