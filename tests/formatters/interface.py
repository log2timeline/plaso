#!/usr/bin/env python3
"""Tests for the event formatters interface classes."""

import unittest

from acstore.containers import interface as containers_interface

from dfdatetime import filetime as dfdatetime_filetime

from plaso.formatters import interface
from plaso.lib import definitions

from tests.containers import test_lib as containers_test_lib
from tests.formatters import test_lib


class BooleanEventFormatterHelperTest(test_lib.EventFormatterTestCase):
    """Tests for the boolean event formatter helper."""

    def testInitialization(self):
        """Tests the initialization."""
        event_formatter_helper = interface.BooleanEventFormatterHelper()
        self.assertIsNotNone(event_formatter_helper)

    def testFormatEventValues(self):
        """Tests the FormatEventValues function."""
        event_formatter_helper = interface.BooleanEventFormatterHelper(
            input_attribute="flag",
            output_attribute="result",
            value_if_false="no",
            value_if_true="yes",
        )

        output_mediator = self._CreateOutputMediator()

        event_values = {"flag": True}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["result"], "yes")

        event_values = {"flag": False}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["result"], "no")


class EnumerationEventFormatterHelperTest(test_lib.EventFormatterTestCase):
    """Tests for the enumeration event formatter helper."""

    def testInitialization(self):
        """Tests the initialization."""
        event_formatter_helper = interface.EnumerationEventFormatterHelper()
        self.assertIsNotNone(event_formatter_helper)

    def testFormatEventValues(self):
        """Tests the FormatEventValues function."""
        output_mediator = self._CreateOutputMediator()

        event_formatter_helper = interface.EnumerationEventFormatterHelper(
            input_attribute="code",
            output_attribute="label",
            values={1: "one", 2: "two"},
        )

        event_values = {}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertNotIn("label", event_values)

        event_values = {"code": 1}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["label"], "one")

        # When default is None, an unmapped input value is kept as-is.
        event_values = {"code": 99}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["label"], 99)

        # When default is set, an unmapped input value falls back to default.
        event_formatter_helper = interface.EnumerationEventFormatterHelper(
            default="unknown",
            input_attribute="code",
            output_attribute="label",
            values={1: "one"},
        )
        event_values = {"code": 99}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["label"], "unknown")


class FlagsEventFormatterHelperTest(test_lib.EventFormatterTestCase):
    """Tests for the flags event formatter helper."""

    def testInitialization(self):
        """Tests the initialization."""
        event_formatter_helper = interface.FlagsEventFormatterHelper(
            input_attribute="flags",
            output_attribute="test",
            values={1: "flag1", 2: "flag2"},
        )
        self.assertIsNotNone(event_formatter_helper)

    def testFormatEventValues(self):
        """Tests the FormatEventValues function."""
        event_formatter_helper = interface.FlagsEventFormatterHelper(
            input_attribute="flags",
            output_attribute="test",
            values={1: "flag1", 2: "flag2"},
        )
        output_mediator = self._CreateOutputMediator()

        event_values = {"flags": 3}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["test"], "flag1, flag2")

        event_values = {}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertNotIn("test", event_values)


class RangeEventFormatterHelperTest(test_lib.EventFormatterTestCase):
    """Tests for the range event formatter helper."""

    def testFormatEventValues(self):
        """Tests the FormatEventValues function."""
        output_mediator = self._CreateOutputMediator()
        event_formatter_helper = interface.RangeEventFormatterHelper(
            input_attribute="rssi",
            output_attribute="rssi_label",
            ranges=[(None, -100, "low"), (-99, -80, "medium"), (-79, None, "high")],
        )

        for value, expected in (
            (-101, "low"),
            (-100, "low"),
            (-99, "medium"),
            (-97, "medium"),
            (-80, "medium"),
            (-79, "high"),
            (0, "high"),
        ):
            with self.subTest(value=value):
                event_values = {"rssi": value}
                event_formatter_helper.FormatEventValues(output_mediator, event_values)
                self.assertEqual(event_values["rssi_label"], expected)
                self.assertEqual(event_values["rssi"], value)

        for event_values in ({}, {"rssi": None}):
            event_formatter_helper.FormatEventValues(output_mediator, event_values)
            self.assertNotIn("rssi_label", event_values)

    def testFormatUnmatchedEventValues(self):
        """Tests formatting of values outside the configured ranges."""
        output_mediator = self._CreateOutputMediator()
        event_formatter_helper = interface.RangeEventFormatterHelper(
            input_attribute="number",
            output_attribute="label",
            ranges=[(1, 3, "one to three"), (5, 5, "five")],
        )
        for value in (0, 4, 6, "2", True):
            with self.subTest(value=value):
                event_values = {"number": value}
                event_formatter_helper.FormatEventValues(output_mediator, event_values)
                self.assertEqual(event_values["label"], value)

        event_formatter_helper.default = "UNKNOWN"
        event_values = {"number": 4}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["label"], "UNKNOWN")

        event_values = {"number": 5}
        event_formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["label"], "five")


