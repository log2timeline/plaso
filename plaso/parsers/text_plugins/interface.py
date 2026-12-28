"""This file contains the interface for text plugins."""

import abc
import codecs
import os

import pyparsing

from plaso.lib import errors
from plaso.parsers import logger
from plaso.parsers import plugins
from plaso.parsers import text_parser


class TextPlugin(plugins.BasePlugin):
    """The interface for text plugins."""

    NAME = "text_plugin"
    DATA_FORMAT = "Text file"

    ENCODING = None

    # List of tuples of pyparsing expression per unique identifier that define
    # the supported grammar.
    _LINE_STRUCTURES = []

    # PyParsing grammar used to verify the text-log file format. Note that since
    # this is called often it should optimize on failing fast.
    VERIFICATION_GRAMMAR = None
    VERIFICATION_LITERALS = None

    # The maximum number of consecutive lines that do not match the grammar before
    # aborting parsing, or if lines were parsed before, skipping lines until
    # a line matches the grammar.
    _MAXIMUM_CONSECUTIVE_LINE_FAILURES = 20

    # The maximum number of times per file that lines are skipped until a line
    # matches the grammar, before aborting parsing.
    _MAXIMUM_NUMBER_OF_RESYNCS = 3

    # The maximum number of lines skipped during a single resync before aborting
    # parsing.
    _MAXIMUM_RESYNC_LINES = 1000

    # Message of the exception that stops the scan for a match that starts on
    # the first line.
    _END_OF_FIRST_LINE = "End of first line"

    def __init__(self):
        """Initializes a parser."""
        super().__init__()
        self._current_offset = 0
        self._encoding_error_handler_name = f"text_parser_handler_{self.NAME:s}"
        self._parser_mediator = None
        self._pyparsing_grammar = None
        self._pyparsing_first_line_grammar = None

        codecs.register_error(
            self._encoding_error_handler_name, self._EncodingErrorHandler
        )

        self._SetLineStructures(self._LINE_STRUCTURES)

    def _EncodingErrorHandler(self, exception):
        """Encoding error handler.

        Args:
          exception [UnicodeDecodeError]: exception.

        Returns:
          tuple[str, int]: replacement string and a position where encoding should
              continue.

        Raises:
          TypeError: if exception is not of type UnicodeDecodeError.
        """
        if not isinstance(exception, UnicodeDecodeError):
            raise TypeError("Unsupported exception type.")

        byte_value = exception.object[exception.start]
        if self._parser_mediator:
            offset = self._current_offset + exception.start
            self._parser_mediator.ProduceWarning(
                f"error decoding 0x{byte_value:02x} at offset: {offset:d}"
            )

        return f"\\x{byte_value:02x}", exception.start + 1

    def _GetDecimalValueFromStructure(self, structure, name):
        """Retrieves a decimal integer value from a Pyparsing structure.

        Args:
          structure (pyparsing.ParseResults): tokens from a parsed log line.
          name (str): name of the token.

        Returns:
          int: decimal integer value or None if not available or invalid.
        """
        integer_value = self._GetValueFromStructure(structure, name)

        try:
            return int(integer_value, 10)
        except (TypeError, ValueError):
            pass

        return None

    def _GetStringValueFromStructure(self, structure, name):
        """Retrieves a string value from a Pyparsing structure.

        Args:
          structure (pyparsing.ParseResults): tokens from a parsed log line.
          name (str): name of the token.

        Returns:
          str: string value or None if not available or empty.
        """
        string_value = self._GetValueFromStructure(structure, name, default_value="")
        return string_value.strip() or None

    def _GetValueFromStructure(self, structure, name, default_value=None):
        """Retrieves a token value from a Pyparsing structure.

        This method ensures the token value is set to the default value when
        the token is not present in the structure. Instead of returning
        the Pyparsing default value of an empty byte stream (b'').

        Args:
          structure (pyparsing.ParseResults): tokens from a parsed log line.
          name (str): name of the token.
          default_value (Optional[object]): default value.

        Returns:
          object: value in the token or default value if the token is not available
              in the structure.
        """
        value = structure.get(name, default_value)
        if isinstance(value, pyparsing.ParseResults) and not value:
            # Ensure the return value is not an empty pyparsing.ParseResults otherwise
            # serialization will fail.
            return None

        return value

    def _ParseFinalize(self, parser_mediator):  # pylint: disable=unused-argument
        """Finalizes parsing.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
        """
        return

    def _ParseHeader(
        self, parser_mediator, text_reader
    ):  # pylint: disable=unused-argument
        """Parses a text-log file header.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Raises:
          ParseError: when the header cannot be parsed.
        """
        return

    def _ParseLines(self, parser_mediator, text_reader):
        """Parses lines of text using a pyparsing definition.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.
        """
        consecutive_line_failures = 0
        first_failed_line_number = 0
        # Whether a record was parsed since the start of the file or the last resync.
        has_parsed_lines = False
        number_of_resyncs = 0

        try:
            text_reader.ReadLines()
            self._current_offset = text_reader.get_offset()
        except UnicodeDecodeError as exception:
            parser_mediator.ProduceWarning(
                f"unable to read and decode log line at offset: "
                f"{self._current_offset:d} with error: {exception!s}"
            )
            return

        while text_reader.lines:
            if parser_mediator.abort:
                break

            if consecutive_line_failures > self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:
                # Abort if no line was parsed since the start of the file or since
                # the previous resync, or if the maximum number of resyncs is reached.
                if not has_parsed_lines and not number_of_resyncs:
                    parser_mediator.ProduceWarning(
                        f"more than {self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:d} "
                        f"consecutive failures to parse lines."
                    )
                    break

                if not has_parsed_lines:
                    parser_mediator.ProduceWarning(
                        f"more than {self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:d} "
                        f"consecutive failures to parse lines, no lines parsed "
                        f"since the previous resync."
                    )
                    break

                if number_of_resyncs >= self._MAXIMUM_NUMBER_OF_RESYNCS:
                    parser_mediator.ProduceWarning(
                        f"more than {self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:d} "
                        f"consecutive failures to parse lines, maximum number of "
                        f"resyncs: {self._MAXIMUM_NUMBER_OF_RESYNCS:d} reached."
                    )
                    break

                # Since the plugin parsed lines of this file before, skip lines
                # until a line matches the grammar, instead of aborting.
                number_of_resyncs += 1
                has_parsed_lines = False

                decode_error = None
                resync_matched = True
                try:
                    resync_matched = self._SkipLinesUntilMatch(
                        parser_mediator, text_reader
                    )
                except UnicodeDecodeError as exception:
                    decode_error = exception

                if not resync_matched:
                    parser_mediator.ProduceWarning(
                        f"more than {self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:d} "
                        f"consecutive failures to parse lines, unable to parse lines: "
                        f"{first_failed_line_number:d} to {text_reader.line_number:d}, "
                        f"maximum number of skipped lines: "
                        f"{self._MAXIMUM_RESYNC_LINES:d} reached."
                    )
                    break

                parser_mediator.ProduceWarning(
                    f"more than {self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:d} "
                    f"consecutive failures to parse lines, unable to parse lines: "
                    f"{first_failed_line_number:d} to {text_reader.line_number:d}."
                )
                if decode_error:
                    parser_mediator.ProduceWarning(
                        f"unable to read and decode log line at offset: "
                        f"{self._current_offset:d} with error: {decode_error!s}"
                    )
                    break

                consecutive_line_failures = 0
                continue

            try:
                key, structure, _, end = self._ParseString(text_reader.lines)

            except errors.ParseError as exception:
                line = text_reader.ReadLine()
                # Pyparsing does not appear to detect single empty lines hence that
                # we ignore them here.
                if not line:
                    continue

                logger.debug(f"unable to parse string with error: {exception!s}")

                if len(line) > 80:
                    truncated_line = line[:77]
                    line = f"{truncated_line:s}..."

                parser_mediator.ProduceWarning(
                    f"unable to parse log line: {text_reader.line_number:d} "
                    f'"{line:s}"'
                )
                if not consecutive_line_failures:
                    first_failed_line_number = text_reader.line_number

                consecutive_line_failures += 1

                continue

            consecutive_line_failures = 0

            if key != "_line_continuation" or structure:
                try:
                    # TODO: use a callback per key.
                    self._ParseRecord(parser_mediator, key, structure)

                except errors.ParseError as exception:
                    parser_mediator.ProduceWarning(
                        f"unable to parse record: {key:s} with error: {exception!s}"
                    )
                else:
                    if key != "_line_continuation":
                        has_parsed_lines = True

            text_reader.SkipAhead(end)

            try:
                text_reader.ReadLines()
                self._current_offset = text_reader.get_offset()
            except UnicodeDecodeError as exception:
                parser_mediator.ProduceWarning(
                    f"unable to read and decode log line at offset: "
                    f"{self._current_offset:d} with error: {exception!s}"
                )
                break

    @abc.abstractmethod
    def _ParseRecord(self, parser_mediator, key, structure):
        """Parses a pyparsing structure.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          key (str): name of the parsed structure.
          structure (pyparsing.ParseResults): tokens from a parsed log line.

        Raises:
          ParseError: when the structure type is unknown.
        """

    @classmethod
    def _IsOnFirstLine(cls, string, location, unused_tokens):
        """Determines if a location is on the first line of a string.

        Args:
          string (str): string being parsed.
          location (int): location in the string.
          unused_tokens (pyparsing.ParseResults): tokens.

        Returns:
          bool: True if the location is 0 or before the first newline.
        """
        return location == 0 or string.find("\n", 0, location + 1) == -1

    def _ScanFirstLineMatch(self, string):
        """Scans for the first grammar match that starts on the first line.

        This is equivalent to pyparsing.ParserElement.scan_string() with
        max_matches=1 but only attempts to match at offsets before the first
        newline. A match that _ParseString() accepts must start before the first
        newline (a match that starts on a later line is rejected as having a
        preceding line), so there is no need to let pyparsing walk the remainder
        of the forward read buffer one character at a time searching for a match
        that would be discarded anyway. The full string is still used as the parse
        input so multi-line grammars can look ahead past the first newline.

        Args:
          string (str): string.

        Returns:
          tuple[pyparsing.ParseResults, int, int] or None: parsed tokens, start
              and end offset, or None if there is no match starting on the first
              line.
        """
        try:
            return next(
                self._pyparsing_first_line_grammar.scan_string(string, max_matches=1),
                None,
            )

        except pyparsing.ParseFatalException as exception:
            # The scan reached the first newline without a match.
            if exception.msg != self._END_OF_FIRST_LINE:
                raise

        return None

    def _ParseString(self, string):
        """Parses a string for known grammar.

        Args:
          string (str): string.

        Returns:
          tuple[str, pyparsing.ParseResults, int, int]: key, parsed tokens, start
              and end offset.

        Raises:
          ParseError: when the string cannot be parsed by the grammar.
        """
        first_newline_offset = string.find("\n")

        structure = None
        start = 0
        end = 0
        try:
            if first_newline_offset == -1 or self._pyparsing_grammar.ignoreExprs:
                # The forward read buffer contains no newline or the grammar has
                # ignore expressions, so fall back to an unbounded scan to preserve
                # the original behavior.
                structure_generator = self._pyparsing_grammar.scan_string(
                    string, max_matches=1
                )
                structure, start, end = next(structure_generator)

            else:
                match = self._ScanFirstLineMatch(string)
                if match is not None:
                    structure, start, end = match

        except StopIteration:
            structure = None

        except pyparsing.ParseException as exception:
            raise errors.ParseError(exception)

        if not structure:
            raise errors.ParseError("No match found.")

        if start > 0 and "\n" in string[: start + 1]:
            raise errors.ParseError("Found a line preceding match.")

        # Unwrap the line structure and retrieve its name (key).
        keys = list(structure.keys())
        if len(keys) != 1:
            raise errors.ParseError("Missing key of line structructure.")

        return keys[0], structure[0], start, end

    def _SetLineStructures(self, line_structures):
        """Sets the line structures.

        Args:
          line_structures ([(str, pyparsing.ParserElement)]): tuples of pyparsing
              expressions to parse a line and their names.
        """
        self._pyparsing_grammar = None

        for key, expression in line_structures:
            # Wrap the line structures in groups with a result name to build a single
            # pyparsing grammar.
            if not isinstance(expression, pyparsing.Group):
                expression = pyparsing.Group(expression).set_results_name(key)

            if not self._pyparsing_grammar:
                self._pyparsing_grammar = expression
            else:
                self._pyparsing_grammar |= expression

        # Override Pyparsing's default replacement of tabs with spaces to
        # SkipAhead() the correct number of bytes after a match.
        self._pyparsing_grammar.parse_with_tabs()

        # Override Pyparsing's whitespace characters to spaces only.
        self._pyparsing_grammar.set_default_whitespace_chars(" ")

        # Prefix the grammar with an empty expression that stops scan_string()
        # in _ScanFirstLineMatch() once it reaches the first newline. The empty
        # expression has the whitespace characters of the grammar so that
        # scan_string() skips the same leading whitespace.
        first_line_condition = (
            pyparsing.Empty()
            .set_whitespace_chars(self._pyparsing_grammar.whiteChars)
            .add_condition(
                self._IsOnFirstLine, fatal=True, message=self._END_OF_FIRST_LINE
            )
        )
        self._pyparsing_first_line_grammar = (
            first_line_condition + self._pyparsing_grammar
        )
        self._pyparsing_first_line_grammar.parse_with_tabs()

    def _SkipLinesUntilMatch(self, parser_mediator, text_reader):
        """Skips lines until a line starts with a match of the grammar.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Returns:
          bool: True if a matching line was found, end-of-file was reached, or
              parsing was aborted; False if the maximum number of skipped lines
              was reached.

        Raises:
          UnicodeDecodeError: if the text cannot be decoded.
        """
        skipped_lines = 0
        while not parser_mediator.abort:
            previous_lines_size = text_reader.lines_size
            text_reader.ReadLines()
            self._current_offset = text_reader.get_offset()

            if not text_reader.lines:
                return True

            lines = text_reader.lines
            lines_size = text_reader.lines_size
            at_eof = (
                lines_size < text_reader.BUFFER_SIZE
                and lines_size == previous_lines_size
            )
            offset = 0
            lines_skipped_in_chunk = 0
            matched = False
            limit_reached = False

            while offset < lines_size and not parser_mediator.abort:
                if (
                    not at_eof
                    and offset > 0
                    and (lines_size - offset) < text_reader.BUFFER_SIZE
                ):
                    break

                line_end = lines.find("\n", offset)
                if line_end < 0:
                    if offset > 0:
                        break
                    line_slice_end = lines_size
                else:
                    line_slice_end = line_end

                if lines[offset:line_slice_end].strip():
                    try:
                        self._pyparsing_grammar.try_parse(lines, offset)
                        matched = True
                        break

                    except pyparsing.ParseBaseException:
                        pass

                if skipped_lines >= self._MAXIMUM_RESYNC_LINES:
                    limit_reached = True
                    break

                if line_end < 0:
                    text_reader.ReadLine()
                    skipped_lines += 1
                    offset = 0
                    lines_skipped_in_chunk = 0
                    break

                offset = line_end + 1
                lines_skipped_in_chunk += 1
                skipped_lines += 1

            if offset > 0:
                text_reader.line_number += lines_skipped_in_chunk
                text_reader.lines = lines[offset:]
                text_reader.lines_size -= offset

            if matched or parser_mediator.abort:
                return True

            if limit_reached:
                return False

            if at_eof and not text_reader.lines:
                return True

        return True

    def _VerifyString(self, string):
        """Checks a string for known grammar.

        Args:
          string (str): string.

        Returns:
          pyparsing.ParseResults: parsed tokens.

        Raises:
          ParseError: when the string cannot be parsed by the grammar.
        """
        try:
            structure = self.VERIFICATION_GRAMMAR.parse_string(string)
        except pyparsing.ParseException as exception:
            raise errors.ParseError(exception)

        if not structure:
            raise errors.ParseError("No match found.")

        return structure

    def ScoreText(self, text):
        """Scores how well the plugin's line grammar matches a text sample.

        Args:
          text (str): decoded text sample.

        Returns:
          tuple[int, int, int]: number of matched records, number of failed
              lines, and number of matched characters.
        """
        if not text or not self._pyparsing_grammar:
            return 0, 0, 0

        lines = text
        matched_records = 0
        failed_lines = 0
        matched_characters = 0
        consecutive_line_failures = 0

        while lines:
            if consecutive_line_failures > self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:
                break

            try:
                key, _, _, end = self._ParseString(lines)
            except errors.ParseError:
                newline_offset = lines.find("\n")
                if newline_offset == -1:
                    line = lines
                    lines = ""
                else:
                    line = lines[:newline_offset]
                    lines = lines[newline_offset + 1 :]

                if not line.strip():
                    continue

                failed_lines += 1
                consecutive_line_failures += 1
                continue

            if end <= 0:
                newline_offset = lines.find("\n")
                if newline_offset == -1:
                    break
                lines = lines[newline_offset + 1 :]
                continue

            if key != "_line_continuation":
                consecutive_line_failures = 0
                matched_records += 1
                matched_characters += end

            lines = lines[end:]

        return matched_records, failed_lines, matched_characters

    @abc.abstractmethod
    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Returns:
          bool: True if this is the correct plugin, False otherwise.
        """

    # pylint: disable=arguments-differ
    def Process(self, parser_mediator, file_object=None, **kwargs):
        """Extracts events from a text log file.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          file_object (Optional[dfvfs.FileIO]): a file-like object.
        """
        # This will raise if unhandled keyword arguments are passed.
        super().Process(parser_mediator)

        # Keep a reference to the parser mediator for the encoding error handler.
        self._parser_mediator = parser_mediator

        try:
            # Set the offset to the beginning of the file.
            file_object.seek(0, os.SEEK_SET)
            self._current_offset = 0

            encoding = self.ENCODING
            if not encoding:
                encoding = parser_mediator.GetCodePage()

            text_reader = text_parser.EncodedTextReader(
                file_object,
                encoding=encoding,
                encoding_errors=self._encoding_error_handler_name,
            )
            try:
                text_reader.ReadLines()
                self._current_offset = text_reader.get_offset()
            except UnicodeDecodeError as exception:
                parser_mediator.ProduceWarning(
                    f"unable to read and decode log line at offset: "
                    f"{self._current_offset:d} with error: {exception!s}"
                )
                return

            try:
                self._ParseHeader(parser_mediator, text_reader)
            except (UnicodeDecodeError, errors.ParseError) as exception:
                parser_mediator.ProduceWarning(
                    f"unable to parse header with error: {exception!s}"
                )
                return

            self._ParseLines(parser_mediator, text_reader)

            self._ParseFinalize(parser_mediator)

        finally:
            self._parser_mediator = None


class TextPluginWithLineContinuation(TextPlugin):
    """The interface for text plugins with line continuation."""

    # pylint: disable=abstract-method

    _MAXIMUM_CONTINUATION_SIZE = 1024 * 1024

    def __init__(self):
        """Initializes a text parser plugin."""
        super().__init__()
        self._continuation_size = 0
        self._continuation_truncated = False
        self._last_string_match = None

    def _TruncateContinuation(self, continuation_string):
        """Caps accumulated continuation text per record to bound memory usage.

        Args:
          continuation_string (str): continuation text chunk.

        Returns:
          str: continuation text to pass to _ParseRecord, or empty string if the
              maximum continuation size has been reached.
        """
        remaining = self._MAXIMUM_CONTINUATION_SIZE - self._continuation_size
        if remaining <= 0:
            if not self._continuation_truncated and self._parser_mediator:
                self._parser_mediator.ProduceWarning(
                    f"Line continuation exceeds maximum size of "
                    f"{self._MAXIMUM_CONTINUATION_SIZE:d} characters; truncating."
                )
            self._continuation_truncated = True
            return ""

        if len(continuation_string) > remaining:
            self._continuation_size = self._MAXIMUM_CONTINUATION_SIZE
            if not self._continuation_truncated and self._parser_mediator:
                self._parser_mediator.ProduceWarning(
                    f"Line continuation exceeds maximum size of "
                    f"{self._MAXIMUM_CONTINUATION_SIZE:d} characters; truncating."
                )
            self._continuation_truncated = True
            return continuation_string[:remaining]

        self._continuation_size += len(continuation_string)
        return continuation_string

    def Process(self, parser_mediator, file_object=None, **kwargs):
        """Extracts events from a text log file.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          file_object (Optional[dfvfs.FileIO]): a file-like object.
        """
        self._continuation_size = 0
        self._continuation_truncated = False
        self._last_string_match = None
        try:
            super().Process(parser_mediator, file_object=file_object, **kwargs)
        finally:
            self._continuation_size = 0
            self._continuation_truncated = False
            self._last_string_match = None

    def ScoreText(self, text):
        """Scores how well the plugin's line grammar matches a text sample.

        Args:
          text (str): decoded text sample.

        Returns:
          tuple[int, int, int]: number of matched records, number of failed
              lines, and number of matched characters.
        """
        saved_state = (
            self._continuation_size,
            self._continuation_truncated,
            self._last_string_match,
        )
        self._continuation_size = 0
        self._continuation_truncated = False
        self._last_string_match = None
        try:
            return super().ScoreText(text)
        finally:
            (
                self._continuation_size,
                self._continuation_truncated,
                self._last_string_match,
            ) = saved_state

    def _ParseString(self, string):
        """Parses a string for known grammar.

        Args:
          string (str): string.

        Returns:
          tuple[str, pyparsing.ParseResults, int, int]: key, parsed tokens, start
              and end offset.

        Raises:
          ParseError: when the string cannot be parsed by the grammar.
        """
        if self._last_string_match:
            last_string_match = self._last_string_match
            self._last_string_match = None
            self._continuation_size = 0
            self._continuation_truncated = False
            return last_string_match

        try:
            structure_generator = self._pyparsing_grammar.scan_string(
                string, max_matches=1
            )
            structure, start, end = next(structure_generator)

        except StopIteration:
            structure = None

        except pyparsing.ParseException as exception:
            raise errors.ParseError(exception)

        if not structure:
            end_offset = len(string)
            if end_offset >= text_parser.EncodedTextReader.BUFFER_SIZE:
                last_newline = string.rfind("\n") + 1
                if (
                    0 < last_newline < end_offset
                    and end_offset - last_newline
                    < text_parser.EncodedTextReader.BUFFER_SIZE
                ):
                    end_offset = last_newline

            continuation = self._TruncateContinuation(string[:end_offset])
            return "_line_continuation", continuation, 0, end_offset

        # Unwrap the line structure and retrieve its name (key).
        keys = list(structure.keys())
        if len(keys) != 1:
            raise errors.ParseError("Missing key of line structructure.")

        if start == 0:
            self._continuation_size = 0
            self._continuation_truncated = False
            return keys[0], structure[0], start, end

        self._last_string_match = (keys[0], structure[0], 0, end - start)
        continuation = self._TruncateContinuation(string[:start])
        return "_line_continuation", continuation, 0, start
