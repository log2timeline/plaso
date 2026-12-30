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
        self.assertEqual(
            event_formatter._format_string_pieces_map,
            [["description"], [], ["numeric"], ["optional"], ["text"]],
        )

        format_string_pieces = [
            "Device: {device_name} ({hardware})",
            "Repeated: {value} (0x{value:02x})",
            "Static text",
        ]
        event_formatter = interface.ConditionalEventFormatter(
            data_type="test", format_string_pieces=format_string_pieces
        )
        event_formatter._CreateFormatStringMaps()
        self.assertEqual(
            event_formatter._format_string_pieces_map,
            [["device_name", "hardware"], ["value"], []],
        )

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

        multi_attr_formatter = interface.ConditionalEventFormatter(
            data_type="test",
            format_string_pieces=[
                "Device: {device_name} ({hardware})",
                "Repeated: {value} (0x{value:02x})",
            ],
        )
        attribute_names = multi_attr_formatter.GetFormatStringAttributeNames()
        self.assertEqual(sorted(attribute_names), ["device_name", "hardware", "value"])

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

        # Piece with multiple attribute names is included only when all
        # referenced attributes are present and not None.
        multi_attr_formatter = interface.ConditionalEventFormatter(
            data_type="test",
            format_string_pieces=[
                "Device: {device_name} ({hardware})",
                "Source: {source_name} (v{software_version})",
                "Fallback",
            ],
        )
        message = multi_attr_formatter.GetMessage(
            {
                "device_name": "iPhone",
                "hardware": "iPhone14,2",
                "source_name": "Health",
                "software_version": "17.0",
            }
        )
        self.assertEqual(
            message,
            "Device: iPhone (iPhone14,2) Source: Health (v17.0) Fallback",
        )

        # Omit pieces where any referenced attribute is missing or None.
        message = multi_attr_formatter.GetMessage(
            {
                "device_name": "iPhone",
                "source_name": "Health",
                "software_version": None,
            }
        )
        self.assertEqual(message, "Fallback")

        # Falsy non-None values (such as 0 and empty string) and repeated
        # attribute placeholders are still formatted and included.
        edge_formatter = interface.ConditionalEventFormatter(
            data_type="test",
            format_string_pieces=[
                "Pair: {label}={count}",
                "Repeated: {count} (0x{count:02x})",
            ],
        )
        self.assertEqual(
            edge_formatter.GetMessage({"label": "", "count": 0}),
                "Pair: =0 Repeated: 0 (0x00)",
        )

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

        # Short pieces also support multiple attribute names per piece.
        multi_attr_formatter = interface.ConditionalEventFormatter(
            data_type="test",
            format_string_pieces=["Device: {device_name} ({hardware})"],
            format_string_short_pieces=[
                "{device_name} ({hardware})",
                "Fallback",
            ],
        )
        self.assertEqual(
            multi_attr_formatter.GetMessageShort(
                {"device_name": "iPhone", "hardware": "iPhone14,2"}
            ),
                "iPhone (iPhone14,2) Fallback",
        )
        self.assertEqual(
            multi_attr_formatter.GetMessageShort({"device_name": "iPhone"}),
                "Fallback",
        )
        self.assertEqual(
            multi_attr_formatter.GetMessageShort(
                {"device_name": "iPhone", "hardware": None}
            ),
                "Fallback",
        )


if __name__ == "__main__":
    unittest.main()
