"""The task-based multi-process processing extraction engine."""

import heapq
import logging
import multiprocessing
import os
import time
import traceback

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.lib import errors as dfvfs_errors
from dfvfs.resolver import context
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.containers import event_sources
from plaso.containers import events
from plaso.containers import tasks
from plaso.containers import warnings
from plaso.engine import extractors
from plaso.engine import path_helper
from plaso.engine import timeliner
from plaso.lib import definitions
from plaso.lib import errors
from plaso.lib import loggers
from plaso.multi_process import extraction_process
from plaso.multi_process import logger
from plaso.multi_process import merge_helpers
from plaso.multi_process import plaso_queue
from plaso.multi_process import task_engine
from plaso.multi_process import task_manager
from plaso.multi_process import zeromq_queue


class _EventSourceHeap:
    """Class that defines an event source heap."""

    def __init__(self, maximum_number_of_items=50000):
        """Initializes an event source heap.

        Args:
          maximum_number_of_items (Optional[int]): maximum number of items in the heap.
        """
        super().__init__()
        self._heap = []
        self._maximum_number_of_items = maximum_number_of_items

    def __len__(self):
        """Determines the number of event sources in the heap.

        Returns:
          int: number of event sources in the heap.
        """
        return len(self._heap)

    def IsFull(self):
        """Determines if the heap is full.

        Returns:
          bool: True if the heap is full, False otherwise.
        """
        return len(self._heap) >= self._maximum_number_of_items

    def PeekEventSource(self):
        """Retrieves the first event source from the heap without removing it.

        Returns:
          EventSource: an event source or None on if no event source is available.
        """
        try:
            _, _, event_source = self._heap[0]

        except IndexError:
            return None

        return event_source

    def PopEventSource(self):
        """Pops an event source from the heap.

        Returns:
          EventSource: an event source or None on if no event source is available.
        """
        try:
            _, _, event_source = heapq.heappop(self._heap)

        except IndexError:
            return None

        return event_source

    def PushEventSource(self, event_source):
        """Pushes an event source onto the heap.

        Args:
          event_source (EventSource): event source.
        """
        if event_source.file_entry_type == (
            dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY
        ):
            weight = 1
        else:
            weight = 100

        heap_values = (weight, time.time(), event_source)
        heapq.heappush(self._heap, heap_values)


