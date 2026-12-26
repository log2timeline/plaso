"""Text parser plugin for Google-formatted log files.

Note that this format is also used by Kubernetes.

Also see:
  https://github.com/google/glog
  https://github.com/kubernetes/klog
"""

import re

from dfdatetime import time_elements as dfdatetime_time_elements

import pyparsing

from plaso.containers import events
from plaso.lib import dateless_helper
from plaso.lib import errors
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import interface


class GoogleLogEventData(events.EventData):
    """Google-formatted log file event data.

    Attributes:
      filename (str): name of the file related to the event.
      last_written_time (dfdatetime.DateTimeValues): entry last written date and time.
      line_number (str): line number of the log record.
      message_body (str): the message body.
      priority (str): the priority of the event - I, W, E or F. These values represent
          events logged at INFO, WARNING, ERROR or FATAL severities, respectively.
      thread_identifier (str): the identifier of the thread that recorded the event.
    """

    DATA_TYPE = "googlelog:log"

    def __init__(self, data_type=DATA_TYPE):
        """Initializes event data.

        Args:
          data_type (Optional[str]): event data type indicator.
        """
        super().__init__(data_type=data_type)
        self.filename = None
        self.last_written_time = None
        self.line_number = None
        self.message_body = None
        self.priority = None
        self.thread_identifier = None


