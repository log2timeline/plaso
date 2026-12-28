#!/usr/bin/env python3
"""Tests for the event attribute containers."""

import unittest

from dfdatetime import posix_time as dfdatetime_posix_time

from plaso.containers import events

from tests import test_lib as shared_test_lib


class DateLessLogHelperTest(shared_test_lib.BaseTestCase):
    """Tests for the date-less log helper attribute container."""

    def testGetAttributeNames(self):
        """Tests the GetAttributeNames function."""
        attribute_container = events.DateLessLogHelper()

        expected_attribute_names = [
            "_event_data_stream_identifier",
            "earliest_date",
            "granularity",
            "last_relative_date",
            "latest_date",
        ]

        attribute_names = sorted(attribute_container.GetAttributeNames())

        self.assertEqual(attribute_names, expected_attribute_names)

    def testGetEventDataStreamIdentifier(self):
        """Tests the GetEventDataStreamIdentifier function."""
        attribute_container = events.DateLessLogHelper()

        identifier = attribute_container.GetEventDataStreamIdentifier()
        self.assertIsNone(identifier)

    def testSetEventDataStreamIdentifier(self):
        """Tests the SetEventDataStreamIdentifier function."""
        attribute_container = events.DateLessLogHelper()

        attribute_container.SetEventDataStreamIdentifier(None)

    def testGetDatesReturnTuples(self):
        """Tests GetEarliestDate, GetLastRelativeDate, and GetLatestDate."""
        helper = events.DateLessLogHelper()
        helper.granularity = events.DateLessLogHelper.GRANULARITY_NO_DATE
        helper.earliest_date = [2024, 5, 1]
        helper.last_relative_date = [2024, 5, 2]
        helper.latest_date = [2024, 5, 3]

        self.assertEqual(helper.GetEarliestDate(), (2024, 5, 1))
        self.assertEqual(helper.GetLastRelativeDate(), (2024, 5, 2))
        self.assertEqual(helper.GetLatestDate(), (2024, 5, 3))
        self.assertIsInstance(helper.GetLatestDate(), tuple)


class EventValuesHelperTest(shared_test_lib.BaseTestCase):
    """Tests for the event values helper functions."""

    # pylint: disable=protected-access

    def testCalculateEventValuesHash(self):
        """Tests the CalculateEventValuesHash function."""
        event_data = events.EventData()
        event_data.data_type = "test"
        event_data.attribute1 = "attribute1"
        event_data.attribute2 = 10
        event_data.attribute3 = ["attribute1"]

        event_data_stream = events.EventDataStream()
        event_data_stream.attribute1 = "ATTR1"
        event_data_stream.attribute2 = 99

        content_identifier = events.CalculateEventValuesHash(
            event_data, event_data_stream
        )

        self.assertEqual(content_identifier, "31aac7b1f8c1446f4b638c0dc5f92981")

    def testCalculateEventValuesHashAttributeTypes(self):
        """Tests the CalculateEventValuesHash function with attribute types."""
        event_data = events.EventData()
        event_data.data_type = "test"
        event_data.attribute_bool = True
        event_data.attribute_float = 1.5
        event_data.attribute_integer = 10
        event_data.attribute_list = ["value1", 2]
        event_data.attribute_string = "string"
        event_data.date_time = dfdatetime_posix_time.PosixTime(timestamp=1281643591)
        event_data.date_time_list = [
            dfdatetime_posix_time.PosixTime(timestamp=1281643591)
        ]

        # Protected attributes are not part of the event values hash.
        event_data._corrupted = True
        event_data._parser_chain = "test_parser"

        content_identifier = events.CalculateEventValuesHash(event_data, None)

        self.assertEqual(content_identifier, "34be9d3899f20ab52814b386173f6b1f")

        event_data.attribute_dict = {"key": "value"}

        with self.assertRaises(RuntimeError):
            events.CalculateEventValuesHash(event_data, None)


