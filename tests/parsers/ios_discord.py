#!/usr/bin/env python3
"""Tests for the Discord message log parser."""

import json
import unittest

from dfvfs.helpers import fake_file_system_builder

from plaso.lib import errors
from plaso.parsers import ios_discord

from tests.parsers import test_lib


class DiscordParserTest(test_lib.ParserTestCase):
    """Tests for the Discord message log parser."""

    def testParseFile(self):
        """Tests parsing a Discord message log file."""
        parser = ios_discord.IOSDiscordParser()
        storage_writer = self._ParseFile(
            ["23AAD8D4-D632-4F99-8E44-152AAB8FA9D6"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 26)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Testing a message containing content
        # and not containing attachment_proxy_urls.
        expected_event_values = {
            "channel_identifier": "622810296226152474",
            "content": "That was painful to watch.",
            "sent_time": "2023-04-24T18:17:21.655000+00:00",
            "user_identifier": "579257851646574644",
            "username": "josh_hickman1",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Testing a message not containing content
        # and containing attachment_proxy_urls.
        expected_event_values = {
            "attachment_name": "IMG_1953.jpg",
            "attachment_proxy_url": (
                "https://media.discordapp.net/attachments/"
                "622810296226152474/1041012392089370735/IMG_1953.jpg"
            ),
            "attachment_size": 2149749,
            "attachment_type": "image/jpeg",
            "channel_identifier": "622810296226152474",
            "content": None,
            "sent_time": "2022-11-12T15:31:35.458000+00:00",
            "user_identifier": "579257851646574644",
            "username": "josh_hickman1",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 10)
        self.CheckEventData(event_data, expected_event_values)

    def testParseEdgeCasesAndErrors(self):
        """Tests null/invalid timestamps and ParseFileObject error paths."""
        parser = ios_discord.IOSDiscordParser()

        def _MakeFileEntryAndObject(name, data):
            builder = fake_file_system_builder.FakeFileSystemBuilder()
            builder.AddFile(f"/{name:s}", data)
            entry = builder.file_system.GetFileEntryByPath(f"/{name:s}")
            return entry, entry.GetFileObject()

        # Valid JSON with null timestamp and invalid ISO8601 timestamp.
        messages = [
            {
                "attachments": [],
                "author": {"id": "1", "username": "alice"},
                "channel_id": "10",
                "content": "no timestamp",
                "timestamp": None,
            },
            {
                "attachments": [],
                "author": {"id": "2", "username": "bob"},
                "channel_id": "10",
                "content": "bad timestamp",
                "timestamp": "not-a-timestamp",
            },
        ]
        storage_writer = self._CreateStorageWriter()
        file_entry, file_object = _MakeFileEntryAndObject(
            "discord.json", json.dumps(messages).encode("utf-8")
        )
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        parser.ParseFileObject(parser_mediator, file_object)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertIsNone(event_data.sent_time)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertIsNone(event_data.sent_time)

        # Missing opening "[{" raises WrongParser.
        file_entry, file_object = _MakeFileEntryAndObject("bad.json", b"{}")
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Invalid UTF-8 raises WrongParser.
        file_entry, file_object = _MakeFileEntryAndObject("bad_utf8.json", b"[{\xff}]")
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Invalid JSON raises WrongParser.
        file_entry, file_object = _MakeFileEntryAndObject("bad_json.json", b"[{invalid")
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # OSError during json.loads raises WrongParser.
        def _RaiseOSError(unused_content):
            """Raises OSError to simulate a read failure during JSON loading."""
            raise OSError("read failure")

        file_entry, file_object = _MakeFileEntryAndObject("oserr.json", b"[{}]")
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        original_json_loads = json.loads
        json.loads = _RaiseOSError
        try:
            with self.assertRaises(errors.WrongParser):
                parser.ParseFileObject(parser_mediator, file_object)
        finally:
            json.loads = original_json_loads

        # Missing required Discord keys raises WrongParser.
        file_entry, file_object = _MakeFileEntryAndObject(
            "missing_keys.json", b'[{"a": 1}]'
        )
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)


if __name__ == "__main__":
    unittest.main()
