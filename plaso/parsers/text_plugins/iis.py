"""Text parser plugin for Microsoft IIS log files."""

import ipaddress
import os
import re

import pyparsing

from dfdatetime import time_elements as dfdatetime_time_elements

from plaso.containers import events
from plaso.lib import errors
from plaso.parsers import plugins
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import interface


class IISEventData(events.EventData):
    """IIS log event data.

    Attributes:
      cs_cookie (str): Content of a sent or received cookie.
      cs_host (str): HTTP host header name.
      cs_referrer (str): Site that referred to the requested site.
      cs_uri_query (str): URI query that was requested.
      cs_username (str): Username of the authenticated user that accessed the server.
      destination_ip_address (str): IP address of the server that generated the
          logged activity.
      destination_port (int): Server port number.
      http_method (str): HTTP request method, such as GET or POST.
      http_status_code (int): HTTP status code that was returned by the server.
      last_written_time (dfdatetime.DateTimeValues): entry last written date and time.
      protocol_version (str): HTTP protocol version that was used.
      received_bytes (int): Number of bytes received and processed by the server.
      requested_uri_stem (str): File requested, such as index.php or Default.htm
      s_computername (str): Name of the server that generated the logged activity.
      s_sitename (str): Service name and instance number that was running on the client.
      sc_substatus (int): HTTP substatus error code that was returned by the server.
      sc_win32_status (int): Windows status code of the server.
      sent_bytes (int): Number of bytes sent by the server.
      source_ip_address (str): IP address of the client that made the request.
      time_taken (int): Time taken, in milliseconds, to process the request.
      user_agent (str): User agent that was used.
    """

    DATA_TYPE = "iis:log:line"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.cs_cookie = None
        self.cs_host = None
        self.cs_referrer = None
        self.cs_uri_query = None
        self.cs_username = None
        self.destination_ip_address = None
        self.destination_port = None
        self.http_method = None
        self.http_status_code = None
        self.last_written_time = None
        self.protocol_version = None
        self.received_bytes = None
        self.requested_uri_stem = None
        self.s_computername = None
        self.sc_substatus = None
        self.sc_win32_status = None
        self.sent_bytes = None
        self.source_ip_address = None
        self.s_sitename = None
        self.time_taken = None
        self.user_agent = None


