#!/usr/bin/env python3
"""Tests for the analysis CLI tool."""

import collections
import unittest

from plaso.cli import analysis_tool
from plaso.containers import reports
from plaso.containers import sessions
from plaso.engine import configurations
from plaso.engine import processing_status
from plaso.multi_process import analysis_engine as multi_analysis_engine
from plaso.storage import factory as storage_factory
from plaso.storage.fake import writer as fake_writer

from tests.cli import test_lib


class _AttributeOverride:
    """Context manager to temporarily override an attribute on an object."""

    def __init__(self, target_object, attribute_name, replacement_value):
        """Initializes an attribute override context manager.

        Args:
          target_object (object): object on which to override the attribute.
          attribute_name (str): name of the attribute to override.
          replacement_value (object): temporary value for the attribute.
        """
        super().__init__()
        self._attribute_name = attribute_name
        self._has_own_attribute = False
        self._original_value = None
        self._replacement_value = replacement_value
        self._target_object = target_object

    def __enter__(self):
        """Overrides the target attribute."""
        object_dict = getattr(self._target_object, "__dict__", None)
        self._has_own_attribute = (
            object_dict is not None and self._attribute_name in object_dict
        )
        if self._has_own_attribute:
            self._original_value = object_dict[self._attribute_name]
        else:
            self._original_value = getattr(self._target_object, self._attribute_name)

        setattr(self._target_object, self._attribute_name, self._replacement_value)

    def __exit__(self, unused_exception_type, unused_value, unused_traceback):
        """Restores the original attribute."""
        object_dict = getattr(self._target_object, "__dict__", None)
        if self._has_own_attribute or object_dict is None:
            setattr(self._target_object, self._attribute_name, self._original_value)
        else:
            delattr(self._target_object, self._attribute_name)


class _TestAnalysisEngine:
    """Fake analysis engine for testing."""

    def __init__(
        self,
        expected_status,
        analyze_error=None,
        worker_memory_limit=None,
        worker_timeout=None,
    ):
        """Initializes a test analysis engine.

        Args:
          expected_status (ProcessingStatus): status to return from AnalyzeEvents.
          analyze_error (Optional[BaseException]): exception to raise from
              AnalyzeEvents.
          worker_memory_limit (Optional[int]): worker memory limit.
          worker_timeout (Optional[float]): worker timeout.
        """
        super().__init__()
        self._analyze_error = analyze_error
        self._expected_status = expected_status
        self.status_update_intervals = []
        self.worker_memory_limit = worker_memory_limit
        self.worker_timeout = worker_timeout

    def AnalyzeEvents(self, *unused_args, **unused_kwargs):
        """Returns the configured processing status or raises an error.

        Returns:
          ProcessingStatus: configured processing status.
        """
        if self._analyze_error:
            raise self._analyze_error
        return self._expected_status

    def SetStatusUpdateInterval(self, interval):
        """Records the status update interval.

        Args:
          interval (float): status update interval.
        """
        self.status_update_intervals.append(interval)


