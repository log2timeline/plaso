#!/usr/bin/env python3
"""Tests for the attribute container store serializers."""

import unittest

from dfdatetime import posix_time as dfdatetime_posix_time
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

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


class JSONPathSpecAttributeSerializerTest(shared_test_lib.BaseTestCase):
    """Tests for the JSON path specification attribute serializers."""

    def testSerializeAndDeserializeWithoutMutation(self):
        """Tests PathSpec serialization and non-mutating deserialization."""
        parent_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/cases/image.dd"
        )
        child_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            inode=15,
            location="/var/log/syslog",
            parent=parent_path_spec,
        )

        attribute_serializer = serializers.JSONPathSpecAttributeSerializer()
        serialized = attribute_serializer.SerializeValue(child_path_spec)
        serialized_snapshot = dict(serialized)
        parent_snapshot = dict(serialized["parent"])

        # Deserializing twice must work without mutating the caller's dict.
        first = attribute_serializer.DeserializeValue(serialized)
        second = attribute_serializer.DeserializeValue(serialized)
        self.assertEqual(first.comparable, child_path_spec.comparable)
        self.assertEqual(second.comparable, child_path_spec.comparable)
        self.assertEqual(serialized, serialized_snapshot)
        self.assertEqual(serialized["parent"], parent_snapshot)

        # Test list serializer and value list serializer.
        list_serializer = serializers.JSONPathSpecListAttributeSerializer()
        serialized_list = list_serializer.SerializeValue([child_path_spec])
        deserialized_list = list_serializer.DeserializeValue(serialized_list)
        self.assertEqual(len(deserialized_list), 1)
        self.assertEqual(deserialized_list[0].comparable, child_path_spec.comparable)

        value_list_serializer = serializers.JSONValueListAttributeSerializer()
        self.assertEqual(value_list_serializer.SerializeValue([1, "a"]), [1, "a"])
        self.assertEqual(value_list_serializer.DeserializeValue([1, "a"]), [1, "a"])


if __name__ == "__main__":
    unittest.main()
