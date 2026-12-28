"""Parser for iOS Discord message (JSON) files."""

import codecs
import json
import os

from dfdatetime import time_elements as dfdatetime_time_elements

from plaso.containers import events
from plaso.lib import errors
from plaso.parsers import interface
from plaso.parsers import manager


class IOSDiscordMessageEventData(events.EventData):
    """iOS discord message event data.

    Attributes:
      attachment_name (str): The attachment filename.
      attachment_proxy_url (str): The attachment proxy URL.
      attachment_size (int): The attachment size.
      attachment_type (str): The attachment type.
      channel_identifier (str): identifier of the user channel.
      content (str): Message content.
      sent_time (dfdatetime.DateTimeValues): Message timestamp.
      user_identifier (str): ID of the message author.
      username (str): The username of the message sender.
    """

    DATA_TYPE = "ios:discord:message"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.attachment_name = None
        self.attachment_proxy_url = None
        self.attachment_size = None
        self.attachment_type = None
        self.channel_identifier = None
        self.content = None
        self.sent_time = None
        self.user_identifier = None
        self.username = None


class IOSDiscordParser(interface.FileObjectParser):
    """Parses iOS discord message files."""

    NAME = "discord_ios"
    DATA_FORMAT = "iOS discord message"

    REQUIRED_MESSAGE_KEYS = frozenset(
        ["attachments", "author", "channel_id", "content", "timestamp"]
    )

    _ENCODING = "utf-8"
    _MAXIMUM_FILE_SIZE = 16 * 1024 * 1024

    def _ParseMessage(self, parser_mediator, message):
        """Parses a iOS discord message.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          message (dict[str, object]): message.
        """
        if not isinstance(message, dict):
            return

        corrupted = False

        attachments = message.get("attachments")
        if (
            isinstance(attachments, list)
            and attachments
            and isinstance(attachments[0], dict)
        ):
            first_attachment = attachments[0]
        else:
            first_attachment = {}

        author = message.get("author")
        if not isinstance(author, dict):
            author = {}

        timestamp = message.get("timestamp")

        if timestamp is None:
            date_time = None
        else:
            try:
                date_time = dfdatetime_time_elements.TimeElementsInMicroseconds()
                date_time.CopyFromStringISO8601(timestamp)
            except (TypeError, ValueError) as exception:
                parser_mediator.ProduceWarning(
                    f"Unable to parse timestamp value: {timestamp!s} with error: "
                    f"{exception!s}"
                )
                date_time = None
                corrupted = True

        event_data = IOSDiscordMessageEventData()
        event_data.attachment_name = first_attachment.get("filename") or None
        event_data.attachment_proxy_url = first_attachment.get("proxy_url") or None
        event_data.attachment_size = first_attachment.get("size") or None
        event_data.attachment_type = first_attachment.get("content_type") or None
        event_data.channel_identifier = message.get("channel_id") or None
        event_data.content = message.get("content") or None
        event_data.sent_time = date_time
        event_data.user_identifier = author.get("id") or None
        event_data.username = author.get("username") or None

        parser_mediator.ProduceEventData(event_data, corrupted=corrupted)

    def ParseFileObject(self, parser_mediator, file_object):
        """Parses a iOS discord message file-like object.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          file_object (dfvfs.FileIO): file-like object.

        Raises:
          WrongParser: when the file cannot be parsed.
        """
        # First check for initial 2 characters being open brace and open list.
        if file_object.read(2) != b"[{":
            display_name = parser_mediator.GetDisplayName()
            raise errors.WrongParser(
                f"[{self.NAME!s}] {display_name!s} is not a valid Discord messages "
                f"file, missing opening brace and list"
            )

        file_object.seek(0, os.SEEK_SET)

        # Note that _MAXIMUM_FILE_SIZE prevents this read to become too large.
        file_content = file_object.read()

        try:
            file_content = codecs.decode(file_content, self._ENCODING)
        except UnicodeDecodeError:
            display_name = parser_mediator.GetDisplayName()
            raise errors.WrongParser(
                f"[{self.NAME!s}] {display_name!s} is not a valid Discord messages "
                f"file, unable to decode as UTF-8"
            )

        # Second verify it is valid JSON.
        try:
            json_dict = json.loads(file_content)
        except (RecursionError, ValueError) as exception:
            display_name = parser_mediator.GetDisplayName()
            raise errors.WrongParser(
                f"[{self.NAME!s}] {display_name!s} is not a valid Discord messages "
                f"file, unable to decode as JSON with error: {exception!s}"
            )

        # Third verify the file has the correct keys for a Discord messages file.
        if (
            not isinstance(json_dict, list)
            or not json_dict
            or not isinstance(json_dict[0], dict)
        ):
            raise errors.WrongParser("File does not contain Discord messages data")

        messages = json_dict

        if not set(self.REQUIRED_MESSAGE_KEYS).issubset(set(messages[0].keys())):
            raise errors.WrongParser("File does not contain Discord messages data")

        for message in messages:
            self._ParseMessage(parser_mediator, message)


manager.ParsersManager.RegisterParser(IOSDiscordParser)
