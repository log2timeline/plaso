#!/usr/bin/env python3
"""Tests for the JSON-L parser plugin for AWS CloudTrail log files."""

import io
import json
import unittest

from plaso.parsers.jsonl_plugins import aws_cloudtrail_log

from tests.parsers.jsonl_plugins import test_lib


class AWSCloudTrailLogJSONLPluginTest(test_lib.JSONLPluginTestCase):
    """Tests for the JSON-L parser plugin for AWS CloudTrail log files."""

    def testProcess(self):
        """Tests the Process function."""
        plugin = aws_cloudtrail_log.AWSCloudTrailLogJSONLPlugin()
        storage_writer = self._ParseJSONLFileWithPlugin(
            ["jsonl", "aws_cloudtrail.jsonl"], plugin
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 6)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "access_key": "0123456789ABCDEFGHIJ",
            "data_type": "aws:cloudtrail:entry",
            "event_name": "DescribeInstances",
            "event_source": "ec2.amazonaws.com",
            "recorded_time": "2022-02-08T09:23:37.000000+11:00",
            "source_ip": "1.2.3.4",
            "user_identity_arn": "arn:aws:iam::012345678901:user/fakeusername",
            "username": "fakeusername",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessAccountIdAndEdgeCases(self):
        """Tests account_identifier extraction, non-string event, and deep JSON."""
        plugin = aws_cloudtrail_log.AWSCloudTrailLogJSONLPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        inner_event = json.dumps(
            {
                "userIdentity": {"accountId": "111122223333", "arn": "arn:aws:test"},
                "sourceIPAddress": "10.0.0.1",
            }
        )
        record_1 = json.dumps(
            {
                "EventTime": "2022-02-08 09:23:37+00:00",
                "EventName": "DescribeInstances",
                "CloudTrailEvent": inner_event,
            }
        )
        record_2 = json.dumps(
            {
                "EventTime": "2022-02-08 09:23:38+00:00",
                "EventName": "AssumeRole",
                "CloudTrailEvent": {"not": "a string"},
            }
        )
        deep_line = ("[" * 2000) + ("]" * 2000)
        data = f"{record_1:s}\n{record_2:s}\n{deep_line:s}\n".encode("utf-8")
        plugin.Process(parser_mediator, file_object=io.BytesIO(data))

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        event_data_0 = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data_0.account_identifier, "111122223333")
        event_data_1 = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertIsNone(event_data_1.cloud_trail_event)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )


if __name__ == "__main__":
    unittest.main()
