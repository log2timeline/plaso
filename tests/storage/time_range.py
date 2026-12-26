#!/usr/bin/env python3
"""Tests for the storage time range object."""

import unittest

from plaso.storage import time_range

from tests import test_lib as shared_test_lib


class TimeRangeTest(shared_test_lib.BaseTestCase):
    """Tests for the TimeRange class."""

    def testInitialize(self):
        """Tests the __init__ function."""
        test_range = time_range.TimeRange(100, 250)
        self.assertEqual(test_range.start_timestamp, 100)
        self.assertEqual(test_range.end_timestamp, 250)
        self.assertEqual(test_range.duration, 150)

        # Boundary where start_timestamp equals end_timestamp.
        zero_range = time_range.TimeRange(100, 100)
        self.assertEqual(zero_range.duration, 0)

        with self.assertRaises(ValueError):
            time_range.TimeRange(None, 250)

        with self.assertRaises(ValueError):
            time_range.TimeRange(100, None)

        with self.assertRaises(ValueError):
            time_range.TimeRange(300, 200)


if __name__ == "__main__":
    unittest.main()
