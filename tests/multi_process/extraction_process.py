#!/usr/bin/env python3
"""Tests for the multi-processing worker process."""

import os
import unittest
from unittest import mock

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import context
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.containers import sessions
from plaso.containers import tasks
from plaso.engine import configurations
from plaso.engine import process_info
from plaso.engine import worker
from plaso.lib import definitions
from plaso.lib import errors
from plaso.multi_process import extraction_process
from plaso.multi_process import plaso_queue
from plaso.multi_process import zeromq_queue

from tests import test_lib as shared_test_lib
from tests.multi_process import test_lib


class TestEventExtractionWorker(worker.EventExtractionWorker):
    """Event extraction worker for testing."""

    # pylint: disable=unused-argument
    def ProcessPathSpec(self, parser_mediator, path_spec, excluded_find_specs=None):
        """Processes a path specification.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          path_spec (dfvfs.PathSpec): path specification.
          excluded_find_specs (Optional[list[dfvfs.FindSpec]]): find specifications
             that are excluded from processing.
        """
        return


class TestFileEntryRecordingExtractionWorker(worker.EventExtractionWorker):
    """Event extraction worker that records the file entries it processes."""

    def __init__(self, process_to_abort=None):
        """Initializes an event extraction worker.

        Args:
          process_to_abort (Optional[ExtractionWorkerProcess]): worker process to
              signal to abort when a file entry is processed.
        """
        super().__init__()
        self._process_to_abort = process_to_abort
        self.processed_locations = []

    # pylint: disable=unused-argument
    def ProcessFileEntry(self, parser_mediator, file_entry):
        """Processes a file entry.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          file_entry (dfvfs.FileEntry): file entry.
        """
        self.processed_locations.append(file_entry.path_spec.location)
        if self._process_to_abort:
            self._process_to_abort.SignalAbort()