class _TestStorageWriter(fake_writer.FakeStorageWriter):
    """Fake storage writer that records lifecycle calls."""

    def __init__(self, close_error=None, update_error=None):
        """Initializes a test storage writer.

        Args:
          close_error (Optional[Exception]): exception to raise from Close.
          update_error (Optional[Exception]): exception to raise from
              UpdateAttributeContainer.
        """
        super().__init__()
        self._close_error = close_error
        self._update_error = update_error
        self.added_containers = []
        self.close_count = 0
        self.open_paths = []
        self.updated_containers = []

    def AddAttributeContainer(self, container):
        """Adds an attribute container and records the call.

        Args:
          container (AttributeContainer): attribute container.
        """
        self.added_containers.append(container)
        super().AddAttributeContainer(container)

    def Close(self):
        """Closes the storage writer and records the call."""
        self.close_count += 1
        super().Close()
        if self._close_error:
            raise self._close_error

    # pylint: disable=arguments-differ
    def Open(self, path=None, **unused_kwargs):
        """Opens the storage writer and records the path.

        Args:
          path (Optional[str]): path to the storage file.
        """
        self.open_paths.append(path)
        super().Open()

    def UpdateAttributeContainer(self, container):
        """Updates an attribute container and records the call.

        Args:
          container (AttributeContainer): attribute container.
        """
        self.updated_containers.append(container)
        if self._update_error:
            raise self._update_error
        super().UpdateAttributeContainer(container)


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
        test_tool._analysis_plugins = {"tagging": object()}

        session = sessions.Session()
        configuration = configurations.ProcessingConfiguration()

        with _AttributeOverride(
            storage_factory.StorageFactory,
            "CreateStorageWriterForFile",
            staticmethod(lambda unused_path: None),
        ):
            with self.assertRaises(RuntimeError):
                test_tool._AnalyzeEvents(session, configuration)

        storage_writer = _TestStorageWriter()
        expected_status = processing_status.ProcessingStatus()
        expected_status.aborted = False
        created_engines = []

        def _CreateTestEngine(worker_memory_limit=None, worker_timeout=None):
            engine_instance = _TestAnalysisEngine(
                expected_status,
                worker_memory_limit=worker_memory_limit,
                worker_timeout=worker_timeout,
            )
            created_engines.append(engine_instance)
            return engine_instance

        with (
            _AttributeOverride(
                storage_factory.StorageFactory,
                "CreateStorageWriterForFile",
                staticmethod(lambda unused_path: storage_writer),
            ),
            _AttributeOverride(
                multi_analysis_engine,
                "AnalysisMultiProcessEngine",
                _CreateTestEngine,
            ),
        ):
            result_status = test_tool._AnalyzeEvents(session, configuration)

        self.assertIs(result_status, expected_status)
        self.assertEqual(len(created_engines), 1)
        engine_instance = created_engines[0]
        self.assertIsNone(engine_instance.worker_memory_limit)
        self.assertIsNone(engine_instance.worker_timeout)
        self.assertEqual(engine_instance.status_update_intervals, [0.5])
        self.assertEqual(storage_writer.open_paths, ["storage.plaso"])
        self.assertEqual(storage_writer.added_containers, [session])
        self.assertEqual(storage_writer.updated_containers, [session])
        self.assertEqual(storage_writer.close_count, 1)
        self.assertFalse(session.aborted)
        self.assertIsNotNone(session.completion_time)
        self.assertEqual(session.command_line_arguments, "psort storage.plaso")
        self.assertTrue(session.debug_mode)

        # KeyboardInterrupt is not masked by session update or close errors.
        aborted_session = sessions.Session()
        failing_writer = _TestStorageWriter(
            close_error=OSError("close failed"),
            update_error=OSError("update failed"),
        )
        with (
            _AttributeOverride(
                storage_factory.StorageFactory,
                "CreateStorageWriterForFile",
                staticmethod(lambda unused_path: failing_writer),
            ),
            _AttributeOverride(
                multi_analysis_engine,
                "AnalysisMultiProcessEngine",
                lambda worker_memory_limit=None, worker_timeout=None: (
                    _TestAnalysisEngine(
                        None,
                        analyze_error=KeyboardInterrupt(),
                        worker_memory_limit=worker_memory_limit,
                        worker_timeout=worker_timeout,
                    )
                ),
            ),
            self.assertLogs("cli", level="ERROR") as log_context,
        ):
            with self.assertRaises(KeyboardInterrupt):
                test_tool._AnalyzeEvents(aborted_session, configuration)

        self.assertTrue(aborted_session.aborted)
        self.assertEqual(failing_writer.close_count, 1)
        self.assertTrue(
            any("Unable to update session" in msg for msg in log_context.output)
        )
        self.assertTrue(
            any("Unable to close storage writer" in msg for msg in log_context.output)
        )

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
