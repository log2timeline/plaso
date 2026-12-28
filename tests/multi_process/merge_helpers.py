#!/usr/bin/env python3
"""Tests for the task merge helpers."""

import unittest

from acstore.containers import interface as containers_interface

from plaso.containers import events
from plaso.containers import reports
from plaso.multi_process import merge_helpers

from tests import test_lib as shared_test_lib


class _FakeTaskStorageReader:
    """In-memory storage reader stub for testing task merge helpers."""

    def __init__(self, containers_by_type):
        """Initializes a fake task storage reader.

        Args:
          containers_by_type (dict[str, list[AttributeContainer]]): containers
              per container type.
        """
        super().__init__()
        self._containers_by_type = containers_by_type
        self.closed = False

    def Close(self):
        """Marks the storage reader as closed."""
        self.closed = True

    def GetAttributeContainersWithStoredData(self, container_type):
        """Yields containers of the requested type and their stored data.

        Args:
          container_type (str): attribute container type.

        Yields:
          tuple[AttributeContainer, object]: attribute container and None, since
              no stored data is available.
        """
        for container in self._containers_by_type.get(container_type, []):
            yield container, None

    def GetCompressionFormat(self):
        """Returns None, since no stored data is available."""
        return


class TaskMergeHelpersTest(shared_test_lib.BaseTestCase):
    """Tests for BaseTaskMergeHelper and its subclasses."""

    def testAnalysisTaskMergeHelper(self):
        """Tests AnalysisTaskMergeHelper iteration, mappings, and Close."""
        event_tag = events.EventTag()
        analysis_report = reports.AnalysisReport(plugin_name="test_plugin")

        reader = _FakeTaskStorageReader(
            {
                events.EventTag.CONTAINER_TYPE: [event_tag],
                reports.AnalysisReport.CONTAINER_TYPE: [analysis_report],
            }
        )
        helper = merge_helpers.AnalysisTaskMergeHelper(reader, "analysis-task-1")

        self.assertEqual(helper.task_identifier, "analysis-task-1")
        self.assertFalse(helper.fully_merged)

        first = helper.GetAttributeContainer()
        self.assertIs(first, event_tag)

        second = helper.GetAttributeContainer()
        self.assertIs(second, analysis_report)

        self.assertIsNone(helper.GetAttributeContainer())
        self.assertTrue(helper.fully_merged)

        identifier = containers_interface.AttributeContainerIdentifier(
            name="event_tag", sequence_number=1
        )
        self.assertIsNone(helper.GetAttributeContainerIdentifier("key-1"))
        helper.SetAttributeContainerIdentifier("key-1", identifier)
        self.assertEqual(helper.GetAttributeContainerIdentifier("key-1"), identifier)

        helper.Close()
        self.assertTrue(reader.closed)

    def testExtractionTaskMergeHelper(self):
        """Tests ExtractionTaskMergeHelper yields containers in dependency order."""
        event_data_stream = events.EventDataStream()
        event_data = events.EventData()

        reader = _FakeTaskStorageReader(
            {
                events.EventDataStream.CONTAINER_TYPE: [event_data_stream],
                events.EventData.CONTAINER_TYPE: [event_data],
            }
        )
        helper = merge_helpers.ExtractionTaskMergeHelper(reader, "extract-task-1")

        self.assertIs(helper.GetAttributeContainer(), event_data_stream)
        self.assertIs(helper.GetAttributeContainer(), event_data)
        self.assertIsNone(helper.GetAttributeContainer())
        self.assertTrue(helper.fully_merged)

        helper.Close()
        self.assertTrue(reader.closed)


if __name__ == "__main__":
    unittest.main()
