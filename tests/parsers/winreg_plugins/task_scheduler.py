#!/usr/bin/env python3
"""Tests for the Task Scheduler Windows Registry plugin."""

import struct
import unittest

from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import fake as dfwinreg_fake

from plaso.lib import errors
from plaso.parsers.winreg_plugins import task_scheduler

from tests.parsers.winreg_plugins import test_lib


class _TestTaskCachePluginWithReadError(task_scheduler.TaskCacheWindowsRegistryPlugin):
    """Test TaskCache plugin whose _ReadStructureFromByteStream fails."""

    # pylint: disable=unused-argument
    def _ReadStructureFromByteStream(
        self, byte_stream, file_offset, data_type_map, context=None
    ):
        """Raises ParseError to simulate corrupt DynamicInfo data."""
        raise errors.ParseError("corrupt dynamic info")


class TaskCacheWindowsRegistryPluginTest(test_lib.RegistryPluginTestCase):
    """Tests for the Task Cache key Windows Registry plugin."""

    def testFilters(self):
        """Tests the FILTERS class attribute."""
        plugin = task_scheduler.TaskCacheWindowsRegistryPlugin()

        self._AssertFiltersOnKeyPath(
            plugin,
            "HKEY_LOCAL_MACHINE\\Software",
            "Microsoft\\Windows NT\\CurrentVersion\\Schedule\\TaskCache",
        )
        self._AssertNotFiltersOnKeyPath(plugin, "HKEY_LOCAL_MACHINE\\Software", "Bogus")

    def testProcess(self):
        """Tests the Process function."""
        test_file_entry = self._GetTestFileEntry(["SOFTWARE-RunTests"])
        key_path = (
            "HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\"
            "Schedule\\TaskCache"
        )
        plugin = task_scheduler.TaskCacheWindowsRegistryPlugin()

        storage_writer = self._ParseKeyPathWithFileEntry(
            test_file_entry,
            key_path,
            plugin,
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 85)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        task_key_path = "\\".join(
            [key_path, "Tasks", "{044A6734-E90E-4F8F-B357-B2DC8AB3B5EC}"]
        )
        expected_event_values = {
            "data_type": "windows:registry:task_scheduler:task_cache:entry",
            "key_path": task_key_path,
            "last_registered_time": "2009-07-14T05:08:50.8116269+00:00",
            "last_written_time": "2011-08-15T08:54:09.0468750+00:00",
            "launch_time": None,
            "task_name": "SynchronizeTime",
            "task_identifier": "{044A6734-E90E-4F8F-B357-B2DC8AB3B5EC}",
            "unknown_time": None,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testExtractEventsEdgeCases(self):
        """Tests ExtractEvents with missing subkeys, v2 DynamicInfo, and errors."""
        plugin = task_scheduler.TaskCacheWindowsRegistryPlugin()

        # Missing Tasks or Tree subkey produces a warning.
        empty_key = dfwinreg_fake.FakeWinRegistryKey("TaskCache")
        storage_writer = self._ParseKeyWithPlugin(empty_key, plugin)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Build synthetic TaskCache key covering all remaining branches.
        task_cache_key = dfwinreg_fake.FakeWinRegistryKey("TaskCache")
        tree_key = dfwinreg_fake.FakeWinRegistryKey("Tree")
        tasks_key = dfwinreg_fake.FakeWinRegistryKey("Tasks")
        task_cache_key.AddSubkey("Tree", tree_key)
        task_cache_key.AddSubkey("Tasks", tasks_key)

        # Tree entry with unsupported Id size (!= 78 bytes).
        bad_tree_task = dfwinreg_fake.FakeWinRegistryKey("BadIdTask")
        bad_tree_task.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "Id", data=b"short", data_type=dfwinreg_definitions.REG_SZ
            )
        )
        tree_key.AddSubkey("BadIdTask", bad_tree_task)

        # Task without DynamicInfo value.
        tasks_key.AddSubkey(
            "{NO-DYNAMIC}", dfwinreg_fake.FakeWinRegistryKey("{NO-DYNAMIC}")
        )

        # Two tasks with unsupported DynamicInfo size (warning reported once).
        for guid in ("{BAD-SIZE-1}", "{BAD-SIZE-2}"):
            bad_size_key = dfwinreg_fake.FakeWinRegistryKey(guid)
            bad_size_key.AddValue(
                dfwinreg_fake.FakeWinRegistryValue(
                    "DynamicInfo",
                    data=b"\x00" * 10,
                    data_type=dfwinreg_definitions.REG_BINARY,
                )
            )
            tasks_key.AddSubkey(guid, bad_size_key)

        # Task with 36-byte DynamicInfo2 record including non-zero unknown_time.
        v2_data = struct.pack(
            "<IQQIIQ",
            3,
            132000000000000000,
            132000000010000000,
            0,
            0,
            132000000020000000,
        )
        v2_task_key = dfwinreg_fake.FakeWinRegistryKey("{V2-TASK}")
        v2_task_key.AddValue(
            dfwinreg_fake.FakeWinRegistryValue(
                "DynamicInfo",
                data=v2_data,
                data_type=dfwinreg_definitions.REG_BINARY,
            )
        )
        tasks_key.AddSubkey("{V2-TASK}", v2_task_key)

        storage_writer = self._ParseKeyWithPlugin(task_cache_key, plugin)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertIsNotNone(event_data.unknown_time)

        # DynamicInfo parse error sets corrupted=True and emits a warning.
        error_plugin = _TestTaskCachePluginWithReadError()
        storage_writer = self._ParseKeyWithPlugin(task_cache_key, error_plugin)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 3
        )
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)


if __name__ == "__main__":
    unittest.main()
