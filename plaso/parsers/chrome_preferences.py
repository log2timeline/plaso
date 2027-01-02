"""A parser for the Chrome Preferences file."""

import codecs
import json
import math
import os

from dfdatetime import posix_time as dfdatetime_posix_time
from dfdatetime import webkit_time as dfdatetime_webkit_time

from plaso.containers import events
from plaso.lib import errors
from plaso.parsers import interface
from plaso.parsers import manager


class ChromeContentSettingsExceptionsEventData(events.EventData):
    """Chrome content settings exceptions event data.

    Attributes:
      last_visited_time (dfdatetime.DateTimeValues): date and time the URL was
          last visited.
      permission (str): permission.
      primary_url (str): primary URL.
      secondary_url (str): secondary URL.
    """

    DATA_TYPE = "chrome:preferences:content_settings:exceptions"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.last_visited_time = None
        self.permission = None
        self.primary_url = None
        self.secondary_url = None


class ChromeExtensionsAutoupdaterEventData(events.EventData):
    """Chrome Extension Autoupdater event data.

    Attributes:
      message_body (str): message body.
      recorded_time (dfdatetime.DateTimeValues): date and time the entry
          was recorded.
    """

    DATA_TYPE = "chrome:preferences:extensions_autoupdater"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.message_body = None
        self.recorded_time = None


class ChromeExtensionInstallationEventData(events.EventData):
    """Chrome extension event data.

    Attributes:
      extension_identifier (str): extension identifier.
      extension_name (str): extension name.
      installation_time (dfdatetime.DateTimeValues): date and time the Chrome
          extension was installed.
      last_ping_time (dfdatetime.DateTimeValues): date and time of the day
          of the last update check (ping) of the Chrome extension.
      path (str): path.
    """

    DATA_TYPE = "chrome:preferences:extension_installation"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.extension_identifier = None
        self.extension_name = None
        self.installation_time = None
        self.last_ping_time = None
        self.path = None


