#!/usr/bin/env python3
"""Tests for the shared functionality for JSON output modules."""

import os
import sys
import unittest

from acstore.containers import interface as containers_interface

from dfdatetime import posix_time as dfdatetime_posix_time

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

from plaso.containers import artifacts
from plaso.containers import events
from plaso.lib import definitions
from plaso.output import mediator
from plaso.output import shared_json
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib
from tests.containers import test_lib as containers_test_lib
from tests.output import test_lib


class TestJSONFieldFormattingHelper(shared_json.JSONFieldFormattingHelper):
    """JSON field formatting helper subclass with tag callback for testing."""

    _FIELD_FORMAT_CALLBACKS = {
        "display_name": "_FormatDisplayName",
        "filename": "_FormatFilename",
        "inode": "_FormatInode",
        "message": "_FormatMessage",
        "tag": "_FormatTag",
        "values": "_FormatValues",
    }


class JSONFieldFormattingHelperTest(test_lib.OutputModuleTestCase):
    """Tests for the JSON output module field formatting helper."""

    # pylint: disable=protected-access

    def testFormatValues(self):
        """Tests the _FormatValues function."""
        output_mediator = self._CreateOutputMediator()
        formatting_helper = shared_json.JSONFieldFormattingHelper()

        event = events.EventObject()
        event_data = events.EventData(data_type="windows:registry:key_value")
        event_data.values = [
            ("binary_val", "REG_BINARY", b"\x01\x02"),
            ("string_val", "REG_SZ", "hello"),
        ]
        event_data_stream = events.EventDataStream()

        formatted = formatting_helper._FormatValues(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(
            formatted,
            [
                {
                    "data": {
                        "__encoding__": "base64url",
                        "__type__": "bytes",
                        "stream": "AQI=",
                    },
                    "data_type": "REG_BINARY",
                    "name": "binary_val",
                },
                {"data": "hello", "data_type": "REG_SZ", "name": "string_val"},
            ],
        )

        other_event_data = events.EventData(data_type="test:event")
        other_event_data.values = "plain"
        formatted = formatting_helper._FormatValues(
            output_mediator, event, other_event_data, event_data_stream
        )
        self.assertEqual(formatted, "plain")

    def testGetFormattedField(self):
        """Tests the GetFormattedField function."""
        output_mediator = self._CreateOutputMediator()
        formatting_helper = TestJSONFieldFormattingHelper()

        event = events.EventObject()
        event_data = events.EventData(data_type="test:event")
        event_data.custom_attr = "val"
        event_data_stream = events.EventDataStream()
        event_data_stream.md5_hash = "d41d8cd98f00b204e9800998ecf8427e"
        event_tag = events.EventTag()
        event_tag.AddLabel("important")

        self.assertEqual(
            formatting_helper.GetFormattedField(
                output_mediator, "tag", event, event_data, event_data_stream, event_tag
            ),
            "important",
        )
        self.assertEqual(
            formatting_helper.GetFormattedField(
                output_mediator,
                "md5_hash",
                event,
                event_data,
                event_data_stream,
                event_tag,
            ),
            "d41d8cd98f00b204e9800998ecf8427e",
        )
        self.assertEqual(
            formatting_helper.GetFormattedField(
                output_mediator,
                "custom_attr",
                event,
                event_data,
                event_data_stream,
                event_tag,
            ),
            "val",
        )


class SharedJSONOutputModuleTest(test_lib.OutputModuleTestCase):
    """Tests the shared functionality for JSON based output modules."""

    # pylint: disable=protected-access

    _OS_LOCATION = os.path.join(os.path.sep, "cases", "image.dd")

    _OS_PATH_SPEC = path_spec_factory.Factory.NewPathSpec(
        dfvfs_definitions.TYPE_INDICATOR_OS, location=_OS_LOCATION
    )

    _TEST_EVENTS = [
        {
            "_parser_chain": "test",
            "data_type": "test:event",
            "hostname": "ubuntu",
            "path_spec": path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_TSK,
                inode=15,
                location="/var/log/syslog.1",
                parent=_OS_PATH_SPEC,
            ),
            "text": (
                "Reporter <CRON> PID: |8442| (pam_unix(cron:session): session\n "
                "closed for user root)"
            ),
            "timestamp": "2012-06-27 18:17:01",
            "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            "username": "root",
        }
    ]

    def testGetFieldValues(self):
        """Tests the GetFieldValues function."""
        output_mediator = self._CreateOutputMediator()

        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = shared_json.SharedJSONOutputModule()

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        expected_timestamp = shared_test_lib.CopyTimestampFromString(
            "2012-06-27 18:17:01"
        )
        expected_os_location = os.path.join(os.path.sep, "cases", "image.dd")
        if sys.platform.startswith("win"):
            # The dict comparison is very picky on Windows hence we have to make
            # sure the drive letter is in the same case.
            expected_os_location = os.path.abspath(expected_os_location)

        expected_field_values = {
            "__container_type__": "event",
            "__type__": "AttributeContainer",
            "date_time": {
                "__class_name__": "PosixTimeInMicroseconds",
                "__type__": "DateTimeValues",
                "timestamp": 1340821021000000,
            },
            "data_type": "test:event",
            "display_name": "TSK:/var/log/syslog.1",
            "hostname": "ubuntu",
            "message": (
                "Reporter <CRON> PID: |8442| (pam_unix(cron:session): session "
                "closed for user root)"
            ),
            "parser": "test",
            "pathspec": {
                "__type__": "PathSpec",
                "type_indicator": "TSK",
                "location": "/var/log/syslog.1",
                "inode": 15,
                "parent": {
                    "__type__": "PathSpec",
                    "type_indicator": "OS",
                    "location": expected_os_location,
                },
            },
            "text": (
                "Reporter <CRON> PID: |8442| (pam_unix(cron:session): "
                "session\n closed for user root)"
            ),
            "timestamp": expected_timestamp,
            "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            "username": "root",
        }
        field_values = output_module.GetFieldValues(
            output_mediator, event, event_data, event_data_stream, None
        )
        self.assertEqual(field_values, expected_field_values)

    def testGetFieldValuesWithFallbackHostname(self):
        """Tests the GetFieldValues function with a fallback hostname."""
        system_configuration = artifacts.SystemConfigurationArtifact()
        system_configuration.hostname = artifacts.HostnameArtifact(name="myhost")

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            storage_writer.AddAttributeContainer(system_configuration)

            output_mediator = mediator.OutputMediator(
                storage_writer, use_fallback_hostname=True
            )
            formatters_directory_path = self._GetTestFilePath(["formatters"])
            output_mediator.ReadMessageFormattersFromDirectory(
                formatters_directory_path
            )
            output_module = shared_json.SharedJSONOutputModule()

            event, event_data, event_data_stream = (
                containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
            )
            event_data.hostname = None
            event_data.username = None

            field_values = output_module.GetFieldValues(
                output_mediator, event, event_data, event_data_stream, None
            )
            # The preprocessing resolved hostname is used as a fallback, and
            # the username stays unresolved. It is omitted rather substituted
            # with a placeholder.

            self.assertEqual(field_values["hostname"], "myhost")
            self.assertNotIn("username", field_values)

        finally:
            storage_writer.Close()

    def testGetFieldValuesWithFallbackPathSpecAndEventTag(self):
        """Tests GetFieldValues with fallback path spec, date times, and event tag."""
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            output_mediator = mediator.OutputMediator(
                storage_writer, use_fallback_path_spec=True
            )
            formatters_directory_path = self._GetTestFilePath(["formatters"])
            output_mediator.ReadMessageFormattersFromDirectory(
                formatters_directory_path
            )
            output_module = shared_json.SharedJSONOutputModule()

            event, event_data, event_data_stream = (
                containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
            )
            event_data.creation_time = dfdatetime_posix_time.PosixTime(
                timestamp=1340821021
            )
            event_data.time_list = [
                dfdatetime_posix_time.PosixTime(timestamp=1340821021)
            ]
            event.SetEventDataIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="event_data", sequence_number=1
                )
            )
            event_tag = events.EventTag()
            event_tag.SetEventIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="event", sequence_number=1
                )
            )
            event_tag.AddLabel("suspicious")

            field_values = output_module.GetFieldValues(
                output_mediator, event, event_data, event_data_stream, event_tag
            )
            self.assertEqual(field_values["filename"], "/var/log/syslog.1")
            self.assertEqual(field_values["inode"], "15")
            self.assertNotIn("creation_time", field_values)
            self.assertNotIn("time_list", field_values)
            self.assertNotIn("_event_data_identifier", field_values)
            self.assertEqual(
                field_values["tag"],
                {
                    "__container_type__": "event_tag",
                    "__type__": "AttributeContainer",
                    "labels": ["suspicious"],
                },
            )

            # Bytes, non-finite floats, sets, and non-string dict keys are sanitized.
            event_data.raw_payload = b"hello\xff"
            event_data.nested_payload = [b"nested\xfe", bytearray(b"arr")]
            event_data.nan_value = float("nan")
            event_data.inf_value = float("inf")
            event_data.mixed_dict = {b"k": 1, 2: "v"}
            field_values = output_module.GetFieldValues(
                output_mediator, event, event_data, event_data_stream, event_tag
            )
            self.assertEqual(field_values["raw_payload"], "hello\\xff")
            self.assertEqual(field_values["nested_payload"], ["nested\\xfe", "arr"])
            self.assertIsNone(field_values["nan_value"])
            self.assertIsNone(field_values["inf_value"])
            self.assertEqual(field_values["mixed_dict"], {"k": 1, "2": "v"})

        finally:
            storage_writer.Close()


if __name__ == "__main__":
    unittest.main()