class WorkerProcessTest(test_lib.MultiProcessingTestCase):
    """Tests the multi-processing worker process."""

    # pylint: disable=protected-access

    _QUEUE_TIMEOUT = 5

    def testInitialization(self):
        """Tests the initialization."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            self.assertIsNotNone(test_process)

    def testGetStatus(self):
        """Tests the _GetStatus function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            status_attributes = test_process._GetStatus()

            self.assertIsNotNone(status_attributes)
            self.assertEqual(status_attributes["identifier"], "TestWorker")
            self.assertEqual(status_attributes["last_activity_timestamp"], 0.0)

            task_storage_writer = self._CreateStorageWriter()
            test_process._parser_mediator = self._CreateParserMediator(
                task_storage_writer
            )
            status_attributes = test_process._GetStatus()

            self.assertIsNotNone(status_attributes)
            self.assertEqual(status_attributes["identifier"], "TestWorker")
            self.assertEqual(status_attributes["last_activity_timestamp"], 0.0)

    def testMain(self):
        """Tests the _Main function."""
        output_task_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            delay_open=True,
            linger_seconds=0,
            maximum_items=1,
            name="test output task queue",
            timeout_seconds=self._QUEUE_TIMEOUT,
        )
        output_task_queue.Open()

        input_task_queue = zeromq_queue.ZeroMQRequestConnectQueue(
            delay_open=True,
            linger_seconds=0,
            name="test input task queue",
            port=output_task_queue.port,
            timeout_seconds=self._QUEUE_TIMEOUT,
        )
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                input_task_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process.start()

            output_task_queue.PushItem(plaso_queue.QueueAbort(), block=False)
            output_task_queue.Close(abort=True)

    def testProcessPathSpec(self):
        """Tests the _ProcessPathSpec function."""
        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            task_storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(task_storage_writer)

            extraction_worker = TestEventExtractionWorker()
            test_process._ProcessPathSpec(extraction_worker, parser_mediator, path_spec)
            self.assertEqual(parser_mediator._number_of_extraction_warnings, 0)

            test_process._ProcessPathSpec(None, parser_mediator, path_spec)
            self.assertEqual(parser_mediator._number_of_extraction_warnings, 1)

    def testProcessTask(self):
        """Tests the _ProcessTask function."""
        session = sessions.Session()
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            test_process._extraction_worker = TestEventExtractionWorker()

            task_storage_writer = self._CreateStorageWriter()
            test_process._parser_mediator = self._CreateParserMediator(
                task_storage_writer
            )
            task = tasks.Task(session_identifier=session.identifier)
            test_process._ProcessTask(task)

    def testProcessTaskWithMultiplePathSpecs(self):
        """Tests the _ProcessTask function with multiple path specifications."""
        test_file_paths = [
            self._GetTestFilePath(["testdir", "filter_1.txt"]),
            self._GetTestFilePath(["testdir", "filter2.txt"]),
        ]
        for test_file_path in test_file_paths:
            self._SkipIfPathNotExists(test_file_path)

        path_specs = [
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
            )
            for test_file_path in test_file_paths
        ]

        session = sessions.Session()
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            extraction_worker = TestFileEntryRecordingExtractionWorker()
            test_process._extraction_worker = extraction_worker

            task_storage_writer = self._CreateStorageWriter()
            test_process._parser_mediator = self._CreateParserMediator(
                task_storage_writer
            )
            task = tasks.Task(session_identifier=session.identifier)
            task.path_specs = path_specs
            test_process._ProcessTask(task)

            self.assertEqual(extraction_worker.processed_locations, test_file_paths)
            self.assertEqual(test_process._number_of_consumed_sources, 2)

            # The remaining path specifications are not processed on abort.
            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            extraction_worker = TestFileEntryRecordingExtractionWorker(
                process_to_abort=test_process
            )
            test_process._extraction_worker = extraction_worker
            test_process._parser_mediator = self._CreateParserMediator(
                task_storage_writer
            )
            task = tasks.Task(session_identifier=session.identifier)
            task.path_specs = path_specs
            test_process._ProcessTask(task)

            self.assertTrue(task.aborted)
            self.assertEqual(extraction_worker.processed_locations, test_file_paths[:1])
            self.assertEqual(test_process._number_of_consumed_sources, 1)

    def testStartAndStopProfiling(self):
        """Tests the _StartProfiling and _StopProfiling functions."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.profiling.directory = temp_directory
            configuration.profiling.profilers = set(
                [
                    "memory",
                    "parsers",
                    "processing",
                    "serializers",
                    "storage",
                    "task_queue",
                ]
            )
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            test_process._extraction_worker = TestEventExtractionWorker()

            test_process._StartProfiling(None)

            test_process._StartProfiling(configuration.profiling)
            test_process._StopProfiling()

    def testSignalAbort(self):
        """Tests the SignalAbort function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            test_process.SignalAbort()
            self.assertTrue(test_process._abort)

            # SignalAbort with extraction worker and parser mediator set.
            mock_worker = mock.MagicMock()
            mock_mediator = mock.MagicMock()
            test_process._extraction_worker = mock_worker
            test_process._parser_mediator = mock_mediator
            test_process.SignalAbort()
            mock_worker.SignalAbort.assert_called_once()
            mock_mediator.SignalAbort.assert_called_once()

    def testCacheFileSystem(self):
        """Tests the _CacheFileSystem function."""
        configuration = configurations.ProcessingConfiguration()
        test_process = extraction_process.ExtractionWorkerProcess(
            None, configuration, [], [], None, name="TestWorker"
        )

        fs1, fs2, fs3, fs4 = object(), object(), object(), object()
        test_process._CacheFileSystem(fs1)
        test_process._CacheFileSystem(fs2)
        test_process._CacheFileSystem(fs3)
        self.assertEqual(test_process._file_system_cache, [fs1, fs2, fs3])

        # Re-caching an existing entry when full moves it to the end.
        test_process._CacheFileSystem(fs1)
        self.assertEqual(test_process._file_system_cache, [fs2, fs3, fs1])

        # Caching a new entry when full evicts the oldest entry.
        test_process._CacheFileSystem(fs4)
        self.assertEqual(test_process._file_system_cache, [fs3, fs1, fs4])

    def testCreateParserMediator(self):
        """Tests the _CreateParserMediator function."""
        configuration = configurations.ProcessingConfiguration()
        test_process = extraction_process.ExtractionWorkerProcess(
            None, configuration, [], [], None, name="TestWorker"
        )
        resolver_context = context.Context()
        mediator = test_process._CreateParserMediator(
            resolver_context, configuration, [], []
        )
        self.assertIsNotNone(mediator)

    def testGetStatusWithWorkerProcessInfoAndProfiler(self):
        """Tests _GetStatus with worker, mediator, process info, and profiler."""
        configuration = configurations.ProcessingConfiguration()
        test_process = extraction_process.ExtractionWorkerProcess(
            None, configuration, [], [], None, name="TestWorker"
        )
        task_storage_writer = self._CreateStorageWriter()
        test_process._parser_mediator = self._CreateParserMediator(task_storage_writer)
        test_process._extraction_worker = TestEventExtractionWorker()
        test_process._process_information = process_info.ProcessInfo(os.getpid())
        test_process._memory_profiler = mock.MagicMock()

        status_attributes = test_process._GetStatus()
        self.assertEqual(status_attributes["identifier"], "TestWorker")
        test_process._memory_profiler.Sample.assert_called_once()

    def testProcessPathSpecEdgeCases(self):
        """Tests _ProcessPathSpec for None file entry, caching, and debug output."""
        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.debug_output = True

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            task_storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(task_storage_writer)
            extraction_worker = TestEventExtractionWorker()

            # OpenFileEntry returning None logs warning and returns cleanly.
            with mock.patch.object(
                path_spec_resolver.Resolver, "OpenFileEntry", return_value=None
            ):
                test_process._ProcessPathSpec(
                    extraction_worker, parser_mediator, path_spec
                )
            self.assertEqual(parser_mediator._number_of_extraction_warnings, 0)

            # Non-system-level, non-GZIP path spec caches the file system.
            fake_file_system = object()
            fake_file_entry = mock.MagicMock()
            fake_file_entry.GetFileSystem.return_value = fake_file_system
            fake_path_spec = mock.MagicMock()
            fake_path_spec.IsSystemLevel.return_value = False
            fake_path_spec.type_indicator = dfvfs_definitions.TYPE_INDICATOR_TSK

            with (
                mock.patch.object(
                    path_spec_resolver.Resolver,
                    "OpenFileEntry",
                    return_value=fake_file_entry,
                ),
                mock.patch.object(
                    parser_mediator,
                    "GetDisplayNameForPathSpec",
                    return_value="TSK:/test",
                ),
            ):
                test_process._ProcessPathSpec(
                    mock.MagicMock(), parser_mediator, fake_path_spec
                )
            self.assertIn(fake_file_system, test_process._file_system_cache)

            # Exception with debug_output=True produces warning and logs exception.
            test_process._ProcessPathSpec(None, parser_mediator, path_spec)
            self.assertEqual(parser_mediator._number_of_extraction_warnings, 1)

    def testProcessTaskWithProfilersAndFinalizeError(self):
        """Tests _ProcessTask with profilers enabled and finalize OSError."""
        session = sessions.Session()
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            test_process._extraction_worker = TestEventExtractionWorker()
            task_storage_writer = self._CreateStorageWriter()
            test_process._parser_mediator = self._CreateParserMediator(
                task_storage_writer
            )
            test_process._tasks_profiler = mock.MagicMock()
            test_process._serializers_profiler = mock.MagicMock()
            test_process._storage_profiler = mock.MagicMock()

            task = tasks.Task(session_identifier=session.identifier)
            with mock.patch.object(
                test_process,
                "_FinalizeTaskStorageWriter",
                side_effect=OSError("finalize error"),
            ):
                test_process._ProcessTask(task)

            self.assertEqual(test_process._tasks_profiler.Sample.call_count, 2)

    def testMainDirect(self):
        """Tests _Main directly in-process for normal, empty, and error paths."""
        session = sessions.Session()

        # 1. Normal execution with credentials, profilers, one task, then QueueAbort.
        with shared_test_lib.TempDirectory() as temp_directory:
            os.mkdir(os.path.join(temp_directory, "processed"))

            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE
            configuration.parser_filter_expression = "filestat"
            configuration.profiling.directory = temp_directory
            configuration.profiling.profilers = set(
                [
                    "analyzers",
                    "memory",
                    "processing",
                    "serializers",
                    "storage",
                    "tasks",
                ]
            )
            credential = configurations.CredentialConfiguration()
            credential.credential_type = "password"
            credential.credential_data = "secret"
            credential.path_spec = mock.MagicMock()
            configuration.credentials = [credential]

            task = tasks.Task(session_identifier=session.identifier)
            fake_queue = mock.MagicMock()
            fake_queue.PopItem.side_effect = [task, plaso_queue.QueueAbort()]

            test_process = extraction_process.ExtractionWorkerProcess(
                fake_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._pid = os.getpid()

            with mock.patch.object(
                path_spec_resolver.Resolver.key_chain, "SetCredential"
            ) as mock_set_cred:
                test_process._Main()

            mock_set_cred.assert_called_once_with(
                credential.path_spec,
                credential.credential_type,
                credential.credential_data,
            )
            self.assertEqual(
                test_process._status, definitions.STATUS_INDICATOR_COMPLETED
            )
            fake_queue.Close.assert_called_once_with(abort=False)

        # 2. QueueEmpty and QueueAlreadyClosed on Close.
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.parser_filter_expression = "filestat"

            fake_queue = mock.MagicMock()
            fake_queue.PopItem.side_effect = errors.QueueEmpty()
            fake_queue.Close.side_effect = errors.QueueAlreadyClosed()

            test_process = extraction_process.ExtractionWorkerProcess(
                fake_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._pid = os.getpid()
            test_process._Main()

            self.assertEqual(
                test_process._status, definitions.STATUS_INDICATOR_COMPLETED
            )

        # 3. Unhandled exception in loop -> abort path.
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.parser_filter_expression = "filestat"

            fake_queue = mock.MagicMock()
            fake_queue.PopItem.side_effect = RuntimeError("worker crash")

            test_process = extraction_process.ExtractionWorkerProcess(
                fake_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._pid = os.getpid()
            test_process._Main()

            self.assertTrue(test_process._abort)
            self.assertEqual(test_process._status, definitions.STATUS_INDICATOR_ABORTED)
            fake_queue.Close.assert_called_once_with(abort=True)


if __name__ == "__main__":
    unittest.main()