class EventFormatterTest(test_lib.EventFormatterTestCase):
    """Tests for the event formatter."""

    # pylint: disable=protected-access

    _TEST_EVENTS = [
        {
            "data_type": "test:event",
            "description": "this is beyond words",
            "numeric": 12,
            "text": "but we're still trying to say something about the event",
            "timestamp": 1335791207939596,
            "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
        }
    ]

    def testInitialization(self):
        """Tests the initialization."""
        event_formatter = interface.BasicEventFormatter(
            data_type="test", format_string="{text}"
        )
        self.assertIsNotNone(event_formatter)

    def testFormatMessage(self):
        """Tests the message formatting with GetMessage."""
        event_formatter = interface.BasicEventFormatter(
            data_type="test", format_string="{text}"
        )

        message = event_formatter.GetMessage({"text": "line1\r\nline2\n"})
        self.assertEqual(message, "line1line2")

        event_values = {"data_type": "test:event", "numeric": 12}
        with self.assertLogs("formatters", level="ERROR") as context_manager:
            message = event_formatter.GetMessage(event_values)

        self.assertEqual(message, "data_type: test:event numeric: 12")
        self.assertEqual(len(context_manager.records), 1)
        self.assertIn(
            'unable to format string: "{text}" with error: ',
            context_manager.records[0].getMessage(),
        )

        # Test the _FormatMessage function.
        event_values = {
            "_event_data_stream_identifier": (
                containers_interface.AttributeContainerIdentifier(
                    name="event_data_stream", sequence_number=1
                )
            ),
            "data_type": "test",
            "date_time": dfdatetime_filetime.Filetime(timestamp=0x01CB3A623D0A17CE),
            "date_times": [dfdatetime_filetime.Filetime(timestamp=0x01CB3A623D0A17CE)],
            "text": "text",
        }

        message = event_formatter._FormatMessage("{text}", event_values)
        self.assertEqual(message, "text")

        # A format string with a missing attribute falls back to the attribute
        # values, without values that have a non-reproducible representation.
        message = event_formatter._FormatMessage("{text} {missing}", event_values)
        self.assertEqual(message, "data_type: test text: text")

        # A UnicodeDecodeError during formatting logs an error and returns empty.
        class _BadUnicodeValue:
            """Value whose formatting raises UnicodeDecodeError."""

            def __format__(self, format_spec):
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

        bad_event_values = {
            "data_type": "test:event",
            "text": _BadUnicodeValue(),
        }
        with self.assertLogs("formatters", level="ERROR") as context_manager:
            message = event_formatter._FormatMessage("{text}", bad_event_values)

        self.assertEqual(message, "")
        self.assertEqual(len(context_manager.records), 1)
        self.assertIn("Unicode decode error:", context_manager.records[0].getMessage())

    def testHelpers(self):
        """Tests AddHelper, AddCustomHelper, and FormatEventValues."""
        event_formatter = interface.BasicEventFormatter(
            data_type="test", format_string="{result}"
        )
        helper = interface.BooleanEventFormatterHelper(
            input_attribute="flag",
            output_attribute="result",
            value_if_false="false",
            value_if_true="true",
        )
        event_formatter.AddHelper(helper)
        event_formatter.AddCustomHelper(
            "custom_id", input_attribute="in", output_attribute="out"
        )
        self.assertEqual(event_formatter.custom_helpers, ["custom_id"])

        output_mediator = self._CreateOutputMediator()
        event_values = {"flag": True}
        event_formatter.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["result"], "true")

    def testGetFormatStringAttributeNames(self):
        """Tests the GetFormatStringAttributeNames function."""
        event_formatter = interface.BasicEventFormatter(
            data_type="test", format_string="{text}"
        )
        expected_attribute_names = ["text"]

        attribute_names = event_formatter.GetFormatStringAttributeNames()
        self.assertEqual(sorted(attribute_names), expected_attribute_names)

    def testGetMessage(self):
        """Tests the GetMessage function."""
        event_formatter = interface.BasicEventFormatter(
            data_type="test", format_string="{text}"
        )
        _, event_data, _ = containers_test_lib.CreateEventFromValues(
            self._TEST_EVENTS[0]
        )
        event_values = event_data.CopyToDict()

        message = event_formatter.GetMessage(event_values)

        self.assertEqual(
            message, "but we're still trying to say something about the event"
        )

    def testGetMessageShort(self):
        """Tests the GetMessageShort function."""
        event_formatter = interface.BasicEventFormatter(
            data_type="test", format_string="{text}"
        )
        _, event_data, _ = containers_test_lib.CreateEventFromValues(
            self._TEST_EVENTS[0]
        )
        event_values = event_data.CopyToDict()

        message_short = event_formatter.GetMessageShort(event_values)

        self.assertEqual(
            message_short, "but we're still trying to say something about the event"
        )

        # Test explicit format_string_short and truncation over 80 characters.
        event_formatter = interface.BasicEventFormatter(
            data_type="test",
            format_string="{text}",
            format_string_short="Short: {text}",
        )
        message_short = event_formatter.GetMessageShort({"text": "x" * 100})
        self.assertEqual(len(message_short), 80)
        self.assertTrue(message_short.endswith("..."))


