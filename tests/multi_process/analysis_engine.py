#!/usr/bin/env python3
"""Tests for the task-based multi-process processing analysis engine."""

import collections
import contextlib
import gzip
import logging
import multiprocessing
import os
import pickle
import shutil
import time
import types
import unittest

from plaso.analysis import interface as analysis_interface
from plaso.analysis import tagging
from plaso.containers import counts
from plaso.containers import events
from plaso.containers import reports
from plaso.containers import sessions
from plaso.engine import configurations
from plaso.engine import process_info
from plaso.filters import event_filter
from plaso.lib import definitions
from plaso.lib import errors
from plaso.lib import loggers
from plaso.multi_process import analysis_engine
from plaso.multi_process import analysis_process
from plaso.multi_process import plaso_xmlrpc
from plaso.multi_process import zeromq_queue
from plaso.storage import factory as storage_factory
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib
from tests.containers import test_lib as containers_test_lib
from tests.filters import test_lib as filters_test_lib
from tests.multi_process import test_lib


@contextlib.contextmanager
def _PatchAttribute(target, attribute_name, value):
    """Temporarily replaces an attribute on a target object.

    Args:
      target (object): object whose attribute should be replaced.
      attribute_name (str): name of the attribute to replace.
      value (object): replacement value.
    """
    target_dict = getattr(target, "__dict__", None)
    if target_dict is None:
        has_original = True
        original_value = getattr(target, attribute_name)
    elif attribute_name in target_dict:
        has_original = True
        original_value = target_dict[attribute_name]
    else:
        has_original = False
        original_value = None

    setattr(target, attribute_name, value)
    try:
        yield
    finally:
        if has_original:
            setattr(target, attribute_name, original_value)
        else:
            delattr(target, attribute_name)


class _FakeAnalysisProcess(test_lib.TestProcess):
    """Fake analysis process with a no-op start method."""

    # Method names match multiprocessing.Process.
    # pylint: disable=invalid-name

    def __init__(self, name, pid):
        """Initializes a fake analysis process.

        Args:
          name (str): process name.
          pid (int): process identifier (PID).
        """
        super().__init__(name, pid)
        self.terminate_calls = 0

    def start(self):
        """Starts the fake process."""
        return

    def terminate(self):
        """Terminates the fake process."""
        self.terminate_calls += 1
        super().terminate()


class _FakeEventQueue:
    """Fake event queue for testing."""

    def __init__(self):
        """Initializes a fake event queue."""
        super().__init__()
        self.close_calls = []
        self.pushed_items = []

    def Close(self, abort=False):
        """Closes the queue.

        Args:
          abort (Optional[bool]): True if closing due to abort.
        """
        self.close_calls.append(abort)

    def PushItem(self, item, block=True):
        """Pushes an item onto the queue.

        Args:
          item (object): item to push.
          block (Optional[bool]): True if the call should block.
        """
        self.pushed_items.append((item, block))


class _FakeMergeHelper:
    """Fake task merge helper for testing."""

    def __init__(self, containers):
        """Initializes a fake task merge helper.

        Args:
          containers (list[AttributeContainer]): attribute containers to yield.
        """
        super().__init__()
        self._containers = list(containers)

    def GetAttributeContainer(self):
        """Retrieves the next attribute container.

        Returns:
          AttributeContainer: next attribute container or None if exhausted.
        """
        if not self._containers:
            return None
        return self._containers.pop(0)


class _FakeTaskStorageReader:
    """Fake task storage reader for testing."""

    def __init__(self):
        """Initializes a fake task storage reader."""
        super().__init__()
        self.closed = False

    def Close(self):
        """Closes the fake task storage reader."""
        self.closed = True


