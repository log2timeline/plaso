#!/usr/bin/env python3
"""Tests the multi-process processing engine."""

import collections
import contextlib
import multiprocessing
import os
import sqlite3
import time
import traceback
import types
import unittest

from acstore.containers import interface as containers_interface
from dfvfs.helpers import file_system_searcher
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.containers import artifacts
from plaso.containers import event_sources
from plaso.containers import events
from plaso.containers import sessions
from plaso.containers import tasks
from plaso.containers import warnings
from plaso.engine import configurations
from plaso.lib import definitions
from plaso.lib import errors
from plaso.lib import loggers
from plaso.multi_process import extraction_engine
from plaso.multi_process import extraction_process
from plaso.multi_process import merge_helpers
from plaso.multi_process import zeromq_queue
from plaso.storage import factory as storage_factory
from plaso.storage.fake import writer as fake_writer
from plaso.storage.sqlite import writer as sqlite_writer

from tests import test_lib as shared_test_lib


class TestFailingMergeExtractionMultiProcessEngine(
    extraction_engine.ExtractionMultiProcessEngine
):
    """Extraction multi-process engine of which every merge check fails."""

    # Number of merge checks after which the task scheduler loop is aborted,
    # so that the test fails instead of hangs when the loop does not stop.
    _MAXIMUM_NUMBER_OF_MERGE_CHECKS = 1000

    def __init__(self):
        """Initializes a test extraction multi-process engine."""
        super().__init__()
        self.number_of_merge_checks = 0

    def _MergeTaskStorage(self, storage_writer, session_identifier):
        """Merges a task storage with the session storage.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          session_identifier (str): the identifier of the session.

        Raises:
          RuntimeError: always.
        """
        self.number_of_merge_checks += 1
        if self.number_of_merge_checks >= self._MAXIMUM_NUMBER_OF_MERGE_CHECKS:
            self._abort = True

        raise RuntimeError("Unable to check task storage to merge.")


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


class _FakeExtractionMergeHelper:
    """Fake extraction task merge helper for testing."""

    def __init__(self, fully_merged=False):
        """Initializes a fake extraction task merge helper.

        Args:
          fully_merged (Optional[bool]): True if the helper is fully merged.
        """
        super().__init__()
        self._identifiers = {}
        self.closed = False
        self.fully_merged = fully_merged

    def Close(self):
        """Marks the merge helper as closed."""
        self.closed = True

    def GetAttributeContainerIdentifier(self, lookup_key):
        """Retrieves an attribute container identifier.

        Args:
          lookup_key (str): lookup key for the attribute container.

        Returns:
          AttributeContainerIdentifier: mapped identifier or None.
        """
        return self._identifiers.get(lookup_key)

    def SetAttributeContainerIdentifier(self, lookup_key, identifier):
        """Stores an attribute container identifier mapping.

        Args:
          lookup_key (str): lookup key for the attribute container.
          identifier (AttributeContainerIdentifier): mapped identifier.
        """
        self._identifiers[lookup_key] = identifier


class _FakeProcessingProfiler:
    """Fake processing profiler that records timing calls."""

    def __init__(self):
        """Initializes a fake processing profiler."""
        super().__init__()
        self.started = []
        self.stopped = []

    def StartTiming(self, name):
        """Records a StartTiming call.

        Args:
          name (str): name of the timed operation.
        """
        self.started.append(name)

    def StopTiming(self, name):
        """Records a StopTiming call.

        Args:
          name (str): name of the timed operation.
        """
        self.stopped.append(name)


class _FakeSampleProfiler:
    """Fake profiler that records Sample calls."""

    def __init__(self):
        """Initializes a fake sample profiler."""
        super().__init__()
        self.samples = []

    def Sample(self, *args):
        """Records a Sample call."""
        self.samples.append(args)


class _FakeTaskQueue:
    """Fake task queue for testing."""

    def __init__(self):
        """Initializes a fake task queue."""
        super().__init__()
        self.close_calls = []
        self.emptied = False
        self.push_error = None
        self.pushed_items = []

    def Close(self, abort=False):
        """Closes the queue.

        Args:
          abort (Optional[bool]): True if closing due to abort.
        """
        self.close_calls.append(abort)

    def Empty(self):
        """Empties the queue."""
        self.emptied = True

    def PushItem(self, item, block=True):
        """Pushes an item onto the queue.

        Args:
          item (object): item to push.
          block (Optional[bool]): True if the call should block.
        """
        if self.push_error is not None:
            raise self.push_error
        self.pushed_items.append((item, block))


class _FakeWorkerProcess:
    """Fake worker process for testing."""

    # Method name matches multiprocessing.Process.start.
    # pylint: disable=invalid-name

    def __init__(self, pid=99999):
        """Initializes a fake worker process.

        Args:
          pid (Optional[int]): process identifier.
        """
        super().__init__()
        self.pid = pid
        self.started = False

    def start(self):
        """Marks the fake worker process as started."""
        self.started = True


class TestExtractionMultiProcessEngineWithPathSpecsLimit(
    extraction_engine.ExtractionMultiProcessEngine
):
    """Multi-process extraction engine with a small path specifications limit."""

    _MAXIMUM_NUMBER_OF_PATH_SPECS_PER_TASK = 2


class TestExtractionMultiProcessEngineWithDataSizeLimit(
    extraction_engine.ExtractionMultiProcessEngine
):
    """Multi-process extraction engine with a small task data size limit."""

    _MAXIMUM_TASK_DATA_SIZE = 1


class EventSourceHeapTest(shared_test_lib.BaseTestCase):
    """Tests for the event source heap."""

    # pylint: disable=protected-access

    def testPeekEventSource(self):
        """Tests the PeekEventSource function."""
        event_source_heap = extraction_engine._EventSourceHeap()

        self.assertEqual(len(event_source_heap), 0)
        self.assertIsNone(event_source_heap.PeekEventSource())

        event_source = event_sources.EventSource()
        event_source_heap.PushEventSource(event_source)

        self.assertEqual(len(event_source_heap), 1)
        self.assertEqual(event_source_heap.PeekEventSource(), event_source)
        self.assertEqual(len(event_source_heap), 1)


