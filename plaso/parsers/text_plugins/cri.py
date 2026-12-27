"""Text file parser plugin for Container Runtime Interface (CRI) log format.

This is a text-based log format used in kubernetes/GKE.

Also see:
  https://github.com/kubernetes/design-proposals-archive/blob/main/node/kubelet-cri-logging.md
"""

import pyparsing

from dfdatetime import time_elements

from plaso.containers import events
from plaso.lib import errors
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import interface


class CRIEventData(events.EventData):
    """CRI log event data.

    Attributes:
      flags (str): flags, where 'P' (partial) and 'F' (full).
      message_body (str): message body.
      stream (str): the log stream. Currently only 'stdout' and 'stderr' are supported.
      written_time (dfdatetime.DateTimeValues): date and time the log entry was written.
    """

    DATA_TYPE = "cri:container:log:entry"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.flags = None
        self.message_body = None
        self.stream = None
        self.written_time = None


class CRITextPlugin(interface.TextPlugin):
    """Text file parser plugin for CRI log files."""

    NAME = "cri_log"
    DATA_FORMAT = "Container Runtime Interface log file"

    ENCODING = "utf-8"

    # Date and time values are formatted as: 2016-10-06T00:17:09.669794202Z
    _DATE_AND_TIME = (
        pyparsing.Regex(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{1,9}Z")
    ).setResultsName("date_time")

    _STREAM = (
        pyparsing.Literal("stderr") ^ pyparsing.Literal("stdout")
    ).setResultsName("stream")

    # P indicates a partial log,
    # F indicates a complete or the end of a multiline log.
    _TAG = pyparsing.oneOf(["P", "F"]).setResultsName("flags")

    _MESSAGE_BODY = (
        pyparsing.restOfLine() + pyparsing.Suppress(pyparsing.LineEnd())
    ).setResultsName("message_body")

    _LOG_LINE = _DATE_AND_TIME + _STREAM + _TAG + _MESSAGE_BODY
    _LINE_STRUCTURES = [("log_line", _LOG_LINE)]

    VERIFICATION_GRAMMAR = _LOG_LINE

    def _ParseRecord(self, parser_mediator, key, structure):
        """Parses a pyparsing structure.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          key (str): name of the parsed structure.
          structure (pyparsing.ParseResults): tokens from a parsed log line.

        Raises:
          ParseError: if the structure cannot be parsed.
        """
        if key == "log_line":
            date_time_string = self._GetValueFromStructure(structure, "date_time")
            date_time = time_elements.TimeElementsInNanoseconds()
            try:
                date_time.CopyFromStringISO8601(date_time_string)
            except ValueError as exception:
                raise errors.ParseError(
                    f"Unable to parse date time: {date_time_string!s} with error: "
                    f"{exception!s}"
                )

            event_data = CRIEventData()
            event_data.flags = self._GetValueFromStructure(structure, "flags")
            event_data.message_body = self._GetValueFromStructure(
                structure, "message_body"
            )[0]
            event_data.stream = self._GetValueFromStructure(structure, "stream")
            event_data.written_time = date_time

            parser_mediator.ProduceEventData(event_data)

    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Check if the log record has the minimal structure required by the parser.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Returns:
          bool: True if this is the correct parser, False otherwise.
        """
        try:
            structure = self._VerifyString(text_reader.lines)
        except errors.ParseError:
            return False

        date_time_string = self._GetValueFromStructure(structure, "date_time")
        try:
            date_time = time_elements.TimeElementsInNanoseconds()
            date_time.CopyFromStringISO8601(date_time_string)
        except ValueError:
            return False

        return True


text_parser.TextLogParser.RegisterPlugin(CRITextPlugin)
