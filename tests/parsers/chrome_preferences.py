#!/usr/bin/env python3
"""Tests for the Chrome Preferences file parser."""

import json
import types
import unittest

from plaso.lib import errors
from plaso.parsers import chrome_preferences

from tests.parsers import test_lib


class ChromePreferencesParserTest(test_lib.ParserTestCase):
    """Tests for the Google Chrome Preferences file parser."""

    def testParseFile(self):
        """Tests parsing a default profile Preferences file."""
        parser = chrome_preferences.ChromePreferencesParser()
        storage_writer = self._ParseFile(["Preferences"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 30)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "chrome:preferences:extensions_autoupdater",
            "message_body": "Chrome extensions autoupdater last run",
            "recorded_time": "2014-11-12T13:01:43.926143+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "chrome:preferences:extensions_autoupdater",
            "message_body": "Chrome extensions autoupdater next run",
            "recorded_time": "2014-11-12T18:20:21.519200+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "chrome:preferences:extensions_autoupdater",
            "message_body": "Chrome history was cleared by user",
            "recorded_time": "2016-06-08T16:17:47.453766+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "chrome:preferences:extension_installation",
            "extension_identifier": "mgndgikekgjfcpckkfioiadnlibdjbkf",
            "extension_name": "Chrome",
            "installation_time": "2014-11-05T18:31:24.154837+00:00",
            "path": (
                "C:\\Program Files\\Google\\Chrome\\Application\\38.0.2125.111\\"
                "resources\\chrome_app"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 17)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "chrome:preferences:content_settings:exceptions",
            "last_visited_time": "2016-11-11T16:20:09.866137+00:00",
            "permission": "midi_sysex",
            "primary_url": "https://rawgit.com:443",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 27)
        self.CheckEventData(event_data, expected_event_values)

    def testParseFileObjectErrorsAndEdgeCases(self):
        """Tests error handling and edge cases in ChromePreferencesParser."""
        parser = chrome_preferences.ChromePreferencesParser()
        storage_writer = self._CreateStorageWriter()
        fake_mediator_entry = types.SimpleNamespace(name="Preferences", path_spec=None)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=fake_mediator_entry
        )

        # Invalid UTF-8 content -> WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("Preferences", b"{\xff\xfe}")
            )

        # Invalid JSON syntax -> WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator,
                self._CreateFileObject("Preferences", b"{not valid json"),
            )

        # Non-dict JSON root -> WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("Preferences", b"[1, 2]")
            )

        # Missing required keys -> WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator,
                self._CreateFileObject("Preferences", b'{"other": 1}'),
            )

        # Empty extensions dict -> WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator,
                self._CreateFileObject(
                    "Preferences", b'{"browser": {}, "extensions": {}}'
                ),
            )

        # Missing extensions.settings -> WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator,
                self._CreateFileObject(
                    "Preferences", b'{"browser": {}, "extensions": {"other": 1}}'
                ),
            )

        # Malformed extension install_time, missing install_time/manifest,
        # and content settings exception without last_used.
        prefs_data = json.dumps(
            {
                "browser": {},
                "extensions": {
                    "settings": {
                        "ext_missing": {},
                        "ext_bad_time": {
                            "install_time": "not_an_int",
                            "manifest": {"name": "BadTime"},
                        },
                    }
                },
                "profile": {
                    "content_settings": {
                        "exceptions": {
                            "notifications": {"https://example.com,*": {"setting": 1}}
                        }
                    }
                },
            }
        ).encode("utf-8")

        parser.ParseFileObject(
            parser_mediator, self._CreateFileObject("Preferences", prefs_data)
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 3)

        # Non-dict JSON root raises WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("Preferences", b"[1, 2]")
            )

        # Deeply nested JSON raises WrongParser instead of unhandled RecursionError.
        deep_json = b'{"a":' + (b"[" * 1200) + (b"]" * 1200) + b"}"
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("Preferences", deep_json)
            )

        # Non-numeric timestamps and non-dict extension/profile entries.
        bad_prefs = json.dumps(
            {
                "browser": {"last_clear_browsing_data_time": "not_an_int"},
                "extensions": {
                    "autoupdate": {
                        "last_check": "bad_last",
                        "next_check": "bad_next",
                    },
                    "settings": {
                        "non_dict_ext": "bad",
                        "bad_manifest": {
                            "install_time": "13000000000000000",
                            "manifest": "not_a_dict",
                        },
                    },
                },
                "profile": {
                    "content_settings": {
                        "exceptions": {
                            "notifications": {"https://bad.example,*": "not_a_dict"}
                        }
                    }
                },
            }
        ).encode("utf-8")
        parser.ParseFileObject(
            parser_mediator, self._CreateFileObject("Preferences", bad_prefs)
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 7
        )

        # Non-finite float (NaN/Infinity) and boolean last_used values must be
        # ignored instead of raising ValueError/OverflowError.
        before_count = storage_writer.GetNumberOfAttributeContainers("event_data")
        non_finite_prefs = (
            b'{"browser": {}, "extensions": {"settings": {"dummy": {}}}, '
            b'"profile": {"content_settings": {"exceptions": {'
            b'"notifications": {'
            b'"https://nan.example,*": {"last_used": NaN},'
            b'"https://inf.example,*": {"last_used": Infinity},'
            b'"https://bool.example,*": {"last_used": true}'
            b"}}}}}"
        )
        parser.ParseFileObject(
            parser_mediator, self._CreateFileObject("Preferences", non_finite_prefs)
        )
        exception_events = [
            event_data
            for event_data in storage_writer.GetAttributeContainers("event_data")
            if event_data.data_type == "chrome:preferences:content_settings:exceptions"
        ]
        self.assertEqual(len(exception_events), 0)
        self.assertGreaterEqual(
            storage_writer.GetNumberOfAttributeContainers("event_data"), before_count
        )


if __name__ == "__main__":
    unittest.main()