class ExtractionMultiProcessEngineTest(shared_test_lib.BaseTestCase):
    """Tests for the task-based multi-process extraction engine."""

    def _ProcessSource(self, source_path_spec):
        """Tests the PreprocessSource and ProcessSource functions.

        Args:
          path_spec (dfvfs.PathSpec): path specification of the source.
        """
        test_artifacts_path = shared_test_lib.GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            maximum_number_of_tasks=100
        )
        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)

        session = sessions.Session()

        processing_configuration = configurations.ProcessingConfiguration()
        processing_configuration.data_location = shared_test_lib.DATA_PATH
        processing_configuration.parser_filter_expression = "filestat"
        processing_configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=temp_file)

            try:
                system_configurations = test_engine.PreprocessSource(
                    [source_path_spec], storage_writer
                )
                # The method is named ProcessSourceMulti because pylint 2.6.0 and later
                # gets confused about keyword arguments when ProcessSource is used.
                processing_status = test_engine.ProcessSourceMulti(
                    storage_writer,
                    session.identifier,
                    processing_configuration,
                    system_configurations,
                    [source_path_spec],
                    storage_file_path=temp_directory,
                )
                number_of_event_sources = storage_writer.GetNumberOfAttributeContainers(
                    "event_source"
                )
                event_source_locations = sorted(
                    event_source.path_spec.location
                    for event_source in storage_writer.GetAttributeContainers(
                        "event_source"
                    )
                )
                number_of_events = storage_writer.GetNumberOfAttributeContainers(
                    "event"
                )
                number_of_extraction_warnings = (
                    storage_writer.GetNumberOfAttributeContainers("extraction_warning")
                )
                number_of_recovery_warnings = (
                    storage_writer.GetNumberOfAttributeContainers("recovery_warning")
                )
                parsers_counter = collections.Counter(
                    {
                        parser_count.name: parser_count.number_of_events
                        for parser_count in storage_writer.GetAttributeContainers(
                            "parser_count"
                        )
                    }
                )

            finally:
                storage_writer.Close()

        self.assertFalse(processing_status.aborted)

        self.assertEqual(number_of_event_sources, 6)
        self.assertEqual(
            event_source_locations,
            [
                "/",
                "/a_directory",
                "/a_directory/a_file",
                "/a_directory/another_file",
                "/lost+found",
                "/passwords.txt",
            ],
        )
        self.assertEqual(number_of_events, 15)
        self.assertEqual(number_of_extraction_warnings, 0)
        self.assertEqual(number_of_recovery_warnings, 0)

        expected_parsers_counter = collections.Counter({"filestat": 15, "total": 15})
        self.assertEqual(parsers_counter, expected_parsers_counter)

    def testInternalFillEventSourceHeap(self):
        """Tests the _FillEventSourceHeap function."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()

        event_source_heap = extraction_engine._EventSourceHeap()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=temp_file)

            try:
                result = test_engine._FillEventSourceHeap(
                    storage_writer, event_source_heap, start_with_first=True
                )
                self.assertFalse(result)

                event_source = event_sources.EventSource()
                storage_writer.AddAttributeContainer(event_source)

                result = test_engine._FillEventSourceHeap(
                    storage_writer, event_source_heap, start_with_first=True
                )
                self.assertTrue(result)

                result = test_engine._FillEventSourceHeap(
                    storage_writer, event_source_heap
                )
                self.assertFalse(result)

            finally:
                storage_writer.Close()

        self.assertIsNotNone(event_source_heap.PopEventSource())
        self.assertIsNone(event_source_heap.PopEventSource())

    def testInternalGetIdleSleepTime(self):
        """Tests the _GetIdleSleepTime function."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()

        minimum_sleep_time = test_engine._IDLE_SLEEP_MINIMUM_SECONDS
        maximum_sleep_time = test_engine._IDLE_SLEEP_MAXIMUM_SECONDS

        idle_sleep_time = test_engine._GetIdleSleepTime(0.0)
        self.assertEqual(idle_sleep_time, minimum_sleep_time)

        idle_sleep_time = test_engine._GetIdleSleepTime(idle_sleep_time)
        self.assertEqual(idle_sleep_time, minimum_sleep_time * 2.0)

        for _ in range(100):
            idle_sleep_time = test_engine._GetIdleSleepTime(idle_sleep_time)
            self.assertLessEqual(idle_sleep_time, maximum_sleep_time)

        self.assertEqual(idle_sleep_time, maximum_sleep_time)

    def _CreateEventSourceHeap(self):
        """Creates an event source heap with a directory and 3 regular files.

        Returns:
          _EventSourceHeap: event source heap.
        """
        # pylint: disable=protected-access
        event_source_heap = extraction_engine._EventSourceHeap()

        test_directory_path = self._GetTestFilePath(["testdir"])
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_directory_path
        )
        event_source = event_sources.EventSource(
            file_entry_type=dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY,
            path_spec=path_spec,
        )
        event_source_heap.PushEventSource(event_source)

        for filename in ("filter_1.txt", "filter2.txt", "filter_3.txt"):
            test_file_path = self._GetTestFilePath(["testdir", filename])
            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
            )
            event_source = event_sources.EventSource(
                file_entry_type=dfvfs_definitions.FILE_ENTRY_TYPE_FILE,
                path_spec=path_spec,
            )
            event_source_heap.PushEventSource(event_source)

        return event_source_heap

    def testInternalCreateTask(self):
        """Tests the _CreateTask function."""
        # pylint: disable=protected-access
        test_directory_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_directory_path)

        session = sessions.Session()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            number_of_worker_processes=1
        )

        # A directory event source is not combined with other event sources.
        event_source_heap = self._CreateEventSourceHeap()
        event_source = event_source_heap.PopEventSource()
        task = test_engine._CreateTask(
            storage_writer,
            session.identifier,
            event_source,
            event_source_heap=event_source_heap,
        )
        self.assertIsNotNone(task)
        self.assertEqual(task.path_specs, [event_source.path_spec])
        self.assertEqual(len(event_source_heap), 3)

        # Regular file event sources are combined into a single task.
        event_source = event_source_heap.PopEventSource()
        task = test_engine._CreateTask(
            storage_writer,
            session.identifier,
            event_source,
            event_source_heap=event_source_heap,
        )
        self.assertIsNotNone(task)
        self.assertEqual(task.path_specs[0], event_source.path_spec)
        self.assertEqual(len(task.path_specs), 3)
        self.assertEqual(len(event_source_heap), 0)

        # Without an event source heap a task contains a single event source.
        event_source_heap = self._CreateEventSourceHeap()
        event_source_heap.PopEventSource()
        event_source = event_source_heap.PopEventSource()
        task = test_engine._CreateTask(storage_writer, session.identifier, event_source)
        self.assertIsNotNone(task)
        self.assertEqual(task.path_specs, [event_source.path_spec])
        self.assertEqual(len(event_source_heap), 2)

        # The number of path specifications per task is limited.
        test_engine = TestExtractionMultiProcessEngineWithPathSpecsLimit(
            number_of_worker_processes=1
        )

        event_source_heap = self._CreateEventSourceHeap()
        event_source_heap.PopEventSource()
        event_source = event_source_heap.PopEventSource()
        task = test_engine._CreateTask(
            storage_writer,
            session.identifier,
            event_source,
            event_source_heap=event_source_heap,
        )
        self.assertIsNotNone(task)
        self.assertEqual(len(task.path_specs), 2)
        self.assertEqual(len(event_source_heap), 1)

        # The size of the data of the regular files per task is limited.
        test_engine = TestExtractionMultiProcessEngineWithDataSizeLimit(
            number_of_worker_processes=1
        )

        event_source_heap = self._CreateEventSourceHeap()
        event_source_heap.PopEventSource()
        event_source = event_source_heap.PopEventSource()
        task = test_engine._CreateTask(
            storage_writer,
            session.identifier,
            event_source,
            event_source_heap=event_source_heap,
        )
        self.assertIsNotNone(task)
        self.assertEqual(task.path_specs, [event_source.path_spec])
        self.assertEqual(len(event_source_heap), 2)

        # Event sources are left in the heap for the other worker processes.
        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            number_of_worker_processes=4
        )

        event_source_heap = self._CreateEventSourceHeap()
        event_source_heap.PopEventSource()
        event_source = event_source_heap.PopEventSource()
        task = test_engine._CreateTask(
            storage_writer,
            session.identifier,
            event_source,
            event_source_heap=event_source_heap,
        )
        self.assertIsNotNone(task)
        self.assertEqual(task.path_specs, [event_source.path_spec])
        self.assertEqual(len(event_source_heap), 2)

        # No task is created for an event source that is excluded from extraction.
        test_engine._excluded_file_system_find_specs = [
            file_system_searcher.FindSpec(
                case_sensitive=False,
                location=event_source.path_spec.location,
                location_separator=os.path.sep,
            )
        ]

        task = test_engine._CreateTask(storage_writer, session.identifier, event_source)
        self.assertIsNone(task)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # No task is created for an event source that cannot be opened.
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS,
            location=os.path.join(test_directory_path, "bogus.txt"),
        )
        event_source = event_sources.EventSource(
            file_entry_type=dfvfs_definitions.FILE_ENTRY_TYPE_FILE,
            path_spec=path_spec,
        )

        task = test_engine._CreateTask(storage_writer, session.identifier, event_source)
        self.assertIsNone(task)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        # An event source that cannot be opened is not added to a task.
        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            number_of_worker_processes=1
        )

        bogus_event_source = event_source

        event_source_heap = self._CreateEventSourceHeap()
        event_source_heap.PopEventSource()
        event_source = event_source_heap.PopEventSource()

        event_source_heap = extraction_engine._EventSourceHeap()
        event_source_heap.PushEventSource(bogus_event_source)

        task = test_engine._CreateTask(
            storage_writer,
            session.identifier,
            event_source,
            event_source_heap=event_source_heap,
        )
        self.assertIsNotNone(task)
        self.assertEqual(task.path_specs, [event_source.path_spec])
        self.assertEqual(len(event_source_heap), 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

        storage_writer.Close()

    def testInternalCheckStatusWorkerProcessWithKilledWorker(self):
        """Tests the _CheckStatusWorkerProcess function with a killed worker."""
        # pylint: disable=protected-access

        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            number_of_worker_processes=1
        )

        with shared_test_lib.TempDirectory() as temp_directory:
            processing_configuration = configurations.ProcessingConfiguration()
            processing_configuration.data_location = shared_test_lib.DATA_PATH
            processing_configuration.task_storage_format = (
                definitions.STORAGE_FORMAT_SQLITE
            )
            processing_configuration.task_storage_path = temp_directory

            test_engine._processing_configuration = processing_configuration
            test_engine._system_configurations = []
            test_engine._windows_event_log_providers = []

            test_engine._task_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
                delay_open=True,
                linger_seconds=0,
                maximum_items=1,
                name="main_task_queue",
                timeout_seconds=test_engine._ZEROMQ_NO_WORKER_REQUEST_TIME_SECONDS,
            )
            test_engine._task_queue.Open()
            test_engine._task_queue_port = test_engine._task_queue.port

            try:
                process = test_engine._StartWorkerProcess("Worker_00")
                self.assertIsNotNone(process)

                pid = process.pid
                self.assertIn(pid, test_engine._process_information_per_pid)

                test_engine._KillProcess(pid)
                # A SIGKILL cannot be handled, hence join returns once the worker
                # process has been terminated.
                process.join()
                self.assertFalse(process.is_alive())

                test_engine._CheckStatusWorkerProcess(pid)

                # The killed worker process is no longer monitored and exactly one
                # replacement worker process was started.
                self.assertNotIn(pid, test_engine._process_information_per_pid)
                self.assertNotIn(pid, test_engine._rpc_clients_per_pid)
                self.assertNotIn(pid, test_engine._processes_per_pid)
                self.assertEqual(len(test_engine._processes_per_pid), 1)
                self.assertEqual(len(test_engine._process_information_per_pid), 1)
                self.assertEqual(test_engine._last_worker_number, 2)

                replacement_pid = next(iter(test_engine._process_information_per_pid))
                replacement_process = test_engine._processes_per_pid[replacement_pid]
                self.assertEqual(replacement_process.name, "Worker_01")

                workers_status_per_pid = {
                    worker_status.pid: worker_status
                    for worker_status in test_engine._processing_status.workers_status
                }
                self.assertEqual(
                    workers_status_per_pid[pid].status,
                    definitions.STATUS_INDICATOR_KILLED,
                )

                # A next status update does not start another replacement worker
                # process for the killed worker process.
                test_engine._UpdateStatus()

                self.assertEqual(len(test_engine._processes_per_pid), 1)
                self.assertEqual(len(test_engine._process_information_per_pid), 1)
                self.assertEqual(test_engine._last_worker_number, 2)

                workers_status_per_pid = {
                    worker_status.pid: worker_status
                    for worker_status in test_engine._processing_status.workers_status
                }
                self.assertNotIn(
                    workers_status_per_pid[replacement_pid].status,
                    definitions.ERROR_STATUS_INDICATORS,
                )

            finally:
                test_engine._StopMonitoringProcesses()
                test_engine._AbortKill()
                for process in test_engine._processes_per_pid.values():
                    process.join()

                test_engine._task_queue.Close(abort=True)

    def testInternalCheckStatusWorkerProcessWithoutReplacement(self):
        """Tests the _CheckStatusWorkerProcess function without replacement."""
        # pylint: disable=protected-access

        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            number_of_worker_processes=1, replace_worker_processes=False
        )

        with shared_test_lib.TempDirectory() as temp_directory:
            processing_configuration = configurations.ProcessingConfiguration()
            processing_configuration.data_location = shared_test_lib.DATA_PATH
            processing_configuration.task_storage_format = (
                definitions.STORAGE_FORMAT_SQLITE
            )
            processing_configuration.task_storage_path = temp_directory

            test_engine._processing_configuration = processing_configuration
            test_engine._system_configurations = []
            test_engine._windows_event_log_providers = []

            test_engine._task_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
                delay_open=True,
                linger_seconds=0,
                maximum_items=1,
                name="main_task_queue",
                timeout_seconds=test_engine._ZEROMQ_NO_WORKER_REQUEST_TIME_SECONDS,
            )
            test_engine._task_queue.Open()
            test_engine._task_queue_port = test_engine._task_queue.port

            try:
                process = test_engine._StartWorkerProcess("Worker_00")
                self.assertIsNotNone(process)

                pid = process.pid
                self.assertIn(pid, test_engine._process_information_per_pid)

                test_engine._KillProcess(pid)
                # A SIGKILL cannot be handled, hence join returns once the worker
                # process has been terminated.
                process.join()
                self.assertFalse(process.is_alive())

                test_engine._CheckStatusWorkerProcess(pid)

                # The killed worker process is no longer registered and no
                # replacement worker process was started.
                self.assertEqual(test_engine._process_information_per_pid, {})
                self.assertEqual(test_engine._processes_per_pid, {})
                self.assertEqual(test_engine._last_worker_number, 1)

            finally:
                test_engine._StopMonitoringProcesses()
                test_engine._AbortKill()
                for process in test_engine._processes_per_pid.values():
                    process.join()

                test_engine._task_queue.Close(abort=True)

    def testInternalMergeTaskStorageWithUnreadableTaskStorage(self):
        """Tests the _MergeTaskStorage function with an unreadable task storage."""
        # pylint: disable=protected-access
        session = sessions.Session()

        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        test_engine._task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        with shared_test_lib.TempDirectory() as temp_directory:
            test_engine._storage_file_path = os.path.join(
                temp_directory, "storage.plaso"
            )
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            task = test_engine._task_manager.CreateTask(session.identifier)
            test_engine._task_manager.UpdateTaskAsProcessingByIdentifier(
                task.identifier
            )

            # A SQLite database without plaso metadata cannot be opened for merging.
            task_storage_path = test_engine._GetProcessedStorageFilePath(task)
            database_connection = sqlite3.connect(task_storage_path)
            database_connection.execute("CREATE TABLE test (value TEXT)")
            database_connection.commit()
            database_connection.close()

            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=test_engine._storage_file_path)

            try:
                test_engine._MergeTaskStorage(storage_writer, session.identifier)
            finally:
                storage_writer.Close()

            self.assertIsNone(test_engine._merge_task)
            self.assertIsNone(test_engine._task_merge_helper)
            self.assertFalse(test_engine._task_manager.HasPendingTasks())

            merge_task_storage_path = test_engine._GetMergeTaskStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            self.assertFalse(os.path.exists(merge_task_storage_path))

            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_SQLITE, session.identifier
            )

    def testInternalMergeTaskStorageWithMissingTaskStorage(self):
        """Tests the _MergeTaskStorage function with a missing task storage."""
        # pylint: disable=protected-access
        session = sessions.Session()

        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        test_engine._task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        with shared_test_lib.TempDirectory() as temp_directory:
            test_engine._storage_file_path = os.path.join(
                temp_directory, "storage.plaso"
            )
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            task = test_engine._task_manager.CreateTask(session.identifier)
            test_engine._task_manager.UpdateTaskAsProcessingByIdentifier(
                task.identifier
            )

            # The task storage is removed after it was prepared for merging.
            task_storage_path = test_engine._GetProcessedStorageFilePath(task)
            with open(task_storage_path, "wb") as file_object:
                file_object.write(b"task storage")

            test_engine._PrepareMergeTaskStorage(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            test_engine._task_manager.UpdateTaskAsPendingMerge(task)

            os.remove(
                test_engine._GetMergeTaskStorageFilePath(
                    definitions.STORAGE_FORMAT_SQLITE, task
                )
            )

            storage_writer = fake_writer.FakeStorageWriter()
            storage_writer.Open()

            try:
                test_engine._MergeTaskStorage(storage_writer, session.identifier)
            finally:
                storage_writer.Close()

            self.assertIsNone(test_engine._merge_task)
            self.assertIsNone(test_engine._task_merge_helper)
            self.assertFalse(test_engine._task_manager.HasPendingTasks())

            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_SQLITE, session.identifier
            )

    def testInternalMergeAttributeContainers(self):
        """Tests the _MergeAttributeContainers function."""
        # pylint: disable=protected-access
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_engine = extraction_engine.ExtractionMultiProcessEngine()

        with shared_test_lib.TempDirectory() as temp_directory:
            task_storage_path = os.path.join(temp_directory, "task.plaso")
            task_storage_writer = (
                storage_factory.StorageFactory.CreateTaskStorageWriter(
                    definitions.STORAGE_FORMAT_SQLITE
                )
            )
            task_storage_writer.Open(path=task_storage_path)

            try:
                message_file = artifacts.WindowsEventLogMessageFileArtifact(
                    path="\\Windows\\System32\\test.dll"
                )
                task_storage_writer.AddAttributeContainer(message_file)

                message_table = artifacts.WindowsEventLogMessageTableArtifact(
                    language_identifier=0x00000409
                )
                message_table.SetMessageFileIdentifier(message_file.GetIdentifier())
                task_storage_writer.AddAttributeContainer(message_table)

                message_string = artifacts.WindowsEventLogMessageStringArtifact(
                    message_identifier=0xB0010001, string="A test value"
                )
                message_string.SetMessageTableIdentifier(message_table.GetIdentifier())
                task_storage_writer.AddAttributeContainer(message_string)

            finally:
                task_storage_writer.Close()

            storage_path = os.path.join(temp_directory, "storage.plaso")
            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=storage_path)

            try:
                # Add a message file and table to the session store so that the
                # identifiers of the merged containers differ from those in the
                # task store.
                storage_writer.AddAttributeContainer(
                    artifacts.WindowsEventLogMessageFileArtifact(
                        path="\\Windows\\System32\\other.dll"
                    )
                )
                storage_writer.AddAttributeContainer(
                    artifacts.WindowsEventLogMessageTableArtifact(
                        language_identifier=0x00000409
                    )
                )

                task_storage_reader = (
                    storage_factory.StorageFactory.CreateTaskStorageReader(
                        definitions.STORAGE_FORMAT_SQLITE, task, task_storage_path
                    )
                )
                merge_helper = merge_helpers.ExtractionTaskMergeHelper(
                    task_storage_reader, task.identifier
                )

                try:
                    test_engine._MergeAttributeContainers(storage_writer, merge_helper)
                finally:
                    merge_helper.Close()

                self.assertTrue(merge_helper.fully_merged)

                number_of_message_tables = (
                    storage_writer.GetNumberOfAttributeContainers(
                        "windows_eventlog_message_table"
                    )
                )
                self.assertEqual(number_of_message_tables, 2)

                number_of_message_strings = (
                    storage_writer.GetNumberOfAttributeContainers(
                        "windows_eventlog_message_string"
                    )
                )
                self.assertEqual(number_of_message_strings, 1)

                message_string = storage_writer.GetAttributeContainerByIndex(
                    "windows_eventlog_message_string", 0
                )
                message_table = storage_writer.GetAttributeContainerByIdentifier(
                    "windows_eventlog_message_table",
                    message_string.GetMessageTableIdentifier(),
                )
                self.assertIsNotNone(message_table)

                message_file = storage_writer.GetAttributeContainerByIdentifier(
                    "windows_eventlog_message_file",
                    message_table.GetMessageFileIdentifier(),
                )
                self.assertIsNotNone(message_file)
                self.assertEqual(message_file.path, "\\Windows\\System32\\test.dll")

            finally:
                storage_writer.Close()

    def _MergeTaskStorageWithInvalidTaskStorage(self, task_storage_data):
        """Merges an invalid task storage with the _MergeTaskStorage function.

        Args:
          task_storage_data (bytes): data of the invalid task storage file.
        """
        # pylint: disable=protected-access
        session = sessions.Session()

        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        test_engine._task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        with shared_test_lib.TempDirectory() as temp_directory:
            test_engine._storage_file_path = os.path.join(
                temp_directory, "storage.plaso"
            )
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            task = test_engine._task_manager.CreateTask(session.identifier)
            test_engine._task_manager.UpdateTaskAsProcessingByIdentifier(
                task.identifier
            )

            task_storage_path = test_engine._GetProcessedStorageFilePath(task)
            with open(task_storage_path, "wb") as file_object:
                file_object.write(task_storage_data)

            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=test_engine._storage_file_path)

            try:
                test_engine._MergeTaskStorage(storage_writer, session.identifier)
            finally:
                storage_writer.Close()

            self.assertIsNone(test_engine._merge_task)
            self.assertIsNone(test_engine._task_merge_helper)
            self.assertFalse(test_engine._task_manager.HasPendingTasks())

            self.assertFalse(os.path.exists(task_storage_path))

            merge_task_storage_path = test_engine._GetMergeTaskStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            self.assertFalse(os.path.exists(merge_task_storage_path))

            # Stopping the task storage without abort fails if a task storage file
            # was left behind.
            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_SQLITE, session.identifier
            )

    def testInternalMergeTaskStorageWithEmptyTaskStorage(self):
        """Tests the _MergeTaskStorage function with an empty task storage."""
        self._MergeTaskStorageWithInvalidTaskStorage(b"")

    def testInternalMergeTaskStorageWithNonSQLiteTaskStorage(self):
        """Tests the _MergeTaskStorage function with a non-SQLite task storage."""
        self._MergeTaskStorageWithInvalidTaskStorage(
            b"This is not a SQLite database file.\n" * 4
        )

    def testInternalMergeTaskStorageWithLocalSources(self):
        """Tests _MergeTaskStorage merges locally processed sources from tasks."""
        # pylint: disable=protected-access
        session = sessions.Session()

        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        test_engine._task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        with shared_test_lib.TempDirectory() as temp_directory:
            test_engine._storage_file_path = os.path.join(
                temp_directory, "storage.plaso"
            )
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            task = test_engine._task_manager.CreateTask(session.identifier)
            task.file_entry_type = dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY
            test_engine._task_manager.UpdateTaskAsProcessingByIdentifier(
                task.identifier
            )

            local_path_specs = [
                path_spec_factory.Factory.NewPathSpec(
                    dfvfs_definitions.TYPE_INDICATOR_OS, location="/dir1"
                ),
                path_spec_factory.Factory.NewPathSpec(
                    dfvfs_definitions.TYPE_INDICATOR_OS, location="/dir2"
                ),
            ]
            file_path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location="/test.txt"
            )

            task_storage_path = test_engine._GetProcessedStorageFilePath(task)
            task_storage_writer = sqlite_writer.SQLiteStorageWriter()
            task_storage_writer.Open(path=task_storage_path)
            try:
                task.local_directory_path_specs = local_path_specs
                task_storage_writer.AddAttributeContainer(task)

                event_source = event_sources.EventSource(
                    file_entry_type=dfvfs_definitions.FILE_ENTRY_TYPE_FILE,
                    path_spec=file_path_spec,
                )
                task_storage_writer.AddAttributeContainer(event_source)
            finally:
                task_storage_writer.Close()

            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=test_engine._storage_file_path)
            try:
                test_engine._MergeTaskStorage(storage_writer, session.identifier)

                stored_event_sources = list(
                    storage_writer.GetAttributeContainers("event_source")
                )
                self.assertEqual(
                    [
                        (
                            stored_event_source.file_entry_type,
                            stored_event_source.path_spec,
                        )
                        for stored_event_source in stored_event_sources
                    ],
                    [
                        (
                            dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY,
                            local_path_specs[0],
                        ),
                        (
                            dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY,
                            local_path_specs[1],
                        ),
                        (dfvfs_definitions.FILE_ENTRY_TYPE_FILE, file_path_spec),
                    ],
                )

                # Locally processed directory event sources are stored, but not
                # re-queued onto the event source heap for processing.
                event_source_heap = extraction_engine._EventSourceHeap()
                has_added = test_engine._FillEventSourceHeap(
                    storage_writer, event_source_heap, start_with_first=True
                )
                self.assertTrue(has_added)
                self.assertEqual(len(event_source_heap), 1)
                queued_event_source = event_source_heap.PopEventSource()
                self.assertEqual(queued_event_source.path_spec, file_path_spec)
                self.assertEqual(test_engine._processed_event_source_identifiers, set())
            finally:
                storage_writer.Close()

            self.assertEqual(test_engine._number_of_produced_sources, 3)
            self.assertEqual(test_engine._number_of_consumed_sources, 2)

            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_SQLITE, session.identifier
            )

    def testInternalProcessEventSourcesWithFailedTask(self):
        """Tests the _ProcessEventSources function with a failed task."""
        # pylint: disable=protected-access

        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_task_manager = test_engine._task_manager

        session = sessions.Session()

        processing_configuration = configurations.ProcessingConfiguration()
        processing_configuration.data_location = shared_test_lib.DATA_PATH
        processing_configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        test_engine._processing_configuration = processing_configuration
        test_engine._task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        completed_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/completed"
        )
        failed_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/failed"
        )

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            test_engine._storage_file_path = temp_file
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            # A task that a worker completed, stored as a worker would store it.
            completed_task = test_task_manager.CreateTask(
                session.identifier, storage_format=definitions.STORAGE_FORMAT_SQLITE
            )
            completed_task.path_specs = [completed_path_spec]
            test_task_manager.UpdateTaskAsProcessingByIdentifier(
                completed_task.identifier
            )

            task_storage_writer = (
                storage_factory.StorageFactory.CreateTaskStorageWriter(
                    definitions.STORAGE_FORMAT_SQLITE
                )
            )
            task_storage_writer.Open(
                path=test_engine._GetProcessedStorageFilePath(completed_task),
                session_identifier=session.identifier,
                task_identifier=completed_task.identifier,
            )
            try:
                task_storage_writer.AddAttributeContainer(completed_task)
                warning = warnings.ExtractionWarning(
                    message="Completed task warning", path_spec=completed_path_spec
                )
                task_storage_writer.AddAttributeContainer(warning)
            finally:
                task_storage_writer.Close()

            # A task that never completes, since the worker processing it, and the
            # workers processing its retries, stop reporting.
            failed_task = test_task_manager.CreateTask(
                session.identifier, storage_format=definitions.STORAGE_FORMAT_SQLITE
            )
            failed_task.path_specs = [failed_path_spec]
            test_task_manager.UpdateTaskAsProcessingByIdentifier(failed_task.identifier)
            failed_task.last_processing_time -= (
                2
                * test_task_manager._TASK_INACTIVE_TIME
                * definitions.MICROSECONDS_PER_SECOND
            )
            self.assertTrue(test_task_manager.HasPendingTasks())

            number_of_retries = 0
            retry_task = test_task_manager.CreateRetryTask()
            while retry_task and number_of_retries < 100:
                number_of_retries += 1
                test_task_manager._AbandonQueuedTasks()
                retry_task = test_task_manager.CreateRetryTask()

            self.assertEqual(
                number_of_retries, test_task_manager._MAXIMUM_NUMBER_OF_RETRIES
            )

            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=temp_file)

            try:
                test_engine._ProcessEventSources(storage_writer, session.identifier)

                extraction_warnings = list(
                    storage_writer.GetAttributeContainers("extraction_warning")
                )
            finally:
                storage_writer.Close()

            processed_task_storage_files = os.listdir(
                test_engine._processed_task_storage_path
            )
            merge_task_storage_files = os.listdir(test_engine._merge_task_storage_path)
            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_SQLITE, session.identifier, abort=True
            )

        self.assertEqual(test_engine._status, definitions.STATUS_INDICATOR_IDLE)
        self.assertFalse(test_task_manager.HasPendingTasks())

        tasks_status = test_task_manager.GetStatusInformation()
        self.assertEqual(tasks_status.number_of_abandoned_tasks, 4)
        self.assertEqual(tasks_status.number_of_queued_tasks, 0)
        self.assertEqual(tasks_status.number_of_tasks_pending_merge, 0)
        self.assertEqual(tasks_status.number_of_tasks_processing, 0)

        # The task storage of the completed task was merged and removed.
        self.assertEqual(processed_task_storage_files, [])
        self.assertEqual(merge_task_storage_files, [])

        # The failed task is reported once, after the completed task was merged.
        warnings_per_message = {
            warning.message: warning.path_spec for warning in extraction_warnings
        }
        self.assertEqual(len(extraction_warnings), 2)
        self.assertEqual(
            warnings_per_message,
            {
                "Completed task warning": completed_path_spec,
                "Worker failed to process path specification": failed_path_spec,
            },
        )
        self.assertEqual(
            test_engine._processing_status.error_path_specs, [failed_path_spec]
        )

    def testInternalProcessEventSourcesWithoutPathSpecification(self):
        """Tests the _ProcessEventSources function without a path specification."""
        # pylint: disable=protected-access
        session = sessions.Session()

        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        test_engine._task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        with shared_test_lib.TempDirectory() as temp_directory:
            test_engine._storage_file_path = os.path.join(
                temp_directory, "storage.plaso"
            )
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=test_engine._storage_file_path)

            try:
                # An event source without a path specification causes the creation
                # of the task to fail, which is handled by the catch all.
                event_source = event_sources.EventSource()
                storage_writer.AddAttributeContainer(event_source)

                test_engine._ProcessEventSources(storage_writer, session.identifier)

                extraction_warnings = list(
                    storage_writer.GetAttributeContainers("extraction_warning")
                )

            finally:
                storage_writer.Close()

            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_SQLITE, session.identifier
            )

        self.assertEqual(len(extraction_warnings), 1)
        self.assertIsNone(extraction_warnings[0].path_spec)
        self.assertTrue(
            extraction_warnings[0].message.startswith(
                "unable to process path specification with error: "
            )
        )
        self.assertEqual(test_engine._processing_status.error_path_specs, [])

    def testInternalUpdateProcessingStatus(self):
        """Tests the _UpdateProcessingStatus function."""
        # pylint: disable=protected-access

        # The worker timeout is specified in minutes.
        test_engine = extraction_engine.ExtractionMultiProcessEngine(worker_timeout=5.0)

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

    def _ProcessEventSourcesWithRepeatingError(
        self, test_engine, fail_add_container=False
    ):
        """Processes event sources with an error that repeats on every iteration.

        Args:
          test_engine (TestFailingMergeExtractionMultiProcessEngine): test
              extraction multi-process engine.
          fail_add_container (Optional[bool]): True if adding attribute containers
              to the storage writer should fail.

        Returns:
          int: number of extraction warnings.
        """
        # pylint: disable=protected-access
        session = sessions.Session()

        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        test_engine._task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        with shared_test_lib.TempDirectory() as temp_directory:
            test_engine._storage_file_path = os.path.join(
                temp_directory, "storage.plaso"
            )
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=test_engine._storage_file_path)

            try:
                if fail_add_container:

                    def _RaiseAddContainerError(unused_container):
                        raise RuntimeError("Unable to produce extraction warning.")

                    with _PatchAttribute(
                        storage_writer,
                        "AddAttributeContainer",
                        _RaiseAddContainerError,
                    ):
                        test_engine._ProcessEventSources(
                            storage_writer, session.identifier
                        )
                else:
                    test_engine._ProcessEventSources(storage_writer, session.identifier)

                number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                    "extraction_warning"
                )

            finally:
                storage_writer.Close()

            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_SQLITE, session.identifier, abort=True
            )

        return number_of_warnings

    def testInternalProcessEventSourcesWithRepeatingError(self):
        """Tests the _ProcessEventSources function with a repeating error."""
        # pylint: disable=protected-access
        test_engine = TestFailingMergeExtractionMultiProcessEngine()

        statuses = []
        test_engine._status_update_callback = lambda status: statuses.append(
            status.aborted
        )

        number_of_warnings = self._ProcessEventSourcesWithRepeatingError(test_engine)

        maximum_number_of_errors = test_engine._MAXIMUM_NUMBER_OF_CONSECUTIVE_ERRORS
        self.assertEqual(test_engine.number_of_merge_checks, maximum_number_of_errors)
        self.assertEqual(number_of_warnings, maximum_number_of_errors)
        self.assertEqual(test_engine._processing_status.error_path_specs, [])
        self.assertTrue(test_engine._abort)
        self.assertTrue(test_engine._processing_status.aborted)
        self.assertEqual(statuses, [True])

    def testInternalProcessEventSourcesWithRepeatingWarningError(self):
        """Tests the _ProcessEventSources function with a failing warning."""
        # pylint: disable=protected-access
        test_engine = TestFailingMergeExtractionMultiProcessEngine()

        number_of_warnings = self._ProcessEventSourcesWithRepeatingError(
            test_engine, fail_add_container=True
        )

        maximum_number_of_errors = test_engine._MAXIMUM_NUMBER_OF_CONSECUTIVE_ERRORS
        self.assertEqual(test_engine.number_of_merge_checks, maximum_number_of_errors)
        self.assertEqual(number_of_warnings, 0)
        self.assertTrue(test_engine._abort)
        self.assertTrue(test_engine._processing_status.aborted)

    def testInternalProcessEventSourcesWithFailedTaskWarningError(self):
        """Tests the _ProcessEventSources function with a failing task warning."""
        # pylint: disable=protected-access
        test_engine = TestFailingMergeExtractionMultiProcessEngine()

        failed_task = tasks.Task()
        failed_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/failed"
        )
        failed_task.path_specs = [failed_path_spec]
        with _PatchAttribute(
            test_engine._task_manager, "GetFailedTasks", lambda: [failed_task]
        ):
            number_of_warnings = self._ProcessEventSourcesWithRepeatingError(
                test_engine, fail_add_container=True
            )

        self.assertEqual(number_of_warnings, 0)
        self.assertEqual(
            test_engine._processing_status.error_path_specs, [failed_path_spec]
        )
        self.assertTrue(test_engine._abort)
        self.assertEqual(test_engine._status, definitions.STATUS_INDICATOR_IDLE)

    def _ProcessEventSourcesWithoutWorkers(
        self, test_engine, merge_results, number_of_pending_checks
    ):
        """Processes event sources without worker processes.

        Args:
          test_engine (ExtractionMultiProcessEngine): engine to test.
          merge_results (list[bool]): results of the consecutive checks for task
              storage to merge.
          number_of_pending_checks (int): number of checks for which there are
              pending tasks.

        Returns:
          int: number of checks for task storage to merge.
        """
        # pylint: disable=protected-access
        number_of_merge_checks = 0

        def _MergeTaskStorage(unused_writer, unused_session):
            nonlocal number_of_merge_checks
            number_of_merge_checks += 1
            return number_of_merge_checks <= len(merge_results) and (
                merge_results[number_of_merge_checks - 1]
            )

        session = sessions.Session()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            with (
                _PatchAttribute(test_engine, "_MergeTaskStorage", _MergeTaskStorage),
                _PatchAttribute(
                    test_engine._task_manager,
                    "HasPendingTasks",
                    lambda: number_of_merge_checks <= number_of_pending_checks,
                ),
                _PatchAttribute(time, "sleep", lambda unused_seconds: None),
            ):
                test_engine._ProcessEventSources(storage_writer, session.identifier)
        finally:
            storage_writer.Close()

        return number_of_merge_checks

    def testInternalProcessEventSourcesWithoutWorkers(self):
        """Tests the _ProcessEventSources function without worker processes."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            replace_worker_processes=False
        )
        statuses = []
        test_engine._status_update_callback = lambda status: statuses.append(
            status.aborted
        )

        # The remaining results are merged before processing is aborted.
        number_of_merge_checks = self._ProcessEventSourcesWithoutWorkers(
            test_engine, [True, True], 5
        )
        self.assertEqual(number_of_merge_checks, 3)
        self.assertTrue(test_engine._abort)
        self.assertTrue(test_engine._processing_status.aborted)
        self.assertEqual(statuses, [True])

        # Test when there is nothing left to process.
        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            replace_worker_processes=False
        )
        number_of_merge_checks = self._ProcessEventSourcesWithoutWorkers(
            test_engine, [True, False], 1
        )
        self.assertEqual(number_of_merge_checks, 2)
        self.assertFalse(test_engine._abort)
        self.assertFalse(test_engine._processing_status.aborted)

        # Test with a worker process left.
        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            replace_worker_processes=False
        )
        test_engine._processes_per_pid[99999] = _FakeWorkerProcess()

        number_of_merge_checks = self._ProcessEventSourcesWithoutWorkers(
            test_engine, [], 5
        )
        self.assertEqual(number_of_merge_checks, 6)
        self.assertFalse(test_engine._abort)

        # Test with replacement of worker processes.
        test_engine = extraction_engine.ExtractionMultiProcessEngine()

        number_of_merge_checks = self._ProcessEventSourcesWithoutWorkers(
            test_engine, [], 5
        )
        self.assertEqual(number_of_merge_checks, 6)
        self.assertFalse(test_engine._abort)

    def testInternalProcessEventSourcesResetsConsecutiveErrors(self):
        """Tests that _ProcessEventSources resets the error counter after success."""
        # pylint: disable=protected-access
        session = sessions.Session()
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        merge_calls = 0

        def _AlternatingMergeTaskStorage(unused_writer, unused_session):
            nonlocal merge_calls
            merge_calls += 1
            if merge_calls in (1, 3):
                raise RuntimeError("transient merge error")
            return False

        try:
            with (
                _PatchAttribute(
                    test_engine, "_MAXIMUM_NUMBER_OF_CONSECUTIVE_ERRORS", 2
                ),
                _PatchAttribute(
                    test_engine, "_MergeTaskStorage", _AlternatingMergeTaskStorage
                ),
                _PatchAttribute(
                    test_engine._task_manager,
                    "HasPendingTasks",
                    lambda: merge_calls < 4,
                ),
                _PatchAttribute(time, "sleep", lambda unused_seconds: None),
            ):
                test_engine._ProcessEventSources(storage_writer, session.identifier)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
        finally:
            storage_writer.Close()

        self.assertEqual(merge_calls, 4)
        self.assertEqual(number_of_warnings, 2)
        self.assertFalse(test_engine._abort)
        self.assertFalse(test_engine._processing_status.aborted)

    def testInternalProduceExtractionWarning(self):
        """Tests the _ProduceExtractionWarning function."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/failed"
        )

        # Adding the warning fails since the storage writer is not open.
        storage_writer = sqlite_writer.SQLiteStorageWriter()
        test_engine._ProduceExtractionWarning(storage_writer, "test warning", path_spec)

        self.assertEqual(test_engine._processing_status.error_path_specs, [path_spec])

    def testProcessSource(self):
        """Tests the PreprocessSource and ProcessSource functions."""
        test_file_path = self._GetTestFilePath(["ímynd.dd"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_EXT, location="/", parent=os_path_spec
        )
        self._ProcessSource(source_path_spec)

    def testProcessSourceWithKilledWorkerWithoutReplacement(self):
        """Tests the ProcessSourceMulti function when the last worker is killed."""
        # pylint: disable=protected-access
        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        test_artifacts_path = shared_test_lib.GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            number_of_worker_processes=1, replace_worker_processes=False
        )
        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)

        # Limit the time the test takes if processing is not aborted.
        test_engine._task_manager._TASK_INACTIVE_TIME = 5

        start_worker_process = test_engine._StartWorkerProcess

        def _StartAndKillWorkerProcess(process_name):
            process = start_worker_process(process_name)
            test_engine._KillProcess(process.pid)
            process.join()
            return process

        session = sessions.Session()

        processing_configuration = configurations.ProcessingConfiguration()
        processing_configuration.data_location = shared_test_lib.DATA_PATH
        processing_configuration.parser_filter_expression = "filestat"
        processing_configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            storage_writer = sqlite_writer.SQLiteStorageWriter()
            storage_writer.Open(path=temp_file)

            try:
                with _PatchAttribute(
                    test_engine, "_StartWorkerProcess", _StartAndKillWorkerProcess
                ):
                    processing_status = test_engine.ProcessSourceMulti(
                        storage_writer,
                        session.identifier,
                        processing_configuration,
                        [],
                        [source_path_spec],
                        storage_file_path=temp_directory,
                    )
            finally:
                storage_writer.Close()

            # The task storage is removed and the storage file can be read.
            self.assertEqual(os.listdir(temp_directory), ["storage.plaso"])

            storage_reader = storage_factory.StorageFactory.CreateStorageReaderForFile(
                temp_file
            )
            try:
                self.assertTrue(storage_reader.HasAttributeContainers("event_source"))
            finally:
                storage_reader.Close()

        self.assertTrue(processing_status.aborted)
        self.assertEqual(
            processing_status.foreman_status.status,
            definitions.STATUS_INDICATOR_ABORTED,
        )

    def testProcessSourceWithTsk(self):
        """Tests the PreprocessSource and ProcessSource functions."""
        # Testing with TSK helps catch potential issues with TSKTime.
        test_file_path = self._GetTestFilePath(["ímynd.dd"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=os_path_spec
        )
        self._ProcessSource(source_path_spec)

    def testInitWorkerCountEdgeCases(self):
        """Tests __init__ worker count calculation edge cases."""
        # pylint: disable=protected-access
        with _PatchAttribute(multiprocessing, "cpu_count", lambda: 2):
            test_engine = extraction_engine.ExtractionMultiProcessEngine(
                number_of_worker_processes=0
            )
            self.assertEqual(
                test_engine._number_of_worker_processes,
                test_engine._WORKER_PROCESSES_MINIMUM,
            )

        with _PatchAttribute(multiprocessing, "cpu_count", lambda: 200):
            test_engine = extraction_engine.ExtractionMultiProcessEngine(
                number_of_worker_processes=0
            )
            self.assertEqual(
                test_engine._number_of_worker_processes,
                test_engine._WORKER_PROCESSES_MAXIMUM,
            )

        def _RaiseNotImplementedError():
            raise NotImplementedError

        with _PatchAttribute(multiprocessing, "cpu_count", _RaiseNotImplementedError):
            test_engine = extraction_engine.ExtractionMultiProcessEngine(
                number_of_worker_processes=0
            )
            self.assertEqual(
                test_engine._number_of_worker_processes,
                test_engine._WORKER_PROCESSES_MINIMUM,
            )

    def testCacheFileSystem(self):
        """Tests the _CacheFileSystem function."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        fs1, fs2, fs3, fs4 = object(), object(), object(), object()

        test_engine._CacheFileSystem(fs1)
        test_engine._CacheFileSystem(fs2)
        test_engine._CacheFileSystem(fs3)
        self.assertEqual(test_engine._file_system_cache, [fs1, fs2, fs3])

        test_engine._CacheFileSystem(fs1)
        self.assertEqual(test_engine._file_system_cache, [fs2, fs3, fs1])

        test_engine._CacheFileSystem(fs4)
        self.assertEqual(test_engine._file_system_cache, [fs3, fs1, fs4])

    def testInternalCollectInitialEventSourcesEdgeCases(self):
        """Tests _CollectInitialEventSources abort, exclusion, callback, errors."""
        # pylint: disable=protected-access
        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            # 1. Outer abort.
            test_engine = extraction_engine.ExtractionMultiProcessEngine()
            test_engine._abort = True
            test_engine._CollectInitialEventSources(storage_writer, [path_spec])
            self.assertEqual(test_engine._number_of_produced_sources, 0)

            # 2. Inner abort.
            test_engine = extraction_engine.ExtractionMultiProcessEngine()

            def _AbortGen(*unused_args, **unused_kwargs):
                test_engine._abort = True
                yield path_spec

            with _PatchAttribute(
                test_engine._path_spec_extractor, "ExtractPathSpecs", _AbortGen
            ):
                test_engine._CollectInitialEventSources(storage_writer, [path_spec])
            self.assertEqual(test_engine._number_of_produced_sources, 0)

            # 3. Excluded path spec.
            test_engine = extraction_engine.ExtractionMultiProcessEngine()
            with _PatchAttribute(
                test_engine,
                "_CheckExcludedPathSpec",
                lambda unused_fs, unused_ps: True,
            ):
                test_engine._CollectInitialEventSources(storage_writer, [path_spec])
            self.assertEqual(test_engine._number_of_produced_sources, 0)

            # 4. Normal collection invokes status_update_callback.
            statuses = []
            test_engine = extraction_engine.ExtractionMultiProcessEngine(
                status_update_callback=statuses.append
            )
            test_engine._CollectInitialEventSources(storage_writer, [path_spec])
            self.assertEqual(test_engine._number_of_produced_sources, 1)
            self.assertEqual(len(statuses), 1)

            # 5. KeyboardInterrupt sets abort and calls callback.
            statuses = []
            test_engine = extraction_engine.ExtractionMultiProcessEngine(
                status_update_callback=statuses.append
            )

            def _RaiseKeyboardInterrupt(*unused_args, **unused_kwargs):
                raise KeyboardInterrupt

            with _PatchAttribute(
                path_spec_resolver.Resolver,
                "OpenFileSystem",
                staticmethod(_RaiseKeyboardInterrupt),
            ):
                test_engine._CollectInitialEventSources(storage_writer, [path_spec])
            self.assertTrue(test_engine._abort)
            self.assertTrue(test_engine._processing_status.aborted)
            self.assertEqual(len(statuses), 1)

            # 6. Generic Exception produces extraction warning.
            test_engine = extraction_engine.ExtractionMultiProcessEngine()

            def _RaiseRuntimeError(*unused_args, **unused_kwargs):
                raise RuntimeError("boom")

            with _PatchAttribute(
                path_spec_resolver.Resolver,
                "OpenFileSystem",
                staticmethod(_RaiseRuntimeError),
            ):
                test_engine._CollectInitialEventSources(storage_writer, [path_spec])
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
            )
        finally:
            storage_writer.Close()

    def testInternalFillEventSourceHeapProfilerAndFull(self):
        """Tests _FillEventSourceHeap with profiler and full heap."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        processing_profiler = _FakeProcessingProfiler()
        test_engine._processing_profiler = processing_profiler

        event_source_heap = extraction_engine._EventSourceHeap(
            maximum_number_of_items=1
        )
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            storage_writer.AddAttributeContainer(event_sources.EventSource())
            storage_writer.AddAttributeContainer(event_sources.EventSource())

            result = test_engine._FillEventSourceHeap(
                storage_writer, event_source_heap, start_with_first=True
            )
            self.assertTrue(result)
            self.assertTrue(event_source_heap.IsFull())
            self.assertGreater(len(processing_profiler.started), 0)
        finally:
            storage_writer.Close()

    def testInternalMergeAttributeContainerEdgeCases(self):
        """Tests _MergeAttributeContainer missing stream and Windows EventLog types."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        merge_helper = _FakeExtractionMergeHelper()
        empty_merge_helper = _FakeExtractionMergeHelper()

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            # 1. EventData with missing event_data_stream lookup key -> skipped.
            event_data = events.EventData()
            stream = events.EventDataStream()
            event_data.SetEventDataStreamIdentifier(stream.GetIdentifier())
            test_engine._MergeAttributeContainer(
                storage_writer, empty_merge_helper, event_data
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("event_data"), 0
            )

            # 2. windows_eventlog_message_file stored and mapped in merge_helper.
            message_file = artifacts.WindowsEventLogMessageFileArtifact(
                path="\\Windows\\System32\\test.dll"
            )
            original_file_identifier = message_file.GetIdentifier()
            original_file_key = original_file_identifier.CopyToString()
            test_engine._MergeAttributeContainer(
                storage_writer, merge_helper, message_file
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers(
                    "windows_eventlog_message_file"
                ),
                1,
            )
            self.assertEqual(
                merge_helper.GetAttributeContainerIdentifier(original_file_key),
                message_file.GetIdentifier(),
            )

            # 3. windows_eventlog_message_table with found message file identifier.
            message_table = artifacts.WindowsEventLogMessageTableArtifact(
                language_identifier=0x00000409
            )
            message_table.SetMessageFileIdentifier(original_file_identifier)
            original_table_identifier = message_table.GetIdentifier()
            original_table_key = original_table_identifier.CopyToString()
            test_engine._MergeAttributeContainer(
                storage_writer, merge_helper, message_table
            )
            self.assertEqual(
                message_table.GetMessageFileIdentifier(),
                message_file.GetIdentifier(),
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers(
                    "windows_eventlog_message_table"
                ),
                1,
            )
            self.assertEqual(
                merge_helper.GetAttributeContainerIdentifier(original_table_key),
                message_table.GetIdentifier(),
            )

            # 4. windows_eventlog_message_table with missing message file identifier.
            missing_table = artifacts.WindowsEventLogMessageTableArtifact(
                language_identifier=0x00000409
            )
            missing_table.SetMessageFileIdentifier(original_file_identifier)
            test_engine._MergeAttributeContainer(
                storage_writer, empty_merge_helper, missing_table
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers(
                    "windows_eventlog_message_table"
                ),
                1,
            )

            # 5. windows_eventlog_message_string with found message table identifier.
            message_string = artifacts.WindowsEventLogMessageStringArtifact(
                message_identifier=0xB0010001, string="A test value"
            )
            message_string.SetMessageTableIdentifier(original_table_identifier)
            test_engine._MergeAttributeContainer(
                storage_writer, merge_helper, message_string
            )
            self.assertEqual(
                message_string.GetMessageTableIdentifier(),
                message_table.GetIdentifier(),
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers(
                    "windows_eventlog_message_string"
                ),
                1,
            )

            # 6. windows_eventlog_message_string with missing message table identifier.
            missing_string = artifacts.WindowsEventLogMessageStringArtifact(
                message_identifier=0xB0010002, string="Missing table"
            )
            missing_string.SetMessageTableIdentifier(original_table_identifier)
            test_engine._MergeAttributeContainer(
                storage_writer, empty_merge_helper, missing_string
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers(
                    "windows_eventlog_message_string"
                ),
                1,
            )

            # 7. windows_wevt_template_event with missing message file identifier.
            wevt_template = artifacts.WindowsWevtTemplateEvent(identifier=1, version=1)
            wevt_template.SetMessageFileIdentifier(original_file_identifier)
            test_engine._MergeAttributeContainer(
                storage_writer, empty_merge_helper, wevt_template
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers(
                    "windows_wevt_template_event"
                ),
                0,
            )
        finally:
            storage_writer.Close()

    def testInternalMergeAttributeContainerWithMissingReference(self):
        """Tests the _MergeAttributeContainer function with a missing reference."""
        # pylint: disable=protected-access

        test_engine = extraction_engine.ExtractionMultiProcessEngine()

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/file"
        )
        other_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/other_file"
        )

        task_storage_writer = fake_writer.FakeStorageWriter()
        task_storage_writer.Open()

        merge_helper = merge_helpers.ExtractionTaskMergeHelper(
            task_storage_writer, "task"
        )

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            # The warning has the path specification of a task with a single path
            # specification.
            test_engine._merge_task = tasks.Task()
            test_engine._merge_task.path_specs = [path_spec]

            event_data = events.EventData()
            event_data.SetIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="event_data", sequence_number=1
                )
            )
            event_data.SetEventDataStreamIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="event_data_stream", sequence_number=1
                )
            )
            test_engine._MergeAttributeContainer(
                storage_writer, merge_helper, event_data
            )

            # The warning has no path specification if the task has multiple.
            test_engine._merge_task = tasks.Task()
            test_engine._merge_task.path_specs = [path_spec, other_path_spec]

            event_definition = artifacts.WindowsWevtTemplateEvent()
            event_definition.SetIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="windows_wevt_template_event", sequence_number=1
                )
            )
            event_definition.SetMessageFileIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="windows_eventlog_message_file", sequence_number=1
                )
            )
            test_engine._MergeAttributeContainer(
                storage_writer, merge_helper, event_definition
            )

            message_table = artifacts.WindowsEventLogMessageTableArtifact()
            message_table.SetIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="windows_eventlog_message_table", sequence_number=1
                )
            )
            message_table.SetMessageFileIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="windows_eventlog_message_file", sequence_number=1
                )
            )
            test_engine._MergeAttributeContainer(
                storage_writer, merge_helper, message_table
            )

            message_string = artifacts.WindowsEventLogMessageStringArtifact()
            message_string.SetIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="windows_eventlog_message_string", sequence_number=1
                )
            )
            message_string.SetMessageTableIdentifier(
                containers_interface.AttributeContainerIdentifier(
                    name="windows_eventlog_message_table", sequence_number=1
                )
            )
            test_engine._MergeAttributeContainer(
                storage_writer, merge_helper, message_string
            )

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            number_of_event_definitions = storage_writer.GetNumberOfAttributeContainers(
                "windows_wevt_template_event"
            )
            extraction_warnings = list(
                storage_writer.GetAttributeContainers("extraction_warning")
            )

        finally:
            storage_writer.Close()
            task_storage_writer.Close()

        self.assertEqual(number_of_event_data, 0)
        self.assertEqual(number_of_event_definitions, 0)
        self.assertEqual(len(extraction_warnings), 4)

        expected_message = (
            "Unable to merge event_data attribute container: event_data.1 since "
            "corresponding event data stream: event_data_stream.1 could not be found."
        )
        self.assertEqual(extraction_warnings[0].message, expected_message)
        self.assertEqual(extraction_warnings[0].path_spec, path_spec)

        expected_message = (
            "Unable to merge WEVT_TEMPLATE event definition attribute container: "
            "windows_wevt_template_event.1 since corresponding Windows EventLog "
            "message file: windows_eventlog_message_file.1 could not be found."
        )
        self.assertEqual(extraction_warnings[1].message, expected_message)
        self.assertIsNone(extraction_warnings[1].path_spec)

        expected_message = (
            "Unable to merge Windows EventLog message table attribute container: "
            "windows_eventlog_message_table.1 since corresponding Windows EventLog "
            "message file: windows_eventlog_message_file.1 could not be found."
        )
        self.assertEqual(extraction_warnings[2].message, expected_message)

        expected_message = (
            "Unable to merge Windows EventLog message string attribute container: "
            "windows_eventlog_message_string.1 since corresponding Windows EventLog "
            "message table: windows_eventlog_message_table.1 could not be found."
        )
        self.assertEqual(extraction_warnings[3].message, expected_message)

    def testInternalMergeTaskStorageEdgeCases(self):
        """Tests _MergeTaskStorage profiler, discard, hold/resume, and errors."""
        # pylint: disable=protected-access
        session = sessions.Session()
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_profiler = _FakeProcessingProfiler()
        test_engine._task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        task1 = tasks.Task(session_identifier=session.identifier)
        task2 = tasks.Task(session_identifier=session.identifier)
        task3 = tasks.Task(session_identifier=session.identifier)

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            # 1. KeyError on GetProcessedTaskByIdentifier and CheckTaskToMerge=False.
            removed_processed = []
            removed_tasks = []

            def _GetProcessedTask(task_identifier):
                if task_identifier == "unknown":
                    raise KeyError("missing")
                return task1

            with (
                _PatchAttribute(
                    test_engine,
                    "_GetProcessedTaskIdentifiers",
                    lambda unused_fmt, unused_session: ["unknown", task1.identifier],
                ),
                _PatchAttribute(
                    test_engine._task_manager,
                    "GetProcessedTaskByIdentifier",
                    _GetProcessedTask,
                ),
                _PatchAttribute(
                    test_engine._task_manager,
                    "CheckTaskToMerge",
                    lambda unused_task: False,
                ),
                _PatchAttribute(
                    test_engine,
                    "_RemoveProcessedTaskStorage",
                    lambda fmt, task: removed_processed.append((fmt, task)),
                ),
                _PatchAttribute(
                    test_engine._task_manager, "RemoveTask", removed_tasks.append
                ),
                _PatchAttribute(
                    test_engine._task_manager,
                    "GetTaskPendingMerge",
                    lambda unused_task: None,
                ),
            ):
                has_merged = test_engine._MergeTaskStorage(
                    storage_writer, session.identifier
                )
            self.assertTrue(has_merged)
            self.assertEqual(len(removed_processed), 1)
            self.assertEqual(removed_tasks, [task1])

            # 2. Existing merge helper put on hold, new task finishes, hold resumed,
            # and CompleteTask raises KeyError.
            existing_helper = _FakeExtractionMergeHelper()
            test_engine._merge_task = task1
            test_engine._task_merge_helper = existing_helper

            new_helper = _FakeExtractionMergeHelper(fully_merged=True)

            def _RaiseCompleteError(unused_task):
                raise KeyError("not found")

            with (
                _PatchAttribute(
                    test_engine,
                    "_GetProcessedTaskIdentifiers",
                    lambda unused_fmt, unused_session: [],
                ),
                _PatchAttribute(
                    test_engine._task_manager,
                    "GetTaskPendingMerge",
                    lambda unused_task: task2,
                ),
                _PatchAttribute(
                    test_engine,
                    "_GetMergeTaskStorage",
                    lambda unused_fmt, unused_task: object(),
                ),
                _PatchAttribute(
                    merge_helpers,
                    "ExtractionTaskMergeHelper",
                    lambda unused_reader, unused_id: new_helper,
                ),
                _PatchAttribute(
                    test_engine,
                    "_MergeAttributeContainers",
                    lambda *unused_args, **unused_kwargs: 0,
                ),
                _PatchAttribute(
                    test_engine,
                    "_RemoveMergeTaskStorage",
                    lambda unused_fmt, unused_task: None,
                ),
                _PatchAttribute(
                    test_engine._task_manager, "CompleteTask", _RaiseCompleteError
                ),
            ):
                has_merged = test_engine._MergeTaskStorage(
                    storage_writer, session.identifier
                )

            self.assertTrue(has_merged)
            self.assertIs(test_engine._merge_task, task1)
            self.assertIs(test_engine._task_merge_helper, existing_helper)
            self.assertIsNone(test_engine._merge_task_on_hold)
            self.assertIsNone(test_engine._task_merge_helper_on_hold)
            self.assertTrue(new_helper.closed)

            # 3. _GetMergeTaskStorage raises OSError -> logs error, sets helper None.
            test_engine._merge_task = None
            test_engine._task_merge_helper = None

            def _RaiseBadFile(unused_fmt, unused_task):
                raise OSError("bad file")

            with (
                _PatchAttribute(
                    test_engine,
                    "_GetProcessedTaskIdentifiers",
                    lambda unused_fmt, unused_session: [],
                ),
                _PatchAttribute(
                    test_engine._task_manager,
                    "GetTaskPendingMerge",
                    lambda unused_task: task3,
                ),
                _PatchAttribute(test_engine, "_GetMergeTaskStorage", _RaiseBadFile),
            ):
                has_merged = test_engine._MergeTaskStorage(
                    storage_writer, session.identifier
                )
            self.assertTrue(has_merged)
            self.assertIsNone(test_engine._merge_task)
            self.assertIsNone(test_engine._task_merge_helper)
        finally:
            storage_writer.Close()

    def testInternalProcessEventSourcesEdgeCases(self):
        """Tests _ProcessEventSources abort, schedule failure, full heap, errors."""
        # pylint: disable=protected-access
        session = sessions.Session()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            # 1. Immediate abort path.
            test_engine = extraction_engine.ExtractionMultiProcessEngine()
            test_engine._abort = True
            test_engine._ProcessEventSources(storage_writer, session.identifier)
            self.assertEqual(test_engine._status, definitions.STATUS_INDICATOR_IDLE)

            # 2. Schedule returns False, heap full, then KeyboardInterrupt.
            statuses = []
            test_engine = extraction_engine.ExtractionMultiProcessEngine(
                status_update_callback=statuses.append
            )
            test_engine._debug_output = True
            task = tasks.Task(session_identifier=session.identifier)

            schedule_calls = 0

            def _FakeScheduleTask(unused_task):
                nonlocal schedule_calls
                schedule_calls += 1
                if schedule_calls == 1:
                    return False
                raise KeyboardInterrupt

            print_exc_calls = []

            # First iteration: CreateRetryTask -> task, _ScheduleTask -> False,
            # heap.IsFull -> True; second iteration: _ScheduleTask -> KeyboardInterrupt.
            with (
                _PatchAttribute(
                    test_engine._task_manager,
                    "CreateRetryTask",
                    lambda: task,
                ),
                _PatchAttribute(test_engine, "_ScheduleTask", _FakeScheduleTask),
                _PatchAttribute(
                    test_engine,
                    "_MergeTaskStorage",
                    lambda unused_writer, unused_session: False,
                ),
                _PatchAttribute(
                    extraction_engine._EventSourceHeap,
                    "IsFull",
                    lambda unused_self: True,
                ),
                _PatchAttribute(
                    test_engine._task_manager, "HasPendingTasks", lambda: True
                ),
                _PatchAttribute(time, "sleep", lambda unused_seconds: None),
                _PatchAttribute(
                    traceback,
                    "print_exc",
                    lambda *unused_args, **unused_kwargs: print_exc_calls.append(True),
                ),
            ):
                test_engine._ProcessEventSources(storage_writer, session.identifier)

            self.assertTrue(test_engine._abort)
            self.assertTrue(test_engine._processing_status.aborted)
            self.assertEqual(len(statuses), 1)
            self.assertEqual(len(print_exc_calls), 1)

            # 3. Generic Exception produces extraction warning.
            test_engine = extraction_engine.ExtractionMultiProcessEngine()
            retry_calls = 0

            def _CreateRetryTaskOnce():
                nonlocal retry_calls
                retry_calls += 1
                if retry_calls == 1:
                    raise RuntimeError("scheduler error")

            with (
                _PatchAttribute(
                    test_engine._task_manager,
                    "CreateRetryTask",
                    _CreateRetryTaskOnce,
                ),
                _PatchAttribute(
                    test_engine._task_manager, "HasPendingTasks", lambda: False
                ),
                _PatchAttribute(
                    test_engine,
                    "_MergeTaskStorage",
                    lambda unused_writer, unused_session: False,
                ),
            ):
                test_engine._ProcessEventSources(storage_writer, session.identifier)

            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
            )
        finally:
            storage_writer.Close()

    def testInternalProcessSourceWithProfilersAbortAndCallback(self):
        """Tests _ProcessSource with profilers, abort, and callback."""
        # pylint: disable=protected-access
        session = sessions.Session()
        statuses = []
        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            status_update_callback=statuses.append
        )
        processing_profiler = _FakeProcessingProfiler()
        task_queue_profiler = _FakeSampleProfiler()
        test_engine._processing_profiler = processing_profiler
        test_engine._task_queue_profiler = task_queue_profiler
        test_engine._event_data_timeliner = types.SimpleNamespace(
            data_types_counter=collections.Counter(),
            parsers_counter=collections.Counter(),
            event_labels_counter=collections.Counter(),
        )
        test_engine._abort = True

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            with _PatchAttribute(
                test_engine,
                "_CollectInitialEventSources",
                lambda unused_writer, unused_specs: None,
            ):
                test_engine._ProcessSource(storage_writer, session.identifier, [])
        finally:
            storage_writer.Close()

        self.assertEqual(test_engine._status, definitions.STATUS_INDICATOR_ABORTED)
        self.assertEqual(processing_profiler.started, ["process_source"])
        self.assertEqual(processing_profiler.stopped, ["process_source"])
        self.assertEqual(len(task_queue_profiler.samples), 1)
        self.assertEqual(len(statuses), 1)

    def testInternalScheduleTaskProfilerAndQueueFull(self):
        """Tests _ScheduleTask with profiler and QueueFull."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        processing_profiler = _FakeProcessingProfiler()
        task_queue = _FakeTaskQueue()
        test_engine._processing_profiler = processing_profiler
        test_engine._task_queue = task_queue

        task = tasks.Task()
        self.assertTrue(test_engine._ScheduleTask(task))

        task_queue.push_error = errors.QueueFull()
        self.assertFalse(test_engine._ScheduleTask(task))
        self.assertEqual(len(processing_profiler.started), 2)
        self.assertEqual(len(processing_profiler.stopped), 2)

    def testInternalStartAndStopWorkerProcessEdgeCases(self):
        """Tests _StartWorkerProcess monitor error and _StopExtractionProcesses."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        test_engine._task_queue_port = 55555

        fake_process = _FakeWorkerProcess(pid=99999)
        terminated_processes = []

        def _RaiseMonitorError(unused_process):
            raise OSError("monitor error")

        with (
            _PatchAttribute(
                extraction_process,
                "ExtractionWorkerProcess",
                lambda *unused_args, **unused_kwargs: fake_process,
            ),
            _PatchAttribute(
                loggers,
                "ConfigureLogging",
                lambda *unused_args, **unused_kwargs: None,
            ),
            _PatchAttribute(test_engine, "_StartMonitoringProcess", _RaiseMonitorError),
            _PatchAttribute(
                test_engine, "_TerminateProcess", terminated_processes.append
            ),
        ):
            result = test_engine._StartWorkerProcess("Worker_00")

        self.assertIsNone(result)
        self.assertEqual(terminated_processes, [fake_process])

        # _StopExtractionProcesses with abort=True and QueueFull on PushItem.
        test_engine._processes_per_pid = {1: fake_process}
        task_queue = _FakeTaskQueue()
        task_queue.push_error = errors.QueueFull()
        test_engine._task_queue = task_queue
        abort_terminate_calls = []
        abort_kill_calls = []

        with (
            _PatchAttribute(test_engine, "_StopMonitoringProcesses", lambda: None),
            _PatchAttribute(
                test_engine,
                "_AbortTerminate",
                lambda: abort_terminate_calls.append(True),
            ),
            _PatchAttribute(
                test_engine, "_AbortJoin", lambda *unused_args, **unused_kwargs: None
            ),
            _PatchAttribute(
                test_engine, "_AbortKill", lambda: abort_kill_calls.append(True)
            ),
        ):
            test_engine._StopExtractionProcesses(abort=True)

        self.assertEqual(len(abort_terminate_calls), 1)
        self.assertEqual(len(abort_kill_calls), 1)

    def testInternalStatusMethodsEdgeCases(self):
        """Tests _UpdateForemanProcessStatus, _UpdateProcessingStatus, _UpdateStatus."""
        # pylint: disable=protected-access
        statuses = []
        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            status_update_callback=statuses.append
        )
        memory_profiler = _FakeSampleProfiler()
        task_queue_profiler = _FakeSampleProfiler()
        test_engine._memory_profiler = memory_profiler
        test_engine._task_queue_profiler = task_queue_profiler

        test_engine._UpdateStatus()
        self.assertEqual(len(memory_profiler.samples), 1)
        self.assertEqual(len(task_queue_profiler.samples), 1)
        self.assertEqual(len(statuses), 1)

        process = multiprocessing.Process(name="Worker_00")
        test_engine._processes_per_pid[1] = process
        test_engine._process_information_per_pid[1] = None

        # Empty process_status returns early.
        test_engine._UpdateProcessingStatus(1, None, 0)

        # Unknown task_identifier logs debug without raising.
        test_engine._UpdateProcessingStatus(
            1,
            {
                "processing_status": definitions.STATUS_INDICATOR_RUNNING,
                "task_identifier": "nonexistent_task",
            },
            0,
        )

    def testProcessSourceMultiWithUnexpectedError(self):
        """Tests the ProcessSourceMulti function with an unexpected error."""
        # pylint: disable=protected-access
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        session = sessions.Session()

        configuration = configurations.ProcessingConfiguration()
        configuration.artifact_definitions_path = test_artifacts_path
        configuration.data_location = shared_test_lib.DATA_PATH
        configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            number_of_worker_processes=1
        )
        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)

        stop_calls = []
        stop_extraction_processes = test_engine._StopExtractionProcesses

        def _StopExtractionProcesses(abort=False):
            stop_calls.append(abort)
            stop_extraction_processes(abort=abort)

        def _RaiseRuntimeError(*unused_args, **unused_kwargs):
            raise RuntimeError("Unable to process source.")

        with shared_test_lib.TempDirectory() as temp_directory:
            storage_writer = fake_writer.FakeStorageWriter()
            storage_writer.Open()

            try:
                with (
                    _PatchAttribute(
                        test_engine, "_StartWorkerProcess", lambda unused_name: None
                    ),
                    _PatchAttribute(test_engine, "_ProcessSource", _RaiseRuntimeError),
                    _PatchAttribute(
                        test_engine,
                        "_StopExtractionProcesses",
                        _StopExtractionProcesses,
                    ),
                ):
                    with self.assertRaises(RuntimeError):
                        test_engine.ProcessSourceMulti(
                            storage_writer,
                            session.identifier,
                            configuration,
                            [],
                            [],
                            storage_file_path=os.path.join(
                                temp_directory, "storage.plaso"
                            ),
                        )

            finally:
                storage_writer.Close()
                # Make sure the task queue thread stops if the test fails.
                test_engine._task_queue.Close(abort=True)

            # The task storage was removed.
            self.assertEqual(os.listdir(temp_directory), [])

        self.assertEqual(stop_calls, [True])

    def testProcessSourceMultiEdgeCases(self):
        """Tests ProcessSourceMulti config errors, profilers, and abort paths."""
        # pylint: disable=protected-access
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        session = sessions.Session()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            # 1. Auto-build artifacts + InvalidFilter -> BadConfigOption.
            test_engine = extraction_engine.ExtractionMultiProcessEngine(
                number_of_worker_processes=1
            )
            configuration = configurations.ProcessingConfiguration()
            configuration.artifact_definitions_path = test_artifacts_path
            configuration.data_location = shared_test_lib.DATA_PATH

            def _RaiseInvalidFilter(*unused_args, **unused_kwargs):
                raise errors.InvalidFilter("bad")

            with _PatchAttribute(
                test_engine, "BuildCollectionFilters", _RaiseInvalidFilter
            ):
                with self.assertRaises(errors.BadConfigOption):
                    test_engine.ProcessSourceMulti(
                        storage_writer, session.identifier, configuration, [], []
                    )

            # 2. Invalid time zone -> BadConfigOption.
            configuration.preferred_time_zone = "Invalid/Timezone_Name"
            with self.assertRaises(errors.BadConfigOption):
                test_engine.ProcessSourceMulti(
                    storage_writer, session.identifier, configuration, [], []
                )

            # 3. Worker creation returns None, profilers active, KeyboardInterrupt
            # during _StopExtractionProcesses, error_path_specs set, _StopTaskStorage
            # raises OSError, and _abort=True.
            with shared_test_lib.TempDirectory() as temp_directory:
                configuration = configurations.ProcessingConfiguration()
                configuration.artifact_definitions_path = test_artifacts_path
                configuration.data_location = shared_test_lib.DATA_PATH
                configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE
                configuration.profiling.directory = temp_directory
                configuration.profiling.profilers = set(["serializers", "storage"])

                test_engine = extraction_engine.ExtractionMultiProcessEngine(
                    number_of_worker_processes=1
                )
                test_engine.BuildArtifactsRegistry(test_artifacts_path, None)
                test_engine._abort = True
                test_engine._processing_status.error_path_specs.append("err_spec")

                abort_kill_calls = []
                killed_pids = []

                def _NoOp(*unused_args, **unused_kwargs):
                    return

                def _RaiseKeyboardInterrupt(*unused_args, **unused_kwargs):
                    raise KeyboardInterrupt

                def _RaiseStopFail(*unused_args, **unused_kwargs):
                    raise OSError("stop fail")

                with (
                    _PatchAttribute(test_engine, "_StartTaskStorage", _NoOp),
                    _PatchAttribute(
                        test_engine,
                        "_StartWorkerProcess",
                        lambda unused_name: None,
                    ),
                    _PatchAttribute(test_engine, "_StartStatusUpdateThread", _NoOp),
                    _PatchAttribute(test_engine, "_StopStatusUpdateThread", _NoOp),
                    _PatchAttribute(test_engine, "_ProcessSource", _NoOp),
                    _PatchAttribute(
                        test_engine,
                        "_StopExtractionProcesses",
                        _RaiseKeyboardInterrupt,
                    ),
                    _PatchAttribute(
                        test_engine,
                        "_AbortKill",
                        lambda: abort_kill_calls.append(True),
                    ),
                    _PatchAttribute(test_engine, "_KillProcess", killed_pids.append),
                    _PatchAttribute(test_engine, "_StopTaskStorage", _RaiseStopFail),
                ):
                    status = test_engine.ProcessSourceMulti(
                        storage_writer,
                        session.identifier,
                        configuration,
                        [],
                        [],
                        storage_file_path=temp_directory,
                    )

                self.assertTrue(status.aborted)
                self.assertEqual(len(abort_kill_calls), 1)
                self.assertEqual(killed_pids, [os.getpid()])
        finally:
            storage_writer.Close()

    def testMergeHelperFailureSetsFullyMergedAndOpenFileEntryHandlesErrors(self):
        """Tests corrupt task merge sets fully_merged and open errors warn."""

        # pylint: disable=protected-access

        class _FailingTaskStorageReader:
            """Task storage reader stub that raises OSError during iteration."""

            def GetAttributeContainers(self, unused_container_type):
                """Raises OSError to simulate a corrupt task row."""
                raise OSError("corrupt task row")

            def Close(self):
                """No-op close."""
                return

        helper = merge_helpers.ExtractionTaskMergeHelper(
            _FailingTaskStorageReader(), "task-1"
        )
        with self.assertRaises(OSError):
            helper.GetAttributeContainer()
        self.assertTrue(helper.fully_merged)
        self.assertIsNone(helper.GetAttributeContainer())

        # _OpenFileEntryToProcess catches OSError and produces an extraction warning.
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            source = event_sources.EventSource(
                path_spec=path_spec_factory.Factory.NewPathSpec(
                    dfvfs_definitions.TYPE_INDICATOR_OS, location="/nonexistent"
                )
            )

            def _RaiseOpenError(unused_path_spec, resolver_context=None):
                """Raises OSError."""
                _ = resolver_context
                raise OSError("cannot open")

            with _PatchAttribute(
                path_spec_resolver.Resolver, "OpenFileEntry", _RaiseOpenError
            ):
                result = test_engine._OpenFileEntryToProcess(storage_writer, source)
            self.assertIsNone(result)
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
            )
        finally:
            storage_writer.Close()


if __name__ == "__main__":
    unittest.main()