class ConditionalEventFormatterTest(test_lib.EventFormatterTestCase):
    """Tests for the conditional event formatter."""

    # pylint: disable=protected-access

    _TEST_EVENTS = [
        {
            "data_type": "test:event:conditional",
            "description": "this is beyond words",
            "numeric": 12,
            "text": "but we're still trying to say something about the event",
            "timestamp": 1335791207939596,
            "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
        }
    ]

    _TEST_FORMAT_STRING_PIECES = [
        "Description: {description}",
        "Comment",
        "Value: 0x{numeric:02x}",
        "Optional: {optional}",
        "Text: {text}",
    ]

    def testCreateFormatStringMaps(self):
        """Tests the _CreateFormatStringMaps function."""
        event_formatter = interface.ConditionalEventFormatter(
            data_type="test", format_string_pieces=self._TEST_FORMAT_STRING_PIECES
        )
        event_formatter._CreateFormatStringMaps()

        with self.assertRaises(RuntimeError):
            format_string_pieces = ["{too} {many} formatting placeholders"]
            event_formatter = interface.ConditionalEventFormatter(
                data_type="test", format_string_pieces=format_string_pieces
            )
            event_formatter._CreateFormatStringMaps()

    def testGetFormatStringAttributeNames(self):
        """Tests the GetFormatStringAttributeNames function."""
        event_formatter = interface.ConditionalEventFormatter(
            data_type="test", format_string_pieces=self._TEST_FORMAT_STRING_PIECES
        )
        expected_attribute_names = sorted(
            ["description", "numeric", "optional", "text"]
        )
        attribute_names = event_formatter.GetFormatStringAttributeNames()
        self.assertEqual(sorted(attribute_names), expected_attribute_names)

    def testGetMessage(self):
        """Tests the GetMessage function."""
        event_formatter = interface.ConditionalEventFormatter(
            data_type="test", format_string_pieces=self._TEST_FORMAT_STRING_PIECES
        )
        _, event_data, _ = containers_test_lib.CreateEventFromValues(
            self._TEST_EVENTS[0]
        )
        event_values = event_data.CopyToDict()

        message = event_formatter.GetMessage(event_values)

        expected_message = (
            "Description: this is beyond words Comment Value: 0x0c "
            "Text: but we're still trying to say something about the event"
        )
        self.assertEqual(message, expected_message)

    def testGetMessageShort(self):
        """Tests the GetMessageShort function."""
        event_formatter = interface.ConditionalEventFormatter(
            data_type="test", format_string_pieces=self._TEST_FORMAT_STRING_PIECES
        )
        _, event_data, _ = containers_test_lib.CreateEventFromValues(
            self._TEST_EVENTS[0]
        )
        event_values = event_data.CopyToDict()

        # Without format_string_short_pieces, falls back to long pieces and
        # truncates to 80 characters.
        message_short = event_formatter.GetMessageShort(event_values)
        expected_message_short = (
            "Description: this is beyond words Comment Value: 0x0c "
            "Text: but we're still t..."
        )
        self.assertEqual(len(message_short), 80)
        self.assertEqual(message_short, expected_message_short)

        # With format_string_short_pieces, uses the short pieces directly.
        event_formatter = interface.ConditionalEventFormatter(
            data_type="test",
            format_string_pieces=self._TEST_FORMAT_STRING_PIECES,
            format_string_short_pieces=["Desc: {description}"],
        )
        message_short = event_formatter.GetMessageShort(event_values)
        self.assertEqual(message_short, "Desc: this is beyond words")


if __name__ == "__main__":
    unittest.main()