class _TestAnalysisMultiProcessEngine(analysis_engine.AnalysisMultiProcessEngine):
    """Test analysis engine with controllable lifecycle hooks."""

    # pylint: disable=abstract-method,redefined-outer-name,unused-argument

    def __init__(self):
        """Initializes a test analysis engine."""
        super().__init__()
        self.abort_kill_calls = 0
        self.abort_terminate_calls = 0
        self.analyze_events_callback = None
        self.killed_pids = []
        self.stop_analysis_processes_error = None
        self.stop_task_storage_error = None
        self.stub_stop_analysis_processes = True

    def _AbortJoin(self, timeout=None):
        """No-op _AbortJoin for testing."""
        return

    def _AbortKill(self):
        """Records _AbortKill calls."""
        self.abort_kill_calls += 1

    def _AbortTerminate(self):
        """Records _AbortTerminate calls."""
        self.abort_terminate_calls += 1

    def _AnalyzeEvents(self, storage_writer, analysis_plugins, event_filter=None):
        """Runs the configured callback or delegates to the base implementation.

        Returns:
          collections.Counter: events counter.
        """
        if self.analyze_events_callback is not None:
            return self.analyze_events_callback(
                storage_writer, analysis_plugins, event_filter=event_filter
            )
        return super()._AnalyzeEvents(
            storage_writer, analysis_plugins, event_filter=event_filter
        )

    def _KillProcess(self, pid):
        """Records killed process identifiers."""
        self.killed_pids.append(pid)

    def _StartAnalysisProcesses(self, analysis_plugins):
        """No-op _StartAnalysisProcesses for testing."""
        return

    def _StartStatusUpdateThread(self):
        """No-op _StartStatusUpdateThread for testing."""
        return

    def _StartTaskStorage(self, task_storage_format):
        """No-op _StartTaskStorage for testing."""
        return

    def _StopAnalysisProcesses(self, abort=False):
        """Raises a configured error, stubs out, or delegates to the base method."""
        if self.stop_analysis_processes_error is not None:
            raise self.stop_analysis_processes_error
        if not self.stub_stop_analysis_processes:
            super()._StopAnalysisProcesses(abort=abort)

    def _StopMonitoringProcesses(self):
        """No-op _StopMonitoringProcesses for testing."""
        return

    def _StopStatusUpdateThread(self):
        """No-op _StopStatusUpdateThread for testing."""
        return

    def _StopTaskStorage(self, task_storage_format, session_identifier, abort=False):
        """Raises a configured error or does nothing."""
        if self.stop_task_storage_error is not None:
            raise self.stop_task_storage_error


class _ToggleAbortEngine(analysis_engine.AnalysisMultiProcessEngine):
    """Engine whose _abort flag is True once then False."""

    # pylint: disable=abstract-method,unused-argument

    def __init__(self):
        """Initializes a toggle abort analysis engine."""
        super().__init__()
        self._abort_reads = 0

    @property
    def _abort(self):
        self._abort_reads += 1
        return self._abort_reads == 1

    @_abort.setter
    def _abort(self, value):
        del value

    def _CheckTaskReadyForMerge(self, task_storage_format, task):
        return True

    def _GetMergeTaskStorage(self, task_storage_format, task):
        return _FakeTaskStorageReader()

    def _MergeAttributeContainers(self, storage_writer, merge_helper):
        return 0

    def _PrepareMergeTaskStorage(self, task_storage_format, task):
        return

    def _RemoveMergeTaskStorage(self, task_storage_format, task):
        return


class _TestAnalysisProcessExitFilter:
    """Event filter for testing that waits for an analysis process to exit.

    All events match the filter. The filter waits after the first event, so that the
    remaining events are pushed to the queue of a stopped analysis process.
    """

    def __init__(self, test_engine, plugin_name):
        """Initializes an event filter for testing.

        Args:
          test_engine (AnalysisMultiProcessEngine): analysis engine.
          plugin_name (str): name of the analysis plugin whose process will exit.
        """
        super().__init__()
        self._number_of_events = 0
        self._plugin_name = plugin_name
        self._test_engine = test_engine

    # pylint: disable=protected-access,unused-argument
    def Match(self, event, event_data, event_data_stream, event_tag):
        """Determines if an event matches the filter.

        Args:
          event (EventObject): event.
          event_data (EventData): event data.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag.

        Returns:
          bool: True if the event matches the filter.
        """
        self._number_of_events += 1
        if self._number_of_events == 2:
            for _ in range(600):
                if not self._test_engine._IsAnalysisProcessAlive(self._plugin_name):
                    break
                time.sleep(0.1)

        return True


