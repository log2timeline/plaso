"""SQLite-based storage file."""

import ast
import json
import os
import sqlite3
import sys
import zlib

from acstore import sqlite_store
from acstore.containers import interface as containers_interface

from plaso.containers import events
from plaso.lib import definitions
from plaso.serializer import json_serializer


class SQLiteStorageFile(sqlite_store.SQLiteAttributeContainerStore):
    """SQLite-based storage file.

    Attributes:
      compression_format (str): compression format.
    """

    _FORMAT_VERSION = 20260516

    # The earliest format version, stored in-file, that this class
    # is able to append (write).
    _APPEND_COMPATIBLE_FORMAT_VERSION = 20260516

    # The earliest format version, stored in-file, that this class
    # is able to upgrade (write new format features).
    _UPGRADE_COMPATIBLE_FORMAT_VERSION = 20260516

    # The earliest format version, stored in-file, that this class
    # is able to read.
    _READ_COMPATIBLE_FORMAT_VERSION = 20260516

    _CONTAINER_TYPE_DATE_LESS_LOG_HELPER = events.DateLessLogHelper.CONTAINER_TYPE
    _CONTAINER_TYPE_EVENT = events.EventObject.CONTAINER_TYPE
    _CONTAINER_TYPE_EVENT_DATA = events.EventData.CONTAINER_TYPE
    _CONTAINER_TYPE_EVENT_TAG = events.EventTag.CONTAINER_TYPE

    # Maximum size, in bytes, of a database that is kept in memory, before it
    # is moved to the storage file.
    _MAXIMUM_IN_MEMORY_SIZE = 64 * 1024 * 1024

    def __init__(self):
        """Initializes a SQLite-based storage file."""
        super().__init__()
        self._in_memory_path = None
        self._maximum_in_memory_pages = 0
        self._serializer = json_serializer.JSONAttributeContainerSerializer
        self._serializers_profiler = None

        self.compression_format = definitions.COMPRESSION_FORMAT_ZLIB

    @classmethod
    def _CheckStorageMetadata(cls, metadata_values, check_readable_only=False):
        """Checks the storage metadata.

        Args:
          metadata_values (dict[str, str]): metadata values per key.
          check_readable_only (Optional[bool]): whether the store should only be checked
              to see if it can be read. If False, the store will be checked to see if it
              can be read and written to.

        Raises:
          OSError: if the format version or the serializer format is not supported.
        """
        super()._CheckStorageMetadata(
            metadata_values, check_readable_only=check_readable_only
        )
        compression_format = metadata_values.get("compression_format")
        if compression_format not in definitions.COMPRESSION_FORMATS:
            raise OSError(f"Unsupported compression format: {compression_format!s}")

    def _CreateAttributeContainerFromRow(
        self,
        container_type,
        column_names,
        row,
        first_column_index,
        column_types=None,
    ):
        """Creates an attribute container of a row in the database.

        Args:
          container_type (str): attribute container type.
          column_names (list[str]): names of the columns selected.
          row (sqlite3.Row): row as a result from a SELECT query.
          first_column_index (int): index of the first column in row.
          column_types (Optional[list[tuple[str, str]]]): pre-resolved column name
              and data type pairs.

        Returns:
          AttributeContainer: attribute container.
        """
        schema = self._GetAttributeContainerSchema(container_type)
        if schema and container_type != self._CONTAINER_TYPE_EVENT_DATA:
            return super()._CreateAttributeContainerFromRow(
                container_type,
                column_names,
                row,
                first_column_index,
                column_types=column_types,
            )

        if self.compression_format == definitions.COMPRESSION_FORMAT_ZLIB:
            compressed_data = row[first_column_index]
            try:
                serialized_data = zlib.decompress(compressed_data)
            except (TypeError, zlib.error) as exception:
                raise OSError(
                    f"Unable to decompress serialized data with error: {exception!s}"
                )
        else:
            compressed_data = b""
            serialized_data = row[first_column_index]

        if self._storage_profiler:
            self._storage_profiler.Sample(
                "read_create",
                "read",
                container_type,
                len(serialized_data),
                len(compressed_data),
            )

        return self._DeserializeAttributeContainer(container_type, serialized_data)

    def _CreateAttributeContainerTable(self, container_type):
        """Creates a table for a specific attribute container type.

        Args:
          container_type (str): attribute container type.

        Raises:
          OSError: when there is an error querying the storage file or if an unsupported
              attribute container is provided.
        """
        schema = self._GetAttributeContainerSchema(container_type)
        if schema and container_type != self._CONTAINER_TYPE_EVENT_DATA:
            super()._CreateAttributeContainerTable(container_type)
        else:
            if self.compression_format == definitions.COMPRESSION_FORMAT_ZLIB:
                data_column_type = "BLOB"
            else:
                data_column_type = "TEXT"

            quoted_table_name = self._QuoteIdentifier(container_type)
            query = (
                f"CREATE TABLE {quoted_table_name:s} (_identifier INTEGER PRIMARY KEY "
                f"AUTOINCREMENT, _data {data_column_type:s});"
            )
            try:
                self._cursor.execute(query)
            except (sqlite3.InterfaceError, sqlite3.OperationalError) as exception:
                raise OSError(f"Unable to query storage file with error: {exception!s}")

        if container_type == self._CONTAINER_TYPE_EVENT_TAG:
            query = "CREATE INDEX event_tag_per_event ON event_tag (_event_identifier)"
            try:
                self._cursor.execute(query)
            except (sqlite3.InterfaceError, sqlite3.OperationalError) as exception:
                raise OSError(f"Unable to query storage file with error: {exception!s}")

        elif container_type == self._CONTAINER_TYPE_DATE_LESS_LOG_HELPER:
            query = (
                "CREATE INDEX date_less_log_helper_per_stream ON "
                "date_less_log_helper (_event_data_stream_identifier)"
            )
            try:
                self._cursor.execute(query)
            except (sqlite3.InterfaceError, sqlite3.OperationalError) as exception:
                raise OSError(f"Unable to query storage file with error: {exception!s}")

    def _DeserializeAttributeContainer(self, container_type, serialized_data):
        """Deserializes an attribute container.

        Args:
          container_type (str): attribute container type.
          serialized_data (bytes): serialized attribute container data.

        Returns:
          AttributeContainer: attribute container or None.

        Raises:
          OSError: if the serialized data cannot be decoded.
        """
        if not serialized_data:
            return None

        if self._serializers_profiler:
            self._serializers_profiler.StartTiming(container_type)

        try:
            serialized_string = serialized_data.decode("utf-8")
            container = self._serializer.ReadSerialized(serialized_string)

        except UnicodeDecodeError as exception:
            raise OSError(f"Unable to decode serialized data with error: {exception!s}")

        except (TypeError, ValueError) as exception:
            # TODO: consider re-reading attribute container with error correction.
            raise OSError(f"Unable to read serialized data with error: {exception!s}")

        finally:
            if self._serializers_profiler:
                self._serializers_profiler.StopTiming(container_type)

        if not container:
            raise OSError(
                f"Unable to read serialized attribute container: {container_type:s}"
            )

        if container.CONTAINER_TYPE == self._CONTAINER_TYPE_EVENT_DATA:
            serialized_identifier = getattr(
                container, "_event_data_stream_identifier", None
            )
            if serialized_identifier:
                event_data_stream_identifier = (
                    containers_interface.AttributeContainerIdentifier()
                )
                event_data_stream_identifier.CopyFromString(serialized_identifier)
                container.SetEventDataStreamIdentifier(event_data_stream_identifier)

        return container

    def _FlushWriteCache(self, container_type, write_cache, **kwargs):
        """Flushes attribute container values cached for writing.

        Args:
          container_type (str): attribute container type.
          write_cache (list[tuple[str]]): cached attribute container values.

        Raises:
          OSError: when there is an error querying the attribute container store.
        """
        # Move the in-memory database before writing the values, so that the values
        # remain cached if the database cannot be moved.
        if self._in_memory_path:
            page_count = self._connection.execute("PRAGMA page_count").fetchone()[0]
            if page_count > self._maximum_in_memory_pages:
                self._MoveInMemoryDatabaseToFile()
                self._SetWALJournalMode()

        super()._FlushWriteCache(container_type, write_cache, **kwargs)

    def _GetCachedSchemaColumns(self, container_type):
        """Retrieves cached sorted column names and types for a container type.

        Args:
          container_type (str): attribute container type.

        Returns:
          tuple[list[str], list[tuple[str, str]]]: sorted column names and
              column name/data type pairs.

        Raises:
          OSError: if the attribute container type is not supported.
        """
        schema = self._GetAttributeContainerSchema(container_type)
        if schema and container_type != self._CONTAINER_TYPE_EVENT_DATA:
            return super()._GetCachedSchemaColumns(container_type)

        return ["_data"], [("_data", "bytes")]

    def _MoveInMemoryDatabaseToFile(self):
        """Moves the in-memory database to the storage file.

        The in-memory database remains in use if it cannot be moved. An incomplete
        storage file is removed, unless the file already existed.

        Raises:
          OSError: when there is an error writing the storage file.
        """
        file_existed = os.path.exists(self._in_memory_path)

        connection = None
        is_moved = False

        try:
            self._connection.commit()

            connection = sqlite3.connect(
                self._in_memory_path, isolation_level="DEFERRED"
            )
            # Use the same synchronous setting as for a store that is opened from file.
            connection.execute("PRAGMA synchronous=NORMAL")

            self._connection.backup(connection)
            is_moved = True

        except sqlite3.Error as exception:
            raise OSError(
                f"Unable to write in-memory database to: {self._in_memory_path:s} "
                f"with error: {exception!s}"
            )

        finally:
            if not is_moved:
                if connection:
                    connection.close()
                if not file_existed:
                    self._RemoveIncompleteStorageFile()

        self._connection.close()

        self._connection = connection
        self._cursor = connection.cursor()
        self._in_memory_path = None

    def _ReadAndCheckStorageMetadata(self, check_readable_only=False):
        """Reads storage metadata and checks that the values are valid.

        Args:
          check_readable_only (Optional[bool]): whether the store should only be checked
              to see if it can be read. If False, the store will be checked to see if it
              can be read and written to.

        Raises:
          OSError: when there is an error querying the attribute container store.
        """
        metadata_values = self._ReadMetadata()

        self._CheckStorageMetadata(
            metadata_values, check_readable_only=check_readable_only
        )
        self.format_version = metadata_values["format_version"]
        self.compression_format = metadata_values["compression_format"]
        self.serialization_format = metadata_values["serialization_format"]

    def _RemoveIncompleteStorageFile(self):
        """Removes an incomplete storage file of an in-memory database."""
        try:
            os.remove(self._in_memory_path)
        except OSError:
            pass

    def _SerializeAttributeContainer(self, container):
        """Serializes an attribute container.

        Args:
          container (AttributeContainer): attribute container.

        Returns:
          bytes: serialized attribute container.

        Raises:
          OSError: if the attribute container cannot be serialized.
        """
        if self._serializers_profiler:
            self._serializers_profiler.StartTiming(container.CONTAINER_TYPE)

        try:
            json_dict = self._serializer.WriteSerializedDict(container)

            if container.CONTAINER_TYPE == self._CONTAINER_TYPE_EVENT_DATA:
                event_data_stream_identifier = container.GetEventDataStreamIdentifier()
                if event_data_stream_identifier:
                    json_dict["_event_data_stream_identifier"] = (
                        event_data_stream_identifier.CopyToString()
                    )

            try:
                serialized_string = json.dumps(json_dict)
            except TypeError as exception:
                raise OSError(
                    f"Unable to serialize attribute container: "
                    f"{container.CONTAINER_TYPE:s} with error: {exception!s}."
                )

            if not serialized_string:
                raise OSError(
                    f"Unable to serialize attribute container: "
                    f"{container.CONTAINER_TYPE:s}"
                )

            serialized_string = serialized_string.encode("utf-8")

        finally:
            if self._serializers_profiler:
                self._serializers_profiler.StopTiming(container.CONTAINER_TYPE)

        return serialized_string

    def _SetWALJournalMode(self):
        """Sets the journal mode of the storage file to write-ahead logging (WAL).

        This is the journal mode acstore uses for a store that is opened for writing, so
        that not every commit requires the file to be synchronized. The journal mode is
        reset by acstore on close.
        """
        # Note that acstore versions before 20261228 do not use WAL, hence do not reset
        # the journal mode on close.
        if not hasattr(self, "_is_wal_mode"):
            return

        try:
            cursor = self._connection.execute("PRAGMA journal_mode=WAL")
            self._is_wal_mode = cursor.fetchone()[0].lower() == "wal"

        except sqlite3.Error:
            # The storage file can be written without WAL.
            pass

    def _WriteInMemoryDatabase(self):
        """Writes the serialized in-memory database to the storage file.

        Raises:
          OSError: when there is an error writing the storage file.
        """
        is_incomplete = False

        try:
            # Serialize before opening the file, so that no file is created if this
            # fails.
            serialized_database = self._connection.serialize()

            with open(self._in_memory_path, "wb") as file_object:
                is_incomplete = True
                file_object.write(serialized_database)

            is_incomplete = False

        except (OSError, sqlite3.Error) as exception:
            raise OSError(
                f"Unable to write in-memory database to: {self._in_memory_path:s} "
                f"with error: {exception!s}"
            )

        finally:
            if is_incomplete:
                self._RemoveIncompleteStorageFile()

    def _WriteMetadata(self):
        """Writes metadata.

        Raises:
          OSError: when there is an error querying the attribute container store.
        """
        try:
            self._cursor.execute(self._CREATE_METADATA_TABLE_QUERY)
        except (sqlite3.InterfaceError, sqlite3.OperationalError) as exception:
            raise OSError(
                f"Unable to query attribute container store with error: "
                f"{exception!s}"
            )

        self._WriteMetadataValue("format_version", f"{self._FORMAT_VERSION:d}")
        self._WriteMetadataValue("compression_format", self.compression_format)
        self._WriteMetadataValue("serialization_format", self.serialization_format)

    def _WriteExistingAttributeContainer(self, container):
        """Writes an existing attribute container to the store.

        The table for the container type must exist.

        Args:
          container (AttributeContainer): attribute container.

        Raises:
          OSError: when there is an error querying the storage file.
        """
        schema = self._GetAttributeContainerSchema(container.CONTAINER_TYPE)
        if schema and container.CONTAINER_TYPE != self._CONTAINER_TYPE_EVENT_DATA:
            super()._WriteExistingAttributeContainer(container)
            return

        self._CommitWriteCache(container.CONTAINER_TYPE)

        identifier = container.GetIdentifier()
        if (
            not identifier
            or not identifier.name
            or identifier.name.lower() != container.CONTAINER_TYPE.lower()
            or identifier.sequence_number is None
        ):
            raise OSError(
                f"Missing attribute container: {container.CONTAINER_TYPE:s} with "
                f"identifier: {identifier!s}"
            )

        serialized_data = self._SerializeAttributeContainer(container)
        if self.compression_format == definitions.COMPRESSION_FORMAT_ZLIB:
            compressed_data = zlib.compress(serialized_data)
            column_value = sqlite3.Binary(compressed_data)
        else:
            compressed_data = b""
            column_value = serialized_data

        quoted_table_name = self._QuoteIdentifier(container.CONTAINER_TYPE)
        query = (
            f"UPDATE {quoted_table_name:s} SET _data = ? "
            f"WHERE _identifier = {identifier.sequence_number:d}"
        )

        if self._storage_profiler:
            self._storage_profiler.StartTiming("write_existing")

        try:
            self._cursor.execute(query, (column_value,))
            self._connection.commit()
        except (sqlite3.InterfaceError, sqlite3.OperationalError) as exception:
            raise OSError(f"Unable to query storage file with error: {exception!s}")
        finally:
            if self._storage_profiler:
                self._storage_profiler.StopTiming("write_existing")

        if self._storage_profiler:
            self._storage_profiler.Sample(
                "write_existing",
                "write",
                container.CONTAINER_TYPE,
                len(serialized_data),
                len(compressed_data),
            )

        if self._cursor.rowcount == 0:
            identifier_string = identifier.CopyToString()
            raise OSError(
                f"Missing attribute container: {container.CONTAINER_TYPE:s} with "
                f"identifier: {identifier_string!s}"
            )

        self._CacheAttributeContainerByIndex(container, identifier.sequence_number - 1)

    def _WriteNewAttributeContainer(self, container):
        """Writes a new attribute container to the store.

        The table for the container type must exist.

        Args:
          container (AttributeContainer): attribute container.

        Raises:
          OSError: when there is an error querying the storage file.
        """
        schema = self._GetAttributeContainerSchema(container.CONTAINER_TYPE)
        if schema and container.CONTAINER_TYPE != self._CONTAINER_TYPE_EVENT_DATA:
            super()._WriteNewAttributeContainer(container)
        else:
            serialized_data = self._SerializeAttributeContainer(container)

            if self.compression_format == definitions.COMPRESSION_FORMAT_ZLIB:
                compressed_data = zlib.compress(serialized_data)
                column_value = sqlite3.Binary(compressed_data)
            else:
                compressed_data = b""
                column_value = serialized_data

            self._EnsureContainerTypeLoaded(container.CONTAINER_TYPE)
            lookup_type = container.CONTAINER_TYPE.lower()
            if self._attribute_container_sequence_numbers[
                lookup_type
            ] == 0 and not self._HasTable(container.CONTAINER_TYPE):
                self._CreateAttributeContainerTable(container.CONTAINER_TYPE)

            column_names = ["_data"]
            values = [column_value]

            self._CacheAttributeContainerForWrite(
                container.CONTAINER_TYPE, column_names, values
            )

            next_sequence_number = self._GetAttributeContainerNextSequenceNumber(
                container.CONTAINER_TYPE
            )
            identifier = containers_interface.AttributeContainerIdentifier(
                name=container.CONTAINER_TYPE, sequence_number=next_sequence_number
            )
            container.SetIdentifier(identifier)

            if self._storage_profiler:
                self._storage_profiler.Sample(
                    "write_new",
                    "write",
                    container.CONTAINER_TYPE,
                    len(serialized_data),
                    len(compressed_data),
                )

            self._CacheAttributeContainerByIndex(container, next_sequence_number - 1)

    def Close(self):
        """Closes the file.

        An in-memory database is written to the storage file on close.

        Raises:
          OSError: if the attribute container store is already closed or when
              there is an error writing the in-memory database.
        """
        if not self._is_open or not self._in_memory_path:
            super().Close()
            return

        try:
            # Do not move the in-memory database when flushing, since it is written to
            # the storage file afterwards.
            self._maximum_in_memory_pages = sys.maxsize
            self._Flush()

            # Writing the serialized in-memory database is faster than
            # sqlite3.Connection.backup(), but sqlite3.Connection.serialize()
            # is not available before Python 3.11.
            if getattr(self._connection, "serialize", None):
                self._WriteInMemoryDatabase()
            else:
                self._MoveInMemoryDatabaseToFile()

        finally:
            self._in_memory_path = None
            self._write_cache = {}

            super().Close()

    def GetAttributeContainerByIndex(self, container_type, index):
        """Retrieves a specific attribute container.

        Args:
          container_type (str): attribute container type.
          index (int): attribute container index.

        Returns:
          AttributeContainer: attribute container or None if not available.

        Raises:
          OSError: when the store is closed or when there is an error querying the
              storage file.
        """
        schema = self._GetAttributeContainerSchema(container_type)
        if schema and container_type != self._CONTAINER_TYPE_EVENT_DATA:
            return super().GetAttributeContainerByIndex(container_type, index)

        self._RaiseIfNotReadable()

        container = self._GetCachedAttributeContainer(container_type, index)
        if container:
            return container

        self._CommitWriteCache(container_type)
        self._EnsureContainerTypeLoaded(container_type)

        if not self._attribute_container_sequence_numbers[container_type.lower()]:
            return None

        column_names = ["_data"]

        row_number = index + 1
        column_names_string = ", ".join(column_names)
        quoted_table_name = self._QuoteIdentifier(container_type)
        query = (
            f"SELECT {column_names_string:s} FROM {quoted_table_name:s} "
            f"WHERE rowid = {row_number:d}"
        )
        try:
            self._cursor.execute(query)
        except (sqlite3.InterfaceError, sqlite3.OperationalError) as exception:
            raise OSError(f"Unable to query storage file with error: {exception!s}")

        if self._storage_profiler:
            self._storage_profiler.StartTiming("get_container_by_index")

        try:
            row = self._cursor.fetchone()

        finally:
            if self._storage_profiler:
                self._storage_profiler.StopTiming("get_container_by_index")

        if not row:
            return None

        container = self._CreateAttributeContainerFromRow(
            container_type, column_names, row, 0
        )
        identifier = containers_interface.AttributeContainerIdentifier(
            name=container_type, sequence_number=row_number
        )
        container.SetIdentifier(identifier)

        self._CacheAttributeContainerByIndex(container, index)
        return container

    def GetAttributeContainers(self, container_type, filter_expression=None):
        """Retrieves a specific type of stored attribute containers.

        Args:
          container_type (str): attribute container type.
          filter_expression (Optional[str]): expression to filter the resulting
              attribute containers by.

        Returns:
          generator(AttributeContainer): attribute container generator.

        Raises:
          OSError: when there is an error querying the storage file.
          TypeError: if the filter expression is not supported.
        """
        self._RaiseIfNotReadable()

        schema = self._GetAttributeContainerSchema(container_type)
        if schema and container_type != self._CONTAINER_TYPE_EVENT_DATA:
            return super().GetAttributeContainers(
                container_type, filter_expression=filter_expression
            )
        sql_filter_expression = None
        filter_parameters = None
        if filter_expression:
            expression_ast = ast.parse(filter_expression, mode="eval")
            if not isinstance(expression_ast.body, (ast.BoolOp, ast.Compare)):
                raise TypeError(expression_ast.body)

            filter_parameters = []
            sql_filter_expression = self._ast_to_sql_helper.ConvertNode(
                expression_ast.body, parameters=filter_parameters
            )

        return self._GetAttributeContainersWithFilter(
            container_type,
            column_names=["_data"],
            filter_expression=sql_filter_expression,
            filter_parameters=filter_parameters,
        )

    def GetSortedEvents(self, time_range=None):
        """Retrieves the events in increasing chronological order.

        Args:
          time_range (Optional[TimeRange]): time range used to filter events that fall
              in a specific period.

        Returns:
          generator(EventObject): event generator.
        """
        self._RaiseIfNotReadable()

        schema = self._GetAttributeContainerSchema(self._CONTAINER_TYPE_EVENT)
        column_names = sorted(schema.keys())

        filter_expression = None
        if time_range:
            filter_expression = []

            if time_range.start_timestamp is not None:
                filter_expression.append(f"timestamp >= {time_range.start_timestamp:d}")

            if time_range.end_timestamp is not None:
                filter_expression.append(f"timestamp <= {time_range.end_timestamp:d}")

            filter_expression = " AND ".join(filter_expression)

        return self._GetAttributeContainersWithFilter(
            self._CONTAINER_TYPE_EVENT,
            column_names=column_names,
            filter_expression=filter_expression,
            order_by="timestamp",
        )

    # pylint: disable=arguments-differ
    def Open(self, path=None, read_only=True, in_memory=False, **kwargs):
        """Opens the store.

        Args:
          path (Optional[str]): path to the attribute container store.
          read_only (Optional[bool]): True if the file should be opened in
              read-only mode.
          in_memory (Optional[bool]): True if a new store should be kept in memory
              and only be written to the storage file on close, or when it
              exceeds the maximum in-memory size. This is ignored when the store
              is opened in read-only mode or the storage file already exists.

        Raises:
          OSError: if the attribute container store is already opened or if
              the database cannot be connected.
          ValueError: if path is missing.
        """
        if read_only or not in_memory or not path or os.path.exists(path):
            super().Open(path=path, read_only=read_only, **kwargs)
            return

        if self._is_open:
            raise OSError("Attribute container store already opened.")

        try:
            connection = sqlite3.connect(":memory:", isolation_level="DEFERRED")
        except sqlite3.Error as exception:
            raise OSError(
                f"Unable to create in-memory database with error: {exception!s}"
            )

        try:
            self._connection = connection
            self._cursor = connection.cursor()

            self._WriteMetadata()
            self._connection.commit()

            page_size = connection.execute("PRAGMA page_size").fetchone()[0]

            self._in_memory_path = os.path.abspath(path)
            self._maximum_in_memory_pages = self._MAXIMUM_IN_MEMORY_SIZE // page_size
            self._read_only = False
            self._is_open = True

        except sqlite3.Error as exception:
            raise OSError(
                f"Unable to create in-memory database with error: {exception!s}"
            )

        finally:
            if not self._is_open:
                connection.close()
                self._connection = None
                self._cursor = None

    def PrefetchAttributeContainers(self, container_type, indexes):
        """Reads specific attribute containers into the read cache.

        Only event data attribute containers are prefetched, other attribute
        container types are ignored.

        Args:
          container_type (str): attribute container type.
          indexes (list[int]): attribute container indexes.

        Raises:
          OSError: when there is an error querying the storage file.
        """
        self._RaiseIfNotReadable()

        if container_type != self._CONTAINER_TYPE_EVENT_DATA:
            return

        lookup_type = container_type.lower()
        row_numbers = sorted(
            index + 1
            for index in set(indexes)
            if f"{lookup_type:s}.{index:d}" not in self._attribute_container_cache
        )
        if not row_numbers:
            return

        self._CommitWriteCache(container_type)
        self._EnsureContainerTypeLoaded(container_type)

        if not self._attribute_container_sequence_numbers[container_type.lower()]:
            return

        row_numbers_string = ", ".join(f"{row_number:d}" for row_number in row_numbers)
        quoted_table_name = self._QuoteIdentifier(container_type)
        query = (
            f"SELECT rowid, _data FROM {quoted_table_name:s} "
            f"WHERE rowid IN ({row_numbers_string:s})"
        )
        try:
            self._cursor.execute(query)
        except (sqlite3.InterfaceError, sqlite3.OperationalError) as exception:
            raise OSError(f"Unable to query storage file with error: {exception!s}")

        if self._storage_profiler:
            self._storage_profiler.StartTiming("prefetch_containers")

        try:
            rows = self._cursor.fetchall()

        finally:
            if self._storage_profiler:
                self._storage_profiler.StopTiming("prefetch_containers")

        for row in rows:
            container = self._CreateAttributeContainerFromRow(
                container_type, ["_data"], row, 1
            )
            identifier = containers_interface.AttributeContainerIdentifier(
                name=container_type, sequence_number=row[0]
            )
            container.SetIdentifier(identifier)

            self._CacheAttributeContainerByIndex(container, row[0] - 1)

    def SetSerializersProfiler(self, serializers_profiler):
        """Sets the serializers profiler.

        Args:
          serializers_profiler (SerializersProfiler): serializers profiler.
        """
        self._serializers_profiler = serializers_profiler
