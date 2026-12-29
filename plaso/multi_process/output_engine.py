"""The output and formatting multi-processing engine."""

import heapq
import os

import yaml

from plaso.containers import events
from plaso.engine import processing_status
from plaso.lib import bufferlib
from plaso.lib import definitions
from plaso.lib import errors
from plaso.multi_process import engine
from plaso.multi_process import logger
from plaso.output import mediator as output_mediator
from plaso.storage import time_range as storage_time_range


class PsortEventHeap:
    """Psort event heap."""

    def __init__(self):
        """Initializes a psort events heap."""
        super().__init__()
        self._heap = []

    @property
    def number_of_events(self):
        """int: number of events on the heap."""
        return len(self._heap)

    def PopEvent(self):
        """Pops an event from the heap.

        Returns:
          tuple: containing:

            str: identifier of the event MACB group or None if the event cannot
            be grouped.
            str: identifier of the event content.
            EventObject: event.
            EventData: event data.
            EventDataStream: event data stream.
            EventTag: event tag or None if not resolved.
        """
        try:
            (
                event_values_hash,
                _,
                event,
                event_data,
                event_data_stream,
                event_tag,
            ) = heapq.heappop(self._heap)
            return event_values_hash, event, event_data, event_data_stream, event_tag

        except IndexError:
            return None

    def PopEvents(self):
        """Pops events from the heap.

        Yields:
          tuple: containing:

            str: identifier of the event MACB group or None if the event cannot
            be grouped.
            str: identifier of the event content.
            EventObject: event.
            EventData: event data.
            EventDataStream: event data stream.
        """
        heap_values = self.PopEvent()
        while heap_values:
            yield heap_values
            heap_values = self.PopEvent()

    def PushEvent(self, event, event_data, event_data_stream, event_tag=None):
        """Pushes an event onto the heap.

        Args:
          event (EventObject): event.
          event_data (EventData): event data.
          event_data_stream (EventDataStream): event data stream.
          event_tag (Optional[EventTag]): event tag, or None if the event tag
              should be resolved when the export buffer is flushed.
        """
        event_values_hash = getattr(event_data, "_event_values_hash", None)
        if event_values_hash is None:
            logger.warning("Missing _event_values_hash attribute")
            event_values_hash = "UNKNOWN"

        timestamp_desc = event.timestamp_desc
        if timestamp_desc is None:
            logger.warning("Missing timestamp_desc attribute")
            timestamp_desc = definitions.TIME_DESCRIPTION_UNKNOWN

        # Note that only events with the same timestamp are stored in the event
        # heap. The event values hash is stored first to cluster events with
        # similar event values.
        heapq.heappush(
            self._heap,
            (
                event_values_hash,
                timestamp_desc,
                event,
                event_data,
                event_data_stream,
                event_tag,
            ),
        )