class ChromePreferencesParser(interface.FileObjectParser):
    """Parses Chrome Preferences files."""

    NAME = "chrome_preferences"

    DATA_FORMAT = "Google Chrome Preferences file"

    REQUIRED_KEYS = frozenset(["browser", "extensions"])

    _ENCODING = "utf-8"

    # TODO: add site_engagement & ssl_cert_decisions.
    _EXCEPTIONS_KEYS = frozenset(
        [
            "geolocation",
            "media_stream_camera",
            "media_stream_mic",
            "midi_sysex",
            "notifications",
            "push_messaging",
        ]
    )

    _MAXIMUM_FILE_SIZE = 16 * 1024 * 1024

    def _ExtractExtensionInstallEvents(self, settings_dict, parser_mediator):
        """Extract extension installation events.

        Args:
          settings_dict (dict[str: object]): settings data from a Chrome Preferences
              file.
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
        """
        for extension_identifier, extension in sorted(settings_dict.items()):
            if not isinstance(extension, dict):
                continue

            corrupted = False
            date_time = None

            install_time = extension.get("install_time")
            if not install_time:
                parser_mediator.ProduceWarning(
                    f"missing installation time for extension identifier: "
                    f"'{extension_identifier!s}'"
                )
                corrupted = True
            else:
                try:
                    install_time = int(install_time, 10)
                    date_time = dfdatetime_webkit_time.WebKitTime(
                        timestamp=install_time
                    )
                except (TypeError, ValueError):
                    parser_mediator.ProduceWarning(
                        f"unsupported to installation time: '{install_time!s}' for "
                        f"extension identifier: '{extension_identifier!s}'"
                    )
                    corrupted = True

            last_ping_date_time = None
            last_ping_day = extension.get("lastpingday")
            if last_ping_day:
                try:
                    last_ping_day = int(last_ping_day, 10)
                    last_ping_date_time = dfdatetime_webkit_time.WebKitTime(
                        timestamp=last_ping_day
                    )
                except (TypeError, ValueError):
                    parser_mediator.ProduceWarning(
                        f"unsupported last ping day: '{last_ping_day!s}' for "
                        f"extension identifier: '{extension_identifier!s}'"
                    )
                    corrupted = True

            manifest = extension.get("manifest")
            if not isinstance(manifest, dict) or not manifest:
                parser_mediator.ProduceWarning(
                    f"manifest missing for extension identifier: "
                    f"'{extension_identifier!s}'"
                )
                manifest = {}
                corrupted = True

            event_data = ChromeExtensionInstallationEventData()
            event_data.extension_identifier = extension_identifier
            event_data.extension_name = manifest.get("name")
            event_data.installation_time = date_time
            event_data.last_ping_time = last_ping_date_time
            event_data.path = extension.get("path")

            parser_mediator.ProduceEventData(event_data, corrupted=corrupted)

    def _ExtractContentSettingsExceptions(self, exceptions_dict, parser_mediator):
        """Extracts site specific events.

        Args:
          exceptions_dict (dict): Permission exceptions data from Chrome Preferences
              file.
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
        """
        for permission in exceptions_dict:
            if permission not in self._EXCEPTIONS_KEYS:
                continue

            exception_dict = exceptions_dict.get(permission)
            if not isinstance(exception_dict, dict):
                continue

            for urls, url_dict in exception_dict.items():
                if not isinstance(url_dict, dict):
                    continue

                last_used = url_dict.get("last_used")
                if (
                    isinstance(last_used, bool)
                    or not isinstance(last_used, (int, float))
                    or not math.isfinite(last_used)
                    or not last_used
                ):
                    continue

                timestamp = int(last_used * 1000000)

                # If secondary_url is '*', the permission applies to primary_url.
                # If secondary_url is a valid URL, the permission applies to
                # elements loaded from secondary_url being embedded in primary_url.
                primary_url, separator, secondary_url = urls.partition(",")

                event_data = ChromeContentSettingsExceptionsEventData()
                event_data.last_visited_time = (
                    dfdatetime_posix_time.PosixTimeInMicroseconds(timestamp=timestamp)
                )
                event_data.permission = permission
                event_data.primary_url = (
                    primary_url if separator else primary_url or None
                )
                event_data.secondary_url = (
                    secondary_url if separator else secondary_url or None
                )

                parser_mediator.ProduceEventData(event_data)

    def ParseFileObject(self, parser_mediator, file_object):
        """Parses a Chrome preferences file-like object.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          file_object (dfvfs.FileIO): file-like object.

        Raises:
          WrongParser: when the file cannot be parsed.
        """
        # First check for initial character being open brace.
        if file_object.read(1) != b"{":
            display_name = parser_mediator.GetDisplayName()
            raise errors.WrongParser(
                f"[{self.NAME!s}] {display_name!s} is not a valid Chrome Preferences "
                f"file, missing opening brace"
            )

        file_object.seek(0, os.SEEK_SET)

        # Note that _MAXIMUM_FILE_SIZE prevents this read to become too large.
        file_content = file_object.read()

        try:
            file_content = codecs.decode(file_content, self._ENCODING)
        except UnicodeDecodeError:
            display_name = parser_mediator.GetDisplayName()
            raise errors.WrongParser(
                f"[{self.NAME!s}] {display_name!s} is not a valid Chrome Preferences "
                f"file, unable to decode as UTF-8"
            )

        # Second verify it is valid JSON.
        try:
            json_dict = json.loads(file_content)
        except (RecursionError, ValueError) as exception:
            display_name = parser_mediator.GetDisplayName()
            raise errors.WrongParser(
                f"[{self.NAME!s}] {display_name!s} is not a valid Chrome Preferences "
                f"file, unable to decode as JSON with error: {exception!s}"
            )

        if not isinstance(json_dict, dict):
            raise errors.WrongParser("File does not contain Chrome Preferences data")

        # Third verify the file has the correct keys for a Chrome Preferences file.
        if not set(self.REQUIRED_KEYS).issubset(set(json_dict.keys())):
            raise errors.WrongParser("File does not contain Chrome Preferences data")

        extensions_setting_dict = json_dict.get("extensions")
        if not isinstance(extensions_setting_dict, dict) or not extensions_setting_dict:
            display_name = parser_mediator.GetDisplayName()
            raise errors.WrongParser(
                f"[{self.NAME!s}] {display_name!s} is not a valid Chrome Preferences "
                f"file, does not contain extensions value"
            )

        extensions_dict = extensions_setting_dict.get("settings")
        if not isinstance(extensions_dict, dict) or not extensions_dict:
            display_name = parser_mediator.GetDisplayName()
            raise errors.WrongParser(
                f"[{self.NAME!s}] {display_name!s} is not a valid Chrome Preferences "
                f"file, does not contain extensions settings value"
            )

        extensions_autoupdate_dict = extensions_setting_dict.get("autoupdate")
        if isinstance(extensions_autoupdate_dict, dict) and extensions_autoupdate_dict:
            autoupdate_lastcheck_timestamp = extensions_autoupdate_dict.get(
                "last_check"
            )
            if autoupdate_lastcheck_timestamp:
                try:
                    autoupdate_lastcheck = int(autoupdate_lastcheck_timestamp, 10)
                except (TypeError, ValueError):
                    parser_mediator.ProduceWarning(
                        f"unsupported autoupdate last_check timestamp: "
                        f"'{autoupdate_lastcheck_timestamp!s}'"
                    )
                    autoupdate_lastcheck = None

                if autoupdate_lastcheck is not None:
                    event_data = ChromeExtensionsAutoupdaterEventData()
                    event_data.message_body = "Chrome extensions autoupdater last run"
                    event_data.recorded_time = dfdatetime_webkit_time.WebKitTime(
                        timestamp=autoupdate_lastcheck
                    )
                    parser_mediator.ProduceEventData(event_data)

            autoupdate_nextcheck_timestamp = extensions_autoupdate_dict.get(
                "next_check"
            )
            if autoupdate_nextcheck_timestamp:
                try:
                    autoupdate_nextcheck = int(autoupdate_nextcheck_timestamp, 10)
                except (TypeError, ValueError):
                    parser_mediator.ProduceWarning(
                        f"unsupported autoupdate next_check timestamp: "
                        f"'{autoupdate_nextcheck_timestamp!s}'"
                    )
                    autoupdate_nextcheck = None

                if autoupdate_nextcheck is not None:
                    event_data = ChromeExtensionsAutoupdaterEventData()
                    event_data.message_body = "Chrome extensions autoupdater next run"
                    event_data.recorded_time = dfdatetime_webkit_time.WebKitTime(
                        timestamp=autoupdate_nextcheck
                    )
                    parser_mediator.ProduceEventData(event_data)

        install_signature_dict = extensions_setting_dict.get("install_signature")
        if isinstance(install_signature_dict, dict) and install_signature_dict:
            install_signature_timestamp = install_signature_dict.get("timestamp")
            if install_signature_timestamp:
                try:
                    install_signature_time = int(install_signature_timestamp, 10)
                except (TypeError, ValueError):
                    parser_mediator.ProduceWarning(
                        f"unsupported install signature timestamp: "
                        f"'{install_signature_timestamp!s}'"
                    )
                    install_signature_time = None

                if install_signature_time is not None:
                    event_data = ChromeExtensionsAutoupdaterEventData()
                    event_data.message_body = (
                        "Chrome extensions install signature obtained"
                    )
                    event_data.recorded_time = dfdatetime_webkit_time.WebKitTime(
                        timestamp=install_signature_time
                    )
                    parser_mediator.ProduceEventData(event_data)

        browser_dict = json_dict.get("browser")
        if (
            isinstance(browser_dict, dict)
            and "last_clear_browsing_data_time" in browser_dict
        ):
            last_clear_history_timestamp = browser_dict.get(
                "last_clear_browsing_data_time"
            )
            if last_clear_history_timestamp:
                try:
                    last_clear_history = int(last_clear_history_timestamp, 10)
                except (TypeError, ValueError):
                    parser_mediator.ProduceWarning(
                        f"unsupported last_clear_browsing_data_time timestamp: "
                        f"'{last_clear_history_timestamp!s}'"
                    )
                    last_clear_history = None

                if last_clear_history is not None:
                    event_data = ChromeExtensionsAutoupdaterEventData()
                    event_data.message_body = "Chrome history was cleared by user"
                    event_data.recorded_time = dfdatetime_webkit_time.WebKitTime(
                        timestamp=last_clear_history
                    )
                    parser_mediator.ProduceEventData(event_data)

        self._ExtractExtensionInstallEvents(extensions_dict, parser_mediator)

        profile_dict = json_dict.get("profile")
        if isinstance(profile_dict, dict) and profile_dict:
            content_settings_dict = profile_dict.get("content_settings")
            if isinstance(content_settings_dict, dict) and content_settings_dict:
                exceptions_dict = content_settings_dict.get("exceptions")
                if isinstance(exceptions_dict, dict) and exceptions_dict:
                    self._ExtractContentSettingsExceptions(
                        exceptions_dict, parser_mediator
                    )


manager.ParsersManager.RegisterParser(ChromePreferencesParser)
