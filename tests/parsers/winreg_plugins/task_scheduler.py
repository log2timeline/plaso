#!/usr/bin/env python3
"""Tests for the Task Scheduler Windows Registry plugin."""

import struct
import unittest

from dfwinreg import definitions as dfwinreg_definitions
from dfwinreg import fake as dfwinreg_fake

from plaso.lib import errors
from plaso.parsers.winreg_plugins import task_scheduler

from tests.parsers.winreg_plugins import test_lib


class _TestWindowsRegistryStringValue(dfwinreg_fake.FakeWinRegistryValue):
    """Test Windows Registry value that strips the end-of-string character."""

    def GetDataAsObject(self):
        """Retrieves the data as an object.

        Returns:
          object: data as a Python type, where the end-of-string character of a string
              is removed similar to pyregf.
        """
        value_object = super().GetDataAsObject()
        if isinstance(value_object, str):
            value_object = value_object.rstrip("\x00")
        return value_object


class _TestWindowsRegistryValueWithoutData(dfwinreg_fake.FakeWinRegistryValue):
    """Test Windows Registry value whose data is None."""

    @property
    def data(self):
        """None: value data is not available."""
        return None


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

    _TASK_IDENTIFIER = "{044A6734-E90E-4F8F-B357-B2DC8AB3B5EC}"

    def _CreateTestKey(self, id_value_data, id_value_data_type):
        """Creates Registry keys and values for testing.

        Args:
          id_value_data (bytes): data of the "Id" value of the task in the Tree key,
              where None represents a value without data.
          id_value_data_type (int): data type of the "Id" value.

        Returns:
          dfwinreg.WinRegistryKey: a Windows Registry key.
        """
        registry_key = dfwinreg_fake.FakeWinRegistryKey(
            "TaskCache",
            key_path_prefix="HKEY_LOCAL_MACHINE\\Software",
            relative_key_path=(
                "Microsoft\\Windows NT\\CurrentVersion\\Schedule\\TaskCache"
            ),
        )

        tasks_key = dfwinreg_fake.FakeWinRegistryKey("Tasks")
        registry_key.AddSubkey(tasks_key.name, tasks_key)

        task_key = dfwinreg_fake.FakeWinRegistryKey(self._TASK_IDENTIFIER)
        tasks_key.AddSubkey(task_key.name, task_key)

        registry_value = dfwinreg_fake.FakeWinRegistryValue(
            "DynamicInfo",
            data=b"\x03\x00\x00\x00" + b"\x00" * 24,
            data_type=dfwinreg_definitions.REG_BINARY,
        )
        task_key.AddValue(registry_value)

        tree_key = dfwinreg_fake.FakeWinRegistryKey("Tree")
        registry_key.AddSubkey(tree_key.name, tree_key)

        tree_task_key = dfwinreg_fake.FakeWinRegistryKey("SynchronizeTime")
        tree_key.AddSubkey(tree_task_key.name, tree_task_key)

        if id_value_data is None:
            registry_value = _TestWindowsRegistryValueWithoutData(
                "Id", data_type=id_value_data_type
            )
        else:
            registry_value = _TestWindowsRegistryStringValue(
                "Id", data=id_value_data, data_type=id_value_data_type
            )
        tree_task_key.AddValue(registry_value)

        return registry_key

    def _ParseTestKey(self, id_value_data, id_value_data_type):
        """Parses a test key with the plugin.

        Args:
          id_value_data (bytes): data of the "Id" value of the task in the Tree key,
              where None represents a value without data.
          id_value_data_type (int): data type of the "Id" value.

        Returns:
          tuple[str, int]: task name of the event data and number of extraction
              warnings.
        """
        registry_key = self._CreateTestKey(id_value_data, id_value_data_type)
        plugin = task_scheduler.TaskCacheWindowsRegistryPlugin()
        storage_writer = self._ParseKeyWithPlugin(registry_key, plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        return event_data.task_name, number_of_warnings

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

    def testProcessWithIdValue(self):
        """Tests the Process function with an "Id" value that contains a GUID."""
        id_value_data = self._TASK_IDENTIFIER.encode("utf-16-le") + b"\x00\x00"
        self.assertEqual(len(id_value_data), 78)

        task_name, number_of_warnings = self._ParseTestKey(
            id_value_data, dfwinreg_definitions.REG_SZ
        )
        self.assertEqual(task_name, "SynchronizeTime")
        self.assertEqual(number_of_warnings, 0)

    def testProcessWithIdValueWithoutEndOfStringCharacter(self):
        """Tests the Process function with an "Id" value of an unexpected size."""
        # The "Id" value contains a GUID string but is 76 instead of 78 bytes in
        # size, which is expected to map the task name with a warning.
        task_name, number_of_warnings = self._ParseTestKey(
            self._TASK_IDENTIFIER.encode("utf-16-le"), dfwinreg_definitions.REG_SZ
        )
        self.assertEqual(task_name, "SynchronizeTime")
        self.assertEqual(number_of_warnings, 1)

    def testProcessWithIdValueNotContainingGUID(self):
        """Tests the Process function with an "Id" value that is not a GUID."""
        # The "Id" value is 78 bytes in size but does not contain a GUID string.
        id_value_data = "{044A6734-E90E-4F8F-B357-B2DC8AB3B5EX}".encode("utf-16-le")
        self.assertEqual(len(id_value_data), 76)

        task_name, number_of_warnings = self._ParseTestKey(
            id_value_data + b"\x00\x00", dfwinreg_definitions.REG_SZ
        )
        self.assertEqual(task_name, self._TASK_IDENTIFIER)
        self.assertEqual(number_of_warnings, 1)

        # The "Id" value is 78 bytes in size but contains a GUID string without
        # curly brackets.
        id_value_data = self._TASK_IDENTIFIER[1:-1].encode("utf-16-le")
        id_value_data += b"\x00\x00" * 3
        self.assertEqual(len(id_value_data), 78)

        task_name, number_of_warnings = self._ParseTestKey(
            id_value_data, dfwinreg_definitions.REG_SZ
        )
        self.assertEqual(task_name, self._TASK_IDENTIFIER)
        self.assertEqual(number_of_warnings, 1)

    def testProcessWithIdValueWithoutData(self):
        """Tests the Process function with an "Id" value without data."""
        for id_value_data in (None, b""):
            task_name, number_of_warnings = self._ParseTestKey(
                id_value_data, dfwinreg_definitions.REG_SZ
            )
            self.assertEqual(task_name, self._TASK_IDENTIFIER)
            self.assertEqual(number_of_warnings, 1)

    def testProcessWithIdValueNotDecodable(self):
        """Tests the Process function with an "Id" value that cannot be decoded."""
        id_value_data = self._TASK_IDENTIFIER.encode("utf-16-le")

        # The "Id" value is truncated in the middle of a character and has
        # an unpaired surrogate, respectively.
        for invalid_data in (id_value_data[:-1], id_value_data + b"\x00\xd8"):
            task_name, number_of_warnings = self._ParseTestKey(
                invalid_data, dfwinreg_definitions.REG_SZ
            )
            self.assertEqual(task_name, self._TASK_IDENTIFIER)
            self.assertEqual(number_of_warnings, 1)

    def testProcessWithIdValueNotString(self):
        """Tests the Process function with an "Id" value that is not a string."""
        # The "Id" value is 78 bytes in size but is not stored as a string.
        id_value_data = self._TASK_IDENTIFIER.encode("utf-16-le") + b"\x00\x00"
        self.assertEqual(len(id_value_data), 78)

        task_name, number_of_warnings = self._ParseTestKey(
            id_value_data, dfwinreg_definitions.REG_BINARY
        )
        self.assertEqual(task_name, self._TASK_IDENTIFIER)
        self.assertEqual(number_of_warnings, 1)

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

        # Tree entry with Id data that is not a valid UTF-16 string.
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
