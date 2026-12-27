"""SQLite parser plugin for Android WebviewCache database files."""

import datetime
from email import utils as email_utils

from dfdatetime import java_time as dfdatetime_java_time
from dfdatetime import posix_time as dfdatetime_posix_time
from dfdatetime import semantic_time as dfdatetime_semantic_time

from plaso.containers import events
from plaso.parsers import sqlite
from plaso.parsers.sqlite_plugins import interface


class AndroidWebViewCacheEventData(events.EventData):
    """Android WebViewCache event data.

    Attributes:
      content_length (int): size of the cached content.
      expiration_time (dfdatetime.DateTimeValues): date and time the cache
          entry expires.
      last_modified_time (dfdatetime.DateTimeValues): date and time the cache
          entry was last modified.
      query (str): SQL query that was used to obtain the event data.
      url (str): URL the content was retrieved from.
    """

    DATA_TYPE = "android:webviewcache"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.content_length = None
        self.expiration_time = None
        self.last_modified_time = None
        self.query = None
        self.url = None


class AndroidWebViewCachePlugin(interface.SQLitePlugin):
    """SQLite parser plugin for Android WebviewCache database files."""

    NAME = "android_webviewcache"
    DATA_FORMAT = "Android WebViewCache SQLite database file"

    REQUIRED_STRUCTURE = {
        "android_metadata": frozenset([]),
        "cache": frozenset(["url", "contentlength", "expires", "lastmodify"]),
    }

    QUERIES = frozenset(
        [("SELECT url, contentlength, expires, lastmodify FROM cache", "ParseRow")]
    )

    SCHEMAS = [
        {
            "android_metadata": ("CREATE TABLE android_metadata (locale TEXT)"),
            "cache": (
                "CREATE TABLE cache (_id INTEGER PRIMARY KEY, url TEXT, filepath "
                "TEXT, lastmodify TEXT, etag TEXT, expires INTEGER, expiresstring "
                "TEXT, mimetype TEXT, encoding TEXT, httpstatus INTEGER, location "
                "TEXT, contentlength INTEGER, contentdisposition TEXT, UNIQUE (url) "
                "ON CONFLICT REPLACE)"
            ),
        }
    ]

    def _ParseLastModifiedTime(self, last_modified):
        """Parses a lastmodify column value into a date and time object.

        Args:
          last_modified (object): value of the lastmodify column.

        Returns:
          dfdatetime.DateTimeValues: date and time value or None if not available.
        """
        if isinstance(last_modified, int) and not isinstance(last_modified, bool):
            if last_modified == 0:
                return dfdatetime_semantic_time.NotSet()
            return dfdatetime_java_time.JavaTime(timestamp=last_modified)

        if not isinstance(last_modified, str) or not last_modified:
            return None

        try:
            timestamp = int(last_modified, 10)
        except ValueError:
            timestamp = None

        if timestamp is not None:
            if timestamp == 0:
                return dfdatetime_semantic_time.NotSet()
            return dfdatetime_java_time.JavaTime(timestamp=timestamp)

        try:
            date_time = email_utils.parsedate_to_datetime(last_modified)
        except (OverflowError, TypeError, ValueError):
            return None

        if date_time is None:
            return None

        if date_time.tzinfo is None:
            date_time = date_time.replace(tzinfo=datetime.timezone.utc)

        return dfdatetime_posix_time.PosixTime(timestamp=int(date_time.timestamp()))

    def ParseRow(self, parser_mediator, query, row, **unused_kwargs):
        """Parses a row from the database.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          query (str): query that created the row.
          row (sqlite3.Row): row.
        """
        query_hash = hash(query)

        last_modified = self._GetRowValue(query_hash, row, "lastmodify")

        event_data = AndroidWebViewCacheEventData()
        event_data.content_length = self._GetRowValue(query_hash, row, "contentlength")
        event_data.expiration_time = self._GetJavaTimeRowValue(
            query_hash, row, "expires"
        )
        event_data.last_modified_time = self._ParseLastModifiedTime(last_modified)
        event_data.query = query
        event_data.url = self._GetRowValue(query_hash, row, "url")

        parser_mediator.ProduceEventData(event_data)


sqlite.SQLiteParser.RegisterPlugin(AndroidWebViewCachePlugin)
