#!/usr/bin/env python3
"""Tests for the multi-processing worker process."""

import os
import unittest

import zmq

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.lib import errors as dfvfs_errors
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
from plaso.storage import factory as storage_factory

from tests import test_lib as shared_test_lib
from tests.multi_process import test_lib


class _AttributePatch:
    """Context manager that temporarily replaces an attribute."""

    def __init__(self, target, attribute_name, value):
        """Initializes an attribute patch.

        Args:
          target (object): object or module whose attribute is replaced.
          attribute_name (str): name of the attribute to replace.
          value (object): temporary replacement value.
        """
        super().__init__()
        self._attribute_name = attribute_name
        self._had_attribute = False
        self._original_value = None
        self._target = target
        self._value = value

    def __enter__(self):
        """Replaces the attribute."""
        target_dict = getattr(self._target, "__dict__", None)
        if target_dict is not None:
            self._had_attribute = self._attribute_name in target_dict
            if self._had_attribute:
                self._original_value = target_dict[self._attribute_name]
        else:
            self._had_attribute = True
            self._original_value = getattr(self._target, self._attribute_name)
        setattr(self._target, self._attribute_name, self._value)

    def __exit__(self, unused_exception_type, unused_value, unused_traceback):
        """Restores the original attribute."""
        if self._had_attribute:
            setattr(self._target, self._attribute_name, self._original_value)
        else:
            delattr(self._target, self._attribute_name)


class TestFileEntry:
    """File entry stand-in for testing.

    Attributes:
      path_spec (dfvfs.PathSpec): path specification.
    """

    def __init__(self, path_spec, file_system):
        """Initializes a file entry stand-in.

        Args:
          path_spec (dfvfs.PathSpec): path specification.
          file_system (object): file system returned by GetFileSystem.
        """
        super().__init__()
        self._file_system = file_system
        self.path_spec = path_spec

    def GetFileSystem(self):
        """Retrieves the file system.

        Returns:
          object: file system.
        """
        return self._file_system


class TestMemoryProfiler:
    """Memory profiler for testing.

    Attributes:
      samples (list[tuple[str, int]]): recorded (profile_name, used_memory)
          samples.
    """

    def __init__(self):
        """Initializes a memory profiler for testing."""
        super().__init__()
        self.samples = []

    def Sample(self, profile_name, used_memory):
        """Takes a sample for profiling.

        Args:
          profile_name (str): name of the profile to sample.
          used_memory (int): amount of used memory in bytes.
        """
        self.samples.append((profile_name, used_memory))


class TestTasksProfiler:
    """Tasks profiler for testing.

    Attributes:
      samples (list[tuple[Task, str]]): recorded (task, status) samples.
    """

    def __init__(self):
        """Initializes a tasks profiler for testing."""
        super().__init__()
        self.samples = []

    def Sample(self, task, status):
        """Takes a sample of the status of a task for profiling.

        Args:
          task (Task): task.
          status (str): status.
        """
        self.samples.append((task, status))


class TestTaskQueue(plaso_queue.Queue):
    """Task queue for testing.

    Attributes:
      close_calls (list[bool]): abort values passed to Close.
    """

    def __init__(self, items=None, pop_error=None, close_error=None):
        """Initializes a task queue for testing.

        Args:
          items (Optional[list[object]]): items to return from PopItem.
          pop_error (Optional[Exception]): exception to raise from PopItem.
          close_error (Optional[Exception]): exception to raise from Close.
        """
        super().__init__()
        self._close_error = close_error
        self._items = list(items) if items is not None else []
        self._pop_error = pop_error
        self.close_calls = []

    def Close(self, abort=False):
        """Closes the queue.

        Args:
          abort (Optional[bool]): whether the Close is the result of an abort
              condition. If True, queue contents may be lost.
        """
        self.close_calls.append(abort)
        if self._close_error is not None:
            raise self._close_error

    def IsEmpty(self):
        """Determines if the queue is empty.

        Returns:
          bool: True if the queue is empty.
        """
        return not self._items

    def Open(self):
        """Opens the queue."""
        return

    def PopItem(self):
        """Pops an item off the queue.

        Returns:
          object: item from the queue.

        Raises:
          QueueEmpty: when the queue is empty.
        """
        if self._pop_error is not None:
            raise self._pop_error
        if not self._items:
            raise errors.QueueEmpty()
        return self._items.pop(0)

    def PushItem(self, item, block=True):  # pylint: disable=unused-argument
        """Pushes an item onto the queue.

        Args:
          item (object): item to add.
          block (Optional[bool]): whether to block if the queue is full.
        """
        self._items.append(item)


