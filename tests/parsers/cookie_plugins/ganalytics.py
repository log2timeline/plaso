#!/usr/bin/env python3
"""Tests for the Google Analytics cookies."""

import unittest

from plaso.parsers.cookie_plugins import ganalytics  # pylint: disable=unused-import
from plaso.parsers.sqlite_plugins import chrome_cookies
from plaso.parsers.sqlite_plugins import firefox_cookies

from tests.parsers.sqlite_plugins import test_lib as sqlite_plugins_test_lib


class GoogleAnalyticsPluginTest(sqlite_plugins_test_lib.SQLitePluginTestCase):
    """Tests for the Google Analytics plugin."""

    def testParsingFirefox29CookieDatabase(self):
        """Tests the Process function on a Firefox 29 cookie database file."""
        plugin = firefox_cookies.FirefoxCookie2Plugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["firefox", "firefox_2_cookies.sqlite"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 105)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "cookie_name": "__utmz",
            "cookie_values": [
                ("utmccn", "(referral)"),
                (
                    "utmcct",
                    "/frettir/erlent/2013/10/30/maelt_med_kerfisbundnum_hydingum/",
                ),
                ("utmcmd", "referral"),
                ("utmcsr", "mbl.is"),
            ],
            "data_type": "cookie:google:analytics:utmz",
            "domain_hash": "137167072",
            "last_visited_time": "2013-10-30T21:56:06+00:00",
            "sessions": 1,
            "sources": 1,
            "url": "http://ads.aha.is/",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 48)
        self.CheckEventData(event_data, expected_event_values)

    def testParsingChromeCookieDatabase(self):
        """Test the process function on a Chrome cookie database."""
        plugin = chrome_cookies.Chrome17CookiePlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["chrome", "cookies.db"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 603)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Check an UTMZ Google Analytics entry.
        expected_event_values = {
            "cookie_name": "__utmz",
            "cookie_values": [
                ("utmccn", "(organic)"),
                ("utmcmd", "organic"),
                ("utmcsr", "google"),
                ("utmctr", "enders game"),
            ],
            "data_type": "cookie:google:analytics:utmz",
            "domain_hash": "68898382",
            "last_visited_time": "2012-03-22T01:57:06+00:00",
            "sessions": 1,
            "sources": 1,
            "url": "http://imdb.com/",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 287)
        self.CheckEventData(event_data, expected_event_values)

        # Check an UTMA Google Analytics entry.
        expected_event_values = {
            "cookie_name": "__utma",
            "data_type": "cookie:google:analytics:utma",
            "domain_hash": "151488169",
            "sessions": 2,
            "url": "http://assets.tumblr.com/",
            "visited_times": [
                "2012-03-22T01:55:29+00:00",
                "2012-03-22T01:55:29+00:00",
                "2012-04-01T13:31:52+00:00",
            ],
            "visitor_identifier": "1827102436",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 329)
        self.CheckEventData(event_data, expected_event_values)

        # Check an UTMB Google Analytics entry.
        expected_event_values = {
            "cookie_name": "__utmb",
            "data_type": "cookie:google:analytics:utmb",
            "domain_hash": "154523900",
            "last_visited_time": "2012-03-22T01:48:30+00:00",
            "pages_viewed": 1,
            "url": "http://upressonline.com/",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 180)
        self.CheckEventData(event_data, expected_event_values)

    def testUtmaCookieEdgeCases(self):
        """Tests GoogleAnalyticsUtmaPlugin single-field and unsupported cookies."""
        plugin = ganalytics.GoogleAnalyticsUtmaPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Single-field __utma cookie (100-nanosecond POSIX timestamp).
        plugin.Process(
            parser_mediator,
            cookie_name="__utma",
            cookie_data="13113225820000000",
            url="http://example.com/",
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.cookie_name, "__utma")
        self.assertIsNone(event_data.domain_hash)
        self.assertEqual(len(event_data.visited_times), 1)

        # Unsupported number of fields produces a warning.
        plugin.Process(
            parser_mediator,
            cookie_name="__utma",
            cookie_data="1.2.3",
            url="http://example.com/",
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testUtmbCookieEdgeCases(self):
        """Tests GoogleAnalyticsUtmbPlugin single-field, ms, and invalid cookies."""
        plugin = ganalytics.GoogleAnalyticsUtmbPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Single-field __utmb cookie.
        plugin.Process(
            parser_mediator,
            cookie_name="__utmb",
            cookie_data="13113225820000000",
            url="http://example.com/",
        )
        # Millisecond timestamp variant (field 2 == "8").
        plugin.Process(
            parser_mediator,
            cookie_name="__utmb",
            cookie_data="173272373.6.8.1440489514899",
            url="http://example.com/",
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertIsNone(event_data.domain_hash)
        self.assertIsNotNone(event_data.last_visited_time)

        # Unsupported number of fields produces a warning.
        plugin.Process(
            parser_mediator,
            cookie_name="__utmb",
            cookie_data="1.2",
            url="http://example.com/",
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testUtmtCookie(self):
        """Tests GoogleAnalyticsUtmtPlugin valid and unsupported cookies."""
        plugin = ganalytics.GoogleAnalyticsUtmtPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        plugin.Process(
            parser_mediator,
            cookie_name="__utmt",
            cookie_data="13113215173000000",
            url="http://example.com/",
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.data_type, "cookie:google:analytics:utmt")
        self.assertEqual(event_data.cookie_name, "__utmt")
        self.assertEqual(event_data.url, "http://example.com/")
        self.assertIsNotNone(event_data.last_visited_time)

        # Unsupported number of fields produces a warning.
        plugin.Process(
            parser_mediator,
            cookie_name="__utmt",
            cookie_data="1.2",
            url="http://example.com/",
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testUtmzCookieEdgeCases(self):
        """Tests GoogleAnalyticsUtmzPlugin single-field and unsupported cookies."""
        plugin = ganalytics.GoogleAnalyticsUtmzPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        plugin.Process(
            parser_mediator,
            cookie_name="__utmz",
            cookie_data="13128990382000000",
            url="http://example.com/",
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertIsNone(event_data.domain_hash)
        self.assertEqual(event_data.cookie_values, [])
        self.assertIsNotNone(event_data.last_visited_time)

        # Unsupported number of fields produces a warning.
        plugin.Process(
            parser_mediator,
            cookie_name="__utmz",
            cookie_data="1.2.3",
            url="http://example.com/",
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )


if __name__ == "__main__":
    unittest.main()
