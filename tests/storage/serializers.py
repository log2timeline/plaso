#!/usr/bin/env python3
"""Tests for the attribute container store serializers."""

import unittest

from dfdatetime import posix_time as dfdatetime_posix_time

from plaso.storage import serializers

from tests import test_lib as shared_test_lib


class JSONDateTimeAttributeSerializerTest(shared_test_lib.BaseTestCase):
    """Tests for the JSON date time values attribute serializer."""

    def testSerializeAndDeserializeValue(self):
        """Tests the SerializeValue and DeserializeValue functions."""
        attribute_serializer = serializers.JSONDateTimeAttributeSerializer()

        expected_date_time = dfdatetime_posix_time.PosixTime(timestamp=1621839644)

        serialized_value = attribute_serializer.SerializeValue(expected_date_time)
        self.assertIsInstance(serialized_value, dict)
        self.assertEqual(serialized_value.get("__type__"), "DateTimeValues")
        self.assertEqual(serialized_value.get("__class_name__"), "PosixTime")

        date_time = attribute_serializer.DeserializeValue(serialized_value)
        self.assertIsInstance(date_time, dfdatetime_posix_time.PosixTime)
        self.assertEqual(
            date_time.CopyToDateTimeStringISO8601(),
            expected_date_time.CopyToDateTimeStringISO8601(),
        )


if __name__ == "__main__":
    unittest.main()
