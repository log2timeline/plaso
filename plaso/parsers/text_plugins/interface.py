"""This file contains the interface for text plugins."""

import abc
import codecs
import os

import pyparsing

from plaso.lib import errors
from plaso.lib import grammar_regex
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
    # aborting parsing.
    _MAXIMUM_CONSECUTIVE_LINE_FAILURES = 20

    # The number of strings to parse with pyparsing before the grammar is translated
    # into regular expressions, which takes more time than parsing a small file.
    _MINIMUM_NUMBER_OF_STRINGS_FOR_REGEX = 50

    # Message of the exception that stops the scan for a match that starts on
    # the first line.
    _END_OF_FIRST_LINE = "End of first line"

    def __init__(self):
        """Initializes a parser."""
        super().__init__()
        self._current_offset = 0
        self._grammar_regex = None
        self._number_of_strings_until_regex = 0
        self._parser_mediator = None
        self._pyparsing_grammar = None
        self._pyparsing_first_line_grammar = None

        codecs.register_error("text_parser_handler", self._EncodingErrorHandler)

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

        return f"\\x{byte_value:2x}", exception.start + 1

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
                parser_mediator.ProduceWarning(
                    f"more than {self._MAXIMUM_CONSECUTIVE_LINE_FAILURES:d} "
                    f"consecutive failures to parse lines."
                )
                break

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
                consecutive_line_failures += 1

                continue

            consecutive_line_failures = 0

            try:
                # TODO: use a callback per key.
                self._ParseRecord(parser_mediator, key, structure)

            except errors.ParseError as exception:
                parser_mediator.ProduceWarning(
                    f"unable to parse record: {key:s} with error: {exception!s}"
                )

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

    @staticmethod
    def _IsOnFirstLine(string, location, unused_tokens):
        """Determines if a location is on the first line of a string.

        Args:
          string (str): string being parsed.
          location (int): location in the string.
          unused_tokens (pyparsing.ParseResults): tokens.

        Returns:
          bool: True if the location is 0 or before the first newline.
        """
        return location == 0 or string.find("\n", 0, location + 1) == -1

    def _ScanForMatch(self, string, first_line_only=False):
        """Scans for the first grammar match.

        Args:
          string (str): string.
          first_line_only (Optional[bool]): True if the match should start on
              the first line of the string.

        Returns:
          tuple[pyparsing.ParseResults, int, int] or None: parsed tokens, start
              and end offset, or None if there is no match.
        """
        if self._number_of_strings_until_regex > 0:
            self._number_of_strings_until_regex -= 1
            if self._number_of_strings_until_regex == 0:
                try:
                    self._grammar_regex = grammar_regex.GrammarRegex(
                        self._pyparsing_grammar
                    )
                except grammar_regex.UnsupportedGrammar as exception:
                    logger.debug(f"{self.NAME:s}: {exception!s}")

        if self._grammar_regex:
            match = self._grammar_regex.Match(string)
            if match:
                return match

            offset = self._grammar_regex.FindOffset(
                string, first_line_only=first_line_only
            )
            if offset is None:
                return None

            if offset > 0:
                match = self._grammar_regex.Match(string, offset=offset)
                if match:
                    return match

        if first_line_only:
            match = self._ScanFirstLineMatch(string)
        else:
            match = next(
                self._pyparsing_grammar.scan_string(string, max_matches=1), None
            )

        if not match and self._number_of_strings_until_regex > 1:
            # Scanning a string without a match is slow, hence do not wait.
            self._number_of_strings_until_regex = 1

        return match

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
        # If the forward read buffer contains no newline or the grammar has ignore
        # expressions, fall back to an unbounded scan to preserve the original
        # behavior.
        first_line_only = "\n" in string and not self._pyparsing_grammar.ignoreExprs

        try:
            match = self._ScanForMatch(string, first_line_only=first_line_only)
        except pyparsing.ParseException as exception:
            raise errors.ParseError(exception)

        if not match or not match[0]:
            raise errors.ParseError("No match found.")

        structure, start, end = match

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

        self._grammar_regex = None
        self._number_of_strings_until_regex = self._MINIMUM_NUMBER_OF_STRINGS_FOR_REGEX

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
                file_object, encoding=encoding, encoding_errors="text_parser_handler"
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
            except UnicodeDecodeError as exception:
                parser_mediator.ProduceWarning(
                    f"unable to parser header with error: {exception!s}"
                )
                return

            self._ParseLines(parser_mediator, text_reader)

            self._ParseFinalize(parser_mediator)

        finally:
            self._parser_mediator = None


class TextPluginWithLineContinuation(TextPlugin):
    """The interface for text plugins with line continuation."""

    # pylint: disable=abstract-method

    def __init__(self):
        """Initializes a text parser plugin."""
        super().__init__()
        self._last_string_match = None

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
            return last_string_match

        try:
            match = self._ScanForMatch(string)
        except pyparsing.ParseException as exception:
            raise errors.ParseError(exception)

        if not match or not match[0]:
            return "_line_continuation", string, 0, len(string)

        structure, start, end = match

        # Unwrap the line structure and retrieve its name (key).
        keys = list(structure.keys())
        if len(keys) != 1:
            raise errors.ParseError("Missing key of line structructure.")

        if start == 0:
            return keys[0], structure[0], start, end

        self._last_string_match = (keys[0], structure[0], 0, end - start)
        return "_line_continuation", string[:start], 0, start