class OutputAndFormattingMultiProcessEngine(engine.MultiProcessEngine):
    """Output and formatting multi-processing engine."""

    # TODO: move this to a single process engine.
    # pylint: disable=abstract-method

    # Number of sorted events of which the event data is prefetched at once.
    _EVENT_DATA_PREFETCH_SIZE = 256

    _HEAP_MAXIMUM_EVENTS = 100000

    _MESSAGE_FORMATTERS_DIRECTORY_NAME = "formatters"

    _MESSAGE_FORMATTERS_FILE_NAME = "formatters.yaml"

    def __init__(self):
        """Initializes an output and formatting multi-processing engine."""
        super().__init__()
        # The export event heap is used to make sure the events are sorted in
        # a deterministic way.
        self._event_tags = None
        self._events_status = processing_status.EventsStatus()
        self._export_event_heap = PsortEventHeap()
        self._export_event_timestamp = 0
        self._number_of_consumed_events = 0
        self._output_mediator = None
        self._processing_configuration = None
        self._status = definitions.STATUS_INDICATOR_IDLE
        self._status_update_callback = None

    def _CreateOutputMediator(self, storage_reader, processing_configuration):
        """Creates an output mediator.

        Args:
          storage_reader (StorageReader): storage reader.
          processing_configuration (ProcessingConfiguration): processing
              configuration.

        Returns:
          OutputMediator: mediates interactions between output modules and other
              components, such as storage and dfVFS.

        Raises:
          BadConfigOption: if the message formatters file or directory cannot be
              read.
        """
        mediator = output_mediator.OutputMediator(
            storage_reader,
            data_location=processing_configuration.data_location,
            dynamic_time=processing_configuration.dynamic_time,
            preferred_encoding=processing_configuration.preferred_encoding,
            use_fallback_hostname=processing_configuration.use_fallback_hostname,
            use_fallback_path_spec=processing_configuration.use_fallback_path,
        )
        if processing_configuration.preferred_language:
            try:
                mediator.SetPreferredLanguageIdentifier(
                    processing_configuration.preferred_language
                )
            except (KeyError, TypeError):
                logger.warning(
                    f"Unable to to set preferred language: "
                    f"{processing_configuration.preferred_language!s}"
                )

        mediator.SetTimeZone(processing_configuration.preferred_time_zone)

        self._ReadMessageFormatters(
            mediator,
            processing_configuration.data_location,
            processing_configuration.custom_formatters_path,
        )
        return mediator

    def _GetSortedEvents(self, storage_reader, time_range=None):
        """Retrieves the events in increasing chronological order.

        The event data of the events is prefetched in batches, which is faster
        than reading the event data of each event individually.

        Args:
          storage_reader (StorageReader): storage reader.
          time_range (Optional[TimeRange]): time range used to filter events that
              fall in a specific period.

        Yields:
          EventObject: event.
        """
        events_batch = []
        for event in storage_reader.GetSortedEvents(time_range=time_range):
            events_batch.append(event)
            if len(events_batch) >= self._EVENT_DATA_PREFETCH_SIZE:
                self._PrefetchEventData(storage_reader, events_batch)
                yield from events_batch
                events_batch = []

        if events_batch:
            self._PrefetchEventData(storage_reader, events_batch)
            yield from events_batch

    def _PrefetchEventData(self, storage_reader, events_batch):
        """Prefetches the event data of events.

        Args:
          storage_reader (StorageReader): storage reader.
          events_batch (list[EventObject]): events.
        """
        event_data_identifiers = [
            event.GetEventDataIdentifier() for event in events_batch
        ]
        storage_reader.PrefetchAttributeContainers(
            events.EventData.CONTAINER_TYPE, event_data_identifiers
        )

    def _ExportEvent(
        self,
        storage_reader,
        output_module,
        event,
        event_data,
        event_data_stream,
        deduplicate_events=True,
        event_tag=None,
        resolve_event_tag=True,
    ):
        """Exports an event using an output module.

        Args:
          storage_reader (StorageReader): storage reader.
          output_module (OutputModule): output module.
          event (EventObject): event.
          event_data (EventData): event data.
          event_data_stream (EventDataStream): event data stream.
          deduplicate_events (Optional[bool]): True if events should be
              deduplicated.
          event_tag (Optional[EventTag]): event tag, or None if the event tag
              should be resolved when the export buffer is flushed.
          resolve_event_tag (Optional[bool]): True if the event tag should be
              resolved when the export buffer is flushed.
        """
        if (
            event.timestamp != self._export_event_timestamp
            or self._export_event_heap.number_of_events > self._HEAP_MAXIMUM_EVENTS
        ):
            self._FlushExportBuffer(
                storage_reader,
                output_module,
                deduplicate_events=deduplicate_events,
                resolve_event_tag=resolve_event_tag,
            )
            self._export_event_timestamp = event.timestamp

        self._export_event_heap.PushEvent(
            event, event_data, event_data_stream, event_tag=event_tag
        )

    def _ExportEvents(
        self,
        storage_reader,
        output_module,
        deduplicate_events=True,
        event_filter=None,
        time_slice=None,
        use_time_slicer=False,
    ):
        """Exports events using an output module.

        Args:
          storage_reader (StorageReader): storage reader.
          output_module (OutputModule): output module.
          deduplicate_events (Optional[bool]): True if events should be
              deduplicated.
          event_filter (Optional[EventObjectFilter]): event filter.
          time_slice (Optional[TimeRange]): time range that defines a time slice
              to filter events.
          use_time_slicer (Optional[bool]): True if the 'time slicer' should be
              used. The 'time slicer' will provide a context of events around
              an event of interest.
        """
        self._status = definitions.STATUS_INDICATOR_EXPORTING

        # An event filter can match on the labels of an event tag, in which case
        # the event tag needs to be resolved before the filter is applied.
        # Otherwise it is resolved when the export buffer is flushed, after
        # duplicate events have been discarded.
        resolve_event_tag = event_filter is None

        self._event_tags = None

        time_slice_buffer = None
        time_slice_range = None

        if time_slice:
            if time_slice.event_timestamp is not None:
                time_slice_range = storage_time_range.TimeRange(
                    time_slice.start_timestamp, time_slice.end_timestamp
                )

            if use_time_slicer:
                time_slice_buffer = bufferlib.CircularBuffer(time_slice.duration)

        filter_limit = getattr(event_filter, "limit", None)
        forward_entries = 0

        # Events with timestamps that cannot match the event filter are not read
        # if there is no time slice, since a time slice buffer needs these events.
        time_range = time_slice_range
        if event_filter and not time_slice:
            time_range = event_filter.GetTimestampRange()

        number_of_events = 0

        self._events_status.number_of_filtered_events = 0
        self._events_status.number_of_events_from_time_slice = 0

        for event in self._GetSortedEvents(storage_reader, time_range=time_range):
            number_of_events += 1

            event_data_identifier = event.GetEventDataIdentifier()
            event_data = storage_reader.GetAttributeContainerByIdentifier(
                events.EventData.CONTAINER_TYPE, event_data_identifier
            )

            event_data_stream_identifier = event_data.GetEventDataStreamIdentifier()
            if event_data_stream_identifier:
                event_data_stream = storage_reader.GetAttributeContainerByIdentifier(
                    events.EventDataStream.CONTAINER_TYPE, event_data_stream_identifier
                )
            else:
                event_data_stream = None

            event_tag = None
            if not resolve_event_tag:
                event_tag = self._GetEventTag(storage_reader, event)

            if time_slice_range and event.timestamp != time_slice.event_timestamp:
                self._events_status.number_of_events_from_time_slice += 1

            if event_filter:
                filter_match = event_filter.Match(
                    event, event_data, event_data_stream, event_tag
                )
            else:
                filter_match = None

            # pylint: disable=singleton-comparison
            if filter_match == False:
                if not time_slice_buffer:
                    self._events_status.number_of_filtered_events += 1

                elif forward_entries == 0:
                    time_slice_buffer.Append((event, event_data, event_data_stream))
                    self._events_status.number_of_filtered_events += 1

                elif forward_entries <= time_slice_buffer.size:
                    self._ExportEvent(
                        storage_reader,
                        output_module,
                        event,
                        event_data,
                        event_data_stream,
                        event_tag=event_tag,
                        deduplicate_events=deduplicate_events,
                        resolve_event_tag=resolve_event_tag,
                    )
                    self._number_of_consumed_events += 1
                    self._events_status.number_of_events_from_time_slice += 1
                    forward_entries += 1

                else:
                    # We reached the maximum size of the time slice and don't need to
                    # include other entries.
                    time_slice_buffer.Append((event, event_data, event_data_stream))
                    self._events_status.number_of_filtered_events += 1
                    forward_entries = 0

            else:
                # pylint: disable=singleton-comparison
                if filter_match == True and time_slice_buffer:
                    # Empty the time slice buffer.
                    for (
                        event_in_buffer,
                        event_data_in_buffer,
                        event_data_stream_in_buffer,
                    ) in time_slice_buffer.Flush():
                        event_tag_in_buffer = None
                        if not resolve_event_tag:
                            event_tag_in_buffer = self._GetEventTag(
                                storage_reader, event_in_buffer
                            )

                        self._ExportEvent(
                            storage_reader,
                            output_module,
                            event_in_buffer,
                            event_data_in_buffer,
                            event_data_stream_in_buffer,
                            event_tag=event_tag_in_buffer,
                            deduplicate_events=deduplicate_events,
                            resolve_event_tag=resolve_event_tag,
                        )
                        self._number_of_consumed_events += 1
                        self._events_status.number_of_filtered_events -= 1
                        self._events_status.number_of_events_from_time_slice += 1

                    forward_entries = 1

                self._ExportEvent(
                    storage_reader,
                    output_module,
                    event,
                    event_data,
                    event_data_stream,
                    event_tag=event_tag,
                    deduplicate_events=deduplicate_events,
                    resolve_event_tag=resolve_event_tag,
                )
                self._number_of_consumed_events += 1

                # pylint: disable=singleton-comparison
                if (
                    filter_match == True
                    and filter_limit
                    and self._number_of_consumed_events >= filter_limit
                ):
                    break

        else:
            if time_range and not time_slice:
                # Count the events that were not read since they cannot match
                # the event filter.
                self._events_status.number_of_filtered_events += (
                    storage_reader.GetNumberOfAttributeContainers("event")
                    - number_of_events
                )

        self._FlushExportBuffer(
            storage_reader,
            output_module,
            deduplicate_events=deduplicate_events,
            resolve_event_tag=resolve_event_tag,
        )

    def _FlushExportBuffer(
        self,
        storage_reader,
        output_module,
        deduplicate_events=True,
        resolve_event_tag=True,
    ):
        """Flushes buffered events and writes them to the output module.

        Args:
          storage_reader (StorageReader): storage reader.
          output_module (OutputModule): output module.
          deduplicate_events (Optional[bool]): True if events should be
              deduplicated.
          resolve_event_tag (Optional[bool]): True if the event tag should be
              resolved, which is the case if it was not resolved before the
              event filter was applied.
        """
        last_event_values_hash = None
        last_macb_group_identifier = None
        last_timestamp_desc = None
        macb_group = []

        for (
            event_values_hash,
            event,
            event_data,
            event_data_stream,
            event_tag,
        ) in self._export_event_heap.PopEvents():
            timestamp_desc = event.timestamp_desc

            if (
                deduplicate_events
                and timestamp_desc == last_timestamp_desc
                and event_values_hash == last_event_values_hash
            ):
                self._events_status.number_of_duplicate_events += 1
                continue

            if resolve_event_tag:
                event_tag = self._GetEventTag(storage_reader, event)

            if timestamp_desc in (
                definitions.TIME_DESCRIPTION_LAST_ACCESS,
                definitions.TIME_DESCRIPTION_CREATION,
                definitions.TIME_DESCRIPTION_METADATA_MODIFICATION,
                definitions.TIME_DESCRIPTION_MODIFICATION,
            ):
                macb_group_identifier = event_values_hash
            else:
                macb_group_identifier = None

            if macb_group_identifier is None:
                if macb_group:
                    output_module.WriteFieldValuesOfMACBGroup(
                        self._output_mediator, macb_group
                    )
                    macb_group = []

                field_values = output_module.GetFieldValues(
                    self._output_mediator,
                    event,
                    event_data,
                    event_data_stream,
                    event_tag,
                )
                output_module.WriteFieldValues(self._output_mediator, field_values)

            else:
                if (
                    last_macb_group_identifier == macb_group_identifier
                    or not macb_group
                ):
                    macb_group.append((event, event_data, event_data_stream, event_tag))

                else:
                    output_module.WriteFieldValuesOfMACBGroup(
                        self._output_mediator, macb_group
                    )
                    macb_group = [(event, event_data, event_data_stream, event_tag)]

                self._events_status.number_of_macb_grouped_events += 1

            last_event_values_hash = event_values_hash
            last_macb_group_identifier = macb_group_identifier
            last_timestamp_desc = timestamp_desc

        if macb_group:
            output_module.WriteFieldValuesOfMACBGroup(self._output_mediator, macb_group)

    def _GetEventTag(self, storage_reader, event):
        """Retrieves the event tag of an event.

        The event tags are read from the storage once and cached, instead of
        querying the storage for every event.

        Args:
          storage_reader (StorageReader): storage reader.
          event (EventObject): event.

        Returns:
          EventTag: event tag or None if the event has no event tag.
        """
        if self._event_tags is None:
            self._event_tags = {}
            for event_tag in storage_reader.GetAttributeContainers("event_tag"):
                lookup_key = event_tag.GetEventIdentifier().CopyToString()
                self._event_tags.setdefault(lookup_key, event_tag)

        return self._event_tags.get(event.GetIdentifier().CopyToString())

    def _ReadMessageFormatters(
        self, output_mediator_object, data_location, custom_formatters_path
    ):
        """Reads the message formatters from a formatters file or directory.

        Args:
          output_mediator_object (OutputMediator): mediates interactions between
              output modules and other components, such as storage and dfVFS.
          data_location (str): path to the data files.
          custom_formatters_path (str): path to custom formatter definitions file.

        Raises:
          BadConfigOption: if the message formatters file or directory cannot be
              read.
        """
        formatters_directory = os.path.join(
            data_location, self._MESSAGE_FORMATTERS_DIRECTORY_NAME
        )
        formatters_file = os.path.join(
            data_location, self._MESSAGE_FORMATTERS_FILE_NAME
        )

        if os.path.isdir(formatters_directory):
            try:
                output_mediator_object.ReadMessageFormattersFromDirectory(
                    formatters_directory
                )
            except KeyError as exception:
                raise errors.BadConfigOption(
                    (
                        f"Unable to read message formatters from directory: "
                        f"{formatters_directory:s} with error: {exception!s}"
                    )
                )

        elif os.path.isfile(formatters_file):
            try:
                output_mediator_object.ReadMessageFormattersFromFile(formatters_file)
            except KeyError as exception:
                raise errors.BadConfigOption(
                    f"Unable to read message formatters from file: "
                    f"{formatters_file:s} with error: {exception!s}"
                )

        else:
            raise errors.BadConfigOption("Missing formatters file and directory.")

        if custom_formatters_path:
            try:
                output_mediator_object.ReadMessageFormattersFromFile(
                    custom_formatters_path, override_existing=True
                )
            except (
                KeyError,
                OSError,
                errors.ParseError,
                yaml.YAMLError,
            ) as exception:
                raise errors.BadConfigOption(
                    f"Unable to read custom message formatters from file: "
                    f"{custom_formatters_path:s} with error: {exception!s}"
                )

    def _UpdateForemanProcessStatus(self):
        """Update the foreman process status."""
        used_memory = self._process_information.GetUsedMemory() or 0

        self._processing_status.UpdateForemanStatus(
            self._name,
            self._status,
            self._pid,
            used_memory,
            "",
            0,
            0,
            0,
            0,
            self._number_of_consumed_events,
            0,
            0,
            0,
            0,
            0,
        )
        self._processing_status.UpdateEventsStatus(self._events_status)

    def _UpdateStatus(self):
        """Update the status."""
        self._UpdateForemanProcessStatus()

        if self._status_update_callback:
            self._status_update_callback(self._processing_status)

    def ExportEvents(
        self,
        storage_reader,
        output_module,
        processing_configuration,
        deduplicate_events=True,
        event_filter=None,
        status_update_callback=None,
        time_slice=None,
        use_time_slicer=False,
    ):
        """Exports events using an output module.

        Args:
          storage_reader (StorageReader): storage reader.
          output_module (OutputModule): output module.
          processing_configuration (ProcessingConfiguration): processing
              configuration.
          deduplicate_events (Optional[bool]): True if events should be
              deduplicated.
          event_filter (Optional[EventObjectFilter]): event filter.
          status_update_callback (Optional[function]): callback function for status
              updates.
          time_slice (Optional[TimeSlice]): slice of time to output.
          use_time_slicer (Optional[bool]): True if the 'time slicer' should be
              used. The 'time slicer' will provide a context of events around
              an event of interest.

        Raises:
          BadConfigOption: if the message formatters file or directory cannot be
              read.
        """
        self._events_status = processing_status.EventsStatus()
        self._processing_configuration = processing_configuration
        self._status_update_callback = status_update_callback

        total_number_of_events = 0
        if storage_reader.HasAttributeContainers("parser_count"):
            parsers_counter = {
                parser_count.name: parser_count.number_of_events
                for parser_count in storage_reader.GetAttributeContainers(
                    "parser_count"
                )
            }
            total_number_of_events = parsers_counter.get("total", 0)

        self._events_status.total_number_of_events = total_number_of_events

        self._output_mediator = self._CreateOutputMediator(
            storage_reader, processing_configuration
        )

        completed = False
        try:
            output_module.WriteHeader(self._output_mediator)

            self._StartStatusUpdateThread()

            self._StartProfiling(self._processing_configuration.profiling)

            if self._caches_profiler:
                self._output_mediator.SetCachesProfiler(self._caches_profiler)

            self._ExportEvents(
                storage_reader,
                output_module,
                deduplicate_events=deduplicate_events,
                event_filter=event_filter,
                time_slice=time_slice,
                use_time_slicer=use_time_slicer,
            )

            self._status = definitions.STATUS_INDICATOR_COMPLETED
            completed = True

        finally:
            # Stop the status update thread after close of the storage writer
            # so we include the storage sync to disk in the status updates.
            self._StopStatusUpdateThread()

            if self._caches_profiler:
                self._output_mediator.SetCachesProfiler(None)

            self._StopProfiling()
            if completed:
                self._output_mediator.Close()
            else:
                try:
                    self._output_mediator.Close()
                except Exception as exception:  # pylint: disable=broad-except
                    logger.error(
                        f"Unable to close output mediator with error: {exception!s}"
                    )
                self._events_status = None
                self._output_mediator = None
                self._processing_configuration = None
                self._status_update_callback = None

        output_module.WriteFooter()

        # Update the status view one last time.
        self._UpdateStatus()

        # Reset values.
        self._events_status = None
        self._output_mediator = None
        self._processing_configuration = None
        self._status_update_callback = None