class ExtractionMultiProcessEngine(task_engine.TaskMultiProcessEngine):
    """Task-based multi-process extraction engine.

    This class contains functionality to:
    * monitor and manage extraction tasks;
    * merge results returned by extraction worker processes.
    """

    _CONTAINER_TYPE_DATE_LESS_LOG_HELPER = events.DateLessLogHelper.CONTAINER_TYPE
    _CONTAINER_TYPE_EVENT_DATA = events.EventData.CONTAINER_TYPE
    _CONTAINER_TYPE_EVENT_DATA_STREAM = events.EventDataStream.CONTAINER_TYPE
    _CONTAINER_TYPE_EVENT_SOURCE = event_sources.EventSource.CONTAINER_TYPE
    _CONTAINER_TYPE_TASK = tasks.Task.CONTAINER_TYPE

    # Maximum number of dfVFS file system objects to cache in the foreman process.
    _FILE_SYSTEM_CACHE_SIZE = 3

    # Minimum and maximum number of seconds the task scheduler loop sleeps when
    # an iteration did not produce any work.
    _IDLE_SLEEP_MINIMUM_SECONDS = 0.001
    _IDLE_SLEEP_MAXIMUM_SECONDS = 0.05

    # Maximum number of concurrent tasks.
    _MAXIMUM_NUMBER_OF_TASKS = 10000

    # Maximum number of consecutive iterations of the task scheduler loop that
    # fail with an error, before processing is aborted.
    _MAXIMUM_NUMBER_OF_CONSECUTIVE_ERRORS = 100

    # Maximum number of path specifications of regular files that are processed
    # by a single task, to reduce the per-task overhead for many small files.
    _MAXIMUM_NUMBER_OF_PATH_SPECS_PER_TASK = 32

    # Size in bytes of the data of regular files that, when reached, stops more
    # path specifications being added to a task.
    _MAXIMUM_TASK_DATA_SIZE = 1024 * 1024

    _TASK_QUEUE_TIMEOUT_SECONDS = 2

    _WORKER_PROCESSES_MINIMUM = 2
    _WORKER_PROCESSES_MAXIMUM = 99

    _ZEROMQ_NO_WORKER_REQUEST_TIME_SECONDS = 10 * 60

    def __init__(
        self,
        maximum_number_of_tasks=None,
        number_of_worker_processes=0,
        replace_worker_processes=True,
        status_update_callback=None,
        worker_memory_limit=None,
        worker_timeout=None,
    ):
        """Initializes an engine.

        Args:
          maximum_number_of_tasks (Optional[int]): maximum number of concurrent
              tasks, where 0 represents no limit.
          number_of_worker_processes (Optional[int]): number of worker processes.
          replace_worker_processes (Optional[bool]): True if a worker process that
              is not functioning correctly should be replaced. If False processing
              is aborted when no worker processes are left.
          status_update_callback (Optional[function]): callback function for status
              updates.
          worker_memory_limit (Optional[int]): maximum amount of memory a worker is
              allowed to consume, where None represents the default memory limit
              and 0 represents no limit.
          worker_timeout (Optional[float]): number of minutes before a worker
              process that is not providing status updates is considered inactive,
              where None or 0.0 represents the default timeout.
        """
        if maximum_number_of_tasks is None:
            maximum_number_of_tasks = self._MAXIMUM_NUMBER_OF_TASKS

        if number_of_worker_processes < 1:
            # One worker for each "available" CPU (minus other processes).
            # The number here is derived from the fact that the engine starts up:
            # * A main process.
            #
            # If we want to utilize all CPUs on the system we therefore need to start
            # up workers that amounts to the total number of CPUs - the other
            # processes.
            try:
                cpu_count = multiprocessing.cpu_count() - 1

                if cpu_count <= self._WORKER_PROCESSES_MINIMUM:
                    cpu_count = self._WORKER_PROCESSES_MINIMUM

                elif cpu_count >= self._WORKER_PROCESSES_MAXIMUM:
                    cpu_count = self._WORKER_PROCESSES_MAXIMUM

            except NotImplementedError:
                logger.error(
                    f"Unable to determine number of CPUs defaulting to "
                    f"{self._WORKER_PROCESSES_MINIMUM:d} worker processes."
                )
                cpu_count = self._WORKER_PROCESSES_MINIMUM

            number_of_worker_processes = cpu_count

        if worker_memory_limit is None:
            worker_memory_limit = definitions.DEFAULT_WORKER_MEMORY_LIMIT

        if worker_timeout:
            # The worker timeout is specified in minutes.
            worker_timeout *= 60.0
        else:
            worker_timeout = definitions.DEFAULT_WORKER_TIMEOUT

        super().__init__()
        self._enable_sigsegv_handler = False
        self._event_data_timeliner = None
        self._file_system_cache = []
        self._maximum_number_of_containers = 50
        self._maximum_number_of_tasks = maximum_number_of_tasks
        self._merge_task = None
        self._merge_task_on_hold = None
        self._number_of_consumed_event_data = 0
        self._number_of_consumed_sources = 0
        self._number_of_produced_event_data = 0
        self._number_of_produced_events = 0
        self._number_of_produced_sources = 0
        self._number_of_worker_processes = number_of_worker_processes
        self._path_spec_extractor = extractors.PathSpecExtractor()
        self._processed_event_source_identifiers = set()
        self._replace_worker_processes = replace_worker_processes
        self._resolver_context = context.Context()
        self._status = definitions.STATUS_INDICATOR_IDLE
        self._status_update_callback = status_update_callback
        self._system_configurations = None
        self._task_manager = task_manager.TaskManager()
        self._task_merge_helper = None
        self._task_merge_helper_on_hold = None
        self._task_queue = None
        self._task_queue_port = None
        self._task_storage_format = None
        self._windows_event_log_providers = None
        self._worker_memory_limit = worker_memory_limit
        self._worker_timeout = worker_timeout

    def _CacheFileSystem(self, file_system):
        """Caches a dfVFS file system object.

        Keeping and additional reference to a dfVFS file system object causes the
        object to remain cached in the resolver context. This minimizes the number
        times the file system is re-opened.

        Args:
          file_system (dfvfs.FileSystem): file system.
        """
        if file_system not in self._file_system_cache:
            if len(self._file_system_cache) == self._FILE_SYSTEM_CACHE_SIZE:
                self._file_system_cache.pop(0)
            self._file_system_cache.append(file_system)

        elif len(self._file_system_cache) == self._FILE_SYSTEM_CACHE_SIZE:
            # Move the file system to the end of the list to preserve the most
            # recently file system object.
            self._file_system_cache.remove(file_system)
            self._file_system_cache.append(file_system)

    def _CheckExcludedPathSpec(self, file_system, path_spec):
        """Determines if the path specification should be excluded from extraction.

        Args:
          file_system (dfvfs.FileSystem): file system which the path specification
              is part of.
          path_spec (dfvfs.PathSpec): path specification.

        Returns:
          bool: True if the path specification should be excluded from extraction.
        """
        for find_spec in self._excluded_file_system_find_specs or []:
            if find_spec.ComparePathSpecLocation(path_spec, file_system):
                return True

        return False

    def _CollectInitialEventSources(self, storage_writer, file_system_path_specs):
        """Collects the initial event sources.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          file_system_path_specs (list[dfvfs.PathSpec]): path specifications of
              the source file systems to process.
        """
        self._status = definitions.STATUS_INDICATOR_COLLECTING

        included_find_specs = self.GetCollectionIncludedFindSpecs()

        for file_system_path_spec in file_system_path_specs:
            if self._abort:
                break

            try:
                file_system = path_spec_resolver.Resolver.OpenFileSystem(
                    file_system_path_spec, resolver_context=self._resolver_context
                )
                path_spec_generator = self._path_spec_extractor.ExtractPathSpecs(
                    file_system_path_spec,
                    find_specs=included_find_specs,
                    recurse_file_system=False,
                    resolver_context=self._resolver_context,
                )
                for path_spec in path_spec_generator:
                    if self._abort:
                        break

                    if self._CheckExcludedPathSpec(file_system, path_spec):
                        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(
                            path_spec
                        )
                        logger.debug(f"Excluded from extraction: {display_name:s}.")
                        continue

                    event_source = event_sources.EventSource(path_spec=path_spec)
                    storage_writer.AddAttributeContainer(event_source)

                    self._number_of_produced_sources += 1

                    # Update the foreman process status in case we are using a filter
                    # file.
                    self._UpdateForemanProcessStatus()

                    if self._status_update_callback:
                        self._status_update_callback(self._processing_status)

            except KeyboardInterrupt:
                self._abort = True

                self._processing_status.aborted = True
                if self._status_update_callback:
                    self._status_update_callback(self._processing_status)

            # All exceptions need to be caught here to prevent the foreman
            # from being killed by an uncaught exception.
            except Exception as exception:  # pylint: disable=broad-except
                warning_message = (
                    f"unable to process path specification with error: {exception!s}"
                )
                self._ProduceExtractionWarning(
                    storage_writer,
                    warning_message,
                    file_system_path_spec,
                )

    def _AddEventSourcesToTask(
        self, storage_writer, event_source_heap, path_specs, size
    ):
        """Adds regular file event sources from the event source heap to a task.

        Regular file event sources are added while they are the first in the heap,
        up to a maximum number of path specifications and size of data per task,
        so that many small files do not each require a separate task.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          event_source_heap (_EventSourceHeap): event source heap.
          path_specs (list[dfvfs.PathSpec]): path specifications of the task.
          size (int): size of the data of the regular file of the task.
        """
        # Leave event sources in the heap for the other worker processes.
        maximum_number_of_path_specs = min(
            self._MAXIMUM_NUMBER_OF_PATH_SPECS_PER_TASK,
            1 + len(event_source_heap) // max(1, self._number_of_worker_processes),
        )

        while (
            len(path_specs) < maximum_number_of_path_specs
            and size < self._MAXIMUM_TASK_DATA_SIZE
        ):
            event_source = event_source_heap.PeekEventSource()
            if (
                not event_source
                or event_source.file_entry_type
                != dfvfs_definitions.FILE_ENTRY_TYPE_FILE
            ):
                break

            event_source_heap.PopEventSource()
            self._number_of_consumed_sources += 1

            file_entry = self._OpenFileEntryToProcess(storage_writer, event_source)
            if file_entry:
                path_specs.append(event_source.path_spec)
                size += file_entry.size or 0

    def _CreateTask(
        self, storage_writer, session_identifier, event_source, event_source_heap=None
    ):
        """Creates a task to processes an event source.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          session_identifier (str): the identifier of the session the tasks are
              part of.
          event_source (EventSource): event source.
          event_source_heap (Optional[_EventSourceHeap]): event source heap to
              take additional regular file event sources from, where None
              represents that the task only processes the event source.

        Returns:
          Task: task or None if no task could be created.
        """
        file_entry = self._OpenFileEntryToProcess(storage_writer, event_source)
        if not file_entry:
            return None

        path_specs = [event_source.path_spec]

        if (
            event_source_heap is not None
            and event_source.file_entry_type == dfvfs_definitions.FILE_ENTRY_TYPE_FILE
        ):
            self._AddEventSourcesToTask(
                storage_writer, event_source_heap, path_specs, file_entry.size or 0
            )

        task = self._task_manager.CreateTask(
            session_identifier, storage_format=self._task_storage_format
        )
        task.file_entry_type = event_source.file_entry_type
        task.path_specs = path_specs

        return task

    def _FillEventSourceHeap(
        self, storage_writer, event_source_heap, start_with_first=False
    ):
        """Fills the event source heap with the available written event sources.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          event_source_heap (_EventSourceHeap): event source heap.
          start_with_first (Optional[bool]): True if the function should start
              with the first written event source.

        Returns:
          bool: True if event sources were added to the heap.
        """
        if self._processing_profiler:
            self._processing_profiler.StartTiming("fill_event_source_heap")

        has_added_event_sources = False

        if self._processing_profiler:
            self._processing_profiler.StartTiming("get_event_source")

        if start_with_first:
            event_source = storage_writer.GetFirstWrittenEventSource()
        else:
            event_source = storage_writer.GetNextWrittenEventSource()

        if self._processing_profiler:
            self._processing_profiler.StopTiming("get_event_source")

        while event_source:
            identifier = event_source.GetIdentifier()
            identifier_string = identifier.CopyToString() if identifier else None
            if identifier_string in self._processed_event_source_identifiers:
                self._processed_event_source_identifiers.discard(identifier_string)
            else:
                event_source_heap.PushEventSource(event_source)
                has_added_event_sources = True
                if event_source_heap.IsFull():
                    logger.debug("Event source heap is full.")
                    break

            if self._processing_profiler:
                self._processing_profiler.StartTiming("get_event_source")

            event_source = storage_writer.GetNextWrittenEventSource()

            if self._processing_profiler:
                self._processing_profiler.StopTiming("get_event_source")

        if self._processing_profiler:
            self._processing_profiler.StopTiming("fill_event_source_heap")

        return has_added_event_sources

    def _GetIdleSleepTime(self, idle_sleep_time):
        """Determines the next idle sleep time of the task scheduler loop.

        The sleep time is doubled on every consecutive idle iteration, starting
        with the minimum and up to the maximum idle sleep time.

        Args:
          idle_sleep_time (float): current idle sleep time in seconds or 0.0 if
              the previous iteration produced work.

        Returns:
          float: next idle sleep time in seconds.
        """
        if idle_sleep_time <= 0.0:
            return self._IDLE_SLEEP_MINIMUM_SECONDS

        return min(idle_sleep_time * 2.0, self._IDLE_SLEEP_MAXIMUM_SECONDS)

    def _GetPathSpecificationString(self, path_spec):
        """Retrieves a printable string representation of the path specification.

        Args:
          path_spec (dfvfs.PathSpec): path specification.

        Returns:
          str: printable string representation of the path specification.
        """
        return ", ".join(
            [
                line.translate(definitions.NON_PRINTABLE_CHARACTER_TRANSLATION_TABLE)
                for line in path_spec.comparable.split("\n")
            ]
        )

    def _MergeAttributeContainer(self, storage_writer, merge_helper, container):
        """Merges an attribute container from a task store into the storage writer.

        Args:
          storage_writer (StorageWriter): storage writer.
          merge_helper (ExtractionTaskMergeHelper): helper to merge attribute
              containers.
          container (AttributeContainer): attribute container.
        """
        self._status = definitions.STATUS_INDICATOR_MERGING

        if container.CONTAINER_TYPE in (
            self._CONTAINER_TYPE_DATE_LESS_LOG_HELPER,
            self._CONTAINER_TYPE_EVENT_DATA,
        ):
            event_data_stream_identifier = container.GetEventDataStreamIdentifier()
            event_data_stream_lookup_key = None
            if event_data_stream_identifier:
                event_data_stream_lookup_key = (
                    event_data_stream_identifier.CopyToString()
                )
                event_data_stream_identifier = (
                    merge_helper.GetAttributeContainerIdentifier(
                        event_data_stream_lookup_key
                    )
                )

            if event_data_stream_identifier:
                container.SetEventDataStreamIdentifier(event_data_stream_identifier)
            elif event_data_stream_lookup_key:
                identifier = container.GetIdentifier()
                identifier_string = identifier.CopyToString()

                message = (
                    f"Unable to merge {container.CONTAINER_TYPE:s} attribute "
                    f"container: {identifier_string:s} since corresponding event data "
                    f"stream: {event_data_stream_lookup_key:s} could not be found."
                )
                logger.error(message)
                self._ProduceMergeWarning(storage_writer, message)
                return

        elif container.CONTAINER_TYPE in (
            "windows_eventlog_message_table",
            "windows_wevt_template_event",
        ):
            message_file_identifier = container.GetMessageFileIdentifier()
            message_file_lookup_key = message_file_identifier.CopyToString()

            message_file_identifier = merge_helper.GetAttributeContainerIdentifier(
                message_file_lookup_key
            )
            if message_file_identifier:
                container.SetMessageFileIdentifier(message_file_identifier)
            else:
                identifier = container.GetIdentifier()
                identifier_string = identifier.CopyToString()

                if container.CONTAINER_TYPE == "windows_eventlog_message_table":
                    description = "Windows EventLog message table"
                else:
                    description = "WEVT_TEMPLATE event definition"

                message = (
                    f"Unable to merge {description:s} attribute container: "
                    f"{identifier_string:s} since corresponding Windows EventLog "
                    f"message file: {message_file_lookup_key:s} could not be found."
                )
                logger.error(message)
                self._ProduceMergeWarning(storage_writer, message)
                return

        elif container.CONTAINER_TYPE == "windows_eventlog_message_string":
            message_table_identifier = container.GetMessageTableIdentifier()
            message_table_lookup_key = message_table_identifier.CopyToString()

            message_table_identifier = merge_helper.GetAttributeContainerIdentifier(
                message_table_lookup_key
            )
            if message_table_identifier:
                container.SetMessageTableIdentifier(message_table_identifier)
            else:
                identifier = container.GetIdentifier()
                identifier_string = identifier.CopyToString()

                message = (
                    f"Unable to merge Windows EventLog message string attribute "
                    f"container: {identifier_string:s} since corresponding Windows "
                    f"EventLog message table: {message_table_lookup_key:s} could not "
                    f"be found."
                )
                logger.error(message)
                self._ProduceMergeWarning(storage_writer, message)
                return

        lookup_key = None
        if container.CONTAINER_TYPE in (
            self._CONTAINER_TYPE_EVENT_DATA,
            self._CONTAINER_TYPE_EVENT_DATA_STREAM,
            "windows_eventlog_message_file",
            "windows_eventlog_message_table",
        ):
            # Preserve the lookup key before adding it to the attribute container
            # store.
            identifier = container.GetIdentifier()
            lookup_key = identifier.CopyToString()

        storage_writer.AddAttributeContainer(container)

        if lookup_key:
            identifier = container.GetIdentifier()
            merge_helper.SetAttributeContainerIdentifier(lookup_key, identifier)

        if container.CONTAINER_TYPE == self._CONTAINER_TYPE_EVENT_DATA:
            self._number_of_produced_event_data += 1

            self._status = definitions.STATUS_INDICATOR_TIMELINING

            event_data_stream_identifier = container.GetEventDataStreamIdentifier()

            event_data_stream = None
            if event_data_stream_identifier:
                event_data_stream = storage_writer.GetAttributeContainerByIdentifier(
                    self._CONTAINER_TYPE_EVENT_DATA_STREAM,
                    event_data_stream_identifier,
                )

            # Generate events on merge.
            self._event_data_timeliner.ProcessEventData(
                storage_writer, container, event_data_stream
            )
            self._number_of_consumed_event_data += 1
            self._number_of_produced_events += (
                self._event_data_timeliner.number_of_produced_events
            )

        elif container.CONTAINER_TYPE == self._CONTAINER_TYPE_EVENT_SOURCE:
            self._number_of_produced_sources += 1

        self._status = definitions.STATUS_INDICATOR_RUNNING

    def _MergeAttributeContainers(
        self, storage_writer, merge_helper, maximum_number_of_containers=0
    ):
        """Merges attribute containers from a task store into the storage writer.

        Args:
          storage_writer (StorageWriter): storage writer.
          merge_helper (ExtractionTaskMergeHelper): helper to merge attribute
              containers.
          maximum_number_of_containers (Optional[int]): maximum number of
              containers to merge, where 0 represent no limit.

        Returns:
          int: number of containers merged.
        """
        number_of_containers = 0

        container = merge_helper.GetAttributeContainer()

        while container:
            number_of_containers += 1

            self._MergeAttributeContainer(storage_writer, merge_helper, container)

            if 0 < maximum_number_of_containers <= number_of_containers:
                break

            container = merge_helper.GetAttributeContainer()

        return number_of_containers

    def _MergeLocalDirectoryEventSources(self, storage_writer, task_storage_reader):
        """Merges event sources of locally processed sub directories.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          task_storage_reader (StorageReader): task storage reader.
        """
        if not hasattr(task_storage_reader, "GetAttributeContainerByIndex"):
            return

        stored_task = task_storage_reader.GetAttributeContainerByIndex(
            self._CONTAINER_TYPE_TASK, 0
        )
        local_directory_path_specs = (
            getattr(stored_task, "local_directory_path_specs", None) or []
        )
        for path_spec in local_directory_path_specs:
            event_source = event_sources.EventSource(
                file_entry_type=dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY,
                path_spec=path_spec,
            )
            storage_writer.AddAttributeContainer(event_source)

            identifier = event_source.GetIdentifier()
            if identifier:
                self._processed_event_source_identifiers.add(identifier.CopyToString())

            self._number_of_consumed_sources += 1
            self._number_of_produced_sources += 1

    def _MergeTaskStorage(self, storage_writer, session_identifier):
        """Merges a task storage with the session storage.

        This function checks all task stores that are ready to merge and updates
        the scheduled tasks. Note that to prevent this function holding up
        the task scheduling loop only the first available task storage is merged.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage used
              to merge task storage.
          session_identifier (str): the identifier of the session the tasks are
              part of.

        Returns:
          bool: True if task storage was processed or merged.
        """
        if self._processing_profiler:
            self._processing_profiler.StartTiming("merge_check")

        task_identifiers = self._GetProcessedTaskIdentifiers(
            self._task_storage_format, session_identifier
        )
        for task_identifier in task_identifiers:
            try:
                task = self._task_manager.GetProcessedTaskByIdentifier(task_identifier)

                self._task_manager.SampleTaskStatus(task, "processed")

                to_merge = self._task_manager.CheckTaskToMerge(task)
                if not to_merge:
                    self._RemoveProcessedTaskStorage(self._task_storage_format, task)

                    self._task_manager.RemoveTask(task)
                    self._task_manager.SampleTaskStatus(task, "removed_processed")

                else:
                    self._PrepareMergeTaskStorage(self._task_storage_format, task)
                    self._task_manager.UpdateTaskAsPendingMerge(task)

            except (KeyError, OSError, ValueError) as exception:
                logger.error(
                    f"Unable to retrieve task: {task_identifier:s} to prepare it to "
                    f"be merged with error: {exception!s}."
                )
                continue

        if self._processing_profiler:
            self._processing_profiler.StopTiming("merge_check")

        task = None
        if not self._task_merge_helper_on_hold:
            task = self._task_manager.GetTaskPendingMerge(self._merge_task)

        has_merged = bool(task_identifiers or task or self._task_merge_helper)

        if task or self._task_merge_helper:
            if self._processing_profiler:
                self._processing_profiler.StartTiming("merge")

            try:
                if task:
                    if self._task_merge_helper:
                        self._merge_task_on_hold = self._merge_task
                        self._task_merge_helper_on_hold = self._task_merge_helper

                        self._task_manager.SampleTaskStatus(
                            self._merge_task_on_hold, "merge_on_hold"
                        )

                    self._merge_task = task
                    try:
                        task_storage_reader = self._GetMergeTaskStorage(
                            self._task_storage_format, task
                        )
                        if task.file_entry_type in (
                            None,
                            dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY,
                        ):
                            self._MergeLocalDirectoryEventSources(
                                storage_writer, task_storage_reader
                            )

                        self._task_merge_helper = (
                            merge_helpers.ExtractionTaskMergeHelper(
                                task_storage_reader, task.identifier
                            )
                        )
                        self._task_manager.SampleTaskStatus(task, "merge_started")

                    except OSError as exception:
                        logger.error(
                            f"Unable to merge results of task: {task.identifier:s} "
                            f"with error: {exception!s}"
                        )
                        self._task_merge_helper = None

                if self._task_merge_helper:
                    merge_duration = time.time()

                    number_of_containers = self._MergeAttributeContainers(
                        storage_writer,
                        self._task_merge_helper,
                        maximum_number_of_containers=self._maximum_number_of_containers,
                    )
                    merge_duration = time.time() - merge_duration

                    fully_merged = self._task_merge_helper.fully_merged

                    if merge_duration > 0.0 and number_of_containers > 0:
                        # Limit the number of attribute containers from a single
                        # task-based storage file that are merged per loop to keep
                        # tasks flowing.
                        containers_per_second = number_of_containers / merge_duration
                        maximum_number_of_containers = max(
                            1, int(0.5 * containers_per_second)
                        )

                        if fully_merged:
                            self._maximum_number_of_containers = max(
                                self._maximum_number_of_containers,
                                maximum_number_of_containers,
                            )
                        else:
                            self._maximum_number_of_containers = (
                                maximum_number_of_containers
                            )

                else:
                    # TODO: Do something more sensible when this happens, perhaps
                    # retrying the task once that is implemented. For now, we mark
                    # the task as fully merged because we can't continue with it.
                    fully_merged = True
            finally:
                if self._processing_profiler:
                    self._processing_profiler.StopTiming("merge")

            if fully_merged:
                if self._task_merge_helper:
                    self._task_merge_helper.Close()

                try:
                    self._RemoveMergeTaskStorage(
                        self._task_storage_format, self._merge_task
                    )
                except OSError as exception:
                    logger.error(
                        f"Unable to remove merge task storage for task: "
                        f"{self._merge_task.identifier:s} with error: "
                        f"{exception!s}"
                    )
                try:
                    self._task_manager.CompleteTask(self._merge_task)

                except KeyError as exception:
                    logger.error(
                        f"Unable to complete task: {self._merge_task.identifier:s} "
                        f"with error: {exception!s}"
                    )

                if not self._task_merge_helper_on_hold:
                    self._merge_task = None
                    self._task_merge_helper = None
                else:
                    self._merge_task = self._merge_task_on_hold
                    self._task_merge_helper = self._task_merge_helper_on_hold

                    self._merge_task_on_hold = None
                    self._task_merge_helper_on_hold = None

                    self._task_manager.SampleTaskStatus(
                        self._merge_task, "merge_resumed"
                    )

        return has_merged

    def _OpenFileEntryToProcess(self, storage_writer, event_source):
        """Opens the file entry of an event source that is to be processed.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          event_source (EventSource): event source.

        Returns:
          dfvfs.FileEntry: file entry or None if the file entry could not be opened
              or is excluded from extraction.
        """
        try:
            file_entry = path_spec_resolver.Resolver.OpenFileEntry(
                event_source.path_spec, resolver_context=self._resolver_context
            )
            if file_entry is None:
                self._ProduceExtractionWarning(
                    storage_writer, "Unable to open file entry", event_source.path_spec
                )
                return None

            file_system = file_entry.GetFileSystem()
        except (
            OSError,
            dfvfs_errors.AccessError,
            dfvfs_errors.BackEndError,
            dfvfs_errors.PathSpecError,
        ) as exception:
            self._ProduceExtractionWarning(
                storage_writer,
                f"Unable to open file entry with error: {exception!s}",
                event_source.path_spec,
            )
            return None

        if (
            not event_source.path_spec.IsSystemLevel()
            and event_source.path_spec.type_indicator
            != dfvfs_definitions.TYPE_INDICATOR_GZIP
        ):
            self._CacheFileSystem(file_system)

        if self._CheckExcludedPathSpec(file_system, event_source.path_spec):
            display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(
                event_source.path_spec
            )
            logger.debug(f"Excluded from extraction: {display_name:s}.")
            return None

        return file_entry

    def _ProduceExtractionWarning(self, storage_writer, message, path_spec):
        """Produces an extraction warning and logs an error if that fails.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          message (str): message of the warning.
          path_spec (dfvfs.PathSpec): path specification or None if not available.
        """
        if path_spec:
            self._processing_status.error_path_specs.append(path_spec)

        warning = warnings.ExtractionWarning(message=message, path_spec=path_spec)
        try:
            storage_writer.AddAttributeContainer(warning)
        except Exception as exception:  # pylint: disable=broad-except
            logger.error(
                f"Unable to produce extraction warning with error: {exception!s}"
            )

    def _ProduceMergeWarning(self, storage_writer, message):
        """Produces an extraction warning for an attribute container merge failure.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          message (str): message of the warning.
        """
        # A task can contain multiple path specifications, in which case it is
        # not known which one the attribute container originates from.
        path_specs = getattr(self._merge_task, "path_specs", None) or []
        path_spec = path_specs[0] if len(path_specs) == 1 else None

        warning = warnings.ExtractionWarning(message=message, path_spec=path_spec)
        storage_writer.AddAttributeContainer(warning)

    def _ProcessEventSources(self, storage_writer, session_identifier):
        """Processes event sources.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          session_identifier (str): the identifier of the session the tasks are
              part of.
        """
        logger.debug("Task scheduler started")

        self._status = definitions.STATUS_INDICATOR_RUNNING
        self._processed_event_source_identifiers.clear()

        # TODO: make tasks persistent.

        # TODO: protect task scheduler loop by catch all and
        # handle abort path.

        event_source_heap = _EventSourceHeap()

        self._FillEventSourceHeap(
            storage_writer, event_source_heap, start_with_first=True
        )
        event_source = event_source_heap.PopEventSource()

        task = None
        has_pending_tasks = True
        idle_sleep_time = 0.0
        number_of_consecutive_errors = 0

        while event_source or has_pending_tasks:
            if self._abort:
                break

            try:
                has_activity = False

                if not task:
                    task = self._task_manager.CreateRetryTask()

                if not task and event_source:
                    task = self._CreateTask(
                        storage_writer,
                        session_identifier,
                        event_source,
                        event_source_heap=event_source_heap,
                    )
                    event_source = None

                    self._number_of_consumed_sources += 1

                if task:
                    if not self._ScheduleTask(task):
                        self._task_manager.SampleTaskStatus(task, "schedule_attempted")

                    else:
                        for path_spec in task.path_specs:
                            path_spec_string = self._GetPathSpecificationString(
                                path_spec
                            )
                            logger.debug(
                                f"Scheduled task: {task.identifier:s} for path "
                                f"specification: {path_spec_string:s}"
                            )
                        self._task_manager.SampleTaskStatus(task, "scheduled")

                        task = None
                        has_activity = True

                # Determine if there are workers left before checking for results to
                # merge, so that the results of the last worker are not missed.
                no_worker_processes_left = self._no_worker_processes_left
                has_merged = self._MergeTaskStorage(storage_writer, session_identifier)
                if has_merged:
                    has_activity = True

                if event_source_heap.IsFull():
                    logger.debug("Event source heap is full.")
                elif self._FillEventSourceHeap(storage_writer, event_source_heap):
                    has_activity = True

                if not task and not event_source:
                    event_source = event_source_heap.PopEventSource()

                if event_source:
                    has_activity = True

                has_pending_tasks = self._task_manager.HasPendingTasks()

                if (
                    no_worker_processes_left
                    and not has_merged
                    and (event_source or has_pending_tasks)
                ):
                    logger.error(
                        "Aborting task scheduler since no worker processes are left"
                    )
                    self._abort = True

                    self._processing_status.aborted = True
                    if self._status_update_callback:
                        self._status_update_callback(self._processing_status)

                    break

                # Back off when there is no work to prevent the task scheduler loop
                # from busy waiting for workers to finish their tasks.
                if has_activity:
                    idle_sleep_time = 0.0
                elif has_pending_tasks:
                    idle_sleep_time = self._GetIdleSleepTime(idle_sleep_time)
                    time.sleep(idle_sleep_time)

                number_of_consecutive_errors = 0

            except KeyboardInterrupt:
                if self._debug_output:
                    traceback.print_exc()
                self._abort = True

                self._processing_status.aborted = True
                if self._status_update_callback:
                    self._status_update_callback(self._processing_status)

            # All exceptions need to be caught here to prevent the foreman
            # from being killed by an uncaught exception.
            except Exception as exception:  # pylint: disable=broad-except
                path_spec = getattr(event_source, "path_spec", None)
                warning_message = (
                    f"unable to process path specification with error: {exception!s}"
                )
                self._ProduceExtractionWarning(
                    storage_writer, warning_message, path_spec
                )

                event_source = None

                # An error that repeats on every iteration would otherwise make
                # the task scheduler loop spin forever without making progress.
                number_of_consecutive_errors += 1
                if (
                    number_of_consecutive_errors
                    >= self._MAXIMUM_NUMBER_OF_CONSECUTIVE_ERRORS
                ):
                    logger.error(
                        "Aborting task scheduler after "
                        f"{number_of_consecutive_errors:d} consecutive errors, last "
                        f"error: {exception!s}"
                    )
                    self._abort = True

                    self._processing_status.aborted = True
                    if self._status_update_callback:
                        self._status_update_callback(self._processing_status)

        for task in self._task_manager.GetFailedTasks():
            for path_spec in task.path_specs:
                self._ProduceExtractionWarning(
                    storage_writer,
                    "Worker failed to process path specification",
                    path_spec,
                )

        self._status = definitions.STATUS_INDICATOR_IDLE

        if self._abort:
            logger.debug("Task scheduler aborted")
        else:
            logger.debug("Task scheduler stopped")

    def _ProcessSource(
        self, storage_writer, session_identifier, file_system_path_specs
    ):
        """Processes file systems within a source.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          session_identifier (str): the identifier of the session the tasks are
              part of.
          file_system_path_specs (list[dfvfs.PathSpec]): path specifications of
              the source file systems to process.
        """
        if self._processing_profiler:
            self._processing_profiler.StartTiming("process_source")

        self._number_of_consumed_event_data = 0
        self._number_of_consumed_sources = 0
        self._number_of_produced_event_data = 0
        self._number_of_produced_events = 0
        self._number_of_produced_sources = 0

        stored_data_types_counter = storage_writer.GetDataTypesCounter()
        stored_parsers_counter = storage_writer.GetParsersCounter()
        stored_event_labels_counter = storage_writer.GetEventLabelsCounter()

        self._CollectInitialEventSources(storage_writer, file_system_path_specs)

        if not self._abort:
            self._ProcessEventSources(storage_writer, session_identifier)

        if self._abort:
            self._status = definitions.STATUS_INDICATOR_ABORTED
        else:
            self._status = definitions.STATUS_INDICATOR_COMPLETED

        storage_writer.UpdateDataTypesCounter(
            stored_data_types_counter, self._event_data_timeliner.data_types_counter
        )
        storage_writer.UpdateParsersCounter(
            stored_parsers_counter, self._event_data_timeliner.parsers_counter
        )
        storage_writer.UpdateEventLabelsCounter(
            stored_event_labels_counter, self._event_data_timeliner.event_labels_counter
        )
        if self._processing_profiler:
            self._processing_profiler.StopTiming("process_source")

        # Update the foreman process and task status in case we are using a filter file.
        self._UpdateForemanProcessStatus()

        tasks_status = self._task_manager.GetStatusInformation()
        if self._task_queue_profiler:
            self._task_queue_profiler.Sample(tasks_status)

        self._processing_status.UpdateTasksStatus(tasks_status)

        if self._status_update_callback:
            self._status_update_callback(self._processing_status)

    def _ScheduleTask(self, task):
        """Schedules a task.

        Args:
          task (Task): task.

        Returns:
          bool: True if the task was scheduled.
        """
        if self._processing_profiler:
            self._processing_profiler.StartTiming("schedule_task")

        try:
            self._task_queue.PushItem(task, block=False)
            is_scheduled = True

        except errors.QueueFull:
            is_scheduled = False

        if self._processing_profiler:
            self._processing_profiler.StopTiming("schedule_task")

        return is_scheduled

    def _StartWorkerProcess(self, process_name):
        """Creates, starts, monitors and registers a worker process.

        Args:
          process_name (str): process name.

        Returns:
          MultiProcessWorkerProcess: extraction worker process or None if the
              process could not be started.
        """
        logger.debug(f"Starting worker process {process_name:s}")

        queue_name = f"{process_name:s} task queue"
        task_queue = zeromq_queue.ZeroMQRequestConnectQueue(
            delay_open=True,
            linger_seconds=0,
            name=queue_name,
            port=self._task_queue_port,
            timeout_seconds=self._TASK_QUEUE_TIMEOUT_SECONDS,
        )
        process = extraction_process.ExtractionWorkerProcess(
            task_queue,
            self._processing_configuration,
            self._system_configurations,
            self._windows_event_log_providers,
            self._registry_find_specs,
            excluded_find_specs=self._excluded_file_system_find_specs,
            enable_sigsegv_handler=self._enable_sigsegv_handler,
            name=process_name,
        )
        # Remove all possible log handlers to prevent a child process from logging
        # to the main process log file and garbling the log. The log handlers are
        # recreated after the worker process has been started. list() makes a
        # shallow copy of the list of handlers, otherwise removing a handler while
        # iterating skips the next one.
        for handler in list(logging.root.handlers):
            logging.root.removeHandler(handler)
            handler.close()

        process.start()

        loggers.ConfigureLogging(
            debug_output=self._debug_output,
            filename=self._log_filename,
            mode="a",
            quiet_mode=self._quiet_mode,
        )
        try:
            self._StartMonitoringProcess(process)

        except (KeyError, OSError) as exception:
            pid = process.pid
            logger.error(
                f"Unable to monitor replacement worker process: {process_name:s} "
                f"(PID: {pid:d}) with error: {exception!s}"
            )
            self._TerminateProcess(process)
            return None

        self._RegisterProcess(process)

        self._last_worker_number += 1

        return process

    def _StopExtractionProcesses(self, abort=False):
        """Stops the extraction processes.

        Args:
          abort (bool): True to indicated the stop is issued on abort.
        """
        logger.debug("Stopping extraction processes.")
        self._StopMonitoringProcesses()

        if abort:
            # Signal all the processes to abort.
            self._AbortTerminate()

        logger.debug("Emptying task queue.")
        self._task_queue.Empty()

        # Wake the processes to make sure that they are not blocking
        # waiting for the queue new items.
        for _ in self._processes_per_pid:
            try:
                self._task_queue.PushItem(plaso_queue.QueueAbort(), block=False)
            except errors.QueueFull:
                logger.warning("Task queue full, unable to push abort message.")

        # Try waiting for the processes to exit normally.
        self._AbortJoin(timeout=self._PROCESS_JOIN_TIMEOUT)
        self._task_queue.Close(abort=abort)

        if not abort:
            # Check if the processes are still alive and terminate them if necessary.
            self._AbortTerminate()
            self._AbortJoin(timeout=self._PROCESS_JOIN_TIMEOUT)
            self._task_queue.Close(abort=True)

        # Kill any lingering processes.
        self._AbortKill()

    def _UpdateForemanProcessStatus(self):
        """Update the foreman process status."""
        used_memory = self._process_information.GetUsedMemory() or 0

        if self._memory_profiler:
            self._memory_profiler.Sample("main", used_memory)

        display_name = getattr(self._merge_task, "identifier", "")

        self._processing_status.UpdateForemanStatus(
            self._name,
            self._status,
            self._pid,
            used_memory,
            display_name,
            self._number_of_consumed_sources,
            self._number_of_produced_sources,
            self._number_of_consumed_event_data,
            self._number_of_produced_event_data,
            0,
            self._number_of_produced_events,
            0,
            0,
            0,
            0,
        )

    def _UpdateProcessingStatus(self, pid, process_status, used_memory):
        """Updates the processing status.

        Args:
          pid (int): process identifier (PID) of the worker process.
          process_status (dict[str, object]): status values received from
              the worker process.
          used_memory (int): size of used memory in bytes.

        Raises:
          KeyError: if the process is not registered with the engine.
        """
        self._RaiseIfNotRegistered(pid)

        if not process_status:
            return

        process = self._processes_per_pid[pid]

        processing_status = process_status.get("processing_status")

        self._RaiseIfNotMonitored(pid)

        display_name = process_status.get("display_name", "")

        number_of_consumed_event_data = process_status.get(
            "number_of_consumed_event_data", None
        )
        number_of_produced_event_data = process_status.get(
            "number_of_produced_event_data", None
        )
        number_of_consumed_events = process_status.get(
            "number_of_consumed_events", None
        )
        number_of_produced_events = process_status.get(
            "number_of_produced_events", None
        )
        number_of_consumed_sources = process_status.get(
            "number_of_consumed_sources", None
        )
        number_of_produced_sources = process_status.get(
            "number_of_produced_sources", None
        )
        if processing_status != definitions.STATUS_INDICATOR_IDLE:
            last_activity_timestamp = process_status.get("last_activity_timestamp", 0.0)

            if last_activity_timestamp:
                last_activity_timestamp += self._worker_timeout

                current_timestamp = time.time()
                if current_timestamp > last_activity_timestamp:
                    logger.error(
                        f"Process {process.name:s} (PID: {pid:d}) has not reported "
                        f"activity within the timeout period."
                    )
                    processing_status = definitions.STATUS_INDICATOR_NOT_RESPONDING

        self._processing_status.UpdateWorkerStatus(
            process.name,
            processing_status,
            pid,
            used_memory,
            display_name,
            number_of_consumed_sources,
            number_of_produced_sources,
            number_of_consumed_event_data,
            number_of_produced_event_data,
            number_of_consumed_events,
            number_of_produced_events,
            0,
            0,
            0,
            0,
        )
        task_identifier = process_status.get("task_identifier", "")
        if not task_identifier:
            return

        try:
            self._task_manager.UpdateTaskAsProcessingByIdentifier(task_identifier)
            return
        except KeyError:
            logger.debug(
                f"Worker {process.name:s} is processing unknown task: "
                f"{task_identifier:s}."
            )

    def _UpdateStatus(self):
        """Updates the status."""
        # Make a local copy of the PIDs in case the dict is changed by
        # the main thread.
        for pid in list(self._process_information_per_pid.keys()):
            self._CheckStatusWorkerProcess(pid)

        self._UpdateForemanProcessStatus()

        tasks_status = self._task_manager.GetStatusInformation()
        if self._task_queue_profiler:
            self._task_queue_profiler.Sample(tasks_status)

        self._processing_status.UpdateTasksStatus(tasks_status)

        if self._status_update_callback:
            self._status_update_callback(self._processing_status)

    def ProcessSourceMulti(
        self,
        storage_writer,
        session_identifier,
        processing_configuration,
        system_configurations,
        file_system_path_specs,
        enable_sigsegv_handler=False,
        storage_file_path=None,
    ):
        """Processes file systems within a source.

        Args:
          storage_writer (StorageWriter): storage writer for a session storage.
          session_identifier (str): the identifier of the session the tasks are
              part of.
          processing_configuration (ProcessingConfiguration): processing
              configuration.
          system_configurations (list[SystemConfigurationArtifact]): system
              configurations.
          file_system_path_specs (list[dfvfs.PathSpec]): path specifications of
              the source file systems to process.
          enable_sigsegv_handler (Optional[bool]): True if the SIGSEGV handler
              should be enabled.
          storage_file_path (Optional[str]): path to the session storage file.

        Returns:
          ProcessingStatus: processing status.

        Raises:
          BadConfigOption: if an invalid collection filter was specified or if
              the preferred time zone is invalid.
        """
        self._enable_sigsegv_handler = enable_sigsegv_handler
        self._system_configurations = system_configurations

        if not self._artifacts_registry:
            # TODO: refactor.
            self.BuildArtifactsRegistry(
                processing_configuration.artifact_definitions_path,
                processing_configuration.custom_artifacts_path,
            )

        # TODO: get environment_variables per system_configuration
        environment_variables = self.knowledge_base.GetEnvironmentVariables()
        user_accounts = list(storage_writer.GetAttributeContainers("user_account"))

        try:
            self.BuildCollectionFilters(
                environment_variables,
                user_accounts,
                artifact_filter_names=processing_configuration.artifact_filters,
                filter_file_path=processing_configuration.filter_file,
            )
        except errors.InvalidFilter as exception:
            raise errors.BadConfigOption(
                f"Unable to build collection filters with error: {exception!s}"
            )

        self._event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=processing_configuration.data_location,
            preferred_year=processing_configuration.preferred_year,
            system_configurations=system_configurations,
        )
        try:
            self._event_data_timeliner.SetPreferredTimeZone(
                processing_configuration.preferred_time_zone
            )
        except ValueError as exception:
            raise errors.BadConfigOption(exception)

        # Keep track of certain values so we can spawn new extraction workers.
        self._processing_configuration = processing_configuration

        self._debug_output = processing_configuration.debug_output
        self._log_filename = processing_configuration.log_filename
        self._storage_file_path = storage_file_path
        self._storage_writer = storage_writer
        self._task_storage_format = processing_configuration.task_storage_format
        self._windows_event_log_providers = list(
            storage_writer.GetAttributeContainers("windows_eventlog_provider")
        )
        # Set up the task queue.
        task_outbound_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            delay_open=True,
            linger_seconds=0,
            maximum_items=1,
            name="main_task_queue",
            timeout_seconds=self._ZEROMQ_NO_WORKER_REQUEST_TIME_SECONDS,
        )
        self._task_queue = task_outbound_queue

        # The ZeroMQ backed queue must be started first, so we can save its port.
        # TODO: raises: attribute-defined-outside-init
        # self._task_queue.name = 'Task queue'
        self._task_queue.Open()
        self._task_queue_port = self._task_queue.port

        # Set up the task storage before the worker processes.
        self._StartTaskStorage(self._task_storage_format)

        for worker_number in range(self._number_of_worker_processes):
            process_name = f"Worker_{self._last_worker_number:02d}"
            worker_process = self._StartWorkerProcess(process_name)
            if not worker_process:
                logger.error(f"Unable to create worker process: {worker_number:d}")

        self._no_worker_processes_left = not self._processes_per_pid

        self._StartProfiling(self._processing_configuration.profiling)
        self._task_manager.StartProfiling(
            self._processing_configuration.profiling, self._name
        )
        if self._serializers_profiler:
            storage_writer.SetSerializersProfiler(self._serializers_profiler)

        if self._storage_profiler:
            storage_writer.SetStorageProfiler(self._storage_profiler)

        self._StartStatusUpdateThread()

        completed = False
        try:
            self._ProcessSource(
                storage_writer, session_identifier, file_system_path_specs
            )
            completed = True
        finally:
            if not completed:
                self._abort = True

            # Close any open task merge helpers before stopping task storage.
            if self._task_merge_helper:
                self._task_merge_helper.Close()
                self._task_merge_helper = None
                self._merge_task = None

            if self._task_merge_helper_on_hold:
                self._task_merge_helper_on_hold.Close()
                self._task_merge_helper_on_hold = None
                self._merge_task_on_hold = None

            # Stop the status update thread after close of the storage writer
            # so we include the storage sync to disk in the status updates.
            self._StopStatusUpdateThread()

            if self._serializers_profiler:
                storage_writer.SetSerializersProfiler(None)

            if self._storage_profiler:
                storage_writer.SetStorageProfiler(None)

            self._task_manager.StopProfiling()
            self._StopProfiling()

            try:
                self._StopExtractionProcesses(abort=self._abort)

            except KeyboardInterrupt:
                self._AbortKill()

                # The abort can leave the main process unresponsive due to incorrectly
                # finalized IPC.
                self._KillProcess(os.getpid())

            # The task queue should be closed by _StopExtractionProcesses, this close is
            # a failsafe.
            self._task_queue.Close(abort=True)

            if self._processing_status.error_path_specs:
                task_storage_abort = True
            else:
                task_storage_abort = self._abort

            try:
                self._StopTaskStorage(
                    self._task_storage_format,
                    session_identifier,
                    abort=task_storage_abort,
                )
            except OSError as exception:
                logger.error(f"Unable to stop task storage with error: {exception!s}")

        if self._abort:
            logger.debug("Processing aborted.")
            self._processing_status.aborted = True
        else:
            logger.debug("Processing completed.")

        # Update the status view one last time.
        self._UpdateStatus()

        # Reset values.
        self._enable_sigsegv_handler = None
        self._event_data_timeliner = None
        self._file_system_cache = []
        self._processing_configuration = None
        self._storage_file_path = None
        self._storage_writer = None
        self._system_configurations = None
        self._task_storage_format = None
        self._windows_event_log_providers = None

        return self._processing_status
