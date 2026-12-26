"""SQLite parser plugin for iOS Instagram threads database files.

The iOS Instagram threads database file is typically stored in:
  9368974384.db
"""

import plistlib
import struct

from plaso.containers import events
from plaso.parsers import sqlite
from plaso.parsers.plist_plugins import interface as plist_interface
from plaso.parsers.sqlite_plugins import interface


class IOSInstagramMessageEventData(events.EventData):
    """Instagram message event data.

    Attributes:
      message_body (str): Content of the direct message or chat sent in the thread.
      query (str): SQL query that was used to obtain the event data.
      sender_identifier (str): unique identifier (or primary key) of the sender
          account.
      sent_time (dfdatetime.DateTimeValues): Date and time when the message was
          sent.
      shared_media_identifier (str): Identifier of the media shared in the thread.
      shared_media_url (str): URL to the media content shared in the thread.
      username (str): username of the sender or participant in the thread.
      video_chat_call_identifier (str): Identifier of the video call session.
      video_chat_title (str): Title or description of the video chat.
    """

    DATA_TYPE = "ios:instagram:message"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.message_body = None
        self.query = None
        self.sender_identifier = None
        self.shared_media_identifier = None
        self.shared_media_url = None
        self.sent_time = None
        self.username = None
        self.video_chat_call_identifier = None
        self.video_chat_title = None


