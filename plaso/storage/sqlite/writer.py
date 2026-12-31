"""SQLite-based storage writer."""

from plaso.lib import definitions
from plaso.storage import writer
from plaso.storage.sqlite import sqlite_file


class SQLiteStorageWriter(writer.StorageWriter):
    """SQLite-based storage writer."""

    def __init__(self, storage_type=definitions.STORAGE_TYPE_SESSION):
        """Initializes a storage writer.

        Args:
          storage_type (Optional[str]): storage type.
        """
        super().__init__(storage_type=storage_type)
        self._first_written_event_data_index = 0
        self._first_written_event_source_index = 0
        self._written_event_data_index = 0
        self._written_event_source_index = 0

    def AddAttributeContainerWithStoredData(
        self, container, stored_data, compression_format
    ):
        """Adds an attribute container with the data as stored in another store.

        Args:
          container (AttributeContainer): attribute container.
          stored_data (object): data of the attribute container as stored in
              another store, see StorageReader.GetAttributeContainersWithStoredData(),
              or None if not available.
          compression_format (str): compression format of the stored data.

        Raises:
          OSError: when the storage writer is closed.
        """
        self._RaiseIfNotWritable()

        self._store.AddAttributeContainerWithStoredData(
            container, stored_data, compression_format
        )

        self._attribute_containers_counter[container.CONTAINER_TYPE] += 1

    def GetFirstWrittenEventData(self):
        """Retrieves the first event data that was written after open.

        Using GetFirstWrittenEventData and GetNextWrittenEventData newly
        added event data can be retrieved in order of addition.

        Returns:
          EventData: event data or None if there are no newly written ones.

        Raises:
          OSError: when the storage writer is closed.
        """
        if not self._store:
            raise OSError("Unable to read from closed storage writer.")

        if (
            self._first_written_event_data_index
            >= self._store.GetNumberOfAttributeContainers(
                self._CONTAINER_TYPE_EVENT_DATA
            )
        ):
            return None

        event_data = self._store.GetAttributeContainerByIndex(
            self._CONTAINER_TYPE_EVENT_DATA, self._first_written_event_data_index
        )

        if event_data:
            self._written_event_data_index = self._first_written_event_data_index + 1
        return event_data

    def GetNextWrittenEventData(self):
        """Retrieves the next event data that was written after open.

        Returns:
          EventData: event data or None if there are no newly written ones.

        Raises:
          OSError: when the storage writer is closed.
        """
        if not self._store:
            raise OSError("Unable to read from closed storage writer.")

        if (
            self._written_event_data_index
            >= self._store.GetNumberOfAttributeContainers(
                self._CONTAINER_TYPE_EVENT_DATA
            )
        ):
            return None

        event_data = self._store.GetAttributeContainerByIndex(
            self._CONTAINER_TYPE_EVENT_DATA, self._written_event_data_index
        )
        if event_data:
            self._written_event_data_index += 1
        return event_data

    def GetFirstWrittenEventSource(self):
        """Retrieves the first event source that was written after open.

        Using GetFirstWrittenEventSource and GetNextWrittenEventSource newly
        added event sources can be retrieved in order of addition.

        Returns:
          EventSource: event source or None if there are no newly written ones.

        Raises:
          OSError: when the storage writer is closed.
        """
        if not self._store:
            raise OSError("Unable to read from closed storage writer.")

        if (
            self._first_written_event_source_index
            >= self._store.GetNumberOfAttributeContainers(
                self._CONTAINER_TYPE_EVENT_SOURCE
            )
        ):
            return None

        event_source = self._store.GetAttributeContainerByIndex(
            self._CONTAINER_TYPE_EVENT_SOURCE, self._first_written_event_source_index
        )

        if event_source:
            self._written_event_source_index = (
                self._first_written_event_source_index + 1
            )
        return event_source

    def GetNextWrittenEventSource(self):
        """Retrieves the next event source that was written after open.

        Returns:
          EventSource: event source or None if there are no newly written ones.

        Raises:
          OSError: when the storage writer is closed.
        """
        if not self._store:
            raise OSError("Unable to read from closed storage writer.")

        if (
            self._written_event_source_index
            >= self._store.GetNumberOfAttributeContainers(
                self._CONTAINER_TYPE_EVENT_SOURCE
            )
        ):
            return None

        event_source = self._store.GetAttributeContainerByIndex(
            self._CONTAINER_TYPE_EVENT_SOURCE, self._written_event_source_index
        )
        if event_source:
            self._written_event_source_index += 1
        return event_source

    # pylint: disable=arguments-differ
    def Open(self, path=None, **unused_kwargs):
        """Opens the storage writer.

        Args:
          path (Optional[str]): path to the output SQLite database.

        Raises:
          OSError: if the storage writer is already opened.
        """
        if self._store:
            raise OSError("Storage writer already opened.")

        store = sqlite_file.SQLiteStorageFile()

        if self._serializers_profiler:
            store.SetSerializersProfiler(self._serializers_profiler)

        if self._storage_profiler:
            store.SetStorageProfiler(self._storage_profiler)

        store.Open(path=path, read_only=False)
        self._store = store

        number_of_containers = self._store.GetNumberOfAttributeContainers(
            self._CONTAINER_TYPE_EVENT_DATA
        )
        self._first_written_event_data_index = number_of_containers
        self._written_event_data_index = self._first_written_event_data_index

        number_of_containers = self._store.GetNumberOfAttributeContainers(
            self._CONTAINER_TYPE_EVENT_SOURCE
        )
        self._first_written_event_source_index = number_of_containers
        self._written_event_source_index = self._first_written_event_source_index
