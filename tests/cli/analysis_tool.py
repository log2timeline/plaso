#!/usr/bin/env python3
"""Tests for the analysis CLI tool."""

import collections
import unittest
from unittest import mock

from plaso.cli import analysis_tool
from plaso.containers import reports
from plaso.containers import sessions
from plaso.engine import configurations
from plaso.engine import processing_status
from plaso.storage.fake import writer as fake_writer

from tests.cli import test_lib


class AnalysisToolTest(test_lib.CLIToolTestCase):
    """Tests for the analysis CLI tool."""

    # pylint: disable=protected-access

    def testAnalyzeEvents(self):
        """Tests the _AnalyzeEvents function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = analysis_tool.AnalysisTool(output_writer=output_writer)
        test_tool._storage_file_path = "storage.plaso"
        test_tool._command_line_arguments = "psort storage.plaso"
        test_tool._debug_mode = True
        test_tool._analysis_plugins = {"tagging": mock.MagicMock()}

        session = sessions.Session()
        configuration = configurations.ProcessingConfiguration()

        with mock.patch(
            "plaso.storage.factory.StorageFactory.CreateStorageWriterForFile",
            return_value=None,
        ):
            with self.assertRaises(RuntimeError):
                test_tool._AnalyzeEvents(session, configuration)

        mock_storage_writer = mock.MagicMock()
        expected_status = processing_status.ProcessingStatus()
        expected_status.aborted = False

        mock_engine_instance = mock.MagicMock()
        mock_engine_instance.AnalyzeEvents.return_value = expected_status

        with (
            mock.patch(
                "plaso.storage.factory.StorageFactory.CreateStorageWriterForFile",
                return_value=mock_storage_writer,
            ),
            mock.patch(
                "plaso.multi_process.analysis_engine.AnalysisMultiProcessEngine",
                return_value=mock_engine_instance,
            ) as mock_engine_class,
        ):
            result_status = test_tool._AnalyzeEvents(session, configuration)

        self.assertIs(result_status, expected_status)
        mock_engine_class.assert_called_once_with(
            worker_memory_limit=None, worker_timeout=None
        )
        mock_engine_instance.SetStatusUpdateInterval.assert_called_once_with(0.5)
        mock_storage_writer.Open.assert_called_once_with(path="storage.plaso")
        mock_storage_writer.AddAttributeContainer.assert_called_once_with(session)
        mock_storage_writer.UpdateAttributeContainer.assert_called_once_with(session)
        mock_storage_writer.Close.assert_called_once_with()
        self.assertFalse(session.aborted)
        self.assertIsNotNone(session.completion_time)
        self.assertEqual(session.command_line_arguments, "psort storage.plaso")
        self.assertTrue(session.debug_mode)

    def testPrintAnalysisReportsDetails(self):
        """Tests the _PrintAnalysisReportsDetails function."""
        output_writer = test_lib.TestOutputWriter(encoding="utf-8")
        test_tool = analysis_tool.AnalysisTool(output_writer=output_writer)
        test_tool._number_of_stored_analysis_reports = 1

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            skipped_report = reports.AnalysisReport(
                plugin_name="skipped_plugin", text="Should not be printed"
            )
            storage_writer.AddAttributeContainer(skipped_report)

            text_report = reports.AnalysisReport(
                plugin_name="text_plugin", text="Report body text"
            )
            text_report.time_compiled = 1609459200000000
            text_report.event_filter = "data_type == 'fs:stat'"
            storage_writer.AddAttributeContainer(text_report)

            counter_report = reports.AnalysisReport(plugin_name="counter_plugin")
            counter_report.analysis_counter = collections.Counter(
                {"label_a": 3, "label_b": 1}
            )
            storage_writer.AddAttributeContainer(counter_report)

            test_tool._PrintAnalysisReportsDetails(storage_writer)
        finally:
            storage_writer.Close()

        output = output_writer.ReadOutput()
        self.assertNotIn("skipped_plugin", output)
        self.assertIn("Analysis report: text_plugin", output)
        self.assertIn("2021-01-01T00:00:00.000000+00:00", output)
        self.assertIn("data_type == 'fs:stat'", output)
        self.assertIn("Report body text", output)
        self.assertIn("Analysis report: counter_plugin", output)
        self.assertIn("label_a: 3", output)
        self.assertIn("label_b: 1", output)


if __name__ == "__main__":
    unittest.main()