class WinIISTextPlugin(interface.TextPlugin):
    """Text parser plugin for Microsoft IIS log files."""

    NAME = "winiis"
    DATA_FORMAT = "Microsoft IIS log file"

    # Use latin-1 during format verification so non-UTF-8 ANSI bytes (e.g.
    # Windows-1252) inside the initial 64 KiB read buffer do not prevent the
    # plugin from claiming the file. Individual lines are decoded in Process()
    # as UTF-8 with fallback to the mediator's code page.
    ENCODING = "latin-1"

    _READ_BUFFER_SIZE = 65536

    _DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
    _TIME_RE = re.compile(r"^(\d{2}):(\d{2}):(\d{2})$")
    _DATE_DIRECTIVE_RE = re.compile(
        r"^#Date:\s+(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2}):(\d{2})\s*$"
    )
    _IPV6_ZONE_INDEX_RE = re.compile(r"^[A-Za-z0-9._-]+$")

    # Default IIS 6.0 field list used when no #Fields directive is present.
    _DEFAULT_FIELDS = (
        "date",
        "time",
        "s-sitename",
        "s-ip",
        "cs-method",
        "cs-uri-stem",
        "cs-uri-query",
        "s-port",
        "cs-username",
        "c-ip",
        "cs(User-Agent)",
        "sc-status",
        "sc-substatus",
        "sc-win32-status",
    )

    _INTEGER_FIELDS = frozenset(
        [
            "cs-bytes",
            "s-port",
            "sc-bytes",
            "sc-status",
            "sc-substatus",
            "sc-win32-status",
            "time-taken",
        ]
    )

    _IP_FIELDS = frozenset(["c-ip", "s-ip"])

    # Mapping of W3C field names to IISEventData attribute names.
    _FIELD_ATTRIBUTE_MAP = {
        "c-ip": "source_ip_address",
        "cs(Cookie)": "cs_cookie",
        "cs(Referer)": "cs_referrer",
        "cs(Referrer)": "cs_referrer",
        "cs(User-Agent)": "user_agent",
        "cs-bytes": "received_bytes",
        "cs-host": "cs_host",
        "cs-method": "http_method",
        "cs-uri-query": "cs_uri_query",
        "cs-uri-stem": "requested_uri_stem",
        "cs-username": "cs_username",
        "cs-version": "protocol_version",
        "s-computername": "s_computername",
        "s-ip": "destination_ip_address",
        "s-port": "destination_port",
        "s-sitename": "s_sitename",
        "sc-bytes": "sent_bytes",
        "sc-status": "http_status_code",
        "sc-substatus": "sc_substatus",
        "sc-win32-status": "sc_win32_status",
        "time-taken": "time_taken",
    }

    _KNOWN_FIELDS = frozenset(_FIELD_ATTRIBUTE_MAP.keys()) | frozenset(["date", "time"])

    _END_OF_LINE = pyparsing.Suppress(pyparsing.LineEnd())

    _COMMENT_SOFTWARE_LINE = (
        pyparsing.Regex(
            r"#Software: Microsoft Internet Information Services [0-9]+\.[0-9]+"
        )
        + _END_OF_LINE
    )

    VERIFICATION_GRAMMAR = (
        pyparsing.ZeroOrMore(
            pyparsing.Regex(r"#(Date|Fields|Version): .*") + _END_OF_LINE
        )
        + _COMMENT_SOFTWARE_LINE
    )

    VERIFICATION_LITERALS = ["#Software: Microsoft Internet Information Services "]

    _LINE_STRUCTURES = [
        (
            "comment_line",
            pyparsing.LineStart()
            + pyparsing.Suppress("#")
            + pyparsing.rest_of_line()
            + _END_OF_LINE,
        ),
        (
            "log_line",
            pyparsing.LineStart() + pyparsing.Regex(r"[^\r\n]+") + _END_OF_LINE,
        ),
    ]

    def __init__(self):
        """Initializes a parser."""
        super().__init__()
        self._day_of_month = None
        self._fields = list(self._DEFAULT_FIELDS)
        self._month = None
        self._year = None

    def _DecodeLine(self, parser_mediator, raw_line):
        """Decodes a raw log line as UTF-8, falling back to the mediator code page.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          raw_line (bytes): raw line bytes without line terminators.

        Returns:
          str: decoded line.
        """
        try:
            return raw_line.decode("utf-8")
        except UnicodeDecodeError:
            pass

        codepage = parser_mediator.GetCodePage() or "cp1252"
        normalized_codepage = codepage.lower().replace("_", "-")
        if normalized_codepage in ("utf-8", "utf8"):
            return raw_line.decode("utf-8", errors=self._encoding_error_handler_name)

        return raw_line.decode(codepage, errors=self._encoding_error_handler_name)

    def _IsValidIPAddress(self, value):
        """Checks whether a token is a valid IPv4 or IPv6 (with optional zone) IP.

        Args:
          value (str): IP address token.

        Returns:
          bool: True if the token is a valid IP address.
        """
        address, separator, zone_index = value.partition("%")
        try:
            ip_object = ipaddress.ip_address(address)
        except ValueError:
            return False

        if separator:
            if ip_object.version != 6 or not self._IPV6_ZONE_INDEX_RE.match(zone_index):
                return False

        return True

    def _ParseDirectiveLine(self, parser_mediator, line):
        """Parses a W3C metadata directive line starting with '#'.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          line (str): directive line starting with '#'.
        """
        if line.startswith("#Fields:"):
            fields = line[len("#Fields:") :].strip()
            if fields:
                self._ParseFieldsMetadata(parser_mediator, fields)
            return

        if line.startswith("#Date:"):
            match = self._DATE_DIRECTIVE_RE.match(line)
            if match:
                self._year = int(match.group(1), 10)
                self._month = int(match.group(2), 10)
                self._day_of_month = int(match.group(3), 10)

    def _ParseFieldsMetadata(self, parser_mediator, fields):
        """Parses the #Fields metadata and updates the active field list.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          fields (str): space-separated field definitions.
        """
        parsed_fields = []
        for member in fields.split():
            if not member:
                continue

            if member not in self._KNOWN_FIELDS:
                parser_mediator.ProduceWarning(
                    f"missing definition for field: {member:s} defaulting to URI"
                )
            parsed_fields.append(member)

        if parsed_fields:
            self._fields = parsed_fields

    def _ParseLogLine(self, parser_mediator, line_number, line):
        """Parses a single space-delimited IIS log line.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          line_number (int): 1-based line number in the file.
          line (str): decoded log line.
        """
        tokens = re.split("[\t ]+", line)
        if len(tokens) != len(self._fields):
            truncated_line = f"{line[:77]:s}..." if len(line) > 80 else line
            parser_mediator.ProduceWarning(
                f'unable to parse log line: {line_number:d} "{truncated_line:s}"'
            )
            return

        event_data = IISEventData()
        corrupted = False
        date_elements = None
        time_elements = None

        for field_name, token in zip(self._fields, tokens):
            if field_name == "date":
                if token != "-":
                    match = self._DATE_RE.match(token)
                    if match:
                        date_elements = (
                            int(match.group(1), 10),
                            int(match.group(2), 10),
                            int(match.group(3), 10),
                        )
                    else:
                        corrupted = True
                        parser_mediator.ProduceWarning(
                            f"unable to parse date value: {token:s} on line: "
                            f"{line_number:d}"
                        )
                continue

            if field_name == "time":
                if token != "-":
                    match = self._TIME_RE.match(token)
                    if match:
                        time_elements = (
                            int(match.group(1), 10),
                            int(match.group(2), 10),
                            int(match.group(3), 10),
                        )
                    else:
                        corrupted = True
                        parser_mediator.ProduceWarning(
                            f"unable to parse time value: {token:s} on line: "
                            f"{line_number:d}"
                        )
                continue

            attribute_name = self._FIELD_ATTRIBUTE_MAP.get(field_name)
            if not attribute_name:
                continue

            if token == "-":
                continue

            if field_name in self._INTEGER_FIELDS:
                if token.isascii() and token.isdigit():
                    setattr(event_data, attribute_name, int(token, 10))
                else:
                    corrupted = True
                    parser_mediator.ProduceWarning(
                        f"unable to parse integer field: {field_name:s} value: "
                        f"{token:s} on line: {line_number:d}"
                    )
                continue

            if field_name in self._IP_FIELDS and not self._IsValidIPAddress(token):
                corrupted = True
                parser_mediator.ProduceWarning(
                    f"unable to parse IP address field: {field_name:s} value: "
                    f"{token:s} on line: {line_number:d}"
                )

            setattr(event_data, attribute_name, token)

        event_data.last_written_time, time_corrupted = self._BuildTimeElements(
            parser_mediator, line_number, date_elements, time_elements
        )
        corrupted = corrupted or time_corrupted

        parser_mediator.ProduceEventData(event_data, corrupted=corrupted)

    def _BuildTimeElements(
        self, parser_mediator, line_number, date_elements, time_elements
    ):
        """Builds a dfdatetime.TimeElements value from parsed date and time fields.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          line_number (int): 1-based line number in the file.
          date_elements (Optional[tuple[int, int, int]]): year, month, day.
          time_elements (Optional[tuple[int, int, int]]): hours, minutes, seconds.

        Returns:
          tuple[dfdatetime.TimeElements|None, bool]: date and time value (or None)
              and True if the date/time values were invalid or incomplete.
        """
        if time_elements is None:
            return None, False

        if date_elements is not None:
            year, month, day_of_month = date_elements
        else:
            year, month, day_of_month = self._year, self._month, self._day_of_month

        if year is None or month is None or day_of_month is None:
            parser_mediator.ProduceWarning(
                f"unable to determine date for time value on line: {line_number:d}"
            )
            return None, True

        hours, minutes, seconds = time_elements
        try:
            date_time = dfdatetime_time_elements.TimeElements(
                time_elements_tuple=(year, month, day_of_month, hours, minutes, seconds)
            )
        except ValueError as exception:
            parser_mediator.ProduceWarning(
                f"unable to parse time elements on line: {line_number:d} with "
                f"error: {exception!s}"
            )
            return None, True

        return date_time, False

    def _ParseRecord(self, parser_mediator, key, structure):
        """Parses a pyparsing structure.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          key (str): name of the parsed structure.
          structure (pyparsing.ParseResults): tokens from a parsed log line.
        """
        return

    _MAXIMUM_LINE_SIZE = 1024 * 1024

    def _ReadRawLines(self, file_object):
        """Streams raw byte lines with their starting file offset.

        Args:
          file_object (dfvfs.FileIO): file-like object.

        Yields:
          tuple[int, Optional[bytes]]: starting byte offset and raw line
              without trailing CR/LF characters, or None if the line exceeds
              _MAXIMUM_LINE_SIZE.
        """
        buffer_data = bytearray()
        line_offset = 0
        skipping_oversized_line = False
        oversized_line_offset = 0

        while True:
            chunk = file_object.read(self._READ_BUFFER_SIZE)
            if not chunk:
                if skipping_oversized_line:
                    yield oversized_line_offset, None
                elif buffer_data:
                    yield line_offset, bytes(buffer_data).rstrip(b"\r")
                break

            start = 0
            if skipping_oversized_line:
                newline_index = chunk.find(b"\n")
                if newline_index == -1:
                    line_offset += len(chunk)
                    continue

                yield oversized_line_offset, None
                line_offset += newline_index + 1
                start = newline_index + 1
                skipping_oversized_line = False

            buffer_data.extend(chunk[start:])
            offset = 0
            while True:
                newline_index = buffer_data.find(b"\n", offset)
                if newline_index == -1:
                    if offset:
                        del buffer_data[:offset]
                    if len(buffer_data) > self._MAXIMUM_LINE_SIZE:
                        oversized_line_offset = line_offset
                        line_offset += len(buffer_data)
                        buffer_data.clear()
                        skipping_oversized_line = True
                    break

                line_length = newline_index - offset
                if line_length > self._MAXIMUM_LINE_SIZE:
                    yield line_offset, None
                else:
                    raw_line = bytes(buffer_data[offset:newline_index]).rstrip(b"\r")
                    yield line_offset, raw_line

                line_offset += line_length + 1
                offset = newline_index + 1

    def _ResetState(self):
        """Resets stored values."""
        self._day_of_month = None
        self._fields = list(self._DEFAULT_FIELDS)
        self._month = None
        self._year = None

    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Returns:
          bool: True if this is the correct plugin, False otherwise.
        """
        sample_text = text_reader.lines
        if sample_text.startswith("\xef\xbb\xbf"):
            sample_text = sample_text[3:]

        try:
            self._VerifyString(sample_text)
        except errors.ParseError:
            return False

        self._ResetState()

        return True

    # pylint: disable=arguments-differ
    def Process(self, parser_mediator, file_object=None, **kwargs):
        """Extracts events from a Microsoft IIS W3C log file.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          file_object (Optional[dfvfs.FileIO]): a file-like object.
        """
        plugins.BasePlugin.Process(self, parser_mediator, **kwargs)

        self._ResetState()
        self._parser_mediator = parser_mediator

        try:
            file_object.seek(0, os.SEEK_SET)
            self._current_offset = 0

            for line_number, (byte_offset, raw_line) in enumerate(
                self._ReadRawLines(file_object), start=1
            ):
                if parser_mediator.abort:
                    break

                self._current_offset = byte_offset
                if raw_line is None:
                    parser_mediator.ProduceWarning(
                        f"unable to parse log line: {line_number:d} exceeding "
                        f"maximum line size of {self._MAXIMUM_LINE_SIZE:d} bytes."
                    )
                    continue

                line = self._DecodeLine(parser_mediator, raw_line)

                if line_number == 1 and line.startswith("\ufeff"):
                    line = line[1:]

                if not line.strip():
                    continue

                if line.startswith("#"):
                    self._ParseDirectiveLine(parser_mediator, line)
                    continue

                self._ParseLogLine(parser_mediator, line_number, line)

        finally:
            self._parser_mediator = None


text_parser.TextLogParser.RegisterPlugin(WinIISTextPlugin)
