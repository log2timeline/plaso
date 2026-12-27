#!/usr/bin/env python3
"""Tests for the text plugins interface."""

import io
import unittest

import pyparsing

from plaso.lib import errors
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import android_logcat
from plaso.parsers.text_plugins import dpkg
from plaso.parsers.text_plugins import interface
from plaso.parsers.text_plugins import postgresql

from tests.parsers import test_lib


class _FakeTextReader:
    """Fake text reader that raises a configured error on ReadLines."""

    def __init__(self, read_lines_error):
        """Initializes a fake text reader."""
        self._read_lines_error = read_lines_error

    def ReadLines(self):
        """Raises the configured error."""
        raise self._read_lines_error


class _FailOnSecondReadTextReader(text_parser.EncodedTextReader):
    """Encoded text reader that raises UnicodeDecodeError on the second read."""

    def __init__(self, file_object, encoding="utf-8"):
        """Initializes a test text reader."""
        super().__init__(file_object, encoding=encoding)
        self._read_count = 0

    def ReadLines(self):
        """Reads lines on the first call and raises UnicodeDecodeError after."""
        self._read_count += 1
        if self._read_count == 1:
            return super().ReadLines()
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")


class _FailingGrammar:
    """Fake pyparsing grammar whose scan_string raises a configured error."""

    # pylint: disable=invalid-name

    def __init__(self, exception):
        """Initializes a failing grammar."""
        self._exception = exception

    def scan_string(self, unused_string, **unused_kwargs):
        """Raises the configured exception."""
        raise self._exception


class _FailingScanDpkgPlugin(dpkg.DpkgTextPlugin):
    """Dpkg text plugin whose _ScanFirstLineMatch raises ParseException."""

    # pylint: disable=unused-argument
    def _ScanFirstLineMatch(self, string):
        """Raises pyparsing.ParseException."""
        raise pyparsing.ParseException("bad", 0, "parse failed")


class _EmptyVerificationDpkgPlugin(dpkg.DpkgTextPlugin):
    """Dpkg text plugin with an empty verification grammar."""

    VERIFICATION_GRAMMAR = pyparsing.Empty()


class _NoEncodingDpkgPlugin(dpkg.DpkgTextPlugin):
    """Dpkg text plugin without an explicit encoding."""

    ENCODING = None


class _FailingHeaderDpkgPlugin(dpkg.DpkgTextPlugin):
    """Dpkg text plugin whose _ParseHeader raises UnicodeDecodeError."""

    # pylint: disable=unused-argument
    def _ParseHeader(self, parser_mediator, text_reader):
        """Raises UnicodeDecodeError."""
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid header byte")