class _TestQueueTimeoutAnalysisEngine(analysis_engine.AnalysisMultiProcessEngine):
    """Analysis engine for testing with a short event queue timeout.

    Attributes:
      killed_pids (list[int]): identifiers (PIDs) of the processes to kill.
    """

    # pylint: disable=abstract-method

    _QUEUE_TIMEOUT = 20

    def __init__(self):
        """Initializes an analysis engine for testing."""
        super().__init__()
        self.killed_pids = []

    def _KillProcess(self, pid):
        """Records the process to kill, which can be the test process.

        Args:
          pid (int): process identifier (PID).
        """
        self.killed_pids.append(pid)


class TestExitingAnalysisPlugin(analysis_interface.AnalysisPlugin):
    """Analysis plugin for testing that exits its process when reporting."""

    NAME = "test_exiting"

    # pylint: disable=unused-argument
    def CompileReport(self, analysis_mediator):
        """Exits the analysis process without finalizing the task storage.

        Args:
          analysis_mediator (AnalysisMediator): mediates interactions between
              analysis plugins and other components, such as storage and dfVFS.
        """
        os._exit(1)  # pylint: disable=protected-access

    def ExamineEvent(self, analysis_mediator, event, event_data, event_data_stream):
        """Analyzes an event.

        Args:
          analysis_mediator (AnalysisMediator): mediates interactions between
              analysis plugins and other components, such as storage and dfVFS.
          event (EventObject): event.
          event_data (EventData): event data.
          event_data_stream (EventDataStream): event data stream.
        """
        return


class TestExitingOnEventAnalysisPlugin(TestExitingAnalysisPlugin):
    """Analysis plugin for testing that exits its process on the first event."""

    NAME = "test_exiting_on_event"

    def ExamineEvent(self, analysis_mediator, event, event_data, event_data_stream):
        """Exits the analysis process while events are still being pushed.

        Args:
          analysis_mediator (AnalysisMediator): mediates interactions between
              analysis plugins and other components, such as storage and dfVFS.
          event (EventObject): event.
          event_data (EventData): event data.
          event_data_stream (EventDataStream): event data stream.
        """
        os._exit(1)  # pylint: disable=protected-access


