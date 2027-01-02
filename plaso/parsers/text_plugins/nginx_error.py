"""Text parser plugin for nginx error log files.

Also see:
  https://nginx.org/en/docs/ngx_core_module.html#error_log
  https://docs.nginx.com/nginx/admin-guide/monitoring/logging/
"""

import pyparsing

from dfdatetime import time_elements as dfdatetime_time_elements

from plaso.containers import events
from plaso.lib import errors
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import interface


class NginxErrorLogEventData(events.EventData):
    """Nginx error log event data.

    Attributes:
      connection_identifier (int): connection serial number.
      level (str): severity level of the message, such as "error".
      message_body (str): message body.
      process_identifier (int): process identifier (PID).
      recorded_time (dfdatetime.DateTimeValues): date and time the log entry
          was recorded.
      thread_identifier (int): thread identifier (TID).
    """

    DATA_TYPE = "nginx:error_log:entry"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.connection_identifier = None
        self.level = None
        self.message_body = None
        self.process_identifier = None
        self.recorded_time = None
        self.thread_identifier = None


class NginxErrorLogTextPlugin(interface.TextPluginWithLineContinuation):
    """Text parser plugin for nginx error log files."""

    NAME = "nginx_error"
    DATA_FORMAT = "Nginx error log (error.log) file"

    ENCODING = "utf-8"

    # Note that the elements that follow the year only skip spaces, otherwise
    # a log line can match across line ends.
    _INTEGER = (
        pyparsing.Word(pyparsing.nums)
        .set_whitespace_chars(" ")
        .set_parse_action(lambda tokens: int(tokens[0], 10))
    )

    _TWO_DIGITS = (
        pyparsing.Word(pyparsing.nums, exact=2)
        .set_whitespace_chars(" ")
        .set_parse_action(lambda tokens: int(tokens[0], 10))
    )

    _FOUR_DIGITS = pyparsing.Word(pyparsing.nums, exact=4).set_parse_action(
        lambda tokens: int(tokens[0], 10)
    )

    _COLON = pyparsing.Suppress(":").set_whitespace_chars(" ")

    _SLASH = pyparsing.Suppress("/").set_whitespace_chars(" ")

    # Date and time values are formatted as: 2025/10/06 09:15:02
    _DATE_TIME = pyparsing.Group(
        _FOUR_DIGITS
        + _SLASH
        + _TWO_DIGITS
        + _SLASH
        + _TWO_DIGITS
        + _TWO_DIGITS
        + _COLON
        + _TWO_DIGITS
        + _COLON
        + _TWO_DIGITS
    ).set_results_name("date_time")

    # The severity level is formatted as: [error]
    _LEVEL = (
        pyparsing.Suppress("[").set_whitespace_chars(" ")
        + pyparsing.one_of(
            ["alert", "crit", "debug", "emerg", "error", "info", "notice", "warn"]
        )
        .set_whitespace_chars(" ")
        .set_results_name("level")
        + pyparsing.Suppress("]").set_whitespace_chars(" ")
    )

    # The process and thread identifiers are formatted as: 1022#1022:
    _PROCESS_AND_THREAD_IDENTIFIER = (
        _INTEGER.set_results_name("process_identifier")
        + pyparsing.Suppress("#").set_whitespace_chars(" ")
        + _INTEGER.set_results_name("thread_identifier")
        + _COLON
    )

    # The connection serial number is formatted as: *7
    _CONNECTION_IDENTIFIER = pyparsing.Suppress("*") + _INTEGER.set_results_name(
        "connection_identifier"
    )

    _MESSAGE_BODY = (
        pyparsing.restOfLine()
        .set_whitespace_chars(" ")
        .set_results_name("message_body")
    )

    _END_OF_LINE = pyparsing.Suppress(pyparsing.LineEnd())

    # Note that a message can contain newlines, for example a PHP stack trace, and
    # that a continuation line can contain a date and time.
    _LOG_LINE = (
        pyparsing.LineStart()
        + _DATE_TIME
        + _LEVEL
        + _PROCESS_AND_THREAD_IDENTIFIER
        # Only skip spaces, otherwise the line after an empty message is read as
        # the message.
        + pyparsing.Optional(_CONNECTION_IDENTIFIER).set_whitespace_chars(" ")
        + _MESSAGE_BODY
        + _END_OF_LINE
    )

    _LINE_STRUCTURES = [("log_line", _LOG_LINE)]

    VERIFICATION_GRAMMAR = _LOG_LINE

    def __init__(self):
        """Initializes a text parser plugin."""
        super().__init__()
        self._body_lines = None
        self._event_data = None

    def _ParseFinalize(self, parser_mediator):
        """Finalizes parsing.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
        """
        if self._event_data:
            self._event_data.message_body = " ".join(self._body_lines) or None
            parser_mediator.ProduceEventData(self._event_data)

        self._ResetState()

    def _ParseLogline(self, structure):
        """Parses a log line.

        Args:
          structure (pyparsing.ParseResults): tokens from a parsed log line.

        Raises:
          ParseError: if the structure cannot be parsed.
        """
        time_elements_structure = self._GetValueFromStructure(structure, "date_time")

        event_data = NginxErrorLogEventData()
        event_data.connection_identifier = self._GetValueFromStructure(
            structure, "connection_identifier"
        )
        event_data.level = self._GetValueFromStructure(structure, "level")
        event_data.process_identifier = self._GetValueFromStructure(
            structure, "process_identifier"
        )
        event_data.recorded_time = self._ParseTimeElements(time_elements_structure)
        event_data.thread_identifier = self._GetValueFromStructure(
            structure, "thread_identifier"
        )

        message_body = self._GetStringValueFromStructure(structure, "message_body")

        self._body_lines = [message_body] if message_body else []
        self._event_data = event_data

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
        if key == "_line_continuation":
            # Ignore continuation lines at the start of the file.
            if self._body_lines is not None:
                message_body = structure.replace("\n", " ").strip()
                if message_body:
                    self._body_lines.append(message_body)

        else:
            # Produce the event data of the previous log line.
            self._ParseFinalize(parser_mediator)

            self._ParseLogline(structure)

    def _ParseTimeElements(self, time_elements_structure):
        """Parses date and time elements of a log line.

        Args:
          time_elements_structure (pyparsing.ParseResults): date and time elements
              of a log line.

        Returns:
          dfdatetime.TimeElements: date and time value.

        Raises:
          ParseError: if a valid date and time value cannot be derived from
              the time elements.
        """
        try:
            # Note that TimeElements keeps the time elements as-is and that
            # pyparsing.ParseResults cannot be serialized to JSON.
            date_time = dfdatetime_time_elements.TimeElements(
                time_elements_tuple=tuple(time_elements_structure)
            )
            date_time.is_local_time = True

            return date_time

        except (TypeError, ValueError) as exception:
            raise errors.ParseError(
                f"Unable to parse time elements with error: {exception!s}"
            )

    def _ResetState(self):
        """Resets stored values."""
        self._body_lines = None
        self._event_data = None

    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Returns:
          bool: True if this is the correct plugin, False otherwise.
        """
        try:
            structure = self._VerifyString(text_reader.lines)
        except errors.ParseError:
            return False

        time_elements_structure = self._GetValueFromStructure(structure, "date_time")

        try:
            self._ParseTimeElements(time_elements_structure)
        except errors.ParseError:
            return False

        self._ResetState()

        return True


text_parser.TextLogParser.RegisterPlugin(NginxErrorLogTextPlugin)
