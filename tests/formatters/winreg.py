#!/usr/bin/env python3
"""Tests for the Windows Registry custom event formatter helpers."""

import unittest

from plaso.formatters import winreg

from tests.formatters import test_lib


class WindowsRegistryValuesFormatterHelperTest(test_lib.EventFormatterTestCase):
    """Tests for the Windows Registry values formatter helper."""

    def testFormatEventValues(self):
        """Tests the FormatEventValues function."""
        formatter_helper = winreg.WindowsRegistryValuesFormatterHelper()

        output_mediator = self._CreateOutputMediator()

        event_values = {"values": [("value1", "REG_SZ", "string1")]}
        formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["values"], "value1: [REG_SZ] string1")

        event_values = {
            "values": [("value1", "REG_SZ", "string1"), ("value2", "REG_DWORD", 2)]
        }
        formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(
            event_values["values"], "value1: [REG_SZ] string1, value2: [REG_DWORD] 2"
        )

        event_values = {"values": [("", "REG_SZ", "string1")]}
        formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["values"], "(default): [REG_SZ] string1")

        event_values = {"values": [("value1", "REG_SZ", None)]}
        formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["values"], "value1: [REG_SZ] (empty)")

        event_values = {"values": [("value1", "REG_BINARY", b"\x01\x02")]}
        formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["values"], "value1: [REG_BINARY] (2 bytes)")

        event_values = {"values": [("value1", "REG_BINARY", b"")]}
        formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["values"], "value1: [REG_BINARY] (empty)")

        event_values = {"values": "value1, value2"}
        formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["values"], "value1, value2")

        event_values = {"values": None}
        formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(event_values["values"], "(empty)")

        # Duplicate value names with mixed None and bytes data must not crash.
        event_values = {
            "values": [
                ("dup", "REG_BINARY", None),
                ("dup", "REG_BINARY", b"\x01"),
            ]
        }
        formatter_helper.FormatEventValues(output_mediator, event_values)
        self.assertEqual(
            event_values["values"],
            "dup: [REG_BINARY] (empty), dup: [REG_BINARY] (1 bytes)",
        )


if __name__ == "__main__":
    unittest.main()
