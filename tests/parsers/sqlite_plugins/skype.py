#!/usr/bin/env python3
"""Tests for the Skype main.db history database plugin."""

import sqlite3
import unittest

from plaso.parsers import sqlite as sqlite_parser
from plaso.parsers.sqlite_plugins import skype

from tests.parsers.sqlite_plugins import test_lib


class SkypePluginTest(test_lib.SQLitePluginTestCase):
    """Tests for the Skype main.db history database plugin."""

    def testProcess(self):
        """Tests the Process function."""
        plugin = skype.SkypePlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["sqlite", "skype_main.db"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 20)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test chat entry.
        expected_event_values = {
            "data_type": "skype:event:chat",
            "from_account": "Gen Beringer <gen.beringer>",
            "recorded_time": "2013-07-30T21:27:11+00:00",
            "text": "need to know if you got it this time.",
            "title": "European Competitor | need to know if you got it..",
            "to_account": "european.bbq.competitor",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Test account entry.
        expected_event_values = {
            "account_display_name": None,
            "authentication_request_time": None,
            "authentication_request_sent_time": None,
            "country": "us",
            "data_type": "skype:event:account",
            "email": "genberinger@gmail.com",
            "fullname": "Gen Beringer",
            "last_online_time": None,
            "last_used_time": None,
            "mood_change_time": None,
            "offset": 1,
            "profile_change_time": "2013-07-30T21:22:08+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 15)
        self.CheckEventData(event_data, expected_event_values)

        # Test SMS entry.
        expected_event_values = {
            "data_type": "skype:event:sms",
            "number": "+34123456789",
            "recorded_time": "2013-07-01T22:14:22+00:00",
            "text": (
                "If you want I can copy some documents for you, if you can pay it... ;)"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 16)
        self.CheckEventData(event_data, expected_event_values)

        # Test transfer file entry.
        expected_event_values = {
            "accept_time": None,
            "data_type": "skype:event:transferfile",
            "end_time": None,
            "receiver": "european.bbq.competitor",
            "receiver_display_name": "European BBQ",
            "sender": "gen.beringer",
            "sender_display_name": "Gen Beringer",
            "start_time": "2013-10-24T21:49:32+00:00",
            "transfer_status": 2,
            "transferred_filename": "secret-project.pdf",
            "transferred_file_path": "/Users/gberinger/Desktop/secret-project.pdf",
            "transferred_file_size": 69986,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 17)
        self.CheckEventData(event_data, expected_event_values)

        # Test call entry.
        expected_event_values = {
            "attempt_time": "2013-07-01T22:12:17+00:00",
            "data_type": "skype:event:call",
            "dst_call": "european.bbq.competitor",
            "end_time": "2013-07-01T22:23:03+00:00",
            "src_call": "gen.beringer",
            "start_time": "2013-07-01T22:12:17+00:00",
            "user_start_call": True,
            "video_conference": False,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 19)
        self.CheckEventData(event_data, expected_event_values)

    def testParseCallVideoConference(self):
        """Tests the ParseCall function with an incoming video call."""
        plugin = skype.SkypePlugin()
        query, _ = plugin.QUERIES[4]

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        with sqlite3.connect(":memory:") as database_connection:
            database_connection.row_factory = sqlite3.Row
            row = database_connection.execute(
                "SELECT 1 AS id, 'caller-callee-1' AS guid, 1 AS is_incoming, "
                "1 AS call_db_id, 3 AS videostatus, NULL AS try_call, "
                "NULL AS accept_call, NULL AS call_duration"
            ).fetchone()

        plugin.ParseCall(parser_mediator, query, row)

        expected_event_values = {
            "data_type": "skype:event:call",
            "dst_call": "callee",
            "src_call": "caller",
            "user_start_call": False,
            "video_conference": True,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseChatAndTransferEdgeCases(self):
        """Tests ParseChat and ParseFileTransfer with non-string/bad-size columns."""
        plugin = skype.SkypePlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        chat_query = (
            "SELECT participants, author, dialog_partner, from_displayname, "
            "timestamp, body_xml, title FROM Messages"
        )
        transfer_query = (
            "SELECT id, parent_id, pk_id, partner_handle, partner_dispname, "
            "filename, filesize, accepttime, finishtime, starttime FROM Transfers"
        )

        with sqlite3.connect(":memory:") as connection:
            connection.row_factory = sqlite3.Row
            chat_row = connection.execute(
                "SELECT 123 AS participants, 456 AS author, NULL AS dialog_partner, "
                "789 AS from_displayname, 1372716737 AS timestamp, "
                "'hi' AS body_xml, 'chat' AS title"
            ).fetchone()
            plugin.ParseChat(parser_mediator, chat_query, chat_row)

            # Non-numeric filesize string and integer filesize.
            cache = sqlite_parser.SQLiteCache()
            cache.SetResults("source", {})
            cache.SetResults("destination", {})

            for file_size in (1024, "not_an_int"):
                transfer_row = connection.execute(
                    "SELECT 1 AS id, NULL AS parent_id, NULL AS pk_id, "
                    "'alice' AS partner_handle, 'Alice' AS partner_dispname, "
                    "'doc.txt' AS filename, ? AS filesize, NULL AS accepttime, "
                    "NULL AS finishtime, NULL AS starttime, 2 AS status, "
                    "'/tmp/doc.txt' AS filepath",
                    (file_size,),
                ).fetchone()
                plugin.ParseFileTransfer(
                    parser_mediator, transfer_query, transfer_row, cache=cache
                )

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 3)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )


if __name__ == "__main__":
    unittest.main()