class IOSInstagramPlugin(interface.SQLitePlugin):
    """SQLite parser plugin for iOS Instagram threads database files."""

    NAME = "instagram_ios"
    DATA_FORMAT = "iOS Instagram threads SQLite database (9368974384.db) file"

    REQUIRED_STRUCTURE = {
        "messages": frozenset(["message_id", "archive"]),
        "threads": frozenset(["thread_id", "metadata"]),
    }

    QUERIES = [
        (("SELECT message_id, archive FROM messages"), "_ParseMessagesRow"),
    ]

    _THREADS_QUERY = "SELECT thread_id, metadata FROM threads"

    SCHEMAS = [
        {
            "inbox_metadata": (
                "CREATE TABLE inbox_metadata ( sequence_id INTEGER NOT NULL, "
                "snapshot_at_ms REAL NOT NULL, snapshot_app_version TEXT NOT NULL, "
                "cursors BLOB NOT NULL, unseen_count_from_server INTEGER, "
                "business_messaging_high_volume_rate_limit_state INTEGER NOT NULL, "
                "row_id INTEGER PRIMARY KEY AUTOINCREMENT)"
            ),
            "messages": (
                "CREATE TABLE messages ( message_id TEXT NOT NULL, "
                "thread_id TEXT NOT NULL, archive BLOB NOT NULL, "
                "class_name TEXT NOT NULL, "
                "row_id INTEGER PRIMARY KEY AUTOINCREMENT)"
            ),
            "mutations": (
                "CREATE TABLE mutations ( mutation_id TEXT UNIQUE NOT NULL, "
                "archive BLOB NOT NULL, row_id INTEGER PRIMARY KEY AUTOINCREMENT)"
            ),
            "quick_reply": (
                "CREATE TABLE quick_reply ( quickReplyId TEXT, shortcut TEXT, "
                "message TEXT, row_id INTEGER PRIMARY KEY AUTOINCREMENT)"
            ),
            "sqlite_sequence": ("CREATE TABLE sqlite_sequence(name,seq)"),
            "thread_client_state": (
                "CREATE TABLE thread_client_state ( thread_id TEXT NOT NULL, "
                "archive BLOB NOT NULL, row_id INTEGER PRIMARY KEY AUTOINCREMENT)"
            ),
            "threads": (
                "CREATE TABLE threads ( thread_id TEXT UNIQUE NOT NULL, "
                "thread_id_v2 TEXT, viewer_id TEXT NOT NULL, metadata BLOB, "
                "thread_messages_range BLOB, visual_message_info BLOB, "
                "row_id INTEGER PRIMARY KEY AUTOINCREMENT)"
            ),
        }
    ]

    def __init__(self):
        """Initializes the plugin."""
        super().__init__()
        self._plist_decoder = plist_interface.NSKeyedArchiverDecoder()

    def _GetUsernames(self, parser_mediator, cache, database):
        """Retrieves the usernames cached from the threads table.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          cache (SQLiteCache): cache which contains cached user information.
          database (SQLiteDatabase): database.

        Returns:
          dict[str, str]: full names per user identifier.
        """
        usernames = cache.GetResults("usernames") if cache else None
        if usernames is not None:
            return usernames

        usernames = {}
        if database:
            for row in database.Query(self._THREADS_QUERY):
                self._ParseThreadsRow(
                    parser_mediator, self._THREADS_QUERY, row, usernames=usernames
                )

        if cache:
            cache.SetResults("usernames", usernames)

        return usernames

    def _ParseMessagesRow(
        self, parser_mediator, query, row, cache=None, database=None, **unused_kwargs
    ):
        """Parses a row in the messages table.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          query (str): query that created the row.
          row (sqlite3.Row): row.
          cache (Optional[SQLiteCache]): cache which contains cached user information.
          database (Optional[SQLiteDatabase]): database.
        """
        query_hash = hash(query)

        message_identifier = self._GetRowValue(query_hash, row, "message_id")

        archive = self._GetRowValue(query_hash, row, "archive")
        if not archive:
            parser_mediator.ProduceWarning(
                f"Message: {message_identifier!s} missing archive value"
            )
            return

        if not isinstance(archive, bytes) or not archive.startswith(b"bplist"):
            parser_mediator.ProduceWarning(
                f"Message: {message_identifier!s} unsupported archive value - not a "
                f"binary plist."
            )
            return

        try:
            top_level_object = plistlib.loads(archive)

        except (
            IndexError,
            OverflowError,
            plistlib.InvalidFileException,
            struct.error,
            ValueError,
        ) as exception:
            parser_mediator.ProduceWarning(
                f"Message: {message_identifier!s} unable to parse archive plist with "
                f"error: {exception!s}"
            )
            return

        if not self._plist_decoder.IsEncoded(top_level_object):
            parser_mediator.ProduceWarning(
                f"Message: {message_identifier!s} unsupported archive plist encoding."
            )
            return

        try:
            decoded_plist = self._plist_decoder.Decode(top_level_object)
        except RuntimeError as exception:
            parser_mediator.ProduceWarning(
                f"Message: {message_identifier!s} unable to decode archive plist with "
                f"error: {exception!s}"
            )
            return

        if not isinstance(decoded_plist, dict):
            parser_mediator.ProduceWarning(
                f"Message: {message_identifier!s} unsupported archive plist structure."
            )
            return

        content = decoded_plist.get("IGDirectPublishedMessageContent*content")
        if not isinstance(content, dict):
            content = {}

        metadata = decoded_plist.get("IGDirectPublishedMessageMetadata*metadata")
        if not isinstance(metadata, dict):
            metadata = {}

        media = content.get("IGDirectPublishedMessageMedia*media")
        if not isinstance(media, dict):
            media = {}

        thread_activity = content.get(
            "IGDirectThreadActivityAnnouncement*threadActivity"
        )
        if not isinstance(thread_activity, dict):
            thread_activity = {}

        permanent_media = media.get(
            "IGDirectPublishedMessagePermanentMedia*permanentMedia"
        )
        if not isinstance(permanent_media, dict):
            permanent_media = {}

        photo = permanent_media.get("IGPhoto*photo")
        if not isinstance(photo, dict):
            photo = {}

        image_versions = photo.get("imageVersions")

        event_data = IOSInstagramMessageEventData()
        event_data.message_body = content.get("NSString*string")
        event_data.query = query
        event_data.sender_identifier = metadata.get("NSString*senderPk")
        event_data.sent_time = metadata.get("NSDate*serverTimestamp")
        event_data.shared_media_identifier = photo.get("kIGPhotoMediaID")
        event_data.video_chat_call_identifier = thread_activity.get(
            "NSString*videoCallId"
        )
        event_data.video_chat_title = thread_activity.get("NSString*voipTitle")

        if isinstance(event_data.sender_identifier, str) and (
            event_data.sender_identifier
        ):
            usernames = self._GetUsernames(parser_mediator, cache, database)
            event_data.username = usernames.get(event_data.sender_identifier)
        if (
            isinstance(image_versions, list)
            and image_versions
            and isinstance(image_versions[0], dict)
        ):
            event_data.shared_media_url = image_versions[0].get("url")

        parser_mediator.ProduceEventData(event_data)

    def _ParseThreadsRow(
        self, parser_mediator, query, row, cache=None, usernames=None, **unused_kwargs
    ):
        """Parses a row in the threads table.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          query (str): query that created the row.
          row (sqlite3.Row): row.
          cache (Optional[SQLiteCache]): cache which contains cached user information.
          usernames (Optional[dict[str, str]]): mapping of user identifiers to full
              names to populate.
        """
        query_hash = hash(query)

        thread_identifier = self._GetRowValue(query_hash, row, "thread_id")

        metadata = self._GetRowValue(query_hash, row, "metadata")
        if not metadata:
            return

        if not isinstance(metadata, bytes) or not metadata.startswith(b"bplist"):
            parser_mediator.ProduceWarning(
                f"Thread: {thread_identifier!s} unsupported metadata - not a binary "
                f"plist."
            )
            return

        try:
            top_level_object = plistlib.loads(metadata)

        except (
            IndexError,
            OverflowError,
            plistlib.InvalidFileException,
            struct.error,
            ValueError,
        ) as exception:
            parser_mediator.ProduceWarning(
                f"Thread: {thread_identifier!s} unable to parse metadata plist with "
                f"error: {exception!s}"
            )
            return

        if not self._plist_decoder.IsEncoded(top_level_object):
            parser_mediator.ProduceWarning(
                f"Thread: {thread_identifier!s} unsupported metadata plist encoding."
            )
            return

        try:
            decoded_plist = self._plist_decoder.Decode(top_level_object)
        except RuntimeError as exception:
            parser_mediator.ProduceWarning(
                f"Thread: {thread_identifier!s} unable to decode metadata plist with "
                f"error: {exception!s}"
            )
            return

        if not isinstance(decoded_plist, dict):
            parser_mediator.ProduceWarning(
                f"Thread: {thread_identifier!s} unsupported metadata plist structure."
            )
            return

        if usernames is None:
            usernames = cache.GetResults("usernames", default_value={}) if cache else {}

        inviter = decoded_plist.get("IGUser*inviter")
        if isinstance(inviter, dict):
            user_identifier = inviter.get("pk")
            if isinstance(user_identifier, str) and user_identifier:
                usernames[user_identifier] = inviter.get("fullName") or None

        users = decoded_plist.get("NSArray<IGUser *>*users")
        if isinstance(users, list):
            for user in users:
                if not isinstance(user, dict):
                    continue
                user_identifier = user.get("pk")
                if isinstance(user_identifier, str) and user_identifier:
                    usernames[user_identifier] = user.get("fullName") or None

        if cache is not None:
            cache.SetResults("usernames", usernames)


sqlite.SQLiteParser.RegisterPlugin(IOSInstagramPlugin)
