#!/usr/bin/env python3
"""Tests for the iOS Instagram SQLite database plugin."""

import plistlib
import sqlite3
import unittest

from plaso.parsers import sqlite
from plaso.parsers.sqlite_plugins import ios_instagram

from tests.parsers.sqlite_plugins import test_lib


class IOSInstagramThreadsTest(test_lib.SQLitePluginTestCase):
    """Tests for the iOS Instagram SQLite database plugin."""

    # pylint: disable=protected-access

    def testProcess(self):
        """Test the Process function."""
        plugin = ios_instagram.IOSInstagramPlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["ios", "9368974384.db"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 75)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "ios:instagram:message",
            "message_body": None,
            "sender_identifier": "9368974384",
            "sent_time": "2020-03-22T19:12:02.808456+00:00",
            "shared_media_identifier": None,
            "shared_media_url": None,
            "username": "ThisIsDFIR",
            "video_chat_call_identifier": "18135614113062170",
            "video_chat_title": "Video chat ended",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "ios:instagram:message",
            "message_body": (
                "Clicked over to Threads. I still do not understand why this app "
                "exists."
            ),
            "sender_identifier": "22824420",
            "sent_time": "2020-03-25T01:41:17.164115+00:00",
            "shared_media_identifier": None,
            "shared_media_url": None,
            "username": None,
            "video_chat_call_identifier": None,
            "video_chat_title": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "ios:instagram:message",
            "message_body": None,
            "sender_identifier": "9368974384",
            "sent_time": "2020-03-25T01:49:04.901623+00:00",
            "shared_media_identifier": "251704772664178",
            # typos:disable
            "shared_media_url": (
                "https://scontent.cdninstagram.com/v/t51.2885-15/"
                "90697930_220393875685423_3218385085483800637_n.jpg?"
                "stp=dst-jpg_s160x160&_nc_cat=103&ccb=1-7&_nc_sid=5a057b&"
                "_nc_ohc=z194P_hvTg0AX-68NdR&_nc_ad=z-m&_nc_cid=0&"
                "_nc_ht=scontent.cdninstagram.com&"
                "oh=00_AfBhsQiBp9t6qiGma4pWTfN9zkcPJKUCYYlpBnY2BtOHoQ&oe=64505EFD&"
                "ig_cache_key=MjI3MjMxMzg3OTg1ODMxNTUzMg%3D%3D.2-ccb7-5"
            ),
            # typos:enable
            "username": "ThisIsDFIR",
            "video_chat_call_identifier": None,
            "video_chat_title": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.CheckEventData(event_data, expected_event_values)

    def testParseRowErrorPaths(self):
        """Tests _ParseMessagesRow and _ParseThreadsRow error paths."""
        plugin = ios_instagram.IOSInstagramPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        cache = sqlite.SQLiteCache()

        plain_bplist = plistlib.dumps(
            {"plain": "dict"}, fmt=plistlib.PlistFormat.FMT_BINARY
        )
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row

        cursor = connection.cursor()
        cursor.execute("CREATE TABLE messages (message_id TEXT, archive BLOB)")
        cursor.execute("CREATE TABLE threads (thread_id TEXT, metadata BLOB)")
        cursor.executemany(
            "INSERT INTO messages (message_id, archive) VALUES (?, ?)",
            [
                ("m1", None),
                ("m2", b"not_a_plist"),
                ("m3", b"bplist00invalid"),
                ("m4", plain_bplist),
            ],
        )
        cursor.executemany(
            "INSERT INTO threads (thread_id, metadata) VALUES (?, ?)",
            [
                ("t1", None),
                ("t2", b"not_a_plist"),
                ("t3", b"bplist00invalid"),
                ("t4", plain_bplist),
            ],
        )
        threads_query = "SELECT thread_id, metadata FROM threads"
        for row in cursor.execute(threads_query):
            plugin._ParseThreadsRow(parser_mediator, threads_query, row, cache=cache)

        messages_query = "SELECT message_id, archive FROM messages"
        for row in cursor.execute(messages_query):
            plugin._ParseMessagesRow(parser_mediator, messages_query, row, cache=cache)

        connection.close()

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

        # 4 warnings from messages + 3 warnings from threads (t1 returns silently).
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 7
        )

        # Exercise non-dict decoded structures and decoder RuntimeError.
        class _StubDecoder:
            """NSKeyedArchiver stub returning controlled values or raising."""

            def __init__(self, decoded=None, raise_error=False):
                """Initializes the stub decoder."""
                self._decoded = decoded
                self._raise_error = raise_error

            def IsEncoded(self, unused_obj):
                """Returns True."""
                return True

            def Decode(self, unused_obj):
                """Returns decoded value or raises RuntimeError."""
                if self._raise_error:
                    raise RuntimeError("decode failed")
                return self._decoded

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row

        cursor = connection.cursor()
        cursor.execute("SELECT 'm5' AS message_id, ? AS archive", (plain_bplist,))
        message_row = cursor.fetchone()
        cursor.execute("SELECT 't5' AS thread_id, ? AS metadata", (plain_bplist,))
        thread_row = cursor.fetchone()
        connection.close()

        original_decoder = plugin._plist_decoder
        try:
            # Decoder raising RuntimeError.
            plugin._plist_decoder = _StubDecoder(raise_error=True)
            plugin._ParseMessagesRow(
                parser_mediator, messages_query, message_row, cache=cache
            )
            plugin._ParseThreadsRow(
                parser_mediator, threads_query, thread_row, cache=cache
            )

            # Non-dict decoded plist.
            plugin._plist_decoder = _StubDecoder(decoded=["not-a-dict"])
            plugin._ParseMessagesRow(
                parser_mediator, messages_query, message_row, cache=cache
            )
            plugin._ParseThreadsRow(
                parser_mediator, threads_query, thread_row, cache=cache
            )

            # Non-dict nested fields in message and non-dict user in thread.
            plugin._plist_decoder = _StubDecoder(
                decoded={
                    "IGDirectPublishedMessageContent*content": {
                        "IGDirectPublishedMessageMedia*media": "bad",
                        "IGDirectThreadActivityAnnouncement*threadActivity": "bad",
                    },
                    "IGDirectPublishedMessageMetadata*metadata": "bad",
                }
            )
            plugin._ParseMessagesRow(
                parser_mediator, messages_query, message_row, cache=cache
            )

            plugin._plist_decoder = _StubDecoder(
                decoded={"NSArray<IGUser *>*users": ["not-a-dict"]}
            )
            plugin._ParseThreadsRow(
                parser_mediator, threads_query, thread_row, cache=cache
            )
        finally:
            plugin._plist_decoder = original_decoder

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 11
        )


if __name__ == "__main__":
    unittest.main()
