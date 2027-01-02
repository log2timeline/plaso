"""The multi-process extraction worker process."""

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.resolver import context
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.containers import event_sources
from plaso.engine import engine
from plaso.engine import worker
from plaso.lib import definitions
from plaso.lib import errors
from plaso.multi_process import logger
from plaso.multi_process import plaso_queue
from plaso.multi_process import task_process
from plaso.parsers import mediator as parsers_mediator


class ExtractionWorkerProcess(task_process.MultiProcessTaskProcess):
    """Multi-processing extraction worker process."""

    # Maximum number of dfVFS file system objects to cache in the worker process.
    _FILE_SYSTEM_CACHE_SIZE = 3

    # Maximum number of sub directories that are processed as part of a task,
    # instead of being produced as event sources that each require a task.
    _MAXIMUM_NUMBER_OF_LOCAL_DIRECTORIES = 128

    def __init__(
        self,
        task_queue,
        processing_configuration,
        system_configurations,
        windows_event_log_providers,
        registry_find_specs,
        excluded_find_specs=None,
        mount_points=None,
        **kwargs,
    ):
        """Initializes an extraction worker process.

        Non-specified keyword arguments (kwargs) are directly passed to
        multiprocessing.Process.

        Args:
          task_queue (PlasoQueue): task queue.
          processing_configuration (ProcessingConfiguration): processing configuration.
          system_configurations (list[SystemConfigurationArtifact]): system
              configurations.
          windows_event_log_providers (list[WindowsEventLogProviderArtifact]): Windows
              EventLog providers.
          registry_find_specs (list[dfwinreg.FindSpec]): Windows Registry find
              specifications.
          excluded_find_specs (Optional[list[dfvfs.FindSpec]]): find
              specifications of file system paths that are excluded from
              extraction.
          mount_points (Optional[list[dfvfs.PathSpec]]): path specifications of
              the source directories that the find specifications are relative to.
          kwargs: keyword arguments to pass to multiprocessing.Process.
        """
        super().__init__(processing_configuration, **kwargs)
        self._abort = False
        self._current_display_name = ""
        self._excluded_find_specs = excluded_find_specs
        self._extraction_worker = None
        self._file_system_cache = []
        self._mount_points = mount_points
        self._number_of_consumed_sources = 0
        self._number_of_local_sources = 0
        self._parser_mediator = None
        self._registry_find_specs = registry_find_specs
        self._resolver_context = None
        self._status = definitions.STATUS_INDICATOR_INITIALIZED
        self._task = None
        self._task_queue = task_queue
        self._system_configurations = system_configurations
        self._windows_event_log_providers = windows_event_log_providers

    def _CacheFileSystem(self, file_system):
        """Caches a dfVFS file system object.

        Keeping and additional reference to a dfVFS file system object causes the object
        to remain cached in the resolver context. This minimizes the number times the
        file system is re-opened.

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

    def _CreateParserMediator(
        self,
        resolver_context,
        processing_configuration,
        system_configurations,
        windows_event_log_providers,
    ):
        """Creates a parser mediator.

        Args:
          resolver_context (dfvfs.Context): resolver context.
          processing_configuration (ProcessingConfiguration): processing configuration.
          system_configurations (list[SystemConfigurationArtifact]): system
              configurations.
          windows_event_log_providers (list[WindowsEventLogProviderArtifact]): Windows
              EventLog providers.

        Returns:
          ParserMediator: parser mediator.
        """
        parser_mediator = parsers_mediator.ParserMediator(
            registry_find_specs=self._registry_find_specs,
            resolver_context=resolver_context,
            system_configurations=system_configurations,
        )
        parser_mediator.SetExtractWinEvtResources(
            processing_configuration.extraction.extract_winevt_resources
        )
        parser_mediator.SetExtractWinRegBinaryValues(
            processing_configuration.extraction.extract_winreg_binary
        )
        parser_mediator.SetPreferredCodepage(
            processing_configuration.preferred_codepage
        )
        parser_mediator.SetPreferredLanguage(
            processing_configuration.preferred_language
        )
        parser_mediator.SetTemporaryDirectory(
            processing_configuration.temporary_directory
        )
        parser_mediator.SetWindowsEventLogProviders(windows_event_log_providers)

        return parser_mediator

    def _GetStatus(self):
        """Retrieves status information.

        Returns:
          dict[str, object]: status attributes, indexed by name.
        """
        if self._parser_mediator:
            number_of_produced_event_data = (
                self._parser_mediator.number_of_produced_event_data
            )
            number_of_produced_sources = (
                self._parser_mediator.number_of_produced_event_sources
                + self._number_of_local_sources
            )
        else:
            number_of_produced_event_data = None
            number_of_produced_sources = None

        if self._extraction_worker and self._parser_mediator:
            last_activity_timestamp = max(
                self._extraction_worker.last_activity_timestamp,
                self._parser_mediator.last_activity_timestamp,
            )
            processing_status = self._extraction_worker.processing_status
        else:
            last_activity_timestamp = 0.0
            processing_status = self._status

        task_identifier = getattr(self._task, "identifier", "")

        if self._process_information:
            used_memory = self._process_information.GetUsedMemory() or 0
        else:
            used_memory = 0

        if self._memory_profiler:
            self._memory_profiler.Sample("main", used_memory)

        # XML RPC does not support integer values > 2 GiB so we format them as a string.
        used_memory = f"{used_memory:d}"

        status = {
            "display_name": self._current_display_name,
            "identifier": self.name,
            "last_activity_timestamp": last_activity_timestamp,
            "number_of_consumed_event_data": None,
            "number_of_consumed_event_tags": None,
            "number_of_consumed_events": None,
            "number_of_consumed_sources": self._number_of_consumed_sources,
            "number_of_produced_event_data": number_of_produced_event_data,
            "number_of_produced_event_tags": None,
            "number_of_produced_events": None,
            "number_of_produced_sources": number_of_produced_sources,
            "processing_status": processing_status,
            "task_identifier": task_identifier,
            "used_memory": used_memory,
        }
        return status

    def _Main(self):
        """The main loop."""
        # We need a resolver context per process to prevent multi processing issues with
        # file objects stored in images.
        self._resolver_context = context.Context()

        # The preferred dfVFS back-ends are not inherited by worker processes that
        # are not forked, such as with the spawn and forkserver start methods.
        engine.BaseEngine.SetPreferredVFSBackEnd(
            self._processing_configuration.vfs_back_end
        )

        for credential_configuration in self._processing_configuration.credentials:
            path_spec_resolver.Resolver.key_chain.SetCredential(
                credential_configuration.path_spec,
                credential_configuration.credential_type,
                credential_configuration.credential_data,
            )

        self._parser_mediator = self._CreateParserMediator(
            self._resolver_context,
            self._processing_configuration,
            self._system_configurations,
            self._windows_event_log_providers,
        )
        # We need to initialize the parser and hasher objects after the process
        # has forked otherwise on Windows the "fork" will fail with
        # a PickleError for Python modules that cannot be pickled.
        self._extraction_worker = worker.EventExtractionWorker(
            force_parser=self._processing_configuration.force_parser,
            parser_filter_expression=(
                self._processing_configuration.parser_filter_expression
            ),
        )
        self._extraction_worker.SetExtractionConfiguration(
            self._processing_configuration.extraction
        )
        self._extraction_worker.SetLocalDirectoryProcessing(
            True,
            excluded_find_specs=self._excluded_find_specs,
            mount_points=self._mount_points,
        )
        self._parser_mediator.StartProfiling(
            self._processing_configuration.profiling,
            self.name,
            self._process_information,
        )
        self._StartProfiling(self._processing_configuration.profiling)

        if self._analyzers_profiler:
            self._extraction_worker.SetAnalyzersProfiler(self._analyzers_profiler)

        if self._processing_profiler:
            self._extraction_worker.SetProcessingProfiler(self._processing_profiler)

        logger.debug(f"Worker: {self.name!s} (PID: {self._pid:d}) started.")

        self._status = definitions.STATUS_INDICATOR_RUNNING

        try:
            logger.debug(
                f"{self.name!s} (PID: {self._pid:d}) started monitoring task queue."
            )
            # Open the task queue before checking the abort status, otherwise
            # a SignalAbort before PopItem has opened the task queue cannot abort it
            # and PopItem keeps waiting for a task.
            try:
                self._task_queue.Open()
            except errors.QueueAlreadyStarted:
                pass

            while not self._abort:
                try:
                    task = self._task_queue.PopItem()
                except (errors.QueueClose, errors.QueueEmpty) as exception:
                    exception_type = type(exception)
                    logger.debug(
                        f"ConsumeItems exiting with exception: {exception_type!s}."
                    )
                    break

                if task is None or isinstance(task, plaso_queue.QueueAbort):
                    logger.debug("ConsumeItems exiting, dequeued QueueAbort object.")
                    break

                self._ProcessTask(task)

            logger.debug(
                f"{self.name!s} (PID: {self._pid:d}) stopped monitoring task queue."
            )

        # All exceptions need to be caught here to prevent the process
        # from being killed by an uncaught exception.
        except Exception as exception:  # pylint: disable=broad-except
            logger.warning(
                f"Unhandled exception in process: {self.name!s} (PID: {self._pid:d})."
            )
            logger.exception(exception)

            self._abort = True

        if self._analyzers_profiler:
            self._extraction_worker.SetAnalyzersProfiler(None)

        if self._processing_profiler:
            self._extraction_worker.SetProcessingProfiler(None)

        self._StopProfiling()
        self._parser_mediator.StopProfiling()

        self._extraction_worker = None
        self._file_system_cache = []
        self._parser_mediator = None
        self._resolver_context = None

        if self._abort:
            self._status = definitions.STATUS_INDICATOR_ABORTED
        else:
            self._status = definitions.STATUS_INDICATOR_COMPLETED

        logger.debug(f"Worker: {self.name!s} (PID: {self._pid:d}) stopped.")

        try:
            self._task_queue.Close(abort=self._abort)
        except errors.QueueAlreadyClosed:
            logger.error(f"Queue for {self.name:s} was already closed.")
        except RuntimeError:
            logger.debug(f"Queue for {self.name:s} was not opened.")

    def _ProcessPathSpec(self, extraction_worker, parser_mediator, path_spec):
        """Processes a path specification.

        Args:
          extraction_worker (worker.ExtractionWorker): extraction worker.
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          path_spec (dfvfs.PathSpec): path specification.

        Returns:
          bool: False if there is no file entry for the path specification, True
              otherwise.
        """
        self._current_display_name = parser_mediator.GetDisplayNameForPathSpec(
            path_spec
        )
        try:
            file_entry = path_spec_resolver.Resolver.OpenFileEntry(
                path_spec, resolver_context=parser_mediator.resolver_context
            )
            if file_entry is None:
                logger.warning(
                    f"Unable to open file entry: {self._current_display_name:s}"
                )
                return False

            if (
                path_spec
                and not path_spec.IsSystemLevel()
                and path_spec.type_indicator != dfvfs_definitions.TYPE_INDICATOR_GZIP
            ):
                file_system = file_entry.GetFileSystem()
                self._CacheFileSystem(file_system)

            extraction_worker.ProcessFileEntry(parser_mediator, file_entry)

        except Exception as exception:  # pylint: disable=broad-except
            parser_mediator.ProduceWarning(
                f"unable to process path specification with error: {exception!s}",
                path_spec=path_spec,
            )
            if self._processing_configuration.debug_output:
                logger.warning(
                    f"Unhandled exception while processing path specification: "
                    f"{self._current_display_name:s}."
                )
                logger.exception(exception)

        return True

    def _ProcessTask(self, task):
        """Processes a task.

        Args:
          task (Task): task.
        """
        logger.debug(f"Started processing task: {task.identifier:s}.")

        if self._tasks_profiler:
            self._tasks_profiler.Sample(task, "processing_started")

        task.storage_format = self._processing_configuration.task_storage_format

        self._task = task

        task_storage_writer = self._storage_factory.CreateTaskStorageWriter(
            self._processing_configuration.task_storage_format
        )
        if self._serializers_profiler:
            task_storage_writer.SetSerializersProfiler(self._serializers_profiler)

        if self._storage_profiler:
            task_storage_writer.SetStorageProfiler(self._storage_profiler)

        self._parser_mediator.SetStorageWriter(task_storage_writer)

        storage_file_path = self._GetTaskStorageFilePath(
            self._processing_configuration.task_storage_format, task
        )
        # The task storage is kept in memory, when supported, so that it is
        # written to file only once.
        task_storage_writer.Open(
            in_memory=True,
            path=storage_file_path,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )
        try:
            local_directory_path_specs = []
            try:
                task_storage_writer.AddAttributeContainer(task)

                # TODO: add support for more task types.
                for path_spec in task.path_specs:
                    self._ProcessPathSpec(
                        self._extraction_worker, self._parser_mediator, path_spec
                    )
                    self._number_of_consumed_sources += 1

                    if self._abort:
                        break

                # Sub directories are processed as part of the task, instead of each
                # requiring a separate task. This is not done when a task is retried, so
                # that a sub directory that causes the worker to fail does not cause the
                # other sub directories to fail as well.
                while (
                    not self._abort
                    and not task.number_of_retries
                    and len(local_directory_path_specs)
                    < self._MAXIMUM_NUMBER_OF_LOCAL_DIRECTORIES
                ):
                    path_spec = self._extraction_worker.PopLocalDirectoryPathSpec()
                    if not path_spec:
                        break

                    if not self._ProcessPathSpec(
                        self._extraction_worker, self._parser_mediator, path_spec
                    ):
                        # A sub directory without a file entry is produced as an
                        # event source, so that the foreman produces the same
                        # extraction warning as for other event sources.
                        event_source = event_sources.EventSource(
                            file_entry_type=dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY,
                            path_spec=path_spec,
                        )
                        self._parser_mediator.ProduceEventSource(event_source)
                        continue

                    self._number_of_consumed_sources += 1
                    self._number_of_local_sources += 1
                    local_directory_path_specs.append(path_spec)

                # Sub directories that were not processed are produced as event
                # sources, so that they are processed by other tasks.
                self._extraction_worker.ProduceLocalDirectoryEventSources(
                    self._parser_mediator
                )

            finally:
                task.aborted = self._abort
                task.local_directory_path_specs = local_directory_path_specs
                try:
                    task_identifier = task.GetIdentifier()
                    if (
                        task_identifier is not None
                        and task_identifier.sequence_number is not None
                    ):
                        task_storage_writer.UpdateAttributeContainer(task)
                finally:
                    task_storage_writer.Close()
                    self._parser_mediator.SetStorageWriter(None)

            try:
                self._FinalizeTaskStorageWriter(
                    self._processing_configuration.task_storage_format, task
                )
            except OSError as exception:
                logger.warning(
                    f"Unable to finalize task storage for task: {task.identifier:s} "
                    f"with error: {exception!s}"
                )
        finally:
            self._task = None

        if self._tasks_profiler:
            self._tasks_profiler.Sample(task, "processing_completed")

        logger.debug(f"Completed processing task: {task.identifier:s}.")

    def SignalAbort(self):
        """Signals the process to abort."""
        self._abort = True
        if self._extraction_worker:
            self._extraction_worker.SignalAbort()
        if self._parser_mediator:
            self._parser_mediator.SignalAbort()
        if self._task_queue:
            try:
                self._task_queue.Close(abort=True)
            except (errors.QueueAlreadyClosed, RuntimeError):
                pass
