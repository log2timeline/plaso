#!/usr/bin/env python3
"""Tests for the JSON-L parser plugin for Kunai log files."""

import json
import os
import unittest

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

from plaso.parsers import jsonl_parser
from plaso.parsers.jsonl_plugins import kunai

from tests import test_lib as shared_test_lib
from tests.parsers.jsonl_plugins import test_lib


class KunaiJSONLPluginTest(test_lib.JSONLPluginTestCase):
    """Tests for the JSON-L parser plugin for Kunai log files."""

    # pylint: disable=protected-access

    def testCheckRequiredFormat(self):
        """Tests the CheckRequiredFormat function."""
        plugin = kunai.KunaiJSONLPlugin()

        json_dict = {
            "data": {},
            "info": {
                "event": {"source": "kunai", "name": "execve"},
                "utc_time": "2026-09-29T19:05:01.654481038Z",
            },
        }
        self.assertTrue(plugin.CheckRequiredFormat(json_dict))

        json_dict["info"]["event"]["source"] = "other"
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        json_dict["info"]["event"]["source"] = "kunai"
        json_dict["data"] = None
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        json_dict["data"] = {}
        json_dict["info"]["utc_time"] = 1234
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        del json_dict["info"]["utc_time"]
        self.assertFalse(plugin.CheckRequiredFormat(json_dict))

        self.assertFalse(plugin.CheckRequiredFormat({"log": "text"}))

    def testProcess(self):
        """Tests the Process function."""
        plugin = kunai.KunaiJSONLPlugin()
        storage_writer = self._ParseJSONLFileWithPlugin(
            ["jsonl", "kunai.jsonl"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 30)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # DNS query with a response.
        expected_event_values = {
            "ancestors": "/usr/lib/systemd/systemd",
            "batch_identifier": 320615234,
            "command_line": "/usr/lib/systemd/systemd-resolved",
            "community_id": "1:WgFpBUFbWjknUZv0bRzJom0xjFo=",
            "container_name": "host0",
            "container_type": None,
            "data_type": "kunai:dns_query",
            "dns_server_ip_address": "192.0.2.8",
            "dns_server_is_public": False,
            "dns_server_port": 53,
            "event_identifier": 61,
            "event_name": "dns_query",
            "event_uuid": "f2f7a39e-34b0-e005-91e5-d51dd142a79b",
            "executable": "/usr/lib/systemd/systemd-resolved",
            "filter_rules": ["log.interesting_events"],
            "filter_tags": ["os:linux"],
            "group_identifier": 103,
            "group_name": "systemd-resolve",
            "host_identifier": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "hostname": "host0",
            "mount_namespace": 4026532836,
            "parent_group_identifier": 0,
            "parent_group_name": "root",
            "parent_process_guuid": "53932204-0000-0000-ad5d-e82001000000",
            "parent_process_identifier": 1,
            "parent_process_name": "systemd",
            "parent_thread_group_identifier": 1,
            "parent_user_identifier": 0,
            "parent_username": "root",
            "process_guuid": "937ba5a3-8dfa-0200-ad5d-e820015b0000",
            "process_identifier": 23297,
            "process_name": "systemd-resolve",
            "protocol": "UDP",
            "query": "resolver.example.com",
            "recorded_time": "2026-09-29T19:02:00.549983191+00:00",
            "response": "192.0.2.1",
            "socket_domain": "AF_INET",
            "socket_type": "SOCK_DGRAM",
            "source_ip_address": "192.0.2.103",
            "source_port": 51667,
            "thread_group_identifier": 23297,
            "user_identifier": 101,
            "username": "systemd-resolve",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # Network connection.
        expected_event_values = {
            "command_line": "/usr/lib/systemd/systemd-resolved",
            "community_id": "1:j5ghRwHpaftvS6WiJ+Xj99DQQ4M=",
            "connected": True,
            "data_type": "kunai:connect",
            "destination_hostname": "dns.example.com",
            "destination_ip_address": "192.0.2.8",
            "destination_is_public": False,
            "destination_port": 53,
            "event_identifier": 60,
            "event_name": "connect",
            "event_uuid": "caae9822-404f-f276-6800-a92d1e81c0a3",
            "protocol": "UDP",
            "recorded_time": "2026-09-29T19:02:00.553625634+00:00",
            "socket_domain": "AF_INET",
            "socket_type": "SOCK_DGRAM",
            "source_ip_address": "192.0.2.103",
            "source_port": 41263,
            "user_identifier": 101,
            "username": "?",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # Program execution, in an event without container information.
        expected_event_values = {
            "ancestors": "/usr/lib/systemd/systemd|/usr/sbin/cron|/usr/sbin/cron",
            "command_line": (
                '/bin/sh -c "command -v debian-sa1 > /dev/null && debian-sa1 1 1"'
            ),
            "container_name": None,
            "container_type": None,
            "data_type": "kunai:execve",
            "event_identifier": 1,
            "event_name": "execve",
            "executable": "/usr/bin/dash",
            "executable_hash_error": None,
            "executable_md5_hash": "06c607d76755c1bc7e994981951ee015",
            "executable_sha1_hash": "9697fc549039a25a859a827d00e5c97e9729e983",
            "executable_sha256_hash": (
                "86d31f6fb799e91fa21bad341484564510ca287703a16e9e46c53338776f4f42"
            ),
            "executable_sha512_hash": (
                "86929ecebde3105f9b8669ac2574c3dd869f286b17da0a08005d09e0987108f6e9bb1"
                "def39ec3175825bd211d38ff826dec88c5e6ab2244575e7048e44446960"
            ),
            "executable_size": 129784,
            "filter_rules": ["log.exec"],
            "parent_command_line": "/usr/sbin/cron -f -P",
            "parent_executable": "/usr/sbin/cron",
            "parent_process_identifier": 998506,
            "process_identifier": 998507,
            "process_name": "sh",
            "recorded_time": "2026-09-29T19:05:01.654481038+00:00",
            "username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        # Script execution.
        expected_event_values = {
            "command_line": "/bin/sh /usr/lib/sysstat/debian-sa1 1 1",
            "data_type": "kunai:execve_script",
            "event_identifier": 2,
            "event_name": "execve_script",
            "executable": "/usr/lib/sysstat/debian-sa1",
            "executable_sha256_hash": (
                "dbcc108e4c4b56ce676a2e512ffd0dc06fd211dfb606d9fd25764f71ea62f9b0"
            ),
            "executable_size": 446,
            "interpreter_hash_error": None,
            "interpreter_md5_hash": "06c607d76755c1bc7e994981951ee015",
            "interpreter_path": "/usr/bin/dash",
            "interpreter_sha256_hash": (
                "86d31f6fb799e91fa21bad341484564510ca287703a16e9e46c53338776f4f42"
            ),
            "interpreter_size": 129784,
            "parent_command_line": (
                '/bin/sh -c "command -v debian-sa1 > /dev/null && debian-sa1 1 1"'
            ),
            "parent_executable": "/usr/bin/dash",
            "process_name": "debian-sa1",
            "recorded_time": "2026-09-29T19:05:01.654625294+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

        # Program execution where hashing the executable failed: the empty hashes
        # are not set, the size of 0 is kept.
        expected_event_values = {
            "data_type": "kunai:execve",
            "executable": "/usr/bin/python3.12",
            "executable_hash_error": "unknown namespace kind=mnt inum=4026532602",
            "executable_md5_hash": None,
            "executable_sha1_hash": None,
            "executable_sha256_hash": None,
            "executable_sha512_hash": None,
            "executable_size": 0,
            "recorded_time": "2026-09-30T09:48:02.592067321+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        # DNS query with an empty response.
        expected_event_values = {
            "data_type": "kunai:dns_query",
            "query": "resolver.example.com",
            "recorded_time": "2026-09-29T19:02:00.553576798+00:00",
            "response": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.CheckEventData(event_data, expected_event_values)
        # Event without a dedicated event data class: the specific data is kept as
        # a JSON string.
        expected_event_values = {
            "command_line": "/usr/bin/kunai run -c /etc/kunai.conf",
            "data": (
                '{"ancestors":"/usr/lib/systemd/systemd","command_line":'
                '"/usr/bin/kunai run -c /etc/kunai.conf","error_code":0,'
                '"exe":{"path":"/usr/bin/kunai"}}'
            ),
            "data_type": "kunai:event",
            "event_identifier": 4,
            "event_name": "exit",
            "process_name": "kunai",
            "recorded_time": "2026-12-20T21:15:00.703208218+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 6)
        self.CheckEventData(event_data, expected_event_values)

        # Process exit: an error code of 0 is a value, not a missing value. There is
        # no top-level filter in these events.
        expected_event_values = {
            "command_line": "logger -p daemon.info -t heartbeat alive",
            "data_type": "kunai:exit_group",
            "error_code": 0,
            "event_identifier": 5,
            "executable": "/usr/bin/logger",
            "filter_rules": None,
            "filter_tags": None,
            "parent_process_name": "crond",
            "process_identifier": 62226,
            "recorded_time": "2026-12-20T21:20:00.172740045+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 7)
        self.CheckEventData(event_data, expected_event_values)

        # File creation.
        expected_event_values = {
            "container_name": "host0",
            "data_type": "kunai:file_create",
            "event_identifier": 88,
            "path": "/var/lib/rsyslog/imjournal.state.tmp.997.287513414.0",
            "process_name": "in:imjournal",
            "recorded_time": "2026-12-20T21:17:42.308910442+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 8)
        self.CheckEventData(event_data, expected_event_values)

        # File deletion.
        expected_event_values = {
            "data_type": "kunai:file_unlink",
            "event_identifier": 86,
            "path": "/var/log/kunai/events.log.326",
            "recorded_time": "2026-12-20T21:15:00.703085508+00:00",
            "success": True,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 9)
        self.CheckEventData(event_data, expected_event_values)

        # File rename.
        expected_event_values = {
            "data_type": "kunai:file_rename",
            "event_identifier": 85,
            "new_path": "/var/lib/rsyslog/imjournal.state",
            "old_path": "/var/lib/rsyslog/imjournal.state.tmp.997.287513414.0",
            "recorded_time": "2026-12-20T21:17:42.409425613+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 10)
        self.CheckEventData(event_data, expected_event_values)

        # Signal sent to a process.
        expected_event_values = {
            "data_type": "kunai:kill",
            "event_identifier": 8,
            "process_identifier": 1165,
            "process_name": "in:immark",
            "recorded_time": "2026-12-20T21:15:41.888469215+00:00",
            "signal": "SIGTTOU",
            "target_command_line": "/usr/sbin/rsyslogd -n",
            "target_executable": "/usr/bin/rsyslogd",
            "target_group_identifier": 0,
            "target_group_name": "root",
            "target_mount_namespace": 4026533167,
            "target_process_guuid": "44091945-0300-0000-7ee6-8511e5030000",
            "target_process_identifier": 997,
            "target_process_name": "rsyslogd",
            "target_thread_group_identifier": 997,
            "target_user_identifier": 0,
            "target_username": "root",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 11)
        self.CheckEventData(event_data, expected_event_values)

        # Executable file mapped into memory.
        expected_event_values = {
            "data_type": "kunai:mmap_exec",
            "event_identifier": 41,
            "mapped_hash_error": None,
            "mapped_md5_hash": "7ffd6ae072f0be69e1c93503c85a467c",
            "mapped_path": "/usr/lib64/libsystemd.so.0.45.0",
            "mapped_sha1_hash": "30ab6e3a4b8f40bf34284a20100993e1b17dbe02",
            "mapped_sha256_hash": (
                "0ee74df555a9c1745179bc4c49d7ff03a234866586c1ed2b5cb0859ff06809fb"
            ),
            "mapped_size": 1380200,
            "process_name": "logger",
            "recorded_time": "2026-12-20T21:20:00.172637242+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 12)
        self.CheckEventData(event_data, expected_event_values)

        # Data sent over a network socket.
        expected_event_values = {
            "community_id": "1:WD/Sq05rokWR5NAmUbRh3oQ4nBQ=",
            "data_entropy": 5.0635567,
            "data_size": 347,
            "data_type": "kunai:send_data",
            "destination_hostname": "host1.example.com",
            "destination_ip_address": "192.0.2.1",
            "destination_is_public": False,
            "destination_port": 514,
            "event_identifier": 62,
            "process_name": "rs:main Q:Reg",
            "protocol": "UDP",
            "recorded_time": "2026-12-20T21:36:31.370251867+00:00",
            "socket_domain": "AF_INET",
            "socket_type": "SOCK_DGRAM",
            "source_ip_address": "0.0.0.0",
            "source_port": 37835,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 13)
        self.CheckEventData(event_data, expected_event_values)

        # IPv6 network connection where Kunai could not resolve the process: it
        # records "?" and an empty list of ancestors.
        expected_event_values = {
            "ancestors": None,
            "command_line": "?",
            "community_id": "1:KcT81HIVrB7xo2vJHA4FoHW71kg=",
            "connected": True,
            "container_name": "?",
            "data_type": "kunai:connect",
            "destination_hostname": "host2.example.com",
            "destination_ip_address": "2001:db8::3",
            "destination_is_public": True,
            "destination_port": 80,
            "event_identifier": 60,
            "executable": "?",
            "process_name": "NetworkManager",
            "protocol": "TCP",
            "recorded_time": "2026-12-20T21:17:48.213372690+00:00",
            "socket_domain": "AF_INET6",
            "socket_type": "SOCK_STREAM",
            "source_ip_address": "2001:db8::2",
            "source_port": 33674,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 14)
        self.CheckEventData(event_data, expected_event_values)

        # eBPF program load: empty values are not set.
        expected_event_values = {
            "bpf_program_attached_function": None,
            "bpf_program_identifier": 758,
            "bpf_program_kernel_symbol": "bpf_prog_b11459a0e11ca14c",
            "bpf_program_loaded": True,
            "bpf_program_md5_hash": "?",
            "bpf_program_name": None,
            "bpf_program_size": 0,
            "bpf_program_tag": "b11459a0e11ca14c",
            "bpf_program_type_identifier": 8,
            "bpf_program_type_name": "cgroup_skb",
            "bpf_program_verified_instructions": 2,
            "data_type": "kunai:bpf_prog_load",
            "event_identifier": 21,
            "recorded_time": "2026-12-20T21:37:09.224810560+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 15)
        self.CheckEventData(event_data, expected_event_values)

        # eBPF socket filter: the filter of the event data is not the Kunai filter
        # (rules and tags) of the log record.
        expected_event_values = {
            "attached": True,
            "bpf_filter_length": 11,
            "bpf_filter_md5_hash": "53b00728ce16fd94e444144da29b2af8",
            "bpf_filter_sha1_hash": "aec9347c065e2c50b5d045e74b97d1855180e017",
            "bpf_filter_sha256_hash": (
                "3c7040f844f96246192846659ee3f061a984311c37c698c26f478054d5137efa"
            ),
            "bpf_filter_size": 88,
            "data_type": "kunai:bpf_socket_filter",
            "event_identifier": 22,
            "filter_rules": None,
            "filter_tags": None,
            "protocol": "unknown(15)",
            "recorded_time": "2026-12-20T21:37:09.435103550+00:00",
            "socket_domain": "AF_NETLINK",
            "socket_type": "SOCK_RAW",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 16)
        self.CheckEventData(event_data, expected_event_values)

        # Kernel module load: an empty arguments value is not set.
        expected_event_values = {
            "ancestors": "kernel|kernel",
            "command_line": "/usr/bin/modprobe -q -- char-major-10-223",
            "data_type": "kunai:init_module",
            "event_identifier": 20,
            "executable": "/usr/bin/kmod",
            "loaded": True,
            "module_arguments": None,
            "module_name": "uinput",
            "parent_process_name": "kworker/u513:1",
            "process_identifier": 1624,
            "process_name": "modprobe",
            "recorded_time": "2026-12-20T22:25:35.065220532+00:00",
            "syscall": "finit_module",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 17)
        self.CheckEventData(event_data, expected_event_values)

        # Kunai start: has no process information of its own, and a boot time.
        expected_event_values = {
            "batch_identifier": 0,
            "boot_time": "2026-12-20T22:25:13.804894609+00:00",
            "command_line": None,
            "data_type": "kunai:start",
            "event_identifier": 1101,
            "executable": None,
            "kunai_config_sha256_hash": (
                "85a6ffc93787b11747c99a68d5817f2acaff83a91df4c116f235e0cd528ac39d"
            ),
            "kunai_executable": "/usr/bin/kunai",
            "kunai_executable_hash_error": None,
            "kunai_executable_md5_hash": "ec4071d82a7495ef40afe9a9f229493b",
            "kunai_executable_sha256_hash": (
                "cfcd7ee3594e1136290ef3327f1b5bfe550af0cda4fdf5cea46645254b3daba3"
            ),
            "kunai_executable_size": 28925688,
            "kunai_version": "0.6.2",
            "process_name": "kunai",
            "recorded_time": "2026-12-20T22:25:32.628462423+00:00",
            "system_domain_name": "(none)",
            "system_machine": "x86_64",
            "system_name": "Linux",
            "system_release": "7.3.9-300.fc45.x86_64",
            "system_version": "#1 SMP PREEMPT_DYNAMIC Mon Dec 14 15:21:30 UTC 2026",
            "uptime": 18.99,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 18)
        self.CheckEventData(event_data, expected_event_values)

        # Configuration file write, where Kunai could not resolve the process.
        expected_event_values = {
            "ancestors": None,
            "command_line": "?",
            "data_type": "kunai:write_config",
            "event_identifier": 84,
            "executable": "?",
            "path": "/etc/cups/subscriptions.conf.N",
            "process_name": "cupsd",
            "recorded_time": "2026-12-20T22:26:06.877539545+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 19)
        self.CheckEventData(event_data, expected_event_values)

        # Configuration file read.
        expected_event_values = {
            "command_line": "/usr/lib/systemd/systemd-user-sessions stop",
            "data_type": "kunai:read_config",
            "event_identifier": 82,
            "path": "/etc/selinux/config",
            "process_name": "systemd-user-se",
            "recorded_time": "2026-12-20T22:25:07.206691903+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 20)
        self.CheckEventData(event_data, expected_event_values)

        # Detection of rules: the detection is not the Kunai filter.
        expected_event_values = {
            "command_line": "/tmp/example-binary",
            "data_type": "kunai:execve",
            "detection_techniques": ["T1027.011"],
            "detection_iocs": None,
            "detection_rules": ["run.tmpfs"],
            "detection_severity": 2,
            "detection_tags": ["os:linux"],
            "executable": "/tmp/example-binary",
            "filter_rules": None,
            "filter_tags": None,
            "recorded_time": "2026-12-20T23:14:35.512345678+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 21)
        self.CheckEventData(event_data, expected_event_values)

        # Detection of an indicator of compromise in a path.
        expected_event_values = {
            "data_type": "kunai:file_create",
            "detection_techniques": None,
            "detection_iocs": ["/tmp/example-ioc.txt"],
            "detection_rules": None,
            "detection_severity": 5,
            "detection_tags": None,
            "path": "/tmp/example-ioc.txt",
            "recorded_time": "2026-12-22T00:50:30.227566913+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 22)
        self.CheckEventData(event_data, expected_event_values)

        # Detection of an indicator of compromise together with a Kunai filter.
        expected_event_values = {
            "data_type": "kunai:dns_query",
            "detection_iocs": ["resolver.example.com"],
            "detection_severity": 4,
            "filter_rules": ["log.interesting_events"],
            "filter_tags": ["os:linux"],
            "query": "resolver.example.com",
            "recorded_time": "2026-12-22T00:51:23.473415250+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 23)
        self.CheckEventData(event_data, expected_event_values)

        # Close of a written file that matched an indicator of compromise.
        expected_event_values = {
            "data_type": "kunai:write_close",
            "detection_iocs": ["/tmp/example-yara-test.txt"],
            "detection_severity": 5,
            "event_identifier": 87,
            "filter_actions": None,
            "filter_rules": None,
            "path": "/tmp/example-yara-test.txt",
            "recorded_time": "2026-12-22T19:05:07.420052951+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 24)
        self.CheckEventData(event_data, expected_event_values)

        # The same event, logged again because a rule with an action matched.
        expected_event_values = {
            "data_type": "kunai:write_close",
            "event_identifier": 87,
            "event_uuid": "8a4c1e2b-5f6d-4b7a-9c3e-1a2b3c4d5e60",
            "filter_actions": ["scan-files"],
            "filter_rules": ["include.all", "scan.example.file"],
            "path": "/tmp/example-yara-test.txt",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 25)
        self.CheckEventData(event_data, expected_event_values)

        # Scan of a file with YARA rules: a signature matched.
        expected_event_values = {
            "command_line": None,
            "data_type": "kunai:file_scan",
            "detection_iocs": ["/tmp/example-yara-test.txt"],
            "detection_severity": 5,
            "event_identifier": 500,
            "file_hash_error": None,
            "file_md5_hash": "93bd399e54ee9971e69e86249da4c716",
            "file_sha256_hash": (
                "9d8d9e2a2adf8b9ee1cd7b89299437531a2a97e4d034af211b712ae2c72793c0"
            ),
            "file_size": 25,
            "filter_rules": None,
            "path": "/tmp/example-yara-test.txt",
            "positives": 1,
            "recorded_time": "2026-12-22T19:05:07.420052951+00:00",
            "scan_error": None,
            "signatures": ["example_test_marker"],
            "source_event_uuid": "8a4c1e2b-5f6d-4b7a-9c3e-1a2b3c4d5e60",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 26)
        self.CheckEventData(event_data, expected_event_values)

        # The same scan, logged again together with the rules of the filter.
        expected_event_values = {
            "data_type": "kunai:file_scan",
            "filter_actions": None,
            "filter_rules": ["include.all", "show.example.file_scan"],
            "signatures": ["example_test_marker"],
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 27)
        self.CheckEventData(event_data, expected_event_values)

        # Memory made executable, flagged by a detection rule.
        expected_event_values = {
            "address": "0x7f0000001000",
            "command_line": (
                "/usr/local/bin/example-tool scan /tmp/example-rules.yar "
                "/tmp/example-ioc.txt"
            ),
            "data": None,
            "data_type": "kunai:mprotect_exec",
            "detection_techniques": ["T1055"],
            "detection_rules": ["heur.mprotect"],
            "detection_severity": 5,
            "detection_tags": ["os:linux"],
            "event_identifier": 40,
            "executable": "/usr/local/bin/example-tool",
            "filter_rules": None,
            "protection": "0x5",
            "recorded_time": "2026-12-22T19:19:47.350893123+00:00",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 28)
        self.CheckEventData(event_data, expected_event_values)

        # The same event, logged again together with the rules of the filter.
        expected_event_values = {
            "address": "0x7f0000001000",
            "data_type": "kunai:mprotect_exec",
            "filter_rules": ["include.all"],
            "protection": "0x5",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 29)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithMalformedRecords(self):
        """Tests the Process function on records with unexpected values."""
        parser = jsonl_parser.JSONLParser()
        parser.EnablePlugins(["kunai"])

        valid_time = "2026-09-29T19:05:01.654481038Z"
        records = [
            ("execve", valid_time),
            ("execve", "not a date and time"),
            ("execve", 1234),
            (["execve"], valid_time),
            ("execve", valid_time),
        ]

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file_path = os.path.join(temp_directory, "malformed.jsonl")

            with open(temp_file_path, "w", encoding="utf-8") as file_object:
                for event_name, utc_time in records:
                    json_dict = {
                        "data": {},
                        "info": {
                            "event": {"source": "kunai", "name": event_name},
                            "utc_time": utc_time,
                        },
                    }
                    file_object.write(f"{json.dumps(json_dict):s}\n")

            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=temp_file_path
            )
            storage_writer = self._ParseFileByPathSpec(path_spec, parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

        event_data_containers = list(
            storage_writer.GetAttributeContainers("event_data")
        )
        corrupted_values = [
            getattr(event_data, "_corrupted", False)
            for event_data in event_data_containers
        ]
        self.assertEqual(corrupted_values, [False, True, True, False, False])

        # An event name that is not a string results in a generic event.
        self.assertEqual(event_data_containers[3].data_type, "kunai:event")
        self.assertEqual(event_data_containers[4].data_type, "kunai:execve")

    def testProcessWithoutData(self):
        """Tests the Process function on a generic event without data."""
        parser = jsonl_parser.JSONLParser()
        parser.EnablePlugins(["kunai"])

        json_dict = {
            "data": {},
            "info": {
                "event": {"source": "kunai", "name": "exit"},
                "utc_time": "2026-09-29T19:05:01.654481038Z",
            },
        }
        lines = [json.dumps(json_dict)]
        json_dict["data"] = None
        lines.append(json.dumps(json_dict))
        del json_dict["data"]
        lines.append(json.dumps(json_dict))

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file_path = os.path.join(temp_directory, "without_data.jsonl")

            with open(temp_file_path, "w", encoding="utf-8") as file_object:
                file_object.write("\n".join(lines))

            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=temp_file_path
            )
            storage_writer = self._ParseFileByPathSpec(path_spec, parser)

        data_values = [
            event_data.data
            for event_data in storage_writer.GetAttributeContainers("event_data")
        ]
        self.assertEqual(data_values, ["{}", None, None])


if __name__ == "__main__":
    unittest.main()