class GoogleLogTextPlugin(
    interface.TextPlugin, dateless_helper.DateLessLogFormatHelper
):
    """Text parser plugin for Google-formatted log files."""

    NAME = "googlelog"
    DATA_FORMAT = "Google-formatted log file"

    _ONE_OR_TWO_DIGITS = pyparsing.Word(pyparsing.nums, max=2).set_parse_action(
        lambda tokens: int(tokens[0], 10)
    )

    _TWO_DIGITS = pyparsing.Word(pyparsing.nums, exact=2).set_parse_action(
        lambda tokens: int(tokens[0], 10)
    )

    _FOUR_DIGITS = pyparsing.Word(pyparsing.nums, exact=4).set_parse_action(
        lambda tokens: int(tokens[0], 10)
    )

    _SIX_DIGITS = pyparsing.Word(pyparsing.nums, exact=6).set_parse_action(
        lambda tokens: int(tokens[0], 10)
    )

    # Date and time values are formatted as: MMDD hh:mm:ss.######
    # For example: 1231 23:59:59.000001
    _DATE_TIME = (
        _TWO_DIGITS
        + _ONE_OR_TWO_DIGITS
        + _TWO_DIGITS
        + pyparsing.Suppress(":")
        + _TWO_DIGITS
        + pyparsing.Suppress(":")
        + _TWO_DIGITS
        + pyparsing.Optional(pyparsing.Suppress(".") + _SIX_DIGITS)
    ).set_results_name("date_time")

    _PRIORITY = pyparsing.one_of(["E", "F", "I", "W"]).set_results_name("priority")

    _END_OF_LINE = pyparsing.Suppress(pyparsing.LineEnd())

    _LOG_LINE = (
        _PRIORITY
        + _DATE_TIME
        + pyparsing.Word(pyparsing.nums).set_results_name("thread_identifier")
        + pyparsing.Word(pyparsing.printables.replace(":", "")).set_results_name(
            "filename"
        )
        + pyparsing.Suppress(":")
        + pyparsing.Word(pyparsing.nums).set_results_name("line_number")
        + pyparsing.Suppress("] ")
        + pyparsing.Regex(".*?(?=($|\n[IWEF][0-9]{4}))", re.DOTALL).set_results_name(
            "message_body"
        )
        + _END_OF_LINE
    )

    # Header date and time values are formatted as: 2019/07/18 06:07:40
    _HEADER_DATE_TIME = (
        _FOUR_DIGITS
        + pyparsing.Suppress("/")
        + _TWO_DIGITS
        + pyparsing.Suppress("/")
        + _ONE_OR_TWO_DIGITS
        + _TWO_DIGITS
        + pyparsing.Suppress(":")
        + _TWO_DIGITS
        + pyparsing.Suppress(":")
        + _TWO_DIGITS
    )

    _HEADER_LINES = pyparsing.Regex(
        r"Log file created at: (?P<date_time>[0-9]{4}/[0-9]{2}/[0-9]{2} "
        r"[0-9]{2}:[0-9]{2}:[0-9]{2})\n"
    ) + pyparsing.Regex(r"Running on machine: .*\n")

    _HEADER_GRAMMAR = (
        _HEADER_LINES
        + pyparsing.Optional(
            pyparsing.Regex(r"Application fingerprint: .*\n")
            ^ pyparsing.Regex(r"Binary: .*\n")
        )
        + pyparsing.Optional(pyparsing.Regex(r"Running duration \(h:mm:ss\): .*\n"))
        + pyparsing.Regex(r"Log line format: (?P<log_line_format>.*)\n")
    )

    _LINE_STRUCTURES = [("log_line", _LOG_LINE)]

    VERIFICATION_GRAMMAR = _HEADER_LINES

    VERIFICATION_LITERALS = ["Log file created at: ", "Running on machine: "]

    def _ParseHeader(self, parser_mediator, text_reader):
        """Parses a text-log file header.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Raises:
          ParseError: when the header cannot be parsed.
        """
        try:
            structure_generator = self._HEADER_GRAMMAR.scan_string(
                text_reader.lines, max_matches=1
            )
            structure, start, end = next(structure_generator)

        except StopIteration:
            structure = None

        except pyparsing.ParseException as exception:
            raise errors.ParseError(exception)

        if not structure or start != 0:
            raise errors.ParseError("No match found.")

        date_time_structure = self._GetValueFromStructure(structure, "date_time")

        try:
            time_elements_structure = self._HEADER_DATE_TIME.parse_string(
                date_time_structure
            )
        except pyparsing.ParseException:
            raise errors.ParseError("Unable to parser header date time.")

        year, month, _, _, _, _ = time_elements_structure

        try:
            self._SetMonthAndYear(month, year)
        except (TypeError, ValueError):
            raise errors.ParseError("Invalid header date time value.")

        log_line_format = self._GetValueFromStructure(structure, "log_line_format")
        if log_line_format != "[IWEF]mmdd hh:mm:ss.uuuuuu threadid file:line] msg":
            raise errors.ParseError("Unsupported log line format.")

        # TODO: create log file event data with creation time.

        text_reader.SkipAhead(end)

    def _ParseLine(self, parser_mediator, structure):
        """Process a single log line into a GoogleLogEvent.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          structure (pyparsing.ParseResults): elements parsed from the file.
        """
        time_elements_structure = self._GetValueFromStructure(structure, "date_time")

        event_data = GoogleLogEventData()
        event_data.filename = self._GetValueFromStructure(structure, "filename")
        event_data.last_written_time = self._ParseTimeElements(time_elements_structure)
        event_data.line_number = self._GetValueFromStructure(structure, "line_number")
        event_data.message_body = self._GetValueFromStructure(structure, "message_body")
        event_data.priority = self._GetValueFromStructure(structure, "priority")
        event_data.thread_identifier = self._GetValueFromStructure(
            structure, "thread_identifier"
        )
        parser_mediator.ProduceEventData(event_data)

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
        self._ParseLine(parser_mediator, structure)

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
            if len(time_elements_structure) == 5:
                month, day_of_month, hours, minutes, seconds = time_elements_structure
                self._UpdateYear(month)
                relative_year = self._GetRelativeYear()
                time_elements_tuple = (
                    relative_year,
                    month,
                    day_of_month,
                    hours,
                    minutes,
                    seconds,
                )
                date_time = dfdatetime_time_elements.TimeElements(
                    is_delta=True, time_elements_tuple=time_elements_tuple
                )
            else:
                month, day_of_month, hours, minutes, seconds, microseconds = (
                    time_elements_structure
                )
                self._UpdateYear(month)
                relative_year = self._GetRelativeYear()
                time_elements_tuple = (
                    relative_year,
                    month,
                    day_of_month,
                    hours,
                    minutes,
                    seconds,
                    microseconds,
                )
                date_time = dfdatetime_time_elements.TimeElementsInMicroseconds(
                    is_delta=True, time_elements_tuple=time_elements_tuple
                )

            date_time.is_local_time = True

            return date_time

        except (IndexError, TypeError, ValueError) as exception:
            raise errors.ParseError(
                f"Unable to parse time elements with error: {exception!s}"
            )

    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Check if the log record has the minimal structure required by the parser.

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

        date_time_structure = self._GetValueFromStructure(structure, "date_time")

        try:
            time_elements_structure = self._HEADER_DATE_TIME.parse_string(
                date_time_structure
            )
        except pyparsing.ParseException:
            return False

        try:
            year, month, day_of_month, hours, minutes, seconds = time_elements_structure

            time_elements_tuple = (year, month, day_of_month, hours, minutes, seconds)

            dfdatetime_time_elements.TimeElements(
                time_elements_tuple=time_elements_tuple
            )
        except (IndexError, TypeError, ValueError):
            return False

        self._SetEstimatedYear(parser_mediator)

        return True


text_parser.TextLogParser.RegisterPlugin(GoogleLogTextPlugin)
