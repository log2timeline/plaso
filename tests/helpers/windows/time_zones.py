#!/usr/bin/env python3
"""Tests for the Windows time zones helper."""

import unittest

import pytz

from plaso.helpers.windows import time_zones

from tests import test_lib as shared_test_lib


class WindowsTimeZonesHelperTest(shared_test_lib.BaseTestCase):
    """Tests for the Windows time zones helper."""

    def testAllTimeZonesResolveInPytz(self):
        """Tests that all mapped IANA time zone names resolve in pytz."""
        for windows_name, iana_name in time_zones.WINDOWS_TIME_ZONES.items():
            time_zone_info = pytz.timezone(iana_name)
            self.assertIsNotNone(
                time_zone_info, msg=f"{windows_name:s} -> {iana_name:s}"
            )

        # typos:disable
        self.assertEqual(
            time_zones.WINDOWS_TIME_ZONES["FLE Standard Time"], "Europe/Kyiv"
        )
        # typos:enable
        self.assertEqual(
            time_zones.WINDOWS_TIME_ZONES["India Standard Time"], "Asia/Kolkata"
        )
        self.assertEqual(
            time_zones.WINDOWS_TIME_ZONES["Myanmar Standard Time"], "Asia/Yangon"
        )
        self.assertEqual(
            time_zones.WINDOWS_TIME_ZONES["Argentina Standard Time"],
            "America/Argentina/Buenos_Aires",
        )


if __name__ == "__main__":
    unittest.main()