class TestSignalAbortTaskQueue(zeromq_queue.ZeroMQRequestConnectQueue):
    """Task queue for testing that signals a process to abort when opened.

    Attributes:
      number_of_requests (int): number of times an item was requested.
      process (MultiProcessBaseProcess): process to signal to abort.
    """

    def __init__(self, **kwargs):
        """Initializes a task queue for testing."""
        super().__init__(**kwargs)
        self.number_of_requests = 0
        self.process = None

    def _CreateZMQSocket(self):
        """Creates a ZeroMQ socket."""
        # At this point the terminate event does not exist, hence the signal cannot
        # abort the task queue.
        self.process.SignalAbort()
        super()._CreateZMQSocket()

    def _ReceiveItemOnActivity(self, zmq_socket, deserialize=True):
        """Receives an item, which is a QueueAbort to prevent waiting for a task.

        Args:
          zmq_socket (zmq.Socket): used to the receive the item.
          deserialize (Optional[bool]): True if the received item should be
              deserialized (unpickled), False if it should be discarded.

        Returns:
          QueueAbort: queue abort.
        """
        self.number_of_requests += 1
        return plaso_queue.QueueAbort()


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


class TestEventExtractionWorkerWithMissingDirectory(worker.EventExtractionWorker):
    """Event extraction worker for testing with a missing local directory."""

    def __init__(self, missing_path_spec):
        """Initializes an event extraction worker for testing.

        Args:
          missing_path_spec (dfvfs.PathSpec): path specification of a local
              directory that does not exist.
        """
        super().__init__()
        self._missing_path_spec = missing_path_spec

    def PopLocalDirectoryPathSpec(self):
        """Pops the path specification of a sub directory to process locally.

        Returns:
          dfvfs.PathSpec: path specification of a sub directory or None if there
              are no more sub directories to process locally.
        """
        if self._missing_path_spec:
            path_spec = self._missing_path_spec
            self._missing_path_spec = None
            return path_spec

        return super().PopLocalDirectoryPathSpec()


class TestStorageFileRecordingExtractionWorker(worker.EventExtractionWorker):
    """Event extraction worker that records if the task storage file exists.

    Attributes:
      storage_file_exists (list[bool]): whether the task storage file existed, per
          processed file entry.
    """

    def __init__(self, storage_file_path):
        """Initializes an event extraction worker.

        Args:
          storage_file_path (str): path of the task storage file.
        """
        super().__init__()
        self._storage_file_path = storage_file_path
        self.storage_file_exists = []

    # pylint: disable=unused-argument
    def ProcessFileEntry(self, parser_mediator, file_entry):
        """Processes a file entry.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          file_entry (dfvfs.FileEntry): file entry.
        """
        self.storage_file_exists.append(os.path.exists(self._storage_file_path))


class TestExtractionWorkerProcess(extraction_process.ExtractionWorkerProcess):
    """Extraction worker process for testing."""

    _MAXIMUM_NUMBER_OF_LOCAL_DIRECTORIES = 1


