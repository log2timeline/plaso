#!/usr/bin/env python3
"""Tests for the Google Analytics cookie custom event formatter helpers."""

import unittest

from plaso.formatters import ganalytics

from tests.formatters import test_lib


class GoogleAnalyticsUtmzFormatterHelperTest(test_lib.EventFormatterTestCase):
    """Tests for the Google Analytics __utmz cookie formatter helper."""

    def testFormatEventValues(self):
        """Tests the FormatEventValues function."""
        formatter_helper = ganalytics.GoogleAnalyticsUtmzFormatterHelper()

        output_mediator = self._CreateOutputMediator()

        event_values = {
            "cookie_values": [
                ("utmccn", "(organic)"),
                ("utmcmd", "organic"),
                ("utmcsr", "google"),
                ("utmctr", "plaso"),
            ]
        }
        formatter_helper.FormatEventValues(output_mediator, event_values)

        self.assertEqual(event_values["utmccn"], "(organic)")
        self.assertEqual(event_values["utmcmd"], "organic")
        self.assertEqual(event_values["utmcsr"], "google")
        self.assertEqual(event_values["utmctr"], "plaso")


if __name__ == "__main__":
    unittest.main()
