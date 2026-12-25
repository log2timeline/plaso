#!/usr/bin/env python3
"""Tests for the JSON-L parser plugin for Google Cloud (GCP) log files."""

import unittest

from plaso.parsers.jsonl_plugins import gcp_log

from tests.parsers.jsonl_plugins import test_lib


class GCPLogJSONLPluginTest(test_lib.JSONLPluginTestCase):
    """Tests for the JSON-L parser plugin for Google Cloud (GCP) log files."""

    def testProcess(self):
        """Tests the Process function."""
        plugin = gcp_log.GCPLogJSONLPlugin()
        storage_writer = self._ParseJSONLFileWithPlugin(
            ["jsonl", "gcp_logging.jsonl"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 11)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "caller_ip": "1.1.1.1",
            "container": None,
            "event_subtype": "beta.compute.networks.insert",
            "event_type": None,
            "filename": None,
            "firewall_rules": None,
            "firewall_source_ranges": None,
            "log_name": (
                "projects/fake-project/logs/cloudaudit.googleapis.com%2Factivity"
            ),
            "message_body": None,
            "policy_deltas": None,
            "recorded_time": "2021-10-19T02:57:47.339377+00:00",
            "request_account_identifier": None,
            "request_description": None,
            "request_direction": None,
            "request_email": None,
            "request_member": None,
            "request_name": None,
            "request_target_tags": None,
            "resource_labels": [
                "network_id: 4881930676783516364",
                "project_id: fake-project",
            ],
            "resource_name": "projects/fake-project/global/networks/test",
            "service_account_display_name": None,
            "service_name": "compute.googleapis.com",
            "severity": "NOTICE",
            "text_payload": None,
            "user_agent": "UserAgent",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Test event data with compute.instances.insert.
        expected_event_values = {
            "caller_ip": "1.1.1.1",
            "container": None,
            "dcsa_emails": ["fake-service-account@fake-project.com"],
            "dcsa_scopes": ["https://www.googleapis.com/auth/cloud-platform"],
            "delegation_chain": (
                "service-account-one@fake-project.com->"
                "service-account-two@fake-project.com"
            ),
            "event_subtype": "beta.compute.instances.insert",
            "event_type": None,
            "filename": None,
            "firewall_rules": None,
            "firewall_source_ranges": None,
            "gcloud_command_identity": "a1b2c3d4e5f6",
            "gcloud_command_partial": "gcloud compute instances insert",
            "log_name": (
                "projects/fake-project/logs/cloudaudit.googleapis.com%2Factivity"
            ),
            "method_name": "beta.compute.instances.insert",
            "message_body": None,
            "permissions": [
                "compute.instances.create",
                "compute.disks.create",
                "compute.subnetworks.use",
                "compute.subnetworks.useExternalIp",
                "compute.instances.setMetadata",
                "compute.instances.setLabels",
                "compute.instances.setServiceAccount",
            ],
            "policy_deltas": None,
            "principal_email": "fake-account@fake-project.com",
            "principal_subject": "user:fake-account@fake-project.com",
            "recorded_time": "2024-04-26T20:10:10.024055+00:00",
            "request_account_identifier": None,
            "request_description": "Fake GCE instance",
            "request_direction": None,
            "request_email": None,
            "request_member": None,
            "request_metadata": None,
            "request_name": "fake-compute-instance",
            "request_target_tags": None,
            "resource_labels": [
                "instance_id: 9876543210",
                "project_id: fake-project",
                "zone: us-central1-b",
            ],
            "resource_name": (
                "projects/1234567890/zones/us-central1-b/instances/"
                "fake-compute-instance"
            ),
            "service_account_delegation": [
                "service-account-one@fake-project.com",
                "service-account-two@fake-project.com",
            ],
            "service_account_display_name": None,
            "service_account_key_name": None,
            "service_name": "compute.googleapis.com",
            "severity": "NOTICE",
            "source_images": ["projects/fake-project/global/images/fake-source-image"],
            "status_code": None,
            "text_payload": None,
            "user_agent": (
                "fake-user-agent-string command/gcloud.compute.instances.insert"
                " invocation-id/a1b2c3d4e5f6 environment/GCE"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 9)
        self.CheckEventData(event_data, expected_event_values)

        # Test service account creation failure event data.
        expected_event_values = {
            "caller_ip": "34.72.217.225",
            "container": None,
            "dcsa_emails": None,
            "dcsa_scopes": None,
            "delegation_chain": (
                "service-1234567890@compute-system.iam.gserviceaccount.com"
            ),
            "event_subtype": "google.iam.admin.v1.CreateServiceAccount",
            "event_type": None,
            "filename": None,
            "firewall_rules": None,
            "firewall_source_ranges": None,
            "gcloud_command_identifier": None,
            "gcloud_command_pattern": None,
            "log_name": "projects/ketchup/logs/cloudaudit.googleapis.com%2Factivity",
            "message_body": (
                'Permission "iam.serviceAccounts.create" denied on resource (or it may '
                "not exist)."
            ),
            "method_name": "google.iam.admin.v1.CreateServiceAccount",
            "permissions": ["iam.serviceAccounts.create"],
            "policy_deltas": None,
            "principal_email": "dvwa-service-account@ketchup.iam.gserviceaccount.com",
            "principal_subject": (
                "serviceAccount:dvwa-service-account@ketchup.iam.gserviceaccount.com"
            ),
            "recorded_time": "2024-12-03T17:58:44.882119+00:00",
            "request_account_identifier": "theattacker",
            "request_address": None,
            "request_description": None,
            "request_direction": None,
            "request_email": None,
            "request_member": None,
            "request_metadata": None,
            "request_name": "projects/ketchup",
            "request_target": None,
            "request_labels": None,
            "resource_name": "projects/ketchup",
            "service_account_delegation": [
                "service-1234567890@compute-system.iam.gserviceaccount.com"
            ],
            "service_account_display_name": "This is the attacker account",
            "service_account_key_name": None,
            "service_name": "iam.googleapis.com",
            "severity": "ERROR",
            "source_images": None,
            "status_code": "7",
            "status_reasons": ["IAM_PERMISSION_DENIED"],
            "text_payload": None,
            "user_agent": "(gzip),gzip(gfe)",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 10)
        self.CheckEventData(event_data, expected_event_values)

    def testCheckRequiredFormatAndAdditionalFields(self):
        """Tests CheckRequiredFormat and additional GCP protoPayload branches."""
        # pylint: disable=protected-access
        plugin = gcp_log.GCPLogJSONLPlugin()

        # CheckRequiredFormat missing fields and invalid timestamp.
        self.assertFalse(plugin.CheckRequiredFormat({"logName": "test"}))
        self.assertFalse(
            plugin.CheckRequiredFormat({"timestamp": "2024-01-01T00:00:00Z"})
        )
        self.assertFalse(
            plugin.CheckRequiredFormat(
                {"logName": "test", "timestamp": "not-a-timestamp"}
            )
        )
        self.assertTrue(
            plugin.CheckRequiredFormat(
                {"logName": "test", "timestamp": "2024-01-01T00:00:00Z"}
            )
        )

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Record covering serviceAccountKeyName, principalSubject delegation,
        # firewall denieds, policyDeltas, and compute request without @type.
        record1 = {
            "logName": "projects/p1/logs/cloudaudit.googleapis.com%2Factivity",
            "timestamp": "2024-05-01T12:00:00.000000Z",
            "protoPayload": {
                "serviceName": "compute.googleapis.com",
                "authenticationInfo": {
                    "serviceAccountKeyName": "//iam.googleapis.com/keys/123",
                    "serviceAccountDelegationInfo": [
                        {
                            "firstPartyPrincipal": {
                                "principalSubject": "serviceAccount:sub@p1.iam"
                            }
                        }
                    ],
                },
                "request": {
                    "alloweds": [{"IPProtocol": "tcp", "ports": ["443"]}],
                    "denieds": [{"IPProtocol": "udp", "ports": ["53"]}],
                },
                "serviceData": {
                    "policyDelta": {
                        "bindingDeltas": [
                            {
                                "action": "ADD",
                                "member": "user:alice@example.com",
                                "role": "roles/editor",
                            }
                        ]
                    }
                },
            },
        }
        plugin._ParseRecord(parser_mediator, record1)

        # Record covering compute.googleapis.com with no request field.
        record2 = {
            "logName": "projects/p1/logs/cloudaudit.googleapis.com%2Factivity",
            "timestamp": "2024-05-01T12:01:00.000000Z",
            "protoPayload": {"serviceName": "compute.googleapis.com"},
        }
        plugin._ParseRecord(parser_mediator, record2)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(
            event_data.service_account_key_name, "//iam.googleapis.com/keys/123"
        )
        self.assertEqual(event_data.delegation_chain, "serviceAccount:sub@p1.iam")
        self.assertEqual(
            event_data.firewall_rules,
            ["ALLOW: tcp ['443']", "DENY: udp ['53']"],
        )
        self.assertEqual(
            event_data.policy_deltas,
            ["ADD user:alice@example.com with role roles/editor"],
        )


if __name__ == "__main__":
    unittest.main()
