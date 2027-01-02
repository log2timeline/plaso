#!/usr/bin/env python3
"""This file contains the tests for the generic text parser."""

import unittest

import pyparsing

from dfvfs.file_io import fake_file_io
from dfvfs.path import fake_path_spec
from dfvfs.resolver import context as dfvfs_context

from plaso.lib import errors
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import interface as text_plugins_interface

# Register all plugins.
from plaso.parsers import text_plugins  # pylint: disable=unused-import

from tests.parsers import test_lib


class TestTextPlugin(text_plugins_interface.TextPlugin):
    """Text plugin that records the text it was asked to check."""

    NAME = "test_text_plugin"
    DATA_FORMAT = "Test text log file"

    ENCODING = "utf-8"

    _LINE_STRUCTURES = [("line", pyparsing.rest_of_line())]

    checked_lines = []

    def _ParseRecord(self, parser_mediator, key, structure):
        """Parses a pyparsing structure.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          key (str): name of the parsed structure.
          structure (pyparsing.ParseResults): tokens from a parsed log line.
        """
        return

    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Returns:
          bool: True if this is the correct plugin, False otherwise.
        """
        self.checked_lines.append((self.NAME, text_reader.lines))
        return False


class OtherTestTextPlugin(TestTextPlugin):
    """Other text plugin that records the text it was asked to check."""

    NAME = "other_test_text_plugin"


class FailingTestTextPlugin(TestTextPlugin):
    """Text plugin that matches the text and fails during processing."""

    NAME = "failing_test_text_plugin"

    processed = False

    # pylint: disable=arguments-differ
    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          text_reader (EncodedTextReader): text reader.

        Returns:
          bool: True if this is the correct plugin, False otherwise.
        """
        return True

    # pylint: disable=arguments-differ
    def Process(self, parser_mediator, file_object=None, **kwargs):
        """Extracts events from a text log file.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          file_object (Optional[dfvfs.FileIO]): a file-like object.

        Raises:
          RuntimeError: always.
        """
        FailingTestTextPlugin.processed = True
        raise RuntimeError("Unable to process file.")