class EventDataTest(shared_test_lib.BaseTestCase):
    """Tests for the event data attribute container."""

    def testGetAttributeNames(self):
        """Tests the GetAttributeNames function."""
        attribute_container = events.EventData()

        expected_attribute_names = [
            "_corrupted",
            "_event_data_stream_identifier",
            "_event_values_hash",
            "_parser_chain",
            "_recovered",
            "data_type",
        ]

        attribute_names = sorted(attribute_container.GetAttributeNames())

        self.assertEqual(attribute_names, expected_attribute_names)

    def testGetAttributes(self):
        """Tests the GetAttributes function."""
        attribute_container = events.EventData()

        with self.assertRaises(TypeError):
            attribute_container.error = b"bytes"
            attribute_container.GetAttributeValuesHash()

        with self.assertRaises(TypeError):
            attribute_container.error = {"key": "value"}
            attribute_container.GetAttributeValuesHash()

    def testGetEventDataStreamIdentifier(self):
        """Tests the GetEventDataStreamIdentifier function."""
        attribute_container = events.EventData()

        identifier = attribute_container.GetEventDataStreamIdentifier()
        self.assertIsNone(identifier)

    def testSetEventDataStreamIdentifier(self):
        """Tests the SetEventDataStreamIdentifier function."""
        attribute_container = events.EventData()

        attribute_container.SetEventDataStreamIdentifier(None)


class EventDataStreamTest(shared_test_lib.BaseTestCase):
    """Tests for the event data stream attribute container."""

    def testGetAttributeNames(self):
        """Tests the GetAttributeNames function."""
        attribute_container = events.EventDataStream()

        expected_attribute_names = [
            "file_entropy",
            "md5_hash",
            "path_spec",
            "sha1_hash",
            "sha256_hash",
            "yara_match",
        ]

        attribute_names = sorted(attribute_container.GetAttributeNames())

        self.assertEqual(attribute_names, expected_attribute_names)


class EventObjectTest(shared_test_lib.BaseTestCase):
    """Tests for the event attribute container."""

    def testGetAttributeNames(self):
        """Tests the GetAttributeNames function."""
        attribute_container = events.EventObject()

        expected_attribute_names = [
            "_event_data_identifier",
            "date_time",
            "timestamp",
            "timestamp_desc",
        ]

        attribute_names = sorted(attribute_container.GetAttributeNames())

        self.assertEqual(attribute_names, expected_attribute_names)

    def testGetEventDataIdentifier(self):
        """Tests the GetEventDataIdentifier function."""
        attribute_container = events.EventObject()

        identifier = attribute_container.GetEventDataIdentifier()
        self.assertIsNone(identifier)

    def testSetEventDataIdentifier(self):
        """Tests the SetEventDataIdentifier function."""
        attribute_container = events.EventObject()

        attribute_container.SetEventDataIdentifier(None)

    def testLessThan(self):
        """Tests the __lt__ strict weak ordering and None timestamp_desc."""
        event1 = events.EventObject()
        event1.timestamp = 200
        event1.timestamp_desc = "a"

        event2 = events.EventObject()
        event2.timestamp = 100
        event2.timestamp_desc = "z"

        self.assertTrue(event2 < event1)
        self.assertFalse(event1 < event2)

        event3 = events.EventObject()
        event3.timestamp = 100
        event3.timestamp_desc = None
        event4 = events.EventObject()
        event4.timestamp = 100
        event4.timestamp_desc = None
        self.assertFalse(event3 < event4)


class EventTagTest(shared_test_lib.BaseTestCase):
    """Tests for the event tag attribute container."""

    def testGetAttributeNames(self):
        """Tests the GetAttributeNames function."""
        attribute_container = events.EventTag()

        expected_attribute_names = ["_event_identifier", "labels"]

        attribute_names = sorted(attribute_container.GetAttributeNames())

        self.assertEqual(attribute_names, expected_attribute_names)

    def testGetEventIdentifier(self):
        """Tests the GetEventIdentifier function."""
        attribute_container = events.EventTag()

        identifier = attribute_container.GetEventIdentifier()
        self.assertIsNone(identifier)

    def testSetEventIdentifier(self):
        """Tests the SetEventIdentifier function."""
        attribute_container = events.EventTag()

        attribute_container.SetEventIdentifier(None)

    def testAddLabelAndAddLabelsValidation(self):
        """Tests AddLabel and AddLabels reject trailing newlines and non-strings."""
        event_tag = events.EventTag()
        event_tag.AddLabel("valid_label")
        self.assertEqual(event_tag.labels, ["valid_label"])

        with self.assertRaises(ValueError):
            event_tag.AddLabel("malware\n")

        with self.assertRaises(TypeError):
            event_tag.AddLabel(123)

        with self.assertRaises(ValueError):
            event_tag.AddLabels(["ok", "bad\n"])

        with self.assertRaises(TypeError):
            event_tag.AddLabels([None])


if __name__ == "__main__":
    unittest.main()