class _ResyncTestTextPlugin(interface.TextPlugin):
    """Text plugin for testing resync behavior."""

    NAME = "resync_test"
    DATA_FORMAT = "Test text log file"

    ENCODING = "utf-8"

    _LINE_STRUCTURES = [
        (
            "record",
            pyparsing.Keyword("record")
            + pyparsing.Word(pyparsing.nums).set_results_name("number")
            + pyparsing.Suppress(pyparsing.LineEnd()),
        )
    ]

    def __init__(self):
        """Initializes a text plugin for testing."""
        super().__init__()
        self.numbers = []

    def _ParseRecord(self, parser_mediator, key, structure):
        """Parses a pyparsing structure.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          key (str): name of the parsed structure.
          structure (pyparsing.ParseResults): tokens from a parsed log line.
        """
        self.numbers.append(self._GetValueFromStructure(structure, "number"))

    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Returns:
          bool: True if this is the correct plugin, False otherwise.
        """
        return True


class _UnparsableRecordTestTextPlugin(_ResyncTestTextPlugin):
    """Text plugin whose _ParseString fails on "record 0" lines."""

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
        if string.startswith("record 0"):
            raise errors.ParseError("Unsupported record.")

        return super()._ParseString(string)


class _MultiLineTestTextPlugin(_ResyncTestTextPlugin):
    """Text plugin with a two-line grammar for testing multi-line resync."""

    _LINE_STRUCTURES = [
        (
            "record",
            pyparsing.Keyword("BEGIN")
            + pyparsing.Word(pyparsing.nums).set_results_name("number")
            + pyparsing.Suppress(pyparsing.LineEnd())
            + pyparsing.Keyword("END")
            + pyparsing.Suppress(pyparsing.LineEnd()),
        )
    ]


class _FailingParseRecordTestTextPlugin(_ResyncTestTextPlugin):
    """Text plugin whose _ParseRecord raises ParseError on "record 0"."""

    def _ParseRecord(self, parser_mediator, key, structure):
        """Parses a pyparsing structure.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          key (str): name of the parsed structure.
          structure (pyparsing.ParseResults): tokens from a parsed log line.

        Raises:
          ParseError: when number is "0".
        """
        number = self._GetValueFromStructure(structure, "number")
        if number == "0":
            raise errors.ParseError("Invalid record number.")

        self.numbers.append(number)


class _SmallCapResyncTestTextPlugin(_ResyncTestTextPlugin):
    """Text plugin with a small per-resync line cap for testing."""

    _MAXIMUM_RESYNC_LINES = 10


class _FailOnSecondReadTextReaderWithResync(text_parser.EncodedTextReader):
    """Encoded text reader that raises UnicodeDecodeError on a configured read."""

    def __init__(self, file_object, fail_on_read=2, encoding="utf-8"):
        """Initializes a test text reader."""
        super().__init__(file_object, encoding=encoding)
        self._fail_on_read = fail_on_read
        self._read_count = 0

    def ReadLines(self):
        """Raises UnicodeDecodeError on the configured read call."""
        self._read_count += 1
        if self._read_count == self._fail_on_read:
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
        return super().ReadLines()


class _AbortOnSkipTextReader(text_parser.EncodedTextReader):
    """Encoded text reader that signals abort on a configured read."""

    def __init__(self, file_object, parser_mediator, abort_on_read=3, encoding="utf-8"):
        """Initializes a test text reader."""
        super().__init__(file_object, encoding=encoding)
        self._abort_on_read = abort_on_read
        self._parser_mediator = parser_mediator
        self._read_count = 0

    def ReadLines(self):
        """Signals abort on the configured read call."""
        self._read_count += 1
        if self._read_count == self._abort_on_read:
            self._parser_mediator.SignalAbort()
        return super().ReadLines()


class TextPluginTest(test_lib.ParserTestCase):
    """Tests for the text plugins interface."""

    # pylint: disable=protected-access

    _DPKG_LINE = "2009-02-25 11:45:23 conffile /etc/X11/Xsession keep\n"

    _POSTGRESQL_LINE = (
        "2022-04-12 00:16:05.527 UTC [7755] LOG:  listening on IPv4 address "
        '"127.0.0.1", port 5432\n'
    )

    _ANDROID_LOGCAT_LINE = (
        "01-01 01:02:03.123  1234  1234 D threadtime: test of default "
        "threadtime format\n"
    )

    def _GetScanStringMatch(self, plugin, string):
        """Retrieves the first match of scan_string() that starts on the first line.

        Args:
          plugin (TextPlugin): text plugin.
          string (str): string.

        Returns:
          tuple[list[object], dict[str, object], int, int]: match tokens as list
              and dictionary, start and end offset or None if there is no match
              that starts on the first line.
        """
        match = next(plugin._pyparsing_grammar.scan_string(string, max_matches=1), None)
        if match is None:
            return None

        tokens, start, end = match
        if start > 0 and "\n" in string[: start + 1]:
            return None

        return tokens.as_list(), tokens.as_dict(), start, end

    def _GetExtractionWarningMessages(self, storage_writer):
        """Retrieves the messages of the extraction warnings.

        Args:
          storage_writer (FakeStorageWriter): storage writer.

        Returns:
          list[str]: messages of the extraction warnings.
        """
        return [
            warning.message
            for warning in storage_writer.GetAttributeContainers("extraction_warning")
        ]

    def _GetFirstLineMatch(self, plugin, string):
        """Retrieves the match of _ScanFirstLineMatch().

        Args:
          plugin (TextPlugin): text plugin.
          string (str): string.

        Returns:
          tuple[list[object], dict[str, object], int, int]: match tokens as list
              and dictionary, start and end offset or None if there is no match
              that starts on the first line.
        """
        match = plugin._ScanFirstLineMatch(string)
        if match is None:
            return None

        tokens, start, end = match
        if start > 0 and "\n" in string[: start + 1]:
            return None

        return tokens.as_list(), tokens.as_dict(), start, end

    def _CheckEquivalentToScanString(self, plugin, string):
        """Checks that _ScanFirstLineMatch() is equivalent to scan_string().

        Args:
          plugin (TextPlugin): text plugin.
          string (str): string.

        Returns:
          tuple[list[object], dict[str, object], int, int]: match tokens as list
              and dictionary, start and end offset or None if there is no match
              that starts on the first line.
        """
        expected_match = self._GetScanStringMatch(plugin, string)
        match = self._GetFirstLineMatch(plugin, string)
        self.assertEqual(match, expected_match)
        return match

    def testGetValueFromStructure(self):
        """Tests the _GetValueFromStructure function."""
        plugin = dpkg.DpkgTextPlugin()

        _, structure, _, _ = plugin._ParseString(self._DPKG_LINE)

        value = plugin._GetValueFromStructure(structure, "message_body")
        self.assertEqual(value, "conffile /etc/X11/Xsession keep")

        value = plugin._GetValueFromStructure(structure, "bogus")
        self.assertIsNone(value)

        value = plugin._GetValueFromStructure(structure, "bogus", default_value="")
        self.assertEqual(value, "")

        # An empty pyparsing.ParseResults is returned as None.
        expression = pyparsing.Group(
            pyparsing.Optional(pyparsing.Word(pyparsing.nums))
        ).set_results_name("number")
        structure = expression.parse_string("")
        self.assertIsInstance(structure.get("number"), pyparsing.ParseResults)

        value = plugin._GetValueFromStructure(structure, "number", default_value="")
        self.assertIsNone(value)

    def testParseLines(self):
        """Tests the _ParseLines function."""
        plugin = dpkg.DpkgTextPlugin()

        # Lines that cannot be parsed produce a warning and are skipped.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        data = "".join([self._DPKG_LINE, "bogus\n", self._DPKG_LINE])
        file_object = self._CreateFileObject("dpkg.log", data.encode("utf-8"))
        text_reader = text_parser.EncodedTextReader(file_object, encoding="utf-8")

        plugin._ParseLines(parser_mediator, text_reader)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(warning_messages, ['unable to parse log line: 2 "bogus"'])

        # Parsing stops after too many consecutive lines that cannot be parsed.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        maximum_failures = plugin._MAXIMUM_CONSECUTIVE_LINE_FAILURES
        data = "".join(["bogus\n"] * (maximum_failures + 1) + [self._DPKG_LINE])
        file_object = self._CreateFileObject("dpkg.log", data.encode("utf-8"))
        text_reader = text_parser.EncodedTextReader(file_object, encoding="utf-8")

        plugin._ParseLines(parser_mediator, text_reader)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(len(warning_messages), maximum_failures + 2)
        self.assertEqual(
            warning_messages[-1],
            f"more than {maximum_failures:d} consecutive failures to parse lines.",
        )

    def testScanFirstLineMatch(self):
        """Tests the _ScanFirstLineMatch function."""
        test_cases = [
            (dpkg.DpkgTextPlugin(), self._DPKG_LINE),
            (postgresql.PostgreSQLTextPlugin(), self._POSTGRESQL_LINE),
            (android_logcat.AndroidLogcatTextPlugin(), self._ANDROID_LOGCAT_LINE),
        ]
        for plugin, line in test_cases:
            # Match at the start of the first line.
            test_string = line + line
            match = self._CheckEquivalentToScanString(plugin, test_string)
            self.assertIsNotNone(match)
            self.assertEqual(match[2], 0)

            # Match after leading whitespace or text on the first line. Note that
            # the PostgreSQL grammar requires the match to start at a line start.
            test_string = "   " + line + line
            match = self._CheckEquivalentToScanString(plugin, test_string)

            test_string = "bogus " + line
            match_after_text = self._CheckEquivalentToScanString(plugin, test_string)
            if plugin.NAME == "postgresql":
                self.assertIsNone(match)
                self.assertIsNone(match_after_text)
            else:
                self.assertIsNotNone(match)
                self.assertEqual(match[2], 3)
                self.assertIsNotNone(match_after_text)

            # Match at a line start after the first line.
            test_string = "bogus " + line + line
            match = self._CheckEquivalentToScanString(plugin, test_string)
            if plugin.NAME == "postgresql":
                self.assertIsNone(match)

            # Match that only starts on a later line.
            test_string = "bogus\n" + line
            match = self._CheckEquivalentToScanString(plugin, test_string)
            self.assertIsNone(match)

            # Match after a whitespace only first line.
            test_string = "   \n" + line
            self._CheckEquivalentToScanString(plugin, test_string)

            # Match after an empty first line.
            test_string = "\n" + line
            self._CheckEquivalentToScanString(plugin, test_string)

            # Tab on the first line.
            test_string = "\t" + line
            self._CheckEquivalentToScanString(plugin, test_string)
            self._CheckEquivalentToScanString(plugin, line.replace(" ", "\t", 1))

            # No match.
            test_string = "bogus\nbogus\n"
            match = self._CheckEquivalentToScanString(plugin, test_string)
            self.assertIsNone(match)

    def testParseString(self):
        """Tests the _ParseString function."""
        plugin = dpkg.DpkgTextPlugin()

        # Buffer with a newline.
        key, structure, start, end = plugin._ParseString(self._DPKG_LINE)
        tokens, expected_start, expected_end = next(
            plugin._pyparsing_grammar.scan_string(self._DPKG_LINE, max_matches=1)
        )
        self.assertEqual(key, list(tokens.keys())[0])
        self.assertEqual(structure.as_list(), tokens[0].as_list())
        self.assertEqual(structure.as_dict(), tokens[0].as_dict())
        self.assertEqual(start, expected_start)
        self.assertEqual(end, expected_end)

        # Buffer without a newline.
        string = self._DPKG_LINE.rstrip("\n")
        key, structure, start, end = plugin._ParseString(string)
        tokens, expected_start, expected_end = next(
            plugin._pyparsing_grammar.scan_string(string, max_matches=1)
        )
        self.assertEqual(key, list(tokens.keys())[0])
        self.assertEqual(structure.as_list(), tokens[0].as_list())
        self.assertEqual(start, expected_start)
        self.assertEqual(end, expected_end)

        with self.assertRaises(errors.ParseError):
            plugin._ParseString("bogus\n" + self._DPKG_LINE)

        with self.assertRaises(errors.ParseError):
            plugin._ParseString("bogus\nbogus\n")

    def testSetLineStructures(self):
        """Tests the _SetLineStructures function."""
        plugin = dpkg.DpkgTextPlugin()

        line_structures = [
            ("first", pyparsing.Literal("alpha") + pyparsing.Word(pyparsing.nums)),
            (
                "second",
                pyparsing.Group(pyparsing.Literal("beta")).set_results_name("second"),
            ),
        ]
        plugin._SetLineStructures(line_structures)

        self.assertTrue(plugin._pyparsing_grammar.keepTabs)
        self.assertTrue(plugin._pyparsing_first_line_grammar.keepTabs)

        key, structure, start, end = plugin._ParseString("alpha 42\n")
        self.assertEqual(key, "first")
        self.assertEqual(structure.as_list(), ["alpha", "42"])
        self.assertEqual(start, 0)
        self.assertEqual(end, 8)

        key, structure, start, end = plugin._ParseString("beta\n")
        self.assertEqual(key, "second")
        self.assertEqual(structure.as_list(), ["beta"])
        self.assertEqual(start, 0)
        self.assertEqual(end, 4)

        # The line structures replace the previous grammar.
        with self.assertRaises(errors.ParseError):
            plugin._ParseString(self._DPKG_LINE)

    def testProcess(self):
        """Tests the Process function."""
        plugin = dpkg.DpkgTextPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        data = "".join([self._DPKG_LINE, self._DPKG_LINE]).encode("utf-8")
        file_object = self._CreateFileObject("dpkg.log", data)

        # Process reads the file-like object from the start.
        file_object.seek(10)

        plugin.Process(parser_mediator, file_object=file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(warning_messages, [])

        self.assertIsNone(plugin._parser_mediator)

        # Bytes that cannot be decoded are escaped and produce a warning.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        data = b"2009-02-25 11:45:23 conffile /etc/X11/\xffXsession keep\n"
        file_object = self._CreateFileObject("dpkg.log", data)

        plugin.Process(parser_mediator, file_object=file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(
            event_data.message_body, "conffile /etc/X11/\\xffXsession keep"
        )

        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(warning_messages, ["error decoding 0xff at offset: 38"])

        self.assertIsNone(plugin._parser_mediator)

    def testEncodingErrorHandlerInvalidException(self):
        """Tests _EncodingErrorHandler with an unsupported exception type."""
        plugin = dpkg.DpkgTextPlugin()

        with self.assertRaises(TypeError):
            plugin._EncodingErrorHandler(ValueError("not unicode"))

    def testGetDecimalValueFromStructure(self):
        """Tests _GetDecimalValueFromStructure with valid and invalid values."""
        plugin = dpkg.DpkgTextPlugin()

        self.assertEqual(plugin._GetDecimalValueFromStructure({"num": "42"}, "num"), 42)
        self.assertIsNone(plugin._GetDecimalValueFromStructure({"num": "abc"}, "num"))
        self.assertIsNone(plugin._GetDecimalValueFromStructure({}, "num"))
        self.assertEqual(plugin._GetStringValueFromStructure({"s": " hi "}, "s"), "hi")
        self.assertIsNone(plugin._GetStringValueFromStructure({"s": "   "}, "s"))

    def testParseLinesEdgeCases(self):
        """Tests _ParseLines with decode errors and mediator abort."""
        plugin = dpkg.DpkgTextPlugin()

        # Initial ReadLines raises UnicodeDecodeError.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        text_reader = _FakeTextReader(
            UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
        )
        plugin._ParseLines(parser_mediator, text_reader)

        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(len(warning_messages), 1)
        self.assertIn("unable to read and decode log line", warning_messages[0])

        # Subsequent ReadLines inside loop raises UnicodeDecodeError.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject(
            "dpkg.log",
            "".join([self._DPKG_LINE, self._DPKG_LINE]).encode("utf-8"),
        )
        failing_reader = _FailOnSecondReadTextReader(file_object, encoding="utf-8")
        plugin._ParseLines(parser_mediator, failing_reader)

        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(len(warning_messages), 1)
        self.assertIn("unable to read and decode log line", warning_messages[0])

        # Abort flag stops loop immediately.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        long_bad_line = ("x" * 100) + "\n"
        file_object = self._CreateFileObject("dpkg.log", long_bad_line.encode("utf-8"))
        real_reader = text_parser.EncodedTextReader(file_object, encoding="utf-8")
        plugin._ParseLines(parser_mediator, real_reader)
        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(len(warning_messages), 1)
        self.assertIn("...", warning_messages[0])

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator.SignalAbort()

        file_object = self._CreateFileObject(
            "dpkg.log", self._DPKG_LINE.encode("utf-8")
        )
        real_reader = text_parser.EncodedTextReader(file_object, encoding="utf-8")
        plugin._ParseLines(parser_mediator, real_reader)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

    def testScanFirstLineMatchFatalException(self):
        """Tests _ScanFirstLineMatch re-raises unrelated ParseFatalException."""
        plugin = dpkg.DpkgTextPlugin()
        plugin._pyparsing_first_line_grammar = _FailingGrammar(
            pyparsing.ParseFatalException("abc", 0, "other fatal")
        )
        with self.assertRaises(pyparsing.ParseFatalException):
            plugin._ScanFirstLineMatch("abc\ndef\n")

    def testParseStringErrors(self):
        """Tests _ParseString error paths."""
        plugin = dpkg.DpkgTextPlugin()

        # ParseException raised during scan is wrapped in errors.ParseError.
        with self.assertRaises(errors.ParseError):
            _FailingScanDpkgPlugin()._ParseString("bad\n")

        # Match starting on a subsequent line when ignoreExprs forces fallback.
        plugin._pyparsing_grammar.ignore(pyparsing.Literal("##"))
        try:
            with self.assertRaises(errors.ParseError):
                plugin._ParseString("bogus\n" + self._DPKG_LINE)
        finally:
            plugin._pyparsing_grammar.ignoreExprs.clear()

        # No match without newline hits StopIteration branch.
        with self.assertRaises(errors.ParseError):
            plugin._ParseString("bogus_without_newline")

        # Missing key of line structure.
        plugin._SetLineStructures([("only", pyparsing.Group(pyparsing.Literal("x")))])
        with self.assertRaises(errors.ParseError):
            plugin._ParseString("x\n")

    def testVerifyStringEmptyMatch(self):
        """Tests _VerifyString when grammar matches empty ParseResults."""
        plugin = _EmptyVerificationDpkgPlugin()

        with self.assertRaises(errors.ParseError):
            plugin._VerifyString("anything")

    def testProcessFallbackEncodingAndErrors(self):
        """Tests Process fallback codepage and UnicodeDecodeError handling."""
        plugin = dpkg.DpkgTextPlugin()

        # Fallback to parser_mediator.GetCodePage() when ENCODING is None.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject(
            "dpkg.log", self._DPKG_LINE.encode("utf-8")
        )
        _NoEncodingDpkgPlugin().Process(parser_mediator, file_object=file_object)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)

        # UnicodeDecodeError in initial ReadLines inside Process.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject(
            "dpkg.log", self._DPKG_LINE.encode("utf-8")
        )

        def _FailReadLines(unused_self):
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

        original_read_lines = text_parser.EncodedTextReader.ReadLines
        try:
            text_parser.EncodedTextReader.ReadLines = _FailReadLines
            plugin.Process(parser_mediator, file_object=file_object)
        finally:
            text_parser.EncodedTextReader.ReadLines = original_read_lines

        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(len(warning_messages), 1)
        self.assertIn("unable to read and decode log line", warning_messages[0])

        # UnicodeDecodeError in _ParseHeader inside Process.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        file_object = self._CreateFileObject(
            "dpkg.log", self._DPKG_LINE.encode("utf-8")
        )
        _FailingHeaderDpkgPlugin().Process(parser_mediator, file_object=file_object)

        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(len(warning_messages), 1)
        self.assertIn("unable to parse header", warning_messages[0])

    def testTextPluginWithLineContinuationParseStringErrors(self):
        """Tests TextPluginWithLineContinuation._ParseString paths."""

        class _TestContinuationPlugin(interface.TextPluginWithLineContinuation):
            _LINE_STRUCTURES = [("item", pyparsing.Literal("ok"))]

            def _ParseRecord(self, parser_mediator, key, structure):
                return

            def CheckRequiredFormat(self, parser_mediator, text_reader):
                return True

        plugin = _TestContinuationPlugin()

        # No match returns full string as line continuation.
        key, value, start, end = plugin._ParseString("continuation\n")
        self.assertEqual(key, "_line_continuation")
        self.assertEqual(value, "continuation\n")
        self.assertEqual((start, end), (0, 13))

        # Match at start == 0.
        key, value, start, end = plugin._ParseString("ok\n")
        self.assertEqual(key, "item")
        self.assertEqual(value.as_list(), ["ok"])
        self.assertEqual((start, end), (0, 2))

        # Match at start > 0 yields continuation first, then cached match.
        key, value, start, end = plugin._ParseString("prefix ok\n")
        self.assertEqual(key, "_line_continuation")
        self.assertEqual(value, "prefix ")
        self.assertEqual((start, end), (0, 7))

        key, value, start, end = plugin._ParseString("ok\n")
        self.assertEqual(key, "item")
        self.assertEqual(value.as_list(), ["ok"])
        self.assertEqual((start, end), (0, 2))

        # Missing key when Group has no results name.
        plugin._SetLineStructures([("item", pyparsing.Group(pyparsing.Literal("ok")))])
        with self.assertRaises(errors.ParseError):
            plugin._ParseString("ok\n")

        # ParseException raised by scan_string is converted to errors.ParseError.
        plugin._pyparsing_grammar = _FailingGrammar(
            pyparsing.ParseException("bad", 0, "parse failed")
        )
        with self.assertRaises(errors.ParseError):
            plugin._ParseString("bad\n")

    def testScoreText(self):
        """Tests the ScoreText function."""
        plugin = dpkg.DpkgTextPlugin()

        self.assertEqual(plugin.ScoreText(""), (0, 0, 0))

        # Blank lines are ignored and matching lines are counted.
        sample_text = f"{self._DPKG_LINE:s}\n{self._DPKG_LINE:s}"
        matched_records, failed_lines, matched_characters = plugin.ScoreText(
            sample_text
        )
        self.assertEqual(matched_records, 2)
        self.assertEqual(failed_lines, 0)
        self.assertGreater(matched_characters, 0)

        # Mixed valid and invalid lines count both matches and failures.
        mixed_text = f"{self._DPKG_LINE:s}not a dpkg line\n{self._DPKG_LINE:s}"
        matched_records, failed_lines, _ = plugin.ScoreText(mixed_text)
        self.assertEqual(matched_records, 2)
        self.assertEqual(failed_lines, 1)

        # Consecutive failures stop early at _MAXIMUM_CONSECUTIVE_LINE_FAILURES.
        many_bad_lines = "not a dpkg line\n" * 30
        matched_records, failed_lines, matched_characters = plugin.ScoreText(
            many_bad_lines
        )
        self.assertEqual(matched_records, 0)
        self.assertEqual(failed_lines, plugin._MAXIMUM_CONSECUTIVE_LINE_FAILURES + 1)
        self.assertEqual(matched_characters, 0)

        # A zero-length match before a newline advances instead of looping.
        class _ZeroLengthMatchPlugin(interface.TextPlugin):
            _LINE_STRUCTURES = [("line", pyparsing.rest_of_line())]

            def _ParseRecord(self, parser_mediator, key, structure):
                return

            def CheckRequiredFormat(self, parser_mediator, text_reader):
                return True

        zero_plugin = _ZeroLengthMatchPlugin()
        matched_records, failed_lines, _ = zero_plugin.ScoreText("first\nsecond\n")
        self.assertEqual(matched_records, 2)
        self.assertEqual(failed_lines, 0)

        # Missing grammar returns zeros.
        zero_plugin._pyparsing_grammar = None
        self.assertEqual(zero_plugin.ScoreText("first\n"), (0, 0, 0))

    def testTextPluginWithLineContinuationScoreText(self):
        """Tests TextPluginWithLineContinuation.ScoreText."""

        class _TestContinuationPlugin(interface.TextPluginWithLineContinuation):
            _LINE_STRUCTURES = [
                ("item", pyparsing.Literal("REC") + pyparsing.rest_of_line())
            ]

            def _ParseRecord(self, parser_mediator, key, structure):
                return

            def CheckRequiredFormat(self, parser_mediator, text_reader):
                return True

        plugin = _TestContinuationPlugin()
        plugin._continuation_size = 42
        plugin._continuation_truncated = True
        plugin._last_string_match = ("sentinel", None, 0, 1)

        sample_text = "REC one\ncontinuation line\nREC two\n"
        matched_records, failed_lines, matched_characters = plugin.ScoreText(
            sample_text
        )
        self.assertEqual(matched_records, 2)
        self.assertEqual(failed_lines, 0)
        self.assertEqual(matched_characters, len("REC one") + len("REC two"))

        # Existing continuation state must be restored after scoring.
        self.assertEqual(plugin._continuation_size, 42)
        self.assertTrue(plugin._continuation_truncated)
        self.assertEqual(plugin._last_string_match, ("sentinel", None, 0, 1))

    def _ProcessResyncLines(self, lines, plugin_class=_ResyncTestTextPlugin):
        """Processes lines with a test text plugin.

        Args:
          lines (list[str]): lines of text.
          plugin_class (Optional[type]): text plugin class.

        Returns:
          tuple[_ResyncTestTextPlugin, list[str]]: test text plugin and
              extraction warning messages.
        """
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        data = "".join([f"{line:s}\n" for line in lines]).encode("utf-8")
        file_object = io.BytesIO(data)

        plugin = plugin_class()
        plugin.Process(parser_mediator, file_object=file_object)

        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        return plugin, warning_messages

    def testParseLinesWithResync(self):
        """Tests the _ParseLines function resuming after failures."""
        lines = ["record 1", "record 2"]
        lines.extend(["unsupported"] * 25)
        lines.extend(["record 3", "record 4"])

        plugin, warning_messages = self._ProcessResyncLines(lines)

        self.assertEqual(plugin.numbers, ["1", "2", "3", "4"])

        # The first 21 lines that cannot be parsed produce a warning per line,
        # followed by a warning with the line range that could not be parsed.
        self.assertEqual(len(warning_messages), 22)
        self.assertEqual(
            warning_messages[0], 'unable to parse log line: 3 "unsupported"'
        )
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 3 to 27."
            ),
        )

        # Test lines that cannot be parsed up to the end of the file.
        lines = ["record 1"]
        lines.extend(["unsupported"] * 25)

        plugin, warning_messages = self._ProcessResyncLines(lines)

        self.assertEqual(plugin.numbers, ["1"])
        self.assertEqual(len(warning_messages), 22)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 2 to 26."
            ),
        )

        # Test that parsing is aborted if no line was parsed before.
        lines = ["unsupported"] * 25
        lines.extend(["record 1", "record 2"])

        plugin, warning_messages = self._ProcessResyncLines(lines)

        self.assertEqual(plugin.numbers, [])
        self.assertEqual(len(warning_messages), 22)
        self.assertEqual(
            warning_messages[21], "more than 20 consecutive failures to parse lines."
        )

    def testParseLinesWithMultipleResyncs(self):
        """Tests the _ParseLines function with multiple resyncs."""
        lines = ["record 1"]
        lines.extend(["unsupported"] * 25)
        lines.append("record 2")
        lines.extend(["unsupported"] * 25)
        lines.append("record 3")

        plugin, warning_messages = self._ProcessResyncLines(lines)

        self.assertEqual(plugin.numbers, ["1", "2", "3"])
        self.assertEqual(len(warning_messages), 44)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 2 to 26."
            ),
        )
        self.assertEqual(
            warning_messages[43],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 28 to 52."
            ),
        )

    def testParseLinesWithMaximumNumberOfResyncs(self):
        """Tests the _ParseLines function exceeding the maximum number of resyncs."""
        lines = ["record 1"]
        for number in range(2, 6):
            lines.extend(["unsupported"] * 25)
            lines.append(f"record {number:d}")

        plugin, warning_messages = self._ProcessResyncLines(lines)

        # Parsing is aborted at the fourth failure run, hence "record 5" is not
        # parsed.
        self.assertEqual(plugin.numbers, ["1", "2", "3", "4"])
        self.assertEqual(len(warning_messages), 88)
        self.assertEqual(
            warning_messages[65],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 54 to 78."
            ),
        )
        self.assertEqual(
            warning_messages[87],
            (
                "more than 20 consecutive failures to parse lines, maximum "
                "number of resyncs: 3 reached."
            ),
        )

    def testParseLinesWithFailuresAfterResync(self):
        """Tests the _ParseLines function with failures directly after a resync."""
        lines = ["record 1"]
        lines.extend(["unsupported"] * 25)
        lines.append("record 0")
        lines.extend(["unsupported"] * 25)
        lines.append("record 2")

        plugin, warning_messages = self._ProcessResyncLines(
            lines, plugin_class=_UnparsableRecordTestTextPlugin
        )

        # The resync stops at "record 0", which cannot be parsed, hence parsing
        # is aborted at the next failure run, since no line was parsed after
        # the resync.
        self.assertEqual(plugin.numbers, ["1"])
        self.assertEqual(len(warning_messages), 44)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 2 to 26."
            ),
        )
        self.assertEqual(
            warning_messages[22], 'unable to parse log line: 27 "record 0"'
        )
        self.assertEqual(
            warning_messages[43],
            (
                "more than 20 consecutive failures to parse lines, no lines "
                "parsed since the previous resync."
            ),
        )

    def testParseLinesWithMaximumResyncLines(self):
        """Tests _ParseLines aborting when a single resync exceeds the line cap."""
        # 21 consecutive failures + 9 skipped lines (< 10 cap) recovers.
        lines = ["record 1"]
        lines.extend(["unsupported"] * 30)
        lines.append("record 2")

        plugin, warning_messages = self._ProcessResyncLines(
            lines, plugin_class=_SmallCapResyncTestTextPlugin
        )

        self.assertEqual(plugin.numbers, ["1", "2"])
        self.assertEqual(len(warning_messages), 22)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 2 to 31."
            ),
        )

        # 21 consecutive failures + 10 skipped lines (hits 10 cap) aborts.
        lines = ["record 1"]
        lines.extend(["unsupported"] * 31)
        lines.append("record 2")

        plugin, warning_messages = self._ProcessResyncLines(
            lines, plugin_class=_SmallCapResyncTestTextPlugin
        )

        self.assertEqual(plugin.numbers, ["1"])
        self.assertEqual(len(warning_messages), 22)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 2 to 32, maximum number of skipped lines: "
                "10 reached."
            ),
        )

    def testParseLinesWithMultiLineResync(self):
        """Tests _ParseLines resyncing onto a multi-line grammar record."""
        lines = ["BEGIN 1", "END"]
        lines.extend(["unsupported"] * 25)
        lines.extend(["BEGIN 2", "END"])

        plugin, warning_messages = self._ProcessResyncLines(
            lines, plugin_class=_MultiLineTestTextPlugin
        )

        self.assertEqual(plugin.numbers, ["1", "2"])
        self.assertEqual(len(warning_messages), 22)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 3 to 27."
            ),
        )

    def testParseLinesWithFailedParseRecordNoResync(self):
        """Tests that a failed _ParseRecord does not enable resyncing."""
        lines = ["record 0"]
        lines.extend(["unsupported"] * 25)
        lines.append("record 1")

        plugin, warning_messages = self._ProcessResyncLines(
            lines, plugin_class=_FailingParseRecordTestTextPlugin
        )

        self.assertEqual(plugin.numbers, [])
        self.assertEqual(len(warning_messages), 23)
        self.assertEqual(
            warning_messages[0],
            "unable to parse record: record with error: Invalid record number.",
        )
        self.assertEqual(
            warning_messages[22],
            "more than 20 consecutive failures to parse lines.",
        )

    def testParseLinesWithDecodeErrorAndAbortDuringResync(self):
        """Tests UnicodeDecodeError and abort handling during _SkipLinesUntilMatch."""
        # UnicodeDecodeError raised during _SkipLinesUntilMatch.
        lines = ["record 1"]
        lines.extend(["unsupported"] * 25)
        lines.append("record 2")
        data = "".join([f"{line:s}\n" for line in lines]).encode("utf-8")

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        text_reader = _FailOnSecondReadTextReaderWithResync(
            io.BytesIO(data), fail_on_read=3, encoding="utf-8"
        )
        plugin = _ResyncTestTextPlugin()
        plugin._ParseLines(parser_mediator, text_reader)

        self.assertEqual(plugin.numbers, ["1"])
        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(len(warning_messages), 23)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 2 to 22."
            ),
        )
        self.assertIn("unable to read and decode log line", warning_messages[22])

        # parser_mediator.abort set during _SkipLinesUntilMatch.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        text_reader = _AbortOnSkipTextReader(
            io.BytesIO(data), parser_mediator, abort_on_read=3, encoding="utf-8"
        )
        plugin = _ResyncTestTextPlugin()
        plugin._ParseLines(parser_mediator, text_reader)

        self.assertEqual(plugin.numbers, ["1"])
        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(len(warning_messages), 22)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 2 to 22."
            ),
        )

    def testParseLinesWithResyncAcrossBufferBoundary(self):
        """Tests _SkipLinesUntilMatch refilling across buffer boundaries and EOF."""
        # Create >1 MiB of bad lines (using ~2 KiB lines so count stays below
        # _MAXIMUM_RESYNC_LINES) followed by a multi-line record across the
        # buffer refill boundary.
        long_bad_line = "unsupported " + ("x" * 2036)
        lines = ["BEGIN 1", "END"]
        lines.extend([long_bad_line] * 600)
        lines.extend(["BEGIN 2", "END"])

        plugin, warning_messages = self._ProcessResyncLines(
            lines, plugin_class=_MultiLineTestTextPlugin
        )

        self.assertEqual(plugin.numbers, ["1", "2"])
        self.assertEqual(len(warning_messages), 22)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 3 to 602."
            ),
        )

        # Final unparsable line without a trailing newline at EOF.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        data = ("record 1\n" + ("unsupported\n" * 24) + "unsupported_eof").encode(
            "utf-8"
        )
        plugin = _ResyncTestTextPlugin()
        plugin.Process(parser_mediator, file_object=io.BytesIO(data))

        self.assertEqual(plugin.numbers, ["1"])
        warning_messages = self._GetExtractionWarningMessages(storage_writer)
        self.assertEqual(len(warning_messages), 22)
        self.assertEqual(
            warning_messages[21],
            (
                "more than 20 consecutive failures to parse lines, unable to "
                "parse lines: 2 to 26."
            ),
        )


if __name__ == "__main__":
    unittest.main()
