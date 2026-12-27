#!/usr/bin/env python3
"""Tests for the log2timeline (l2t) CSV output module."""

import io
import unittest

from dfvfs.path import fake_path_spec

from plaso.containers import events
from plaso.lib import definitions
from plaso.output import l2t_csv

from tests.containers import test_lib as containers_test_lib
from tests.output import test_lib


class L2TCSVFieldFormattingHelperTest(test_lib.OutputModuleTestCase):
    """L2T CSV field formatting helper."""

    # pylint: disable=protected-access

    _TEST_EVENTS = [
        {
            "_parser_chain": "test_parser",
            "data_type": "test:event",
            "filename": "log/syslog.1",
            "hostname": "ubuntu",
            "my_number": 123,
            "path_spec": fake_path_spec.FakePathSpec(location="log/syslog.1"),
            "some_additional_foo": True,
            "text": (
                "Reporter <CRON> PID: 8442 (pam_unix(cron:session): session\n "
                "closed for user root)"
            ),
            "timestamp": "2012-06-27 18:17:01",
            "timestamp_desc": definitions.TIME_DESCRIPTION_WRITTEN,
        },
        {
            "_parser_chain": "test_parser",
            "data_type": "test:event",
            "filename": "log/syslog.1",
            "hostname": "ubuntu",
            "my_number": 123,
            "path_spec": fake_path_spec.FakePathSpec(location="log/syslog.1"),
            "some_additional_foo": True,
            "text": (
                "Reporter <CRON> PID: 8442 (pam_unix(cron:session): session\n "
                "closed for user root)"
            ),
            "timestamp": "2012-06-28 00:17:01",
            "timestamp_desc": definitions.TIME_DESCRIPTION_WRITTEN,
        },
    ]

    def testFormatDate(self):
        """Tests the _FormatDate function."""
        output_mediator = self._CreateOutputMediator()
        formatting_helper = l2t_csv.L2TCSVFieldFormattingHelper()

        # Test with event.date_time
        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        date_string = formatting_helper._FormatDate(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(date_string, "06/27/2012")

        output_mediator.SetTimeZone("Australia/Sydney")

        date_string = formatting_helper._FormatDate(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(date_string, "06/28/2012")

        output_mediator.SetTimeZone("UTC")

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event.date_time._time_zone_offset = 600

        date_string = formatting_helper._FormatDate(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(date_string, "06/27/2012")

        # Test with event.is_local_time
        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event.timestamp += 600 * 60 * 1000000
        event.date_time.is_local_time = True

        date_string = formatting_helper._FormatDate(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(date_string, "06/28/2012")

        # Test with event.timestamp
        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event.date_time = None

        date_string = formatting_helper._FormatDate(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(date_string, "06/27/2012")

        event.timestamp = -9223372036854775808
        date_string = formatting_helper._FormatDate(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(date_string, "00/00/0000")

    def testFormatExtraAttributes(self):
        """Tests the _FormatExtraAttributes function."""
        output_mediator = self._CreateOutputMediator()

        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        formatting_helper = l2t_csv.L2TCSVFieldFormattingHelper()

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        extra_attributes_string = formatting_helper._FormatExtraAttributes(
            output_mediator, event, event_data, event_data_stream
        )
        expected_extra_attributes_string = "my_number: 123; some_additional_foo: True"
        self.assertEqual(extra_attributes_string, expected_extra_attributes_string)

    def testFormatParser(self):
        """Tests the _FormatParser function."""
        output_mediator = self._CreateOutputMediator()
        formatting_helper = l2t_csv.L2TCSVFieldFormattingHelper()

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        parser_string = formatting_helper._FormatParser(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(parser_string, "test_parser")

    def testFormatType(self):
        """Tests the _FormatType function."""
        output_mediator = self._CreateOutputMediator()
        formatting_helper = l2t_csv.L2TCSVFieldFormattingHelper()

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        type_string = formatting_helper._FormatType(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(type_string, "Content Modification Time")

    def testFormatVersion(self):
        """Tests the _FormatVersion function."""
        output_mediator = self._CreateOutputMediator()
        formatting_helper = l2t_csv.L2TCSVFieldFormattingHelper()

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        version_string = formatting_helper._FormatVersion(
            output_mediator, event, event_data, event_data_stream
        )
        self.assertEqual(version_string, "2")


class L2TCSVTest(test_lib.OutputModuleTestCase):
    """Tests for the L2tCSV output module."""

    # pylint: disable=protected-access

    _TEST_EVENTS = [
        {
            "_parser_chain": "test_parser",
            "data_type": "test:event",
            "filename": "log/syslog.1",
            "hostname": "ubuntu",
            "my_number": 123,
            "path_spec": fake_path_spec.FakePathSpec(location="log/syslog.1"),
            "some_additional_foo": True,
            "text": (
                "Reporter <CRON> PID: 8442 (pam_unix(cron:session): session\n "
                "closed for user root)"
            ),
            "timestamp": "2012-06-27 18:17:01",
            "timestamp_desc": definitions.TIME_DESCRIPTION_WRITTEN,
        }
    ]

    def testGetFieldValues(self):
        """Tests the GetFieldValues function."""
        output_mediator = self._CreateOutputMediator()

        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = l2t_csv.L2TCSVOutputModule()

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event_tag = events.EventTag()
        event_tag.AddLabels(["Malware", "Printed"])

        expected_field_values = {
            "date": "06/27/2012",
            "desc": (
                "Reporter <CRON> PID: 8442 (pam_unix(cron:session): session "
                "closed for user root)"
            ),
            "extra": "my_number: 123; some_additional_foo: True",
            "filename": "FAKE:log/syslog.1",
            "format": "test_parser",
            "host": "ubuntu",
            "inode": "-",
            "MACB": "M...",
            "notes": "Malware Printed",
            "short": (
                "Reporter <CRON> PID: 8442 (pam_unix(cron:session): "
                "session closed for user root)"
            ),
            "source": "FILE",
            "sourcetype": "Test log file",
            "time": "18:17:01",
            "timezone": "UTC",
            "type": "Content Modification Time",
            "user": "-",
            "version": "2",
        }
        field_values = output_module.GetFieldValues(
            output_mediator, event, event_data, event_data_stream, event_tag
        )
        self.assertEqual(field_values, expected_field_values)

    def testWriteFieldValues(self):
        """Tests the WriteFieldValues function."""
        test_file_object = io.StringIO()

        output_mediator = self._CreateOutputMediator()

        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event_tag = events.EventTag()
        event_tag.AddLabels(["Malware", "Printed"])

        field_values = output_module.GetFieldValues(
            output_mediator, event, event_data, event_data_stream, event_tag
        )
        output_module.WriteFieldValues(output_mediator, field_values)

        output_module._FlushSortedStringsHeap()

        expected_event_body = (
            "06/27/2012,18:17:01,UTC,M...,FILE,Test log file,Content Modification "
            "Time,-,ubuntu,Reporter <CRON> PID: 8442 (pam_unix(cron:session): "
            "session closed for user root),Reporter <CRON> PID: 8442 "
            "(pam_unix(cron:session): session closed for user root),"
            "2,FAKE:log/syslog.1,-,Malware Printed,test_parser,my_number: 123; "
            "some_additional_foo: True\n"
        )
        event_body = test_file_object.getvalue()
        self.assertEqual(event_body, expected_event_body)

        # Ensure that the only commas returned are the 16 delimiters.
        self.assertEqual(event_body.count(","), 16)

    def testWriteFieldValuesOfMACBGroup(self):
        """Tests the WriteFieldValuesOfMACBGroup function."""
        test_file_object = io.StringIO()

        output_mediator = self._CreateOutputMediator()

        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        event_tag = events.EventTag()
        event_tag.AddLabels(["Malware", "Printed"])

        macb_group = []
        for timestamp_description in (
            definitions.TIME_DESCRIPTION_WRITTEN,
            definitions.TIME_DESCRIPTION_CREATION,
        ):
            event_values = dict(self._TEST_EVENTS[0])
            event_values["timestamp_desc"] = timestamp_description

            event, event_data, event_data_stream = (
                containers_test_lib.CreateEventFromValues(event_values)
            )
            macb_group.append((event, event_data, event_data_stream, event_tag))

        output_module.WriteFieldValuesOfMACBGroup(output_mediator, macb_group)

        output_module._FlushSortedStringsHeap()

        expected_event_body = (
            "06/27/2012,18:17:01,UTC,M..B,FILE,Test log file,Content Modification "
            "Time; Creation Time,-,ubuntu,Reporter <CRON> PID: 8442 "
            "(pam_unix(cron:session): session closed for user root),Reporter "
            "<CRON> PID: 8442 (pam_unix(cron:session): session closed for user "
            "root),2,FAKE:log/syslog.1,-,Malware Printed,test_parser,my_number: "
            "123; some_additional_foo: True\n"
        )
        event_body = test_file_object.getvalue()
        self.assertEqual(event_body, expected_event_body)

    def testWriteHeader(self):
        """Tests the WriteHeader function."""
        test_file_object = io.StringIO()

        output_mediator = self._CreateOutputMediator()

        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        output_module.WriteHeader(output_mediator)

        expected_header = (
            "date,time,timezone,MACB,source,sourcetype,type,user,host,short,desc,"
            "version,filename,inode,notes,format,extra\n"
        )
        header = test_file_object.getvalue()
        self.assertEqual(header, expected_header)

    def testWriteFieldValuesPreservesDateOrder(self):
        """Tests that events on different dates sharing HH:MM:SS stay ordered."""
        test_file_object = io.StringIO()
        output_mediator = self._CreateOutputMediator()
        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        day1 = {
            "date": "01/01/2020",
            "time": "12:00:00",
            "filename": "z.txt",
            "inode": "-",
        }
        day2 = {
            "date": "01/02/2020",
            "time": "12:00:00",
            "filename": "a.txt",
            "inode": "-",
        }
        output_module.WriteFieldValues(output_mediator, day1)
        output_module.WriteFieldValues(output_mediator, day2)
        output_module.WriteFooter()

        lines = test_file_object.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("01/01/2020,"))
        self.assertTrue(lines[1].startswith("01/02/2020,"))

    def testGetFormattedMACBGroupMergesEventTags(self):
        """Tests GetFormattedMACBGroup preserves tags on non-first group entries."""
        output_mediator = self._CreateOutputMediator()
        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = l2t_csv.L2TCSVOutputModule()
        event1, event_data1, event_data_stream1 = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event2, event_data2, event_data_stream2 = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event_tag2 = events.EventTag()
        event_tag2.AddLabel("TaggedSecond")

        macb_group = [
            (event1, event_data1, event_data_stream1, None),
            (event2, event_data2, event_data_stream2, event_tag2),
        ]
        formatted_line = output_module._event_formatting_helper.GetFormattedMACBGroup(
            output_mediator, macb_group
        )
        self.assertIn("TaggedSecond", formatted_line)

    def testWriteFieldValuesOrdersByCanonicalSubsecondTimestamp(self):
        """Tests events in the same second preserve microsecond order."""
        test_file_object = io.StringIO()
        output_mediator = self._CreateOutputMediator()
        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        first_values = dict(self._TEST_EVENTS[0])
        first_values["filename"] = "log/z.txt"
        first_values["path_spec"] = fake_path_spec.FakePathSpec(location="log/z.txt")
        first_values["timestamp"] = "2012-06-27 18:17:01.100000"

        second_values = dict(self._TEST_EVENTS[0])
        second_values["filename"] = "log/a.txt"
        second_values["path_spec"] = fake_path_spec.FakePathSpec(location="log/a.txt")
        second_values["timestamp"] = "2012-06-27 18:17:01.900000"

        for event_values in (first_values, second_values):
            event, event_data, event_data_stream = (
                containers_test_lib.CreateEventFromValues(event_values)
            )
            field_values = output_module.GetFieldValues(
                output_mediator, event, event_data, event_data_stream, None
            )
            output_module.WriteFieldValues(output_mediator, field_values)

        output_module.WriteFooter()

        lines = test_file_object.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("FAKE:log/z.txt", lines[0])
        self.assertIn("FAKE:log/a.txt", lines[1])

    def testWriteFieldValuesOrdersByCanonicalTimestampAcrossDSTFallback(self):
        """Tests events in a DST repeated hour preserve canonical UTC order."""
        test_file_object = io.StringIO()
        output_mediator = self._CreateOutputMediator()
        output_mediator.SetTimeZone("Europe/Berlin")
        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        # 00:30:00 UTC -> 02:30:00 CEST; 01:30:00 UTC -> 02:30:00 CET.
        first_values = dict(self._TEST_EVENTS[0])
        first_values["filename"] = "log/z.txt"
        first_values["path_spec"] = fake_path_spec.FakePathSpec(location="log/z.txt")
        first_values["timestamp"] = "2020-10-25 00:30:00"

        second_values = dict(self._TEST_EVENTS[0])
        second_values["filename"] = "log/a.txt"
        second_values["path_spec"] = fake_path_spec.FakePathSpec(location="log/a.txt")
        second_values["timestamp"] = "2020-10-25 01:30:00"

        for event_values in (first_values, second_values):
            event, event_data, event_data_stream = (
                containers_test_lib.CreateEventFromValues(event_values)
            )
            field_values = output_module.GetFieldValues(
                output_mediator, event, event_data, event_data_stream, None
            )
            output_module.WriteFieldValues(output_mediator, field_values)

        output_module.WriteFooter()

        lines = test_file_object.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn(",CEST,", lines[0])
        self.assertIn("FAKE:log/z.txt", lines[0])
        self.assertIn(",CET,", lines[1])
        self.assertIn("FAKE:log/a.txt", lines[1])

    def testWriteFieldValuesSeparatesZeroAndInvalidCanonicalTimestamps(self):
        """Tests unconvertible and zero timestamps stay in distinct buckets."""
        test_file_object = io.StringIO()
        output_mediator = self._CreateOutputMediator()
        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        first_values = dict(self._TEST_EVENTS[0])
        first_values["filename"] = "log/z.txt"
        first_values["path_spec"] = fake_path_spec.FakePathSpec(location="log/z.txt")
        first_event, first_event_data, first_stream = (
            containers_test_lib.CreateEventFromValues(first_values)
        )
        first_event.date_time = None
        first_event.timestamp = -9223372036854775808

        second_values = dict(self._TEST_EVENTS[0])
        second_values["filename"] = "log/a.txt"
        second_values["path_spec"] = fake_path_spec.FakePathSpec(location="log/a.txt")
        second_event, second_event_data, second_stream = (
            containers_test_lib.CreateEventFromValues(second_values)
        )
        second_event.date_time = None
        second_event.timestamp = 0

        for event, event_data, event_data_stream in (
            (first_event, first_event_data, first_stream),
            (second_event, second_event_data, second_stream),
        ):
            field_values = output_module.GetFieldValues(
                output_mediator, event, event_data, event_data_stream, None
            )
            output_module.WriteFieldValues(output_mediator, field_values)

        output_module.WriteFooter()

        lines = test_file_object.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("FAKE:log/z.txt", lines[0])
        self.assertIn("FAKE:log/a.txt", lines[1])

    def testWriteFieldValuesOfMACBGroupOrdersWithRegularEvents(self):
        """Tests MACB groups and regular events share the ordered buffer."""
        test_file_object = io.StringIO()
        output_mediator = self._CreateOutputMediator()
        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        regular_values = dict(self._TEST_EVENTS[0])
        regular_values["filename"] = "log/z.txt"
        regular_values["path_spec"] = fake_path_spec.FakePathSpec(location="log/z.txt")
        regular_values["timestamp_desc"] = definitions.TIME_DESCRIPTION_RECORDED
        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(regular_values)
        )
        field_values = output_module.GetFieldValues(
            output_mediator, event, event_data, event_data_stream, None
        )
        output_module.WriteFieldValues(output_mediator, field_values)

        macb_group = []
        for timestamp_description in (
            definitions.TIME_DESCRIPTION_WRITTEN,
            definitions.TIME_DESCRIPTION_CREATION,
        ):
            group_values = dict(self._TEST_EVENTS[0])
            group_values["filename"] = "log/a.txt"
            group_values["path_spec"] = fake_path_spec.FakePathSpec(
                location="log/a.txt"
            )
            group_values["timestamp_desc"] = timestamp_description
            group_event, group_event_data, group_stream = (
                containers_test_lib.CreateEventFromValues(group_values)
            )
            macb_group.append((group_event, group_event_data, group_stream, None))

        output_module.WriteFieldValuesOfMACBGroup(output_mediator, macb_group)

        # Both rows share the same canonical timestamp and must remain buffered
        # until flushed.
        self.assertEqual(test_file_object.getvalue(), "")

        output_module.WriteFooter()

        lines = test_file_object.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn(",M..B,", lines[0])
        self.assertIn("FAKE:log/a.txt", lines[0])
        self.assertIn("FAKE:log/z.txt", lines[1])

    def testWriteFieldValuesOfMACBGroupOrdersMultipleGroups(self):
        """Tests multiple MACB groups at the same timestamp sort cleanly."""
        test_file_object = io.StringIO()
        output_mediator = self._CreateOutputMediator()
        formatters_directory_path = self._GetTestFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        for filename in ("log/z.txt", "log/a.txt"):
            macb_group = []
            for timestamp_description in (
                definitions.TIME_DESCRIPTION_WRITTEN,
                definitions.TIME_DESCRIPTION_CREATION,
            ):
                group_values = dict(self._TEST_EVENTS[0])
                group_values["filename"] = filename
                group_values["path_spec"] = fake_path_spec.FakePathSpec(
                    location=filename
                )
                group_values["timestamp_desc"] = timestamp_description
                group_event, group_event_data, group_stream = (
                    containers_test_lib.CreateEventFromValues(group_values)
                )
                macb_group.append((group_event, group_event_data, group_stream, None))

            output_module.WriteFieldValuesOfMACBGroup(output_mediator, macb_group)

        later_values = dict(self._TEST_EVENTS[0])
        later_values["filename"] = "log/0.txt"
        later_values["path_spec"] = fake_path_spec.FakePathSpec(location="log/0.txt")
        later_values["timestamp"] = "2012-06-27 18:17:02"
        later_event, later_event_data, later_stream = (
            containers_test_lib.CreateEventFromValues(later_values)
        )
        later_field_values = output_module.GetFieldValues(
            output_mediator, later_event, later_event_data, later_stream, None
        )
        output_module.WriteFieldValues(output_mediator, later_field_values)
        output_module.WriteFooter()

        lines = test_file_object.getvalue().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("FAKE:log/a.txt", lines[0])
        self.assertIn("FAKE:log/z.txt", lines[1])
        self.assertIn("FAKE:log/0.txt", lines[2])

    def testWriteFieldValuesOfMACBGroupEmpty(self):
        """Tests WriteFieldValuesOfMACBGroup with an empty group."""
        test_file_object = io.StringIO()
        output_mediator = self._CreateOutputMediator()
        output_module = l2t_csv.L2TCSVOutputModule()
        output_module._file_object = test_file_object

        field_values = output_module._event_formatting_helper.GetFieldValuesOfMACBGroup(
            output_mediator, []
        )
        self.assertEqual(field_values, {})

        output_module.WriteFieldValuesOfMACBGroup(output_mediator, [])
        output_module.WriteFooter()
        self.assertEqual(test_file_object.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