class WorkerProcessTest(test_lib.MultiProcessingTestCase):
    """Tests the multi-processing worker process."""

    # pylint: disable=protected-access

    _PROCESS_JOIN_TIMEOUT = 60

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
        with shared_test_lib.TempDirectory() as temp_directory:
            output_task_queue.Open()

            # The queue has a non-daemon thread that only stops when the queue is
            # closed.
            test_process = None
            try:
                input_task_queue = zeromq_queue.ZeroMQRequestConnectQueue(
                    delay_open=True,
                    linger_seconds=0,
                    name="test input task queue",
                    port=output_task_queue.port,
                    timeout_seconds=self._QUEUE_TIMEOUT,
                )
                configuration = configurations.ProcessingConfiguration()
                configuration.task_storage_path = temp_directory

                test_process = extraction_process.ExtractionWorkerProcess(
                    input_task_queue, configuration, [], [], None, name="TestWorker"
                )
                test_process.start()

                output_task_queue.PushItem(plaso_queue.QueueAbort(), block=False)

                # Wait for the process to dequeue the abort and exit, before the
                # task queue is closed, otherwise the abort can be lost and the
                # process keeps waiting for a task.
                test_process.join(timeout=self._PROCESS_JOIN_TIMEOUT)
                self.assertFalse(test_process.is_alive())
                self.assertEqual(test_process.exitcode, 0)

            finally:
                if test_process and test_process.is_alive():
                    test_process.kill()
                    test_process.join()

                output_task_queue.Close(abort=True)

    def testMainWithAbortedTaskQueue(self):
        """Tests the _Main function with an aborted task queue."""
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
        input_task_queue.Open()
        input_task_queue.Close(abort=True)

        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                input_task_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._pid = os.getpid()
            test_process._Main()

            output_task_queue.Close(abort=True)

            # Test that no task was processed, which would have failed.
            self.assertFalse(test_process._abort)
            self.assertEqual(
                test_process._status, definitions.STATUS_INDICATOR_COMPLETED
            )

    def testMainWithSignalAbortOnOpen(self):
        """Tests the _Main function with an abort signal when opening the queue."""
        input_task_queue = TestSignalAbortTaskQueue(
            delay_open=True,
            linger_seconds=0,
            name="test input task queue",
            port=5555,
            timeout_seconds=self._QUEUE_TIMEOUT,
        )
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                input_task_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._pid = os.getpid()
            input_task_queue.process = test_process

            test_process._Main()

            # Prevent an unsent request from blocking the ZeroMQ context.
            input_task_queue._zmq_socket.close(linger=0)

            self.assertEqual(input_task_queue.number_of_requests, 0)
            self.assertTrue(input_task_queue._terminate_event.is_set())
            self.assertEqual(test_process._status, definitions.STATUS_INDICATOR_ABORTED)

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

    def testProcessTaskWithLocalDirectories(self):
        """Tests the _ProcessTask function with local directory processing."""
        test_file_path = self._GetTestFilePath(["ext4.raw"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_EXT, location="/", parent=os_path_spec
        )

        session = sessions.Session()
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

            os.mkdir(os.path.join(temp_directory, "processed"))

            test_process = TestExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            test_process._extraction_worker = worker.EventExtractionWorker()
            test_process._extraction_worker.SetLocalDirectoryProcessing(True)

            task_storage_writer = self._CreateStorageWriter()
            test_process._parser_mediator = self._CreateParserMediator(
                task_storage_writer
            )
            task = tasks.Task(session_identifier=session.identifier)
            task.path_specs = [path_spec]
            test_process._ProcessTask(task)

            self.assertEqual(test_process._number_of_consumed_sources, 2)
            self.assertEqual(test_process._number_of_local_sources, 1)
            self.assertEqual(
                [
                    local_path_spec.location
                    for local_path_spec in task.local_directory_path_specs
                ],
                ["/a_directory"],
            )
            self.assertEqual(test_process._GetStatus()["number_of_produced_sources"], 6)
            self.assertIsNone(
                test_process._extraction_worker.PopLocalDirectoryPathSpec()
            )

            storage_file_path = test_process._GetProcessedStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            storage_reader = storage_factory.StorageFactory.CreateStorageReaderForFile(
                storage_file_path
            )
            try:
                stored_task = storage_reader.GetAttributeContainerByIndex("task", 0)
                self.assertEqual(
                    [
                        local_path_spec.location
                        for local_path_spec in stored_task.local_directory_path_specs
                    ],
                    ["/a_directory"],
                )

                event_source_locations = sorted(
                    event_source.path_spec.location
                    for event_source in storage_reader.GetAttributeContainers(
                        "event_source"
                    )
                )
            finally:
                storage_reader.Close()

        # The sub directories are processed depth-first, where "/a_directory" is
        # processed as part of the task and "/lost+found" is produced as an event
        # source, since only 1 sub directory is processed as part of the task.
        self.assertEqual(
            event_source_locations,
            [
                "/a_directory/a_file",
                "/a_directory/another_file",
                "/a_link",
                "/lost+found",
                "/passwords.txt",
            ],
        )

    def _ProcessTaskWithDirectory(self, number_of_retries=0):
        """Processes a task with the root directory of a test image.

        Args:
          number_of_retries (Optional[int]): number of retries of the task.

        Returns:
          tuple[int, list[str], list[ExtractionWarning]]: number of consumed
              sources, sorted locations of the event sources and extraction
              warnings.
        """
        test_file_path = self._GetTestFilePath(["ext4.raw"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_EXT, location="/", parent=os_path_spec
        )

        session = sessions.Session()
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

            os.mkdir(os.path.join(temp_directory, "processed"))

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            test_process._extraction_worker = worker.EventExtractionWorker()
            test_process._extraction_worker.SetLocalDirectoryProcessing(True)

            task_storage_writer = self._CreateStorageWriter()
            test_process._parser_mediator = self._CreateParserMediator(
                task_storage_writer
            )
            task = tasks.Task(session_identifier=session.identifier)
            task.number_of_retries = number_of_retries
            task.path_specs = [path_spec]
            test_process._ProcessTask(task)

            storage_file_path = test_process._GetProcessedStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            storage_reader = storage_factory.StorageFactory.CreateStorageReaderForFile(
                storage_file_path
            )
            try:
                event_source_locations = sorted(
                    event_source.path_spec.location
                    for event_source in storage_reader.GetAttributeContainers(
                        "event_source"
                    )
                )
                extraction_warnings = list(
                    storage_reader.GetAttributeContainers("extraction_warning")
                )
            finally:
                storage_reader.Close()

        return (
            test_process._number_of_consumed_sources,
            event_source_locations,
            extraction_warnings,
        )

    def testProcessTaskWithLocalDirectoryError(self):
        """Tests the _ProcessTask function with a local directory that fails."""
        open_file_entry = path_spec_resolver.Resolver.OpenFileEntry
        opened_locations = []

        def _OpenFileEntry(path_spec, resolver_context=None):
            opened_locations.append(path_spec.location)
            if path_spec.location == "/a_directory":
                raise dfvfs_errors.BackEndError("Unable to open directory.")

            return open_file_entry(path_spec, resolver_context=resolver_context)

        with _AttributePatch(
            path_spec_resolver.Resolver, "OpenFileEntry", _OpenFileEntry
        ):
            number_of_consumed_sources, event_source_locations, extraction_warnings = (
                self._ProcessTaskWithDirectory()
            )

        # The other sub directory is still processed and every directory is opened
        # once.
        self.assertEqual(number_of_consumed_sources, 3)
        self.assertEqual(sorted(opened_locations), ["/", "/a_directory", "/lost+found"])
        self.assertEqual(event_source_locations, ["/a_link", "/passwords.txt"])

        self.assertEqual(len(extraction_warnings), 1)
        self.assertEqual(extraction_warnings[0].path_spec.location, "/a_directory")
        self.assertEqual(
            extraction_warnings[0].message,
            "unable to process path specification with error: Unable to open "
            "directory.",
        )

    def testProcessTaskWithRetryTask(self):
        """Tests the _ProcessTask function with a retry task."""
        number_of_consumed_sources, event_source_locations, extraction_warnings = (
            self._ProcessTaskWithDirectory(number_of_retries=1)
        )

        # The sub directories are produced as event sources instead of being
        # processed as part of the task.
        self.assertEqual(number_of_consumed_sources, 1)
        self.assertEqual(
            event_source_locations,
            ["/a_directory", "/a_link", "/lost+found", "/passwords.txt"],
        )
        self.assertEqual(extraction_warnings, [])

    def testProcessTaskWithMissingLocalDirectory(self):
        """Tests the _ProcessTask function with a missing local directory."""
        session = sessions.Session()
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

            os.mkdir(os.path.join(temp_directory, "processed"))

            missing_path = os.path.join(temp_directory, "missing")
            missing_path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=missing_path
            )
            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS,
                location=os.path.join(temp_directory, "processed"),
            )

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            test_process._extraction_worker = (
                TestEventExtractionWorkerWithMissingDirectory(missing_path_spec)
            )
            test_process._extraction_worker.SetLocalDirectoryProcessing(True)

            task_storage_writer = self._CreateStorageWriter()
            test_process._parser_mediator = self._CreateParserMediator(
                task_storage_writer
            )
            task = tasks.Task(session_identifier=session.identifier)
            task.path_specs = [path_spec]
            test_process._ProcessTask(task)

            storage_file_path = test_process._GetProcessedStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            storage_reader = storage_factory.StorageFactory.CreateStorageReaderForFile(
                storage_file_path
            )
            try:
                event_source_locations = [
                    event_source.path_spec.location
                    for event_source in storage_reader.GetAttributeContainers(
                        "event_source"
                    )
                ]
            finally:
                storage_reader.Close()

        # A local directory that cannot be opened is produced as an event source,
        # so that the foreman produces an extraction warning for it.
        self.assertEqual(event_source_locations, [missing_path])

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

    def testProcessTaskWithInMemoryStorage(self):
        """Tests the _ProcessTask function keeps the task storage in memory."""
        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )

        session = sessions.Session()
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.task_storage_format = definitions.STORAGE_FORMAT_SQLITE

            os.mkdir(os.path.join(temp_directory, "processed"))

            test_process = extraction_process.ExtractionWorkerProcess(
                None, configuration, [], [], None, name="TestWorker"
            )
            task = tasks.Task(session_identifier=session.identifier)
            task.path_specs = [path_spec]

            storage_file_path = test_process._GetTaskStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            extraction_worker = TestStorageFileRecordingExtractionWorker(
                storage_file_path
            )
            test_process._extraction_worker = extraction_worker

            task_storage_writer = self._CreateStorageWriter()
            test_process._parser_mediator = self._CreateParserMediator(
                task_storage_writer
            )
            test_process._ProcessTask(task)

            # The task storage file is only written after the task was processed.
            self.assertEqual(extraction_worker.storage_file_exists, [False])

            processed_storage_file_path = test_process._GetProcessedStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            self.assertTrue(os.path.exists(processed_storage_file_path))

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
            extraction_worker = TestEventExtractionWorker()
            task_storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(task_storage_writer)
            test_process._extraction_worker = extraction_worker
            test_process._parser_mediator = parser_mediator
            test_process.SignalAbort()
            self.assertTrue(extraction_worker._abort)
            self.assertTrue(parser_mediator._abort)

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
        memory_profiler = TestMemoryProfiler()
        test_process._memory_profiler = memory_profiler

        status_attributes = test_process._GetStatus()
        self.assertEqual(status_attributes["identifier"], "TestWorker")
        self.assertEqual(len(memory_profiler.samples), 1)
        self.assertEqual(memory_profiler.samples[0][0], "main")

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

            def _OpenNoneFileEntry(unused_path_spec, resolver_context=None):
                _ = resolver_context

            # OpenFileEntry returning None logs warning and returns cleanly.
            with _AttributePatch(
                path_spec_resolver.Resolver, "OpenFileEntry", _OpenNoneFileEntry
            ):
                test_process._ProcessPathSpec(
                    extraction_worker, parser_mediator, path_spec
                )
            self.assertEqual(parser_mediator._number_of_extraction_warnings, 0)

            # Non-system-level, non-GZIP path spec caches the file system.
            tsk_path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_TSK,
                location="/test",
                parent=path_spec,
            )
            fake_file_system = object()
            fake_file_entry = TestFileEntry(tsk_path_spec, fake_file_system)
            recording_worker = TestFileEntryRecordingExtractionWorker()

            def _OpenFakeFileEntry(unused_path_spec, resolver_context=None):
                _ = resolver_context
                return fake_file_entry

            with _AttributePatch(
                path_spec_resolver.Resolver, "OpenFileEntry", _OpenFakeFileEntry
            ):
                test_process._ProcessPathSpec(
                    recording_worker, parser_mediator, tsk_path_spec
                )
            self.assertIn(fake_file_system, test_process._file_system_cache)
            self.assertEqual(recording_worker.processed_locations, ["/test"])

            # Exception with debug_output=True produces warning and logs exception.
            test_process._ProcessPathSpec(None, parser_mediator, path_spec)
            self.assertEqual(parser_mediator._number_of_extraction_warnings, 1)

    def testProcessTaskWithProfilersAndFinalizeError(self):
        """Tests _ProcessTask with profilers enabled and finalize OSError."""
        session = sessions.Session()
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.profiling.directory = temp_directory
            configuration.profiling.profilers = set(["serializers", "storage"])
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
            tasks_profiler = TestTasksProfiler()
            test_process._StartProfiling(configuration.profiling)
            test_process._tasks_profiler = tasks_profiler

            task = tasks.Task(session_identifier=session.identifier)
            try:
                # Omit the processed subdirectory so finalization raises OSError.
                test_process._ProcessTask(task)
            finally:
                test_process._tasks_profiler = None
                test_process._StopProfiling()

            self.assertEqual(
                tasks_profiler.samples,
                [
                    (task, "processing_started"),
                    (task, "processing_completed"),
                ],
            )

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
            credential.path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=temp_directory
            )
            configuration.credentials = [credential]

            task = tasks.Task(session_identifier=session.identifier)
            fake_queue = TestTaskQueue(items=[task, plaso_queue.QueueAbort()])

            test_process = extraction_process.ExtractionWorkerProcess(
                fake_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._pid = os.getpid()

            set_credential_calls = []

            def _RecordSetCredential(path_spec, credential_type, credential_data):
                set_credential_calls.append(
                    (path_spec, credential_type, credential_data)
                )

            with _AttributePatch(
                path_spec_resolver.Resolver.key_chain,
                "SetCredential",
                _RecordSetCredential,
            ):
                test_process._Main()

            self.assertEqual(
                set_credential_calls,
                [
                    (
                        credential.path_spec,
                        credential.credential_type,
                        credential.credential_data,
                    )
                ],
            )
            self.assertEqual(
                test_process._status, definitions.STATUS_INDICATOR_COMPLETED
            )
            self.assertEqual(fake_queue.close_calls, [False])

        # 2. QueueEmpty and QueueAlreadyClosed on Close.
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.parser_filter_expression = "filestat"

            fake_queue = TestTaskQueue(
                pop_error=errors.QueueEmpty(),
                close_error=errors.QueueAlreadyClosed(),
            )

            test_process = extraction_process.ExtractionWorkerProcess(
                fake_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._pid = os.getpid()
            test_process._Main()

            self.assertEqual(
                test_process._status, definitions.STATUS_INDICATOR_COMPLETED
            )
            self.assertEqual(fake_queue.close_calls, [False])

        # 3. Unhandled exception in loop -> abort path.
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.parser_filter_expression = "filestat"

            fake_queue = TestTaskQueue(pop_error=RuntimeError("worker crash"))

            test_process = extraction_process.ExtractionWorkerProcess(
                fake_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._pid = os.getpid()
            test_process._Main()

            self.assertTrue(test_process._abort)
            self.assertEqual(test_process._status, definitions.STATUS_INDICATOR_ABORTED)
            self.assertEqual(fake_queue.close_calls, [True])

    def testSignalAbortWithTaskQueue(self):
        """Tests the SignalAbort function with a task queue."""
        input_task_queue = zeromq_queue.ZeroMQRequestConnectQueue(
            delay_open=True,
            linger_seconds=0,
            name="test input task queue",
            port=5555,
            timeout_seconds=self._QUEUE_TIMEOUT,
        )
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                input_task_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._status = definitions.STATUS_INDICATOR_RUNNING

            # Test with a task queue that is not opened.
            test_process.SignalAbort()
            self.assertTrue(test_process._abort)
            self.assertIsNone(input_task_queue._terminate_event)

            # Test that a next signal aborts a task queue that was opened since.
            input_task_queue.Open()
            try:
                self.assertFalse(input_task_queue._terminate_event.is_set())

                test_process.SignalAbort()
                self.assertTrue(input_task_queue._terminate_event.is_set())
                self.assertIsNone(input_task_queue.PopItem())

            finally:
                input_task_queue.Close(abort=True)
                input_task_queue._zmq_socket.close(linger=0)

    def testSignalAbortWhileWaitingForTask(self):
        """Tests SIGTERM while the worker is waiting for a task that never comes."""
        # A reply socket that receives the request for a task but never replies,
        # like when the QueueAbort was not received.
        zmq_context = zmq.Context()  # pylint: disable=abstract-class-instantiated
        zmq_socket = zmq_context.socket(zmq.REP)
        zmq_socket.setsockopt(zmq.LINGER, 0)
        port = zmq_socket.bind_to_random_port("tcp://127.0.0.1")

        input_task_queue = zeromq_queue.ZeroMQRequestConnectQueue(
            delay_open=True,
            linger_seconds=0,
            name="test input task queue",
            port=port,
            timeout_seconds=self._QUEUE_TIMEOUT,
        )
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = extraction_process.ExtractionWorkerProcess(
                input_task_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process.start()
            try:
                # Wait for the request for a task, at which point the worker is
                # waiting for the reply.
                self.assertTrue(zmq_socket.poll(30000))
                zmq_socket.recv_multipart()

                test_process.terminate()
                test_process.join(timeout=20)
                is_alive = test_process.is_alive()

            finally:
                if test_process.is_alive():
                    test_process.kill()
                    test_process.join()

                zmq_socket.close()
                zmq_context.term()

            self.assertFalse(is_alive)
            if os.name != "nt":
                self.assertEqual(test_process.exitcode, 0)

    def testMainWithVFSBackEnd(self):
        """Tests the _Main function with a preferred dfVFS back-end."""
        for name in (
            "PREFERRED_EXT_BACK_END",
            "PREFERRED_FAT_BACK_END",
            "PREFERRED_GPT_BACK_END",
            "PREFERRED_HFS_BACK_END",
            "PREFERRED_NTFS_BACK_END",
        ):
            self.addCleanup(
                setattr, dfvfs_definitions, name, getattr(dfvfs_definitions, name)
            )

        dfvfs_definitions.PREFERRED_NTFS_BACK_END = (
            dfvfs_definitions.TYPE_INDICATOR_NTFS
        )

        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.parser_filter_expression = "filestat"
            configuration.task_storage_path = temp_directory
            configuration.vfs_back_end = "tsk"

            test_queue = TestTaskQueue(items=[plaso_queue.QueueAbort()])

            test_process = extraction_process.ExtractionWorkerProcess(
                test_queue, configuration, [], [], None, name="TestWorker"
            )
            test_process._pid = os.getpid()
            test_process._Main()

        self.assertEqual(
            dfvfs_definitions.PREFERRED_NTFS_BACK_END,
            dfvfs_definitions.TYPE_INDICATOR_TSK,
        )


if __name__ == "__main__":
    unittest.main()