class AnalysisEngineMultiProcessEngineTest(test_lib.MultiProcessingTestCase):
    """Tests for the task-based multi-process processing analysis engine."""

    # pylint: disable=protected-access

    def _CreateTestEngine(self):
        """Creates an engine with a registered and monitored analysis process.

        The RPC client of the analysis process connects to a port without a RPC
        server, therefore querying the process status via RPC fails.

        Returns:
          tuple[AnalysisMultiProcessEngine, TestProcess]: engine and analysis
              process.
        """
        pid = os.getpid()
        process = test_lib.TestProcess("tagging", pid)

        rpc_client = plaso_xmlrpc.XMLProcessStatusRPCClient()
        rpc_client.Open("localhost", process.rpc_port.value)

        test_engine = analysis_engine.AnalysisMultiProcessEngine(worker_memory_limit=0)
        test_engine._processes_per_pid[pid] = process
        test_engine._process_information_per_pid[pid] = process_info.ProcessInfo(pid)
        test_engine._rpc_clients_per_pid[pid] = rpc_client

        return test_engine, process

    def testInternalAnalyzeEvents(self):
        """Tests the _AnalyzeEvents function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        configuration = configurations.ProcessingConfiguration()
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, temp_file)

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            test_engine._processing_configuration = configuration
            test_engine._session = session

            test_engine._storage_file_path = temp_directory
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            test_engine._StartAnalysisProcesses(analysis_plugins)

            storage_writer.Open(path=temp_file)

            try:
                events_counter = test_engine._AnalyzeEvents(
                    storage_writer, analysis_plugins
                )
            finally:
                storage_writer.Close()

            test_engine._StopAnalysisProcesses()

        self.assertIsNotNone(events_counter)
        self.assertEqual(events_counter["Events filtered"], 0)
        self.assertEqual(events_counter["Events processed"], 38)

    def testInternalCheckStatusAnalysisProcessWithRPCError(self):
        """Tests the _CheckStatusAnalysisProcess function with a RPC error."""
        test_engine, process = self._CreateTestEngine()

        test_engine._CheckStatusAnalysisProcess(process.pid)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(worker_status.status, "RPC error")
        self.assertEqual(test_engine._rpc_errors_per_pid[process.pid], 1)
        self.assertFalse(process.terminated)

    def testInternalCheckStatusAnalysisProcessWithMaximumRPCErrors(self):
        """Tests the _CheckStatusAnalysisProcess function with too many RPC errors."""
        test_engine, process = self._CreateTestEngine()
        test_engine._rpc_errors_per_pid[process.pid] = test_engine._MAXIMUM_RPC_ERRORS

        test_engine._CheckStatusAnalysisProcess(process.pid)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(worker_status.status, definitions.STATUS_INDICATOR_KILLED)
        self.assertTrue(process.terminated)

    def testInternalCheckStatusAnalysisProcessCompleted(self):
        """Tests the _CheckStatusAnalysisProcess function on a completed process."""
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        with self.assertRaises(KeyError):
            test_engine._CheckStatusAnalysisProcess(1)

        process = multiprocessing.Process(name="Worker_00")
        test_engine._processes_per_pid[1] = process
        test_engine._process_information_per_pid[1] = None
        test_engine._completed_analysis_processes.add(1)

        test_engine._CheckStatusAnalysisProcess(1)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(worker_status.identifier, "Worker_00")
        self.assertEqual(worker_status.pid, 1)
        self.assertEqual(worker_status.status, definitions.STATUS_INDICATOR_COMPLETED)
        self.assertEqual(worker_status.used_memory, 0)

        self.assertIn(1, test_engine._process_information_per_pid)

    # TODO: add test for _StartAnalysisProcesses.

    def testInternalStatusUpdateThreadMain(self):
        """Tests the _StatusUpdateThreadMain function."""
        processing_status_updates = []

        def _StatusUpdateCallback(processing_status):
            """Records the processing status and stops the status updates.

            Args:
              processing_status (ProcessingStatus): processing status.
            """
            processing_status_updates.append(processing_status)
            test_engine._status_update_active = False

        test_engine = analysis_engine.AnalysisMultiProcessEngine()
        test_engine._status_update_active = True
        test_engine._status_update_callback = _StatusUpdateCallback
        test_engine._status_update_interval = 0.01

        test_engine._StatusUpdateThreadMain()

        self.assertEqual(len(processing_status_updates), 1)

        foreman_status = processing_status_updates[0].foreman_status
        self.assertIsNotNone(foreman_status)
        self.assertEqual(foreman_status.identifier, "Main")
        self.assertEqual(foreman_status.status, definitions.STATUS_INDICATOR_IDLE)

    # TODO: add test for _StopAnalysisProcesses.

    def testAnalyzeEvents(self):
        """Tests the AnalyzeEvents function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        data_location = ""

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        configuration = configurations.ProcessingConfiguration()
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, temp_file)

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)

            try:
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 2)

                test_engine.AnalyzeEvents(
                    session,
                    storage_writer,
                    data_location,
                    analysis_plugins,
                    configuration,
                    storage_file_path=temp_directory,
                )
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 3)

            finally:
                storage_writer.Close()

    def testAnalyzeEventsWithExitingAnalysisProcess(self):
        """Tests the AnalyzeEvents function with an exiting analysis process."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        # Test that the results of another analysis plugin are still merged.
        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {
            "test_exiting": TestExitingAnalysisPlugin(),
            "tagging": analysis_plugin,
        }

        configuration = configurations.ProcessingConfiguration()
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, temp_file)

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)

            try:
                number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_warning"
                )

                test_engine.AnalyzeEvents(
                    session,
                    storage_writer,
                    "",
                    analysis_plugins,
                    configuration,
                    storage_file_path=temp_file,
                )
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 3)

                analysis_warnings = list(
                    storage_writer.GetAttributeContainers("analysis_warning")
                )
                self.assertEqual(len(analysis_warnings), number_of_warnings + 1)
                self.assertEqual(analysis_warnings[-1].plugin_name, "test_exiting")

            finally:
                storage_writer.Close()

            self.assertEqual(test_engine._event_queues, {})
            self.assertEqual(os.listdir(temp_directory), ["storage.plaso"])

    def testAnalyzeEventsWithProcessExitingOnEvent(self):
        """Tests the AnalyzeEvents function with a process that exits on an event."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        # Test that the results of another analysis plugin are still merged.
        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {
            "test_exiting_on_event": TestExitingOnEventAnalysisPlugin(),
            "tagging": analysis_plugin,
        }

        configuration = configurations.ProcessingConfiguration()
        test_engine = _TestQueueTimeoutAnalysisEngine()
        test_filter = _TestAnalysisProcessExitFilter(
            test_engine, "test_exiting_on_event"
        )

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, temp_file)

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)

            try:
                number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_warning"
                )

                test_engine.AnalyzeEvents(
                    session,
                    storage_writer,
                    "",
                    analysis_plugins,
                    configuration,
                    event_filter=test_filter,
                    storage_file_path=temp_file,
                )
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 3)

                analysis_warnings = list(
                    storage_writer.GetAttributeContainers("analysis_warning")
                )
                self.assertEqual(len(analysis_warnings), number_of_warnings + 1)
                self.assertEqual(
                    analysis_warnings[-1].plugin_name, "test_exiting_on_event"
                )

            finally:
                storage_writer.Close()

            self.assertFalse(session.aborted)
            self.assertEqual(test_engine.killed_pids, [])
            self.assertEqual(test_engine._event_queues, {})
            self.assertEqual(os.listdir(temp_directory), ["storage.plaso"])

    def testAnalyzeEventsWithCompressedLog(self):
        """Tests that analysis processes do not corrupt a compressed log file."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        data_location = ""

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        original_handlers = list(logging.root.handlers)
        for handler in original_handlers:
            logging.root.removeHandler(handler)

        with shared_test_lib.TempDirectory() as temp_directory:
            try:
                temp_file = os.path.join(temp_directory, "storage.plaso")
                shutil.copyfile(test_file_path, temp_file)

                log_file = os.path.join(temp_directory, "test.log.gz")
                loggers.ConfigureLogging(filename=log_file)

                configuration = configurations.ProcessingConfiguration()
                configuration.log_filename = log_file

                storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                    definitions.DEFAULT_STORAGE_FORMAT
                )
                storage_writer.Open(path=temp_file)

                logging.warning("before analysis")

                try:
                    test_engine.AnalyzeEvents(
                        session,
                        storage_writer,
                        data_location,
                        analysis_plugins,
                        configuration,
                        storage_file_path=temp_directory,
                    )
                finally:
                    storage_writer.Close()

                logging.warning("after analysis")

                for handler in list(logging.root.handlers):
                    logging.root.removeHandler(handler)
                    handler.close()

                with gzip.open(log_file, "rt", encoding="utf-8") as file_object:
                    log_text = file_object.read()

            finally:
                for handler in list(logging.root.handlers):
                    logging.root.removeHandler(handler)
                    handler.close()
                for handler in original_handlers:
                    logging.root.addHandler(handler)

        self.assertIn("before analysis", log_text)
        self.assertIn("after analysis", log_text)

    def testAnalyzeEventsWithoutParserCount(self):
        """Tests the AnalyzeEvents function on a storage file without counts."""
        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        data_location = ""

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        configuration = configurations.ProcessingConfiguration()
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)

            try:
                # A storage file of an extraction that generated no events has no
                # parser count attribute containers.
                storage_writer.AddAttributeContainer(session)

                has_parser_count = storage_writer.HasAttributeContainers("parser_count")
                self.assertFalse(has_parser_count)

                test_engine.AnalyzeEvents(
                    session,
                    storage_writer,
                    data_location,
                    analysis_plugins,
                    configuration,
                    storage_file_path=temp_directory,
                )
                self.assertEqual(test_engine._events_status.total_number_of_events, 0)

            finally:
                storage_writer.Close()

    def testAnalyzeEventsWithEventFilter(self):
        """Tests the AnalyzeEvents function with an event filter."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        data_location = ""

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        configuration = configurations.ProcessingConfiguration()
        test_engine = analysis_engine.AnalysisMultiProcessEngine()
        test_filter = filters_test_lib.TestEventFilter()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, temp_file)

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)

            try:
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 2)

                test_engine.AnalyzeEvents(
                    session,
                    storage_writer,
                    data_location,
                    analysis_plugins,
                    configuration,
                    event_filter=test_filter,
                    storage_file_path=temp_directory,
                )
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 3)

            finally:
                storage_writer.Close()

    def testInternalUpdateProcessingStatus(self):
        """Tests the _UpdateProcessingStatus function."""
        # The worker timeout is specified in minutes.
        test_engine = analysis_engine.AnalysisMultiProcessEngine(worker_timeout=5.0)

        process = multiprocessing.Process(name="Worker_00")
        test_engine._processes_per_pid[1] = process
        test_engine._process_information_per_pid[1] = None

        process_status = {
            "last_activity_timestamp": time.time() - 60.0,
            "processing_status": definitions.STATUS_INDICATOR_RUNNING,
        }
        test_engine._UpdateProcessingStatus(1, process_status, 0)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(worker_status.status, definitions.STATUS_INDICATOR_RUNNING)

        process_status = {
            "last_activity_timestamp": time.time() - 600.0,
            "processing_status": definitions.STATUS_INDICATOR_RUNNING,
        }
        test_engine._UpdateProcessingStatus(1, process_status, 0)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(
            worker_status.status, definitions.STATUS_INDICATOR_NOT_RESPONDING
        )

        # Empty process_status returns early without error.
        test_engine._UpdateProcessingStatus(1, None, 0)

    def testInternalAnalyzeEventsFilterLimitNoStreamAndAbort(self):
        """Tests _AnalyzeEvents with filter, limit, no stream, and abort."""
        test_events = [
            {
                "data_type": "test:event",
                "text": "skip",
                "timestamp": 1000,
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
            {
                "data_type": "test:event",
                "text": "match",
                "timestamp": 2000,
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
            {
                "data_type": "test:event",
                "text": "match",
                "timestamp": 3000,
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
        ]
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            for (
                event,
                event_data,
                _,
            ) in containers_test_lib.CreateEventsFromValues(test_events):
                storage_writer.AddAttributeContainer(event_data)
                event.SetEventDataIdentifier(event_data.GetIdentifier())
                storage_writer.AddAttributeContainer(event)

            test_filter = event_filter.EventObjectFilter()
            test_filter.CompileFilter('text is "match"')
            test_filter.limit = 1

            fake_queue = _FakeEventQueue()
            test_engine = analysis_engine.AnalysisMultiProcessEngine()
            test_engine._event_queues = {"test_plugin": fake_queue}

            events_counter = test_engine._AnalyzeEvents(
                storage_writer, {}, event_filter=test_filter
            )

            self.assertEqual(events_counter["Events filtered"], 1)
            self.assertEqual(events_counter["Events processed"], 1)

            # Test that hitting abort cleanly exits the merge loop.
            empty_writer = fake_writer.FakeStorageWriter()
            empty_writer.Open()
            try:
                toggle_engine = _ToggleAbortEngine()
                toggle_engine._event_queues = {"p1": _FakeEventQueue()}
                toggle_engine._AnalyzeEvents(empty_writer, {"p1": object()})
                self.assertEqual(toggle_engine._abort_reads, 1)

                # Test with a plugin without a process and queue, since its process
                # could not be monitored.
                test_engine = analysis_engine.AnalysisMultiProcessEngine()
                with _PatchAttribute(
                    test_engine,
                    "_CheckTaskReadyForMerge",
                    lambda unused_storage_format, unused_task: False,
                ):
                    test_engine._AnalyzeEvents(empty_writer, {"p1": object()})

                analysis_warnings = list(
                    empty_writer.GetAttributeContainers("analysis_warning")
                )
                self.assertEqual(len(analysis_warnings), 1)
                self.assertEqual(analysis_warnings[0].plugin_name, "p1")
            finally:
                empty_writer.Close()
        finally:
            storage_writer.Close()

    def testInternalAnalyzeEventsWithMultipleQueues(self):
        """Tests _AnalyzeEvents serializes an event triple once for all queues."""
        test_events = [
            {
                "data_type": "test:event",
                "text": "match",
                "timestamp": 1000,
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
        ]
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            for (
                event,
                event_data,
                _,
            ) in containers_test_lib.CreateEventsFromValues(test_events):
                storage_writer.AddAttributeContainer(event_data)
                event.SetEventDataIdentifier(event_data.GetIdentifier())
                storage_writer.AddAttributeContainer(event)

            first_queue = _FakeEventQueue()
            second_queue = _FakeEventQueue()
            test_engine = analysis_engine.AnalysisMultiProcessEngine()
            test_engine._event_queues = {
                "first_plugin": first_queue,
                "second_plugin": second_queue,
            }

            test_engine._AnalyzeEvents(storage_writer, {})
        finally:
            storage_writer.Close()

        # Each queue receives the event triple and the queue abort.
        self.assertEqual(len(first_queue.pushed_items), 2)
        self.assertEqual(len(second_queue.pushed_items), 2)

        serialized_item, _ = first_queue.pushed_items[0]
        self.assertIsInstance(serialized_item, zeromq_queue.ZeroMQSerializedItem)
        self.assertIs(second_queue.pushed_items[0][0], serialized_item)

        event_triple = pickle.loads(serialized_item.data)
        self.assertIsInstance(event_triple, events.EventTriple)
        self.assertEqual(event_triple.event.timestamp, 1000)
        self.assertEqual(event_triple.event_data.text, "match")
        self.assertIsNone(event_triple.event_data_stream)

    def testInternalCheckStatusAnalysisProcessMemoryLimit(self):
        """Tests _CheckStatusAnalysisProcess kills process exceeding memory limit."""
        test_engine, process = self._CreateTestEngine()
        test_engine._worker_memory_limit = 100
        killed_pids = []

        with (
            _PatchAttribute(
                test_engine._process_information_per_pid[process.pid],
                "GetUsedMemory",
                lambda: 500,
            ),
            _PatchAttribute(
                test_engine,
                "_QueryProcessStatus",
                lambda unused_process: {
                    "processing_status": definitions.STATUS_INDICATOR_RUNNING
                },
            ),
            _PatchAttribute(test_engine, "_KillProcess", killed_pids.append),
        ):
            test_engine._CheckStatusAnalysisProcess(process.pid)

        self.assertEqual(killed_pids, [process.pid])

    def testInternalMergeAttributeContainersWithEventTagAndReport(self):
        """Tests _MergeAttributeContainers with EventTag and AnalysisReport."""
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            event = events.EventObject()
            storage_writer.AddAttributeContainer(event)

            event_tag = events.EventTag()
            event_tag.SetEventIdentifier(event.GetIdentifier())
            event_tag.AddLabel("important")

            report = reports.AnalysisReport(plugin_name="test", text="report")

            merge_helper = _FakeMergeHelper([event_tag, report])

            test_engine = analysis_engine.AnalysisMultiProcessEngine()
            test_engine._event_labels_counter = collections.Counter()

            count = test_engine._MergeAttributeContainers(storage_writer, merge_helper)
            self.assertEqual(count, 2)
            self.assertEqual(test_engine._number_of_produced_event_tags, 1)
            self.assertEqual(test_engine._number_of_produced_analysis_reports, 1)
            self.assertEqual(test_engine._event_labels_counter["important"], 1)
            self.assertEqual(test_engine._event_labels_counter["total"], 1)
        finally:
            storage_writer.Close()

    def testInternalStartAndStopAnalysisProcessesErrors(self):
        """Tests _StartAnalysisProcesses, _StartWorkerProcess, and stop paths."""
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        # Missing plugin in _StartWorkerProcess returns None.
        self.assertIsNone(test_engine._StartWorkerProcess("missing_plugin"))

        # _StartAnalysisProcesses logs error when _StartWorkerProcess returns None.
        fake_plugin = types.SimpleNamespace(NAME="fake_plugin")
        with _PatchAttribute(
            test_engine, "_StartWorkerProcess", lambda unused_name: None
        ):
            test_engine._StartAnalysisProcesses({"fake_plugin": fake_plugin})

        # _StartWorkerProcess handles _StartMonitoringProcess raising OSError.
        test_engine._analysis_plugins = {"fake_plugin": fake_plugin}
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        fake_process = _FakeAnalysisProcess("fake_plugin", 99999)

        def _RaiseMonitorError(unused_process):
            raise OSError("monitor fail")

        try:
            with (
                _PatchAttribute(
                    analysis_process,
                    "AnalysisProcess",
                    lambda *unused_args, **unused_kwargs: fake_process,
                ),
                _PatchAttribute(
                    loggers,
                    "ConfigureLogging",
                    lambda *unused_args, **unused_kwargs: None,
                ),
                _PatchAttribute(
                    test_engine, "_StartMonitoringProcess", _RaiseMonitorError
                ),
            ):
                result = test_engine._StartWorkerProcess("fake_plugin")

            self.assertIsNone(result)
            self.assertEqual(fake_process.terminate_calls, 1)
            self.assertEqual(test_engine._event_queues, {})
        finally:
            for queue_obj in test_engine._event_queues.values():
                queue_obj.Close(abort=True)
                if queue_obj._zmq_socket:
                    queue_obj._zmq_socket.close(0)
                if queue_obj._zmq_context:
                    queue_obj._zmq_context.term()
            test_engine._event_queues.clear()

        # _StopAnalysisProcesses with abort=True and abort=False.
        for abort_flag in (True, False):
            fake_queue = _FakeEventQueue()
            stop_engine = _TestAnalysisMultiProcessEngine()
            stop_engine.stub_stop_analysis_processes = False
            stop_engine._event_queues = {"p1": fake_queue}

            stop_engine._StopAnalysisProcesses(abort=abort_flag)

            self.assertEqual(stop_engine.abort_terminate_calls, 1)
            if abort_flag:
                self.assertEqual(len(fake_queue.pushed_items), 0)
                self.assertEqual(stop_engine.abort_kill_calls, 1)
                self.assertEqual(fake_queue.close_calls, [True])
            else:
                self.assertEqual(len(fake_queue.pushed_items), 1)
                self.assertEqual(len(fake_queue.close_calls), 2)

    def testAnalyzeEventsEdgeCasesAndErrorPaths(self):
        """Tests AnalyzeEvents missing plugins, labels, QueueFull, and interrupts."""
        session = sessions.Session()
        configuration = configurations.ProcessingConfiguration()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            test_engine = _TestAnalysisMultiProcessEngine()

            # 1. Missing analysis plugins raises ValueError.
            with self.assertRaises(ValueError):
                test_engine.AnalyzeEvents(
                    session, storage_writer, "", {}, configuration
                )

            # 2. Existing and new event_label_count updated/added cleanly,
            # and parser_count without a "total" entry does not raise KeyError.
            storage_writer.AddAttributeContainer(
                counts.ParserCount(name="filestat", number_of_events=3)
            )
            existing_count = counts.EventLabelCount(
                label="existing", number_of_events=2
            )
            storage_writer.AddAttributeContainer(existing_count)

            def _PopulateLabels(*unused_args, **unused_kwargs):
                test_engine._event_labels_counter["existing"] += 3
                test_engine._event_labels_counter["new_label"] += 1
                return collections.Counter()

            test_engine.analyze_events_callback = _PopulateLabels
            test_engine.AnalyzeEvents(
                session, storage_writer, "", {"p1": object()}, configuration
            )

            label_counts = {
                container.label: container.number_of_events
                for container in storage_writer.GetAttributeContainers(
                    "event_label_count"
                )
            }
            self.assertEqual(label_counts["existing"], 5)
            self.assertEqual(label_counts["new_label"], 1)

            # 3. QueueFull -> abort_kill, _KillProcess, and _StopTaskStorage OSError.
            def _RaiseQueueFull(*unused_args, **unused_kwargs):
                raise errors.QueueFull

            test_engine = _TestAnalysisMultiProcessEngine()
            test_engine.analyze_events_callback = _RaiseQueueFull
            test_engine.stop_task_storage_error = OSError("stop storage failed")

            status = test_engine.AnalyzeEvents(
                session, storage_writer, "", {"p1": object()}, configuration
            )
            self.assertTrue(status.aborted)
            self.assertEqual(test_engine.abort_kill_calls, 1)
            self.assertEqual(test_engine.killed_pids, [os.getpid()])

            # 4. KeyboardInterrupt in _AnalyzeEvents and _StopAnalysisProcesses.
            def _RaiseKeyboardInterrupt(*unused_args, **unused_kwargs):
                raise KeyboardInterrupt

            test_engine = _TestAnalysisMultiProcessEngine()
            test_engine.analyze_events_callback = _RaiseKeyboardInterrupt
            test_engine.stop_analysis_processes_error = KeyboardInterrupt()

            with self.assertRaises(KeyboardInterrupt):
                test_engine.AnalyzeEvents(
                    session, storage_writer, "", {"p1": object()}, configuration
                )
            self.assertEqual(test_engine.abort_kill_calls, 1)
            self.assertEqual(test_engine.killed_pids, [os.getpid()])
        finally:
            storage_writer.Close()


if __name__ == "__main__":
    unittest.main()
