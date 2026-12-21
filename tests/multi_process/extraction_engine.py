#!/usr/bin/env python3
"""Tests the multi-process processing engine."""

import collections
import multiprocessing
import os
import time
import unittest
from unittest import mock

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
                self.assertEqual(len(test_engine._processes_per_pid), 2)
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

                self.assertEqual(len(test_engine._processes_per_pid), 2)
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
        with mock.patch("multiprocessing.cpu_count", return_value=2):
            test_engine = extraction_engine.ExtractionMultiProcessEngine(
                number_of_worker_processes=0
            )
            self.assertEqual(
                test_engine._number_of_worker_processes,
                test_engine._WORKER_PROCESSES_MINIMUM,
            )

        with mock.patch("multiprocessing.cpu_count", return_value=200):
            test_engine = extraction_engine.ExtractionMultiProcessEngine(
                number_of_worker_processes=0
            )
            self.assertEqual(
                test_engine._number_of_worker_processes,
                test_engine._WORKER_PROCESSES_MAXIMUM,
            )

        with mock.patch("multiprocessing.cpu_count", side_effect=NotImplementedError):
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

            def _AbortGen(*args, **kwargs):
                del args, kwargs
                test_engine._abort = True
                yield path_spec

            with mock.patch.object(
                test_engine._path_spec_extractor,
                "ExtractPathSpecs",
                side_effect=_AbortGen,
            ):
                test_engine._CollectInitialEventSources(storage_writer, [path_spec])
            self.assertEqual(test_engine._number_of_produced_sources, 0)

            # 3. Excluded path spec.
            test_engine = extraction_engine.ExtractionMultiProcessEngine()
            with mock.patch.object(
                test_engine, "_CheckExcludedPathSpec", return_value=True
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
            with mock.patch.object(
                path_spec_resolver.Resolver,
                "OpenFileSystem",
                side_effect=KeyboardInterrupt,
            ):
                test_engine._CollectInitialEventSources(storage_writer, [path_spec])
            self.assertTrue(test_engine._abort)
            self.assertTrue(test_engine._processing_status.aborted)
            self.assertEqual(len(statuses), 1)

            # 6. Generic Exception produces extraction warning.
            test_engine = extraction_engine.ExtractionMultiProcessEngine()
            with mock.patch.object(
                path_spec_resolver.Resolver,
                "OpenFileSystem",
                side_effect=RuntimeError("boom"),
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
        test_engine._processing_profiler = mock.MagicMock()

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
            self.assertGreater(
                test_engine._processing_profiler.StartTiming.call_count, 0
            )
        finally:
            storage_writer.Close()

    def testInternalMergeAttributeContainerEdgeCases(self):
        """Tests _MergeAttributeContainer missing stream and Windows EventLog types."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        mock_writer = mock.MagicMock()
        mock_helper = mock.MagicMock()

        # 1. EventData with missing event_data_stream lookup key -> skipped.
        event_data = events.EventData()
        stream = events.EventDataStream()
        event_data.SetEventDataStreamIdentifier(stream.GetIdentifier())
        mock_helper.GetAttributeContainerIdentifier.return_value = None
        test_engine._MergeAttributeContainer(mock_writer, mock_helper, event_data)
        mock_writer.AddAttributeContainer.assert_not_called()

        # 2. windows_eventlog_message_file stored and mapped in merge_helper.
        msg_file = mock.MagicMock()
        msg_file.CONTAINER_TYPE = "windows_eventlog_message_file"
        msg_file.GetIdentifier.return_value.CopyToString.return_value = "mf.1"
        test_engine._MergeAttributeContainer(mock_writer, mock_helper, msg_file)
        mock_writer.AddAttributeContainer.assert_called_once_with(msg_file)
        mock_helper.SetAttributeContainerIdentifier.assert_called_once()

        # 3. windows_eventlog_message_table with found message file identifier.
        mock_writer.reset_mock()
        mock_helper.reset_mock()
        msg_table = mock.MagicMock()
        msg_table.CONTAINER_TYPE = "windows_eventlog_message_table"
        msg_table.GetIdentifier.return_value.CopyToString.return_value = "mt.1"
        msg_table.GetMessageFileIdentifier.return_value.CopyToString.return_value = (
            "mf.1"
        )
        new_ident = mock.MagicMock()
        mock_helper.GetAttributeContainerIdentifier.return_value = new_ident
        test_engine._MergeAttributeContainer(mock_writer, mock_helper, msg_table)
        msg_table.SetMessageFileIdentifier.assert_called_once_with(new_ident)
        mock_writer.AddAttributeContainer.assert_called_once_with(msg_table)
        mock_helper.SetAttributeContainerIdentifier.assert_called_once()

        # 4. windows_eventlog_message_table with missing message file identifier.
        mock_writer.reset_mock()
        mock_helper.GetAttributeContainerIdentifier.return_value = None
        test_engine._MergeAttributeContainer(mock_writer, mock_helper, msg_table)
        mock_writer.AddAttributeContainer.assert_not_called()

        # 5. windows_eventlog_message_string with found message table identifier.
        mock_writer.reset_mock()
        msg_str = mock.MagicMock()
        msg_str.CONTAINER_TYPE = "windows_eventlog_message_string"
        msg_str.GetIdentifier.return_value.CopyToString.return_value = "ms.1"
        msg_str.GetMessageTableIdentifier.return_value.CopyToString.return_value = (
            "mt.1"
        )
        mock_helper.GetAttributeContainerIdentifier.return_value = new_ident
        test_engine._MergeAttributeContainer(mock_writer, mock_helper, msg_str)
        msg_str.SetMessageTableIdentifier.assert_called_once_with(new_ident)
        mock_writer.AddAttributeContainer.assert_called_once_with(msg_str)

        # 6. windows_eventlog_message_string with missing message table identifier.
        mock_writer.reset_mock()
        mock_helper.GetAttributeContainerIdentifier.return_value = None
        test_engine._MergeAttributeContainer(mock_writer, mock_helper, msg_str)
        mock_writer.AddAttributeContainer.assert_not_called()

        # 7. windows_wevt_template_event with missing message file identifier.
        wevt_tpl = mock.MagicMock()
        wevt_tpl.CONTAINER_TYPE = "windows_wevt_template_event"
        wevt_tpl.GetIdentifier.return_value.CopyToString.return_value = "wt.1"
        wevt_tpl.GetMessageFileIdentifier.return_value.CopyToString.return_value = (
            "mf.2"
        )
        test_engine._MergeAttributeContainer(mock_writer, mock_helper, wevt_tpl)
        mock_writer.AddAttributeContainer.assert_not_called()

    def testInternalMergeTaskStorageEdgeCases(self):
        """Tests _MergeTaskStorage profiler, discard, hold/resume, and errors."""
        # pylint: disable=protected-access
        session = sessions.Session()
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_profiler = mock.MagicMock()
        test_engine._task_storage_format = definitions.STORAGE_FORMAT_SQLITE

        task1 = tasks.Task(session_identifier=session.identifier)
        task2 = tasks.Task(session_identifier=session.identifier)
        task3 = tasks.Task(session_identifier=session.identifier)
        mock_writer = mock.MagicMock()

        # 1. KeyError on GetProcessedTaskByIdentifier and CheckTaskToMerge=False.
        with (
            mock.patch.object(
                test_engine,
                "_GetProcessedTaskIdentifiers",
                return_value=["unknown", task1.identifier],
            ),
            mock.patch.object(
                test_engine._task_manager,
                "GetProcessedTaskByIdentifier",
                side_effect=[KeyError("missing"), task1],
            ),
            mock.patch.object(
                test_engine._task_manager, "CheckTaskToMerge", return_value=False
            ),
            mock.patch.object(
                test_engine, "_RemoveProcessedTaskStorage"
            ) as mock_remove_proc,
            mock.patch.object(
                test_engine._task_manager, "RemoveTask"
            ) as mock_remove_task,
            mock.patch.object(
                test_engine._task_manager, "GetTaskPendingMerge", return_value=None
            ),
        ):
            has_merged = test_engine._MergeTaskStorage(mock_writer, session.identifier)
        self.assertTrue(has_merged)
        mock_remove_proc.assert_called_once()
        mock_remove_task.assert_called_once_with(task1)

        # 2. Existing merge helper put on hold, new task finishes, hold resumed,
        # and CompleteTask raises KeyError.
        existing_helper = mock.MagicMock()
        test_engine._merge_task = task1
        test_engine._task_merge_helper = existing_helper

        new_helper = mock.MagicMock()
        new_helper.fully_merged = True

        with (
            mock.patch.object(
                test_engine, "_GetProcessedTaskIdentifiers", return_value=[]
            ),
            mock.patch.object(
                test_engine._task_manager, "GetTaskPendingMerge", return_value=task2
            ),
            mock.patch.object(
                test_engine, "_GetMergeTaskStorage", return_value=mock.MagicMock()
            ),
            mock.patch(
                "plaso.multi_process.merge_helpers.ExtractionTaskMergeHelper",
                return_value=new_helper,
            ),
            mock.patch.object(test_engine, "_MergeAttributeContainers", return_value=0),
            mock.patch.object(test_engine, "_RemoveMergeTaskStorage"),
            mock.patch.object(
                test_engine._task_manager,
                "CompleteTask",
                side_effect=KeyError("not found"),
            ),
        ):
            has_merged = test_engine._MergeTaskStorage(mock_writer, session.identifier)

        self.assertTrue(has_merged)
        self.assertIs(test_engine._merge_task, task1)
        self.assertIs(test_engine._task_merge_helper, existing_helper)
        self.assertIsNone(test_engine._merge_task_on_hold)
        self.assertIsNone(test_engine._task_merge_helper_on_hold)

        # 3. _GetMergeTaskStorage raises OSError -> logs error, sets helper None.
        test_engine._merge_task = None
        test_engine._task_merge_helper = None
        with (
            mock.patch.object(
                test_engine, "_GetProcessedTaskIdentifiers", return_value=[]
            ),
            mock.patch.object(
                test_engine._task_manager, "GetTaskPendingMerge", return_value=task3
            ),
            mock.patch.object(
                test_engine, "_GetMergeTaskStorage", side_effect=OSError("bad file")
            ),
        ):
            with self.assertRaises(AttributeError):
                test_engine._MergeTaskStorage(mock_writer, session.identifier)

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

            # First iteration: CreateRetryTask -> task, _ScheduleTask -> False,
            # heap.IsFull -> True; second iteration: _ScheduleTask -> KeyboardInterrupt.
            with (
                mock.patch.object(
                    test_engine._task_manager,
                    "CreateRetryTask",
                    return_value=task,
                ),
                mock.patch.object(
                    test_engine,
                    "_ScheduleTask",
                    side_effect=[False, KeyboardInterrupt],
                ),
                mock.patch.object(test_engine, "_MergeTaskStorage", return_value=False),
                mock.patch.object(
                    extraction_engine._EventSourceHeap, "IsFull", return_value=True
                ),
                mock.patch.object(
                    test_engine._task_manager, "HasPendingTasks", return_value=True
                ),
                mock.patch("time.sleep"),
                mock.patch("traceback.print_exc") as mock_print_exc,
            ):
                test_engine._ProcessEventSources(storage_writer, session.identifier)

            self.assertTrue(test_engine._abort)
            self.assertTrue(test_engine._processing_status.aborted)
            self.assertEqual(len(statuses), 1)
            mock_print_exc.assert_called_once()

            # 3. Generic Exception produces extraction warning.
            test_engine = extraction_engine.ExtractionMultiProcessEngine()
            with (
                mock.patch.object(
                    test_engine._task_manager,
                    "CreateRetryTask",
                    side_effect=[RuntimeError("scheduler error"), None],
                ),
                mock.patch.object(
                    test_engine._task_manager, "HasPendingTasks", return_value=False
                ),
                mock.patch.object(test_engine, "_MergeTaskStorage", return_value=False),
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
        test_engine._processing_profiler = mock.MagicMock()
        test_engine._task_queue_profiler = mock.MagicMock()
        test_engine._event_data_timeliner = mock.MagicMock()
        test_engine._event_data_timeliner.data_types_counter = collections.Counter()
        test_engine._event_data_timeliner.parsers_counter = collections.Counter()
        test_engine._event_data_timeliner.event_labels_counter = collections.Counter()
        test_engine._abort = True

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            with mock.patch.object(test_engine, "_CollectInitialEventSources"):
                test_engine._ProcessSource(storage_writer, session.identifier, [])
        finally:
            storage_writer.Close()

        self.assertEqual(test_engine._status, definitions.STATUS_INDICATOR_ABORTED)
        test_engine._processing_profiler.StartTiming.assert_called_once_with(
            "process_source"
        )
        test_engine._processing_profiler.StopTiming.assert_called_once_with(
            "process_source"
        )
        test_engine._task_queue_profiler.Sample.assert_called_once()
        self.assertEqual(len(statuses), 1)

    def testInternalScheduleTaskProfilerAndQueueFull(self):
        """Tests _ScheduleTask with profiler and QueueFull."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_profiler = mock.MagicMock()
        test_engine._task_queue = mock.MagicMock()

        task = tasks.Task()
        self.assertTrue(test_engine._ScheduleTask(task))

        test_engine._task_queue.PushItem.side_effect = errors.QueueFull
        self.assertFalse(test_engine._ScheduleTask(task))
        self.assertEqual(test_engine._processing_profiler.StartTiming.call_count, 2)
        self.assertEqual(test_engine._processing_profiler.StopTiming.call_count, 2)

    def testInternalStartAndStopWorkerProcessEdgeCases(self):
        """Tests _StartWorkerProcess monitor error and _StopExtractionProcesses."""
        # pylint: disable=protected-access
        test_engine = extraction_engine.ExtractionMultiProcessEngine()
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        test_engine._task_queue_port = 55555

        mock_proc = mock.MagicMock()
        mock_proc.pid = 99999
        with (
            mock.patch.object(
                extraction_process, "ExtractionWorkerProcess", return_value=mock_proc
            ),
            mock.patch.object(loggers, "ConfigureLogging"),
            mock.patch.object(
                test_engine,
                "_StartMonitoringProcess",
                side_effect=OSError("monitor error"),
            ),
            mock.patch.object(test_engine, "_TerminateProcess") as mock_term,
        ):
            result = test_engine._StartWorkerProcess("Worker_00")

        self.assertIsNone(result)
        mock_term.assert_called_once_with(mock_proc)

        # _StopExtractionProcesses with abort=True and QueueFull on PushItem.
        test_engine._processes_per_pid = {1: mock_proc}
        test_engine._task_queue = mock.MagicMock()
        test_engine._task_queue.PushItem.side_effect = errors.QueueFull
        with (
            mock.patch.object(test_engine, "_StopMonitoringProcesses"),
            mock.patch.object(test_engine, "_AbortTerminate") as mock_abort_term,
            mock.patch.object(test_engine, "_AbortJoin"),
            mock.patch.object(test_engine, "_AbortKill") as mock_abort_kill,
        ):
            test_engine._StopExtractionProcesses(abort=True)

        mock_abort_term.assert_called_once()
        mock_abort_kill.assert_called_once()

    def testInternalStatusMethodsEdgeCases(self):
        """Tests _UpdateForemanProcessStatus, _UpdateProcessingStatus, _UpdateStatus."""
        # pylint: disable=protected-access
        statuses = []
        test_engine = extraction_engine.ExtractionMultiProcessEngine(
            status_update_callback=statuses.append
        )
        test_engine._memory_profiler = mock.MagicMock()
        test_engine._task_queue_profiler = mock.MagicMock()

        test_engine._UpdateStatus()
        test_engine._memory_profiler.Sample.assert_called_once()
        test_engine._task_queue_profiler.Sample.assert_called_once()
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
            with mock.patch.object(
                test_engine,
                "BuildCollectionFilters",
                side_effect=errors.InvalidFilter("bad"),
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

                with (
                    mock.patch.object(test_engine, "_StartTaskStorage"),
                    mock.patch.object(
                        test_engine, "_StartWorkerProcess", return_value=None
                    ),
                    mock.patch.object(test_engine, "_StartStatusUpdateThread"),
                    mock.patch.object(test_engine, "_StopStatusUpdateThread"),
                    mock.patch.object(test_engine, "_ProcessSource"),
                    mock.patch.object(
                        test_engine,
                        "_StopExtractionProcesses",
                        side_effect=KeyboardInterrupt,
                    ),
                    mock.patch.object(test_engine, "_AbortKill") as mock_abort_kill,
                    mock.patch.object(test_engine, "_KillProcess") as mock_kill_proc,
                    mock.patch.object(
                        test_engine,
                        "_StopTaskStorage",
                        side_effect=OSError("stop fail"),
                    ),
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
                mock_abort_kill.assert_called_once()
                mock_kill_proc.assert_called_once_with(os.getpid())
        finally:
            storage_writer.Close()


if __name__ == "__main__":
    unittest.main()
