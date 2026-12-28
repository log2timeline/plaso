#!/usr/bin/env python3
"""Tests for the bash history text parser plugin."""

import io
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import bash_history

from tests.parsers.text_plugins import test_lib


class BashHistoryTextPluginTest(test_lib.TextPluginTestCase):
    """Testd for the bash history text parser plugin."""

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        plugin = bash_history.BashHistoryTextPlugin()
        parser_mediator = parsers_mediator.ParserMediator()

        # Check a synchronized bash history file.
        file_object = io.BytesIO(b"#1380630977\n" b"/usr/lib/plaso\n")
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertTrue(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check a desynchronized bash history file.
        file_object = io.BytesIO(b"/sbin/reboot\n" b"#1380630977\n" b"/usr/lib/plaso\n")
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertTrue(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check non-matching format.
        file_object = io.BytesIO(
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in image.dd.\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

    def testProcess(self):
        """Tests the Process function."""
        plugin = bash_history.BashHistoryTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["bash_history"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "command": "/usr/lib/plaso",
            "data_type": "bash:history:entry",
            "written_time": "2013-10-01T12:36:17+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Test multi line.
        expected_event_values = {
            "command": (
                'binary argument1 "--params=\\ ' 'param1=foo, param2=bar " argument2'
            ),
            "data_type": "bash:history:entry",
            "written_time": "2021-06-10T22:30:36+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithDesynchronizedFile(self):
        """Tests the Process function with a desynchronized file.

        A desynchronized bash history file will start with the command line instead of
        the timestamp.
        """
        plugin = bash_history.BashHistoryTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(["bash_history_desync"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "command": "/usr/lib/plaso",
            "data_type": "bash:history:entry",
            "written_time": "2013-10-01T12:36:17+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Test multi line.
        expected_event_values = {
            "command": (
                'binary argument1 "--params=\\ ' 'param1=foo, param2=bar " argument2'
            ),
            "data_type": "bash:history:entry",
            "written_time": "2021-06-10T22:30:36+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessInlineTimestampDoesNotSplitCommand(self):
        """Tests that an inline #timestamp token does not split a command."""
        plugin = bash_history.BashHistoryTextPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        plugin.UpdateChainAndProcess(
            parser_mediator,
            file_object=io.BytesIO(b"#1380800442\necho hello #1380800500\n"),
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.command, "echo hello #1380800500")

    def testProcessHeaderAtBufferBoundaryAndTruncation(self):
        """Tests split header across 1 MiB buffer and continuation size cap."""
        plugin = bash_history.BashHistoryTextPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Header #1700000002 straddles byte 1048576 (1 MiB read buffer).
        data = b"#1700000001\n" + (b"a" * 1048559) + b"\n#1700000002\necho second\n"
        plugin.UpdateChainAndProcess(parser_mediator, file_object=io.BytesIO(data))

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        second_event = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(second_event.command, "echo second")


if __name__ == "__main__":
    unittest.main()