class BroadTestTextPlugin(TestTextPlugin):
    """Text plugin whose verification matches line 1 but grammar fails later lines."""

    NAME = "broad_test_text_plugin"

    _LINE_STRUCTURES = [
        (
            "header",
            pyparsing.Literal("HEADER") + pyparsing.Suppress(pyparsing.LineEnd()),
        )
    ]

    processed = False

    # pylint: disable=arguments-differ
    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Matches files starting with HEADER."""
        return text_reader.lines.startswith("HEADER")

    # pylint: disable=arguments-differ
    def Process(self, parser_mediator, file_object=None, **kwargs):
        """Marks this plugin as processed and fails."""
        BroadTestTextPlugin.processed = True
        raise RuntimeError("Broad plugin should not have been selected.")


class SpecificTestTextPlugin(TestTextPlugin):
    """Text plugin whose grammar matches every line of the test log."""

    NAME = "specific_test_text_plugin"

    _LINE_STRUCTURES = [
        (
            "header",
            pyparsing.Literal("HEADER") + pyparsing.Suppress(pyparsing.LineEnd()),
        ),
        (
            "entry",
            pyparsing.Literal("ENTRY ")
            + pyparsing.rest_of_line()
            + pyparsing.Suppress(pyparsing.LineEnd()),
        ),
    ]

    processed = False

    # pylint: disable=arguments-differ
    def CheckRequiredFormat(self, parser_mediator, text_reader):
        """Matches files starting with HEADER."""
        return text_reader.lines.startswith("HEADER")

    # pylint: disable=arguments-differ
    def Process(self, parser_mediator, file_object=None, **kwargs):
        """Marks this plugin as processed."""
        SpecificTestTextPlugin.processed = True


class SigscanTestTextPlugin(SpecificTestTextPlugin):
    """Text plugin with VERIFICATION_LITERALS for tie-breaking tests."""

    NAME = "sigscan_test_text_plugin"
    VERIFICATION_LITERALS = ["HEADER"]

    processed = False

    # pylint: disable=arguments-differ
    def Process(self, parser_mediator, file_object=None, **kwargs):
        """Marks this plugin as processed."""
        SigscanTestTextPlugin.processed = True


class EncodedTextReaderTest(test_lib.ParserTestCase):
    """Tests for encoded text reader."""

    _TEST_LINES = "\n".join(["Multiple lines", "of text", "in a single", "file."])

    _TEST_DATA = _TEST_LINES.encode("utf-8")

    def _EncodingErrorHandler(self, exception):
        """Encoding error handler.

        Args:
          exception [UnicodeDecodeError]: exception.

        Returns:
          tuple[str, int]: replacement string and number of bytes to skip.

        Raises:
          TypeError: if exception is not of type UnicodeDecodeError.
        """
        if not isinstance(exception, UnicodeDecodeError):
            raise TypeError("Unsupported exception type.")

        # pylint: disable=attribute-defined-outside-init,no-member
        byte_value = exception.object[exception.start]

        self._encoding_errors.append((exception.start, byte_value))
        return (f"\\x{byte_value:2x}", exception.start + 1)

    def testReadLine(self):
        """Tests the ReadLine function."""
        resolver_context = dfvfs_context.Context()

        test_path_spec = fake_path_spec.FakePathSpec(location="/file.txt")
        file_object = fake_file_io.FakeFile(
            resolver_context, test_path_spec, self._TEST_DATA
        )
        file_object.Open()

        text_reader = text_parser.EncodedTextReader(file_object)

        line = text_reader.ReadLine()
        self.assertEqual(line, "Multiple lines")

        line = text_reader.ReadLine()
        self.assertEqual(line, "of text")

    def testReadLines(self):
        """Tests the ReadLines function."""
        resolver_context = dfvfs_context.Context()

        test_path_spec = fake_path_spec.FakePathSpec(location="/file.txt")
        file_object = fake_file_io.FakeFile(
            resolver_context, test_path_spec, self._TEST_DATA
        )
        file_object.Open()

        text_reader = text_parser.EncodedTextReader(file_object)

        text_reader.ReadLines()
        self.assertEqual(text_reader.lines, self._TEST_LINES)

    def testSkipAhead(self):
        """Tests the SkipAhead function."""
        resolver_context = dfvfs_context.Context()

        test_path_spec = fake_path_spec.FakePathSpec(location="/file.txt")
        file_object = fake_file_io.FakeFile(
            resolver_context, test_path_spec, self._TEST_DATA
        )
        file_object.Open()

        text_reader = text_parser.EncodedTextReader(file_object)

        text_reader.SkipAhead(10)
        self.assertEqual(text_reader.lines, self._TEST_LINES[10:])

    def testReadLineUpdatesLinesSize(self):
        """Tests that ReadLine keeps lines_size in sync with the buffer."""
        # Newline-terminated so every line consumed by ReadLine includes its
        # newline, which makes lines_size == len(lines) hold exactly.
        test_data = b"\n".join([b"first line", b"second line", b"third line"])
        test_data = b"".join([test_data, b"\n"])

        resolver_context = dfvfs_context.Context()

        test_path_spec = fake_path_spec.FakePathSpec(location="/file.txt")
        file_object = fake_file_io.FakeFile(resolver_context, test_path_spec, test_data)
        file_object.Open()

        text_reader = text_parser.EncodedTextReader(file_object)

        text_reader.ReadLines()
        while text_reader.lines:
            text_reader.ReadLine()
            self.assertEqual(text_reader.lines_size, len(text_reader.lines))

    def testReadLineReadsEntireLargeFile(self):
        """Tests that ReadLine reads a large file to its end.

        Regression test: a file larger than the read buffer, consumed
        line-by-line via ReadLine (the plugin reject path), must be read to
        its end. Inflating lines_size in ReadLine used to stall the refill in
        ReadLines and produce a false end-of-file.
        """
        number_of_lines = 25000
        test_data = b"\n".join([b"x" * 48] * number_of_lines) + b"\n"

        resolver_context = dfvfs_context.Context()

        test_path_spec = fake_path_spec.FakePathSpec(location="/file.txt")
        file_object = fake_file_io.FakeFile(resolver_context, test_path_spec, test_data)
        file_object.Open()

        text_reader = text_parser.EncodedTextReader(file_object)

        number_of_read_lines = 0
        text_reader.ReadLines()
        while text_reader.lines:
            text_reader.ReadLine()
            text_reader.ReadLines()
            number_of_read_lines += 1

        self.assertEqual(number_of_read_lines, number_of_lines)
        self.assertEqual(text_reader.get_offset(), len(test_data))


class TextLogParserTest(test_lib.ParserTestCase):
    """Tests for the text log parser."""

    # pylint: disable=protected-access

    def testContainsBinary(self):
        """Tests the _ContainsBinary function."""
        parser = text_parser.TextLogParser()

        result = parser._ContainsBinary("this it text\n")
        self.assertFalse(result)

        result = parser._ContainsBinary("\x01\x00binary\x02\x00")
        self.assertTrue(result)

        result = parser._ContainsBinary('res=success\x1dUID="root"\n')
        self.assertFalse(result)

    def testEnablePlugins(self):
        """Tests the EnablePlugins function."""
        parser = text_parser.TextLogParser()

        number_of_plugins = len(parser._plugin_classes)

        parser.EnablePlugins([])
        self.assertEqual(len(parser._plugins_per_name), 0)

        parser.EnablePlugins(parser.ALL_PLUGINS)
        self.assertEqual(len(parser._plugins_per_name), number_of_plugins)

        parser.EnablePlugins(["apache_access"])
        self.assertEqual(len(parser._plugins_per_name), 1)

    def testParseFileObject(self):
        """Tests the ParseFileObject function."""
        parser = text_parser.TextLogParser()
        parser.EnablePlugins(["xchatlog"])

        storage_writer = self._ParseFile(["xchat.log"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 9)

        # The test file contains lines that are not supported by the plugin.
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 3)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.data_type, "xchat:log:line")
        self.assertEqual(event_data._parser_chain, "text/xchatlog")

        test_text = "\n".join(
            [
                "**** BEGIN LOGGING AT Mon Dec 31 21:11:55 2011",
                "",
                "dec 31 21:11:55 --> You are now talking on #gugle",
                "",
            ]
        )

        # Test with text that does not match an enabled plugin.
        parser = text_parser.TextLogParser()
        parser.EnablePlugins(["xchatlog"])

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "test.log", b"This is not a supported log format.\n"
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Test with binary data that otherwise matches an enabled plugin.
        test_data = b"".join([b"\x00\x01\x02\x03", test_text.encode("utf-8")])
        file_object = self._CreateFileObject("test.log", test_data)
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Test with the same data without the binary prefix.
        file_object = self._CreateFileObject("test.log", test_text.encode("utf-8"))
        parser.ParseFileObject(parser_mediator, file_object)

        # The begin logging and talking on lines are both stored as event data.
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

    def testParseFileObjectWithEnrichedAuditLog(self):
        """Tests the ParseFileObject function with an ENRICHED audit log."""
        parser = text_parser.TextLogParser()
        parser.EnablePlugins(["selinux"])

        storage_writer = self._ParseFile(["audit_enriched.log"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 34)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        test_record = (
            "type=ADD_USER msg=audit(1783414573.160:408): pid=2062 uid=0 auid=0 "
            'ses=6 msg=\'op=add-user acct="specimenuser" exe="/usr/sbin/useradd" '
            "hostname=? addr=? terminal=? res=success'"
        )
        test_enrichment = 'UID="root" AUID="root"\n'

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "audit.log", "".join([test_record, "\x1d", test_enrichment]).encode("utf-8")
        )
        parser.ParseFileObject(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        # Test with other control characters that are still considered binary.
        for separator in ("\x00", "\x1c", "\x1e"):
            file_object = self._CreateFileObject(
                "audit.log",
                "".join([test_record, separator, test_enrichment]).encode("utf-8"),
            )
            with self.assertRaises(errors.WrongParser):
                parser.ParseFileObject(parser_mediator, file_object)

    def testParseFileObjectWithUndecodableData(self):
        """Tests the ParseFileObject function with data that cannot be decoded."""
        text_parser.TextLogParser.RegisterPlugins([TestTextPlugin, OtherTestTextPlugin])

        try:
            parser = text_parser.TextLogParser()
            parser.EnablePlugins([TestTextPlugin.NAME, OtherTestTextPlugin.NAME])

            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            # Text that can be decoded is checked by every plugin.
            TestTextPlugin.checked_lines = []
            file_object = self._CreateFileObject("text.log", b"Text log line\n")

            with self.assertRaises(errors.WrongParser):
                parser.ParseFileObject(parser_mediator, file_object)

            self.assertEqual(
                TestTextPlugin.checked_lines,
                [
                    (TestTextPlugin.NAME, "Text log line\n"),
                    (OtherTestTextPlugin.NAME, "Text log line\n"),
                ],
            )

            # Data that cannot be decoded is not checked by any plugin.
            TestTextPlugin.checked_lines = []
            file_object = self._CreateFileObject("binary.log", b"Text\xff\xfelog\n")

            with self.assertRaises(errors.WrongParser):
                parser.ParseFileObject(parser_mediator, file_object)

            self.assertEqual(TestTextPlugin.checked_lines, [])

            # Valid UTF-8 file where a multi-byte character straddles the 64 KiB
            # verification read boundary must still be decoded and checked.
            TestTextPlugin.checked_lines = []
            utf8_prefix = b"a" * (text_parser.EncodedTextReader.BUFFER_SIZE - 1)
            utf8_split_data = utf8_prefix + "\u00e9\n".encode("utf-8")
            file_object = self._CreateFileObject("utf8_split.log", utf8_split_data)

            with self.assertRaises(errors.WrongParser):
                parser.ParseFileObject(parser_mediator, file_object)

            self.assertEqual(len(TestTextPlugin.checked_lines), 2)

        finally:
            text_parser.TextLogParser.DeregisterPlugin(OtherTestTextPlugin)
            text_parser.TextLogParser.DeregisterPlugin(TestTextPlugin)

    def testParseFileObjectWithFailingPlugin(self):
        """Tests ParseFileObject stops after the selected plugin fails."""
        text_parser.TextLogParser.RegisterPlugins(
            [FailingTestTextPlugin, OtherTestTextPlugin]
        )

        try:
            parser = text_parser.TextLogParser()
            parser.EnablePlugins([FailingTestTextPlugin.NAME, OtherTestTextPlugin.NAME])

            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            TestTextPlugin.checked_lines = []
            FailingTestTextPlugin.processed = False
            file_object = self._CreateFileObject("text.log", b"Text log line\n")

            parser.ParseFileObject(parser_mediator, file_object)

            self.assertTrue(FailingTestTextPlugin.processed)
            self.assertEqual(
                TestTextPlugin.checked_lines,
                [(OtherTestTextPlugin.NAME, "Text log line\n")],
            )

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 1)

        finally:
            text_parser.TextLogParser.DeregisterPlugin(OtherTestTextPlugin)
            text_parser.TextLogParser.DeregisterPlugin(FailingTestTextPlugin)

    def testParseFileObjectSelectsBestMatchingPlugin(self):
        """Tests ParseFileObject scores colliding plugins and picks the best match."""
        text_parser.TextLogParser.RegisterPlugins(
            [BroadTestTextPlugin, SpecificTestTextPlugin]
        )

        try:
            parser = text_parser.TextLogParser()
            parser.EnablePlugins(
                [BroadTestTextPlugin.NAME, SpecificTestTextPlugin.NAME]
            )

            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            BroadTestTextPlugin.processed = False
            SpecificTestTextPlugin.processed = False
            file_object = self._CreateFileObject(
                "sample.log", b"HEADER\nENTRY one\nENTRY two\nENTRY three\n"
            )

            parser.ParseFileObject(parser_mediator, file_object)

            self.assertFalse(BroadTestTextPlugin.processed)
            self.assertTrue(SpecificTestTextPlugin.processed)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

        finally:
            text_parser.TextLogParser.DeregisterPlugin(SpecificTestTextPlugin)
            text_parser.TextLogParser.DeregisterPlugin(BroadTestTextPlugin)

    def testParseFileObjectPrefersSigscanPluginOnTie(self):
        """Tests ParseFileObject prefers a sigscan-matched plugin on a score tie."""
        text_parser.TextLogParser.RegisterPlugins(
            [SpecificTestTextPlugin, SigscanTestTextPlugin]
        )

        try:
            parser = text_parser.TextLogParser()
            parser.EnablePlugins(
                [SpecificTestTextPlugin.NAME, SigscanTestTextPlugin.NAME]
            )

            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            SpecificTestTextPlugin.processed = False
            SigscanTestTextPlugin.processed = False
            file_object = self._CreateFileObject("sample.log", b"HEADER\nENTRY one\n")

            parser.ParseFileObject(parser_mediator, file_object)

            self.assertFalse(SpecificTestTextPlugin.processed)
            self.assertTrue(SigscanTestTextPlugin.processed)

        finally:
            text_parser.TextLogParser.DeregisterPlugin(SigscanTestTextPlugin)
            text_parser.TextLogParser.DeregisterPlugin(SpecificTestTextPlugin)

    def testParseFileObjectDisambiguatesOverlappingPlugins(self):
        """Tests ParseFileObject disambiguates overlapping real plugins."""
        parser = text_parser.TextLogParser()
        parser.EnablePlugins(["syslog_traditional", "santa", "mac_securityd"])

        storage_writer = self._ParseFile(["santa_newsyslog.log"], parser)
        event_data_list = list(storage_writer.GetAttributeContainers("event_data"))
        self.assertGreater(len(event_data_list), 0)
        self.assertTrue(
            all(
                event_data.data_type.startswith("santa:")
                for event_data in event_data_list
            )
        )

        storage_writer = self._ParseFile(["security.log"], parser)
        event_data_list = list(storage_writer.GetAttributeContainers("event_data"))
        self.assertGreater(len(event_data_list), 0)
        self.assertTrue(
            all(
                event_data.data_type == "macos:securityd_log:entry"
                for event_data in event_data_list
            )
        )

    def testParseFileObjectFullBufferTrimmingDuringScoring(self):
        """Tests ParseFileObject trims an incomplete final line when scoring."""
        text_parser.TextLogParser.RegisterPlugins(
            [BroadTestTextPlugin, SpecificTestTextPlugin]
        )

        try:
            parser = text_parser.TextLogParser()
            parser.EnablePlugins(
                [BroadTestTextPlugin.NAME, SpecificTestTextPlugin.NAME]
            )

            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            BroadTestTextPlugin.processed = False
            SpecificTestTextPlugin.processed = False
            entry_line = b"ENTRY " + (b"x" * 93) + b"\n"
            # Build a buffer larger than BUFFER_SIZE so the 64 KiB sample ends
            # mid-line.
            file_data = b"HEADER\n" + (entry_line * 700)
            file_object = self._CreateFileObject("large_sample.log", file_data)

            parser.ParseFileObject(parser_mediator, file_object)

            self.assertFalse(BroadTestTextPlugin.processed)
            self.assertTrue(SpecificTestTextPlugin.processed)

        finally:
            text_parser.TextLogParser.DeregisterPlugin(SpecificTestTextPlugin)
            text_parser.TextLogParser.DeregisterPlugin(BroadTestTextPlugin)


if __name__ == "__main__":
    unittest.main()
