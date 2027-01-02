#!/usr/bin/env python3
"""Tests for the SQLite-based storage."""

import csv
import gzip
import io
import json
import os
import sqlite3
import unittest
import zlib

from acstore.containers import interface as containers_interface

from plaso.containers import events
from plaso.engine import configurations
from plaso.engine import profilers
from plaso.lib import definitions
from plaso.storage import time_range as storage_time_range
from plaso.storage.sqlite import sqlite_file

from tests import test_lib as shared_test_lib
from tests.containers import test_lib as containers_test_lib
from tests.storage import test_lib


class _FailingSQLiteCursor:
    """Fake SQLite cursor whose execute method raises OperationalError."""

    # pylint: disable=invalid-name
    def execute(self, *unused_args, **unused_kwargs):
        """Raises sqlite3.OperationalError.

        Raises:
          sqlite3.OperationalError: always raised.
        """
        raise sqlite3.OperationalError("query error")


class _TestSQLiteConnection(sqlite3.Connection):
    """SQLite connection for testing that fails the first backup.

    Attributes:
      backup_connection (sqlite3.Connection): connection to the database the first
          backup was written to.
    """

    # sqlite3.Connection.serialize() is not available before Python 3.11.
    serialize = None

    def __init__(self, *args, **kwargs):
        """Initializes a SQLite connection for testing."""
        super().__init__(*args, **kwargs)
        self.backup_connection = None

    # pylint: disable=invalid-name
    def backup(self, target, **kwargs):
        """Creates a backup of the database.

        Args:
          target (sqlite3.Connection): connection to the database to write to.

        Raises:
          DatabaseError: on the first backup, after the database was written.
        """
        super().backup(target, **kwargs)

        if not self.backup_connection:
            self.backup_connection = target
            raise sqlite3.DatabaseError("Test error.")


class _TestSQLiteConnectionWithSerializeError(sqlite3.Connection):
    """SQLite connection whose serialize method raises DatabaseError."""

    # pylint: disable=invalid-name
    def serialize(self, **unused_kwargs):
        """Serializes the database.

        Raises:
          DatabaseError: always, for testing.
        """
        raise sqlite3.DatabaseError("Test error.")


class _TestFileWithWriteError(io.FileIO):
    """File whose write method raises OSError after a part of the data is written."""

    # pylint: disable=invalid-name
    def write(self, data):
        """Writes a part of the data.

        Args:
          data (bytes): data to write.

        Raises:
          OSError: always, for testing.
        """
        super().write(data[:16])
        raise OSError("Test error.")


class _TestSQLiteStorageFileV20220716(sqlite_file.SQLiteStorageFile):
    """Test class for testing format compatibility checks."""

    _FORMAT_VERSION = 20220716
    _APPEND_COMPATIBLE_FORMAT_VERSION = 20211121
    _UPGRADE_COMPATIBLE_FORMAT_VERSION = 20211121
    _READ_COMPATIBLE_FORMAT_VERSION = 20211121


class _TestSQLiteStorageFileV20221023(sqlite_file.SQLiteStorageFile):
    """Test class for testing format compatibility checks."""

    _FORMAT_VERSION = 20221023
    _APPEND_COMPATIBLE_FORMAT_VERSION = 20221023
    _UPGRADE_COMPATIBLE_FORMAT_VERSION = 20221023
    _READ_COMPATIBLE_FORMAT_VERSION = 20211121


class _TestSQLiteStorageFileWithoutInMemorySize(sqlite_file.SQLiteStorageFile):
    """Test class for testing moving an in-memory database to file."""

    _MAXIMUM_IN_MEMORY_SIZE = 0


class _TestSQLiteStorageFileWithoutCacheSize(_TestSQLiteStorageFileWithoutInMemorySize):
    """Test class for testing writing cached values after every 2 containers."""

    _MAXIMUM_WRITE_CACHE_SIZE = 3


class _TestSQLiteStorageFileWithoutMetadata(sqlite_file.SQLiteStorageFile):
    """Test class for testing an error when opening an in-memory database."""

    def _WriteMetadata(self):
        """Writes metadata.

        Raises:
          OSError: always, for testing.
        """
        raise OSError("Test error.")


class _TestSQLiteStorageFileV20221023Upgrade(sqlite_file.SQLiteStorageFile):
    """Test class for testing format version upgrades."""

    _FORMAT_VERSION = 20221023
    _APPEND_COMPATIBLE_FORMAT_VERSION = 20220716
    _UPGRADE_COMPATIBLE_FORMAT_VERSION = 20220716
    _READ_COMPATIBLE_FORMAT_VERSION = 20211121


class SQLiteStorageFileTest(test_lib.StorageTestCase):
    """Tests for the SQLite-based storage file object."""

    # pylint: disable=protected-access

    def testInitialization(self):
        """Tests the __init__ function."""
        test_store = sqlite_file.SQLiteStorageFile()
        self.assertIsNotNone(test_store)

    def testCacheAttributeContainerByIndex(self):
        """Tests the _CacheAttributeContainerByIndex function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory():
            test_store = sqlite_file.SQLiteStorageFile()

            self.assertEqual(len(test_store._attribute_container_cache), 0)

            test_store._CacheAttributeContainerByIndex(event_data_stream, 0)
            self.assertEqual(len(test_store._attribute_container_cache), 1)

    def testCheckStorageMetadata(self):
        """Tests the _CheckStorageMetadata function."""
        with shared_test_lib.TempDirectory():
            test_store = sqlite_file.SQLiteStorageFile()

            metadata_values = {
                "compression_format": definitions.COMPRESSION_FORMAT_ZLIB,
                "format_version": f"{test_store._FORMAT_VERSION:d}",
                "serialization_format": definitions.SERIALIZER_FORMAT_JSON,
            }
            sqlite_file.SQLiteStorageFile._CheckStorageMetadata(dict(metadata_values))
            test_store._CheckStorageMetadata(metadata_values)

            metadata_values["format_version"] = "bogus"
            with self.assertRaises(OSError):
                test_store._CheckStorageMetadata(metadata_values)

            metadata_values["format_version"] = "1"
            with self.assertRaises(OSError):
                test_store._CheckStorageMetadata(metadata_values)

            metadata_values["format_version"] = f"{test_store._FORMAT_VERSION:d}"
            metadata_values["compression_format"] = None
            with self.assertRaises(OSError):
                test_store._CheckStorageMetadata(metadata_values)

            metadata_values["compression_format"] = definitions.COMPRESSION_FORMAT_ZLIB
            metadata_values["serialization_format"] = None
            with self.assertRaises(OSError):
                test_store._CheckStorageMetadata(metadata_values)

            metadata_values["serialization_format"] = definitions.SERIALIZER_FORMAT_JSON
            with self.assertRaises(OSError):
                test_store._CheckStorageMetadata(metadata_values)

    def testCreateAttributeContainerTable(self):
        """Tests the _CreateAttributeContainerTable function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                test_store._CreateAttributeContainerTable(
                    event_data_stream.CONTAINER_TYPE
                )

                with self.assertRaises(OSError):
                    test_store._CreateAttributeContainerTable(
                        event_data_stream.CONTAINER_TYPE
                    )

                # Non-schema container with no compression uses TEXT column.
                test_store.compression_format = definitions.COMPRESSION_FORMAT_NONE
                test_store._CreateAttributeContainerTable(
                    events.EventData.CONTAINER_TYPE
                )

                with self.assertRaises(OSError):
                    test_store._CreateAttributeContainerTable(
                        events.EventData.CONTAINER_TYPE
                    )

                # EventTag table creation also creates index; fail on index creation.
                test_store._cursor.execute("CREATE TABLE other (id INTEGER)")
                test_store._cursor.execute(
                    "CREATE INDEX event_tag_per_event ON other (id)"
                )
                with self.assertRaises(OSError):
                    test_store._CreateAttributeContainerTable(
                        events.EventTag.CONTAINER_TYPE
                    )

            finally:
                test_store.compression_format = definitions.COMPRESSION_FORMAT_ZLIB
                test_store.Close()

    def testCreateAttributeContainerFromRow(self):
        """Tests the _CreateAttributeContainerFromRow function."""
        event_data = events.EventData(data_type="test:event")

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration = configurations.ProfilingConfiguration()
            profiling_configuration.directory = temp_directory
            storage_profiler = profilers.StorageProfiler(
                "test", profiling_configuration
            )
            storage_profiler.Start()

            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.SetStorageProfiler(storage_profiler)
            test_store.Open(path=test_path, read_only=False)

            try:
                test_store.AddAttributeContainer(event_data)
                test_store._CommitWriteCache(event_data.CONTAINER_TYPE)

                test_store._cursor.execute(
                    f"SELECT _data FROM {event_data.CONTAINER_TYPE:s} WHERE rowid = 1"
                )
                row = test_store._cursor.fetchone()

                container = test_store._CreateAttributeContainerFromRow(
                    event_data.CONTAINER_TYPE, ["_data"], row, 0
                )
                self.assertIsNotNone(container)
                self.assertEqual(container.CONTAINER_TYPE, event_data.CONTAINER_TYPE)
                self.assertEqual(container.data_type, "test:event")

                # Data that is not compressed.
                test_store.compression_format = definitions.COMPRESSION_FORMAT_NONE
                serialized_data = test_store._SerializeAttributeContainer(event_data)

                container = test_store._CreateAttributeContainerFromRow(
                    event_data.CONTAINER_TYPE, ["_data"], [serialized_data], 0
                )
                self.assertIsNotNone(container)
                self.assertEqual(container.data_type, "test:event")

                # Compressed data read as if it was not compressed.
                compressed_data = zlib.compress(serialized_data)
                with self.assertRaises(OSError):
                    test_store._CreateAttributeContainerFromRow(
                        event_data.CONTAINER_TYPE, ["_data"], [compressed_data], 0
                    )

                # Schema-backed container with and without explicit column_types.
                event_data_stream = events.EventDataStream()
                event_data_stream.md5_hash = "8f0bf95a7959baad9666b21a7feed79d"
                test_store.AddAttributeContainer(event_data_stream)
                test_store._CommitWriteCache(event_data_stream.CONTAINER_TYPE)

                column_names, column_types = test_store._GetCachedSchemaColumns(
                    event_data_stream.CONTAINER_TYPE
                )
                columns_string = ", ".join(column_names)
                test_store._cursor.execute(
                    f"SELECT {columns_string:s} "
                    f"FROM {event_data_stream.CONTAINER_TYPE:s} WHERE rowid = 1"
                )
                row = test_store._cursor.fetchone()

                container = test_store._CreateAttributeContainerFromRow(
                    event_data_stream.CONTAINER_TYPE, column_names, row, 0
                )
                self.assertIsNotNone(container)
                self.assertEqual(container.md5_hash, "8f0bf95a7959baad9666b21a7feed79d")

                container = test_store._CreateAttributeContainerFromRow(
                    event_data_stream.CONTAINER_TYPE,
                    column_names,
                    row,
                    0,
                    column_types=column_types,
                )
                self.assertIsNotNone(container)
                self.assertEqual(container.md5_hash, "8f0bf95a7959baad9666b21a7feed79d")

            finally:
                test_store.compression_format = definitions.COMPRESSION_FORMAT_ZLIB
                test_store.Close()
                storage_profiler.Stop()

    def testDeserializeAttributeContainer(self):
        """Tests the _DeserializeAttributeContainer function."""
        event_data_stream_identifier = (
            containers_interface.AttributeContainerIdentifier(
                name=events.EventDataStream.CONTAINER_TYPE, sequence_number=5
            )
        )

        event_data = events.EventData(data_type="test:event")
        event_data.SetEventDataStreamIdentifier(event_data_stream_identifier)

        test_store = sqlite_file.SQLiteStorageFile()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration = configurations.ProfilingConfiguration()
            profiling_configuration.directory = temp_directory
            serializers_profiler = profilers.SerializersProfiler(
                "test", profiling_configuration
            )
            serializers_profiler.Start()
            test_store.SetSerializersProfiler(serializers_profiler)

            try:
                serialized_data = test_store._SerializeAttributeContainer(event_data)

                container = test_store._DeserializeAttributeContainer(
                    event_data.CONTAINER_TYPE, serialized_data
                )
                self.assertIsNotNone(container)
                self.assertEqual(container.data_type, "test:event")

                identifier = container.GetEventDataStreamIdentifier()
                self.assertIsNotNone(identifier)
                self.assertEqual(
                    identifier.CopyToString(),
                    event_data_stream_identifier.CopyToString(),
                )

                container = test_store._DeserializeAttributeContainer(
                    event_data.CONTAINER_TYPE, b""
                )
                self.assertIsNone(container)

                with self.assertRaises(OSError):
                    test_store._DeserializeAttributeContainer(
                        event_data.CONTAINER_TYPE, b"\xff\xfe"
                    )

                with self.assertRaises(OSError):
                    test_store._DeserializeAttributeContainer(
                        event_data.CONTAINER_TYPE, b"{bogus"
                    )
            finally:
                serializers_profiler.Stop()

    def testGetAttributeContainersWithFilter(self):
        """Tests the _GetAttributeContainersWithFilter function."""
        event_data_stream = events.EventDataStream()
        event_data_stream.md5_hash = "8f0bf95a7959baad9666b21a7feed79d"

        column_names = ["md5_hash"]

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                containers = list(
                    test_store._GetAttributeContainersWithFilter(
                        event_data_stream.CONTAINER_TYPE, column_names=column_names
                    )
                )
                self.assertEqual(len(containers), 0)

                test_store.AddAttributeContainer(event_data_stream)

                containers = list(
                    test_store._GetAttributeContainersWithFilter(
                        event_data_stream.CONTAINER_TYPE, column_names=column_names
                    )
                )
                self.assertEqual(len(containers), 1)

                filter_expression = 'md5_hash == "8f0bf95a7959baad9666b21a7feed79d"'
                containers = list(
                    test_store._GetAttributeContainersWithFilter(
                        event_data_stream.CONTAINER_TYPE,
                        column_names=column_names,
                        filter_expression=filter_expression,
                    )
                )
                self.assertEqual(len(containers), 1)

                filter_expression = 'md5_hash != "8f0bf95a7959baad9666b21a7feed79d"'
                containers = list(
                    test_store._GetAttributeContainersWithFilter(
                        event_data_stream.CONTAINER_TYPE,
                        column_names=column_names,
                        filter_expression=filter_expression,
                    )
                )
                self.assertEqual(len(containers), 0)

                containers = list(
                    test_store._GetAttributeContainersWithFilter(
                        "bogus", column_names=column_names
                    )
                )
                self.assertEqual(len(containers), 0)

                event_data = events.EventData(data_type="test:event")
                test_store.AddAttributeContainer(event_data)

                profiling_configuration = configurations.ProfilingConfiguration()
                profiling_configuration.directory = temp_directory
                storage_profiler = profilers.StorageProfiler(
                    "test", profiling_configuration
                )
                storage_profiler.Start()
                test_store.SetStorageProfiler(storage_profiler)
                try:
                    containers = list(
                        test_store._GetAttributeContainersWithFilter(
                            events.EventData.CONTAINER_TYPE,
                            order_by="_identifier",
                        )
                    )
                    self.assertEqual(len(containers), 1)
                finally:
                    test_store.SetStorageProfiler(None)
                    storage_profiler.Stop()

                with self.assertRaises(OSError):
                    list(
                        test_store._GetAttributeContainersWithFilter(
                            events.EventData.CONTAINER_TYPE,
                            filter_expression="nonexistent_column = 1",
                        )
                    )

                generator = test_store._GetAttributeContainersWithFilter(
                    events.EventData.CONTAINER_TYPE
                )
                self.assertIsNotNone(next(generator))
                test_store._connection.close()
                generator.close()
                test_store._connection = None

            finally:
                test_store.Close()

    def testGetCachedAttributeContainer(self):
        """Tests the _GetCachedAttributeContainer function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory():
            test_store = sqlite_file.SQLiteStorageFile()

            attribute_container = test_store._GetCachedAttributeContainer(
                event_data_stream.CONTAINER_TYPE, 1
            )
            self.assertIsNone(attribute_container)

            test_store._CacheAttributeContainerByIndex(event_data_stream, 1)

            attribute_container = test_store._GetCachedAttributeContainer(
                event_data_stream.CONTAINER_TYPE, 1
            )
            self.assertIsNotNone(attribute_container)

    def testGetCachedSchemaColumns(self):
        """Tests the _GetCachedSchemaColumns function."""
        test_store = sqlite_file.SQLiteStorageFile()

        column_names, column_types = test_store._GetCachedSchemaColumns(
            events.EventData.CONTAINER_TYPE
        )
        self.assertEqual(column_names, ["_data"])
        self.assertEqual(column_types, [("_data", "bytes")])

        column_names, column_types = test_store._GetCachedSchemaColumns("bogus")
        self.assertEqual(column_names, ["_data"])
        self.assertEqual(column_types, [("_data", "bytes")])

        schema = test_store._GetAttributeContainerSchema(
            events.EventDataStream.CONTAINER_TYPE
        )
        column_names, column_types = test_store._GetCachedSchemaColumns(
            events.EventDataStream.CONTAINER_TYPE
        )
        self.assertEqual(column_names, sorted(schema.keys()))
        self.assertEqual(column_types, sorted(schema.items()))

    def testHasTable(self):
        """Tests the _HasTable function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                test_store._CreateAttributeContainerTable(
                    events.EventDataStream.CONTAINER_TYPE
                )

                result = test_store._HasTable(events.EventDataStream.CONTAINER_TYPE)
                self.assertTrue(result)

                result = test_store._HasTable("bogus")
                self.assertFalse(result)

            finally:
                test_store.Close()

    def testRaiseIfNotReadable(self):
        """Tests the _RaiseIfNotReadable function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()

            with self.assertRaises(OSError):
                test_store._RaiseIfNotReadable()

            test_store.Open(path=test_path, read_only=False)
            test_store.Close()

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path)

            try:
                test_store._RaiseIfNotReadable()
            finally:
                test_store.Close()

            with self.assertRaises(OSError):
                test_store._RaiseIfNotReadable()

    def testRaiseIfNotWritable(self):
        """Tests the _RaiseIfNotWritable function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()

            with self.assertRaises(OSError):
                test_store._RaiseIfNotWritable()

            test_store.Open(path=test_path, read_only=False)

            try:
                test_store._RaiseIfNotWritable()
            finally:
                test_store.Close()

            with self.assertRaises(OSError):
                test_store._RaiseIfNotWritable()

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path)

            try:
                with self.assertRaises(OSError):
                    test_store._RaiseIfNotWritable()
            finally:
                test_store.Close()

    def testReadAndCheckStorageMetadata(self):
        """Tests the _ReadAndCheckStorageMetadata function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                test_store.format_version = None
                test_store.compression_format = None
                test_store.serialization_format = None

                test_store._ReadAndCheckStorageMetadata()

                self.assertEqual(test_store.format_version, test_store._FORMAT_VERSION)
                self.assertEqual(
                    test_store.compression_format, definitions.COMPRESSION_FORMAT_ZLIB
                )
                self.assertEqual(
                    test_store.serialization_format, definitions.SERIALIZER_FORMAT_JSON
                )

                test_store._cursor.execute(
                    'UPDATE metadata SET value = "bogus" '
                    'WHERE key = "compression_format"'
                )

                with self.assertRaises(OSError):
                    test_store._ReadAndCheckStorageMetadata()

            finally:
                test_store.Close()

    def testSerializeAttributeContainer(self):
        """Tests the _SerializeAttributeContainer function."""
        event_data_stream_identifier = (
            containers_interface.AttributeContainerIdentifier(
                name=events.EventDataStream.CONTAINER_TYPE, sequence_number=5
            )
        )

        event_data = events.EventData(data_type="test:event")

        test_store = sqlite_file.SQLiteStorageFile()

        serialized_data = test_store._SerializeAttributeContainer(event_data)
        self.assertIsInstance(serialized_data, bytes)

        json_dict = json.loads(serialized_data.decode("utf-8"))
        self.assertEqual(json_dict["__container_type__"], event_data.CONTAINER_TYPE)
        self.assertEqual(json_dict["data_type"], "test:event")
        self.assertNotIn("_event_data_stream_identifier", json_dict)

        event_data.SetEventDataStreamIdentifier(event_data_stream_identifier)

        serialized_data = test_store._SerializeAttributeContainer(event_data)

        json_dict = json.loads(serialized_data.decode("utf-8"))
        self.assertEqual(
            json_dict["_event_data_stream_identifier"],
            event_data_stream_identifier.CopyToString(),
        )

        # An attribute value that cannot be serialized to JSON.
        event_data.unsupported = object()

        with self.assertRaises(OSError):
            test_store._SerializeAttributeContainer(event_data)

        event_data = events.EventData(data_type="test:event")
        original_dumps = json.dumps
        json.dumps = lambda *unused_args, **unused_kwargs: ""
        try:
            with self.assertRaises(OSError):
                test_store._SerializeAttributeContainer(event_data)
        finally:
            json.dumps = original_dumps

    def testUpdateStorageMetadataFormatVersion(self):
        """Tests the _UpdateStorageMetadataFormatVersion function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "v20220716.sqlite")
            test_store = _TestSQLiteStorageFileV20220716()
            test_store.Open(path=test_path, read_only=False)
            test_store.Close()

            # Opening the store for writing upgrades the format version.
            test_store = _TestSQLiteStorageFileV20221023Upgrade()
            test_store.Open(path=test_path, read_only=False)

            try:
                metadata_values = test_store._ReadMetadata()
                self.assertEqual(metadata_values["format_version"], "20221023")

                # The stored format version is not updated when the format version
                # of the store is not upgrade compatible.
                test_store._cursor.execute(
                    'UPDATE metadata SET value = "20220716" '
                    'WHERE key = "format_version"'
                )

                test_store.format_version = 20211121
                test_store._UpdateStorageMetadataFormatVersion()

                metadata_values = test_store._ReadMetadata()
                self.assertEqual(metadata_values["format_version"], "20220716")

                test_store.format_version = 20220716
                test_store._UpdateStorageMetadataFormatVersion()

                metadata_values = test_store._ReadMetadata()
                self.assertEqual(metadata_values["format_version"], "20221023")

            finally:
                test_store.Close()

    def testWriteExistingAttributeContainer(self):
        """Tests the _WriteExistingAttributeContainer function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                number_of_containers = test_store._GetNumberOfAttributeContainerRows(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 0)

                test_store._WriteNewAttributeContainer(event_data_stream)

                number_of_containers = test_store._GetNumberOfAttributeContainerRows(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 1)

                test_store._WriteExistingAttributeContainer(event_data_stream)

                number_of_containers = test_store._GetNumberOfAttributeContainerRows(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 1)

            finally:
                test_store.Close()

    def testWriteMetadata(self):
        """Tests the _WriteMetadata function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                test_store._cursor.execute("DROP TABLE metadata")

                test_store.compression_format = definitions.COMPRESSION_FORMAT_NONE
                test_store._WriteMetadata()

                metadata_values = test_store._ReadMetadata()
                self.assertEqual(
                    metadata_values,
                    {
                        "compression_format": definitions.COMPRESSION_FORMAT_NONE,
                        "format_version": f"{test_store._FORMAT_VERSION:d}",
                        "serialization_format": definitions.SERIALIZER_FORMAT_JSON,
                    },
                )

                # The metadata table already exists.
                with self.assertRaises(OSError):
                    test_store._WriteMetadata()

            finally:
                test_store.Close()

    def testWriteMetadataValue(self):
        """Tests the _WriteMetadataValue function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                metadata_values = test_store._ReadMetadata()
                self.assertNotIn("test_key", metadata_values)

                test_store._WriteMetadataValue("test_key", "test_value")

                metadata_values = test_store._ReadMetadata()
                self.assertEqual(metadata_values.get("test_key"), "test_value")

                test_store._cursor.execute("DROP TABLE metadata")

                with self.assertRaises(OSError):
                    test_store._WriteMetadataValue("test_key", "test_value")

            finally:
                test_store.Close()

    def testWriteNewAttributeContainer(self):
        """Tests the _WriteNewAttributeContainer function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                number_of_containers = test_store._GetNumberOfAttributeContainerRows(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 0)

                test_store._WriteNewAttributeContainer(event_data_stream)

                number_of_containers = test_store._GetNumberOfAttributeContainerRows(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 1)

                # Test writing EventData without compression.
                test_store.compression_format = definitions.COMPRESSION_FORMAT_NONE
                event_data = events.EventData(data_type="test:event")
                test_store._WriteNewAttributeContainer(event_data)

                number_of_containers = test_store._GetNumberOfAttributeContainerRows(
                    event_data.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 1)

            finally:
                test_store.compression_format = definitions.COMPRESSION_FORMAT_ZLIB
                test_store.Close()

    def testWriteNewAttributeContainerWithStorageProfiler(self):
        """Tests the _WriteNewAttributeContainer function with a storage profiler."""
        event_data = events.EventData()
        event_data.data_type = "test:event_data"
        event_data.body = "test" * 256

        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            test_profiler = profilers.StorageProfiler("test", profiling_configuration)
            test_profiler.Start()

            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.SetStorageProfiler(test_profiler)
            test_store.Open(path=test_path, read_only=False)

            try:
                test_store._WriteNewAttributeContainer(event_data)
            finally:
                test_store.Close()
                test_profiler.Stop()

            sample_path = os.path.join(temp_directory, "storage-test.csv.gz")
            with gzip.open(sample_path, "rt", encoding="utf-8") as file_object:
                rows = list(csv.reader(file_object, delimiter="\t"))

        write_rows = [row for row in rows if row[1] == "write_new"]
        self.assertEqual(len(write_rows), 2)

        data_size = int(write_rows[0][5])
        compressed_data_size = int(write_rows[0][6])

        self.assertGreater(data_size, compressed_data_size)

    def testAddAttributeContainer(self):
        """Tests the AddAttributeContainer function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 0)

                test_store.AddAttributeContainer(event_data_stream)

                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 1)

            finally:
                test_store.Close()

            with self.assertRaises(OSError):
                test_store.AddAttributeContainer(event_data_stream)

    def testCheckSupportedFormat(self):
        """Tests the CheckSupportedFormat function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")

            result = sqlite_file.SQLiteStorageFile.CheckSupportedFormat(test_path)
            self.assertFalse(result)
            self.assertFalse(os.path.exists(test_path))

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)
            test_store.Close()

            result = sqlite_file.SQLiteStorageFile.CheckSupportedFormat(test_path)
            self.assertTrue(result)

            test_path = os.path.join(temp_directory, "bogus.sqlite")
            with open(test_path, "wb") as file_object:
                file_object.write(b"bogus")

            result = sqlite_file.SQLiteStorageFile.CheckSupportedFormat(test_path)
            self.assertFalse(result)

            # A SQLite database without a metadata table.
            test_path = os.path.join(temp_directory, "other.sqlite")
            connection = sqlite3.connect(test_path)
            connection.execute("CREATE TABLE other (value TEXT)")
            connection.commit()
            connection.close()

            result = sqlite_file.SQLiteStorageFile.CheckSupportedFormat(test_path)
            self.assertFalse(result)

    def testGetAttributeContainers(self):
        """Tests the GetAttributeContainers function."""
        event_data_stream = events.EventDataStream()
        event_data_stream.md5_hash = "8f0bf95a7959baad9666b21a7feed79d"

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                containers = list(
                    test_store.GetAttributeContainers(event_data_stream.CONTAINER_TYPE)
                )
                self.assertEqual(len(containers), 0)

                test_store.AddAttributeContainer(event_data_stream)

                containers = list(
                    test_store.GetAttributeContainers(event_data_stream.CONTAINER_TYPE)
                )
                self.assertEqual(len(containers), 1)

                filter_expression = 'md5_hash == "8f0bf95a7959baad9666b21a7feed79d"'
                containers = list(
                    test_store.GetAttributeContainers(
                        event_data_stream.CONTAINER_TYPE,
                        filter_expression=filter_expression,
                    )
                )
                self.assertEqual(len(containers), 1)

                filter_expression = 'md5_hash != "8f0bf95a7959baad9666b21a7feed79d"'
                containers = list(
                    test_store.GetAttributeContainers(
                        event_data_stream.CONTAINER_TYPE,
                        filter_expression=filter_expression,
                    )
                )
                self.assertEqual(len(containers), 0)

                containers = list(test_store.GetAttributeContainers("bogus"))
                self.assertEqual(len(containers), 0)

                event_data = events.EventData(data_type="test:event_data")
                test_store.AddAttributeContainer(event_data)

                containers = list(
                    test_store.GetAttributeContainers(event_data.CONTAINER_TYPE)
                )
                self.assertEqual(len(containers), 1)

                containers = list(
                    test_store.GetAttributeContainers(
                        event_data.CONTAINER_TYPE, filter_expression="_identifier == 1"
                    )
                )
                self.assertEqual(len(containers), 1)

                containers = list(
                    test_store.GetAttributeContainers(
                        event_data.CONTAINER_TYPE, filter_expression="_identifier != 1"
                    )
                )
                self.assertEqual(len(containers), 0)

                containers = list(
                    test_store.GetAttributeContainers(
                        event_data.CONTAINER_TYPE,
                        filter_expression="_identifier == 1 and _identifier != 2",
                    )
                )
                self.assertEqual(len(containers), 1)

                containers = list(
                    test_store.GetAttributeContainers(
                        event_data.CONTAINER_TYPE,
                        filter_expression="_identifier == 1 and _identifier == 2",
                    )
                )
                self.assertEqual(len(containers), 0)

                with self.assertRaises(TypeError):
                    list(
                        test_store.GetAttributeContainers(
                            event_data.CONTAINER_TYPE, filter_expression="1"
                        )
                    )

            finally:
                test_store.Close()

    def testGetAttributeContainerByIdentifier(self):
        """Tests the GetAttributeContainerByIdentifier function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                test_store.AddAttributeContainer(event_data_stream)

                identifier = event_data_stream.GetIdentifier()

                container = test_store.GetAttributeContainerByIdentifier(
                    event_data_stream.CONTAINER_TYPE, identifier
                )
                self.assertIsNotNone(container)

                identifier.sequence_number = 99

                container = test_store.GetAttributeContainerByIdentifier(
                    event_data_stream.CONTAINER_TYPE, identifier
                )
                self.assertIsNone(container)

            finally:
                test_store.Close()

    def testGetAttributeContainerByIndex(self):
        """Tests the GetAttributeContainerByIndex function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                container = test_store.GetAttributeContainerByIndex(
                    event_data_stream.CONTAINER_TYPE, 0
                )
                self.assertIsNone(container)

                test_store.AddAttributeContainer(event_data_stream)

                container = test_store.GetAttributeContainerByIndex(
                    event_data_stream.CONTAINER_TYPE, 0
                )
                self.assertIsNotNone(container)

                container = test_store.GetAttributeContainerByIndex("bogus", 0)
                self.assertIsNone(container)

            finally:
                test_store.Close()

    def testGetAttributeContainerByIndexWithEventData(self):
        """Tests the GetAttributeContainerByIndex function with event data."""
        event_data = events.EventData(data_type="test:event")
        event_data._corrupted = True
        event_data._recovered = True

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                test_store.AddAttributeContainer(event_data)
            finally:
                test_store.Close()

            profiling_configuration = configurations.ProfilingConfiguration()
            profiling_configuration.directory = temp_directory
            storage_profiler = profilers.StorageProfiler(
                "test", profiling_configuration
            )
            storage_profiler.Start()

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.SetStorageProfiler(storage_profiler)
            test_store.Open(path=test_path)

            try:
                container = test_store.GetAttributeContainerByIndex(
                    event_data.CONTAINER_TYPE, 0
                )
                self.assertIsNotNone(container)
                self.assertTrue(container._corrupted)
                self.assertTrue(container._recovered)

                container = test_store.GetAttributeContainerByIndex(
                    event_data.CONTAINER_TYPE, 99
                )
                self.assertIsNone(container)

                test_store._attribute_container_cache.clear()
                original_cursor = test_store._cursor
                test_store._cursor = _FailingSQLiteCursor()
                try:
                    with self.assertRaises(OSError):
                        test_store.GetAttributeContainerByIndex(
                            event_data.CONTAINER_TYPE, 0
                        )
                finally:
                    test_store._cursor = original_cursor

            finally:
                test_store.Close()
                storage_profiler.Stop()

    def testGetNumberOfAttributeContainers(self):
        """Tests the GetNumberOfAttributeContainers function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 0)

                test_store.AddAttributeContainer(event_data_stream)

                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 1)

                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    "bogus"
                )
                self.assertEqual(number_of_containers, 0)

            finally:
                test_store.Close()

    def testMoveInMemoryDatabaseToFile(self):
        """Tests the _MoveInMemoryDatabaseToFile function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = _TestSQLiteStorageFileWithoutInMemorySize()
            test_store.Open(in_memory=True, path=test_path, read_only=False)

            try:
                self.assertFalse(os.path.exists(test_path))

                for md5_hash in ("8f0bf95a7959baad9666b21a7feed79d", None):
                    event_data_stream = events.EventDataStream()
                    event_data_stream.md5_hash = md5_hash
                    test_store.AddAttributeContainer(event_data_stream)

                # The in-memory database exceeds the maximum in-memory size when
                # the cached attribute containers are written.
                test_store._Flush()

                self.assertIsNone(test_store._in_memory_path)
                self.assertTrue(os.path.exists(test_path))

                event_data_stream = events.EventDataStream()
                test_store.AddAttributeContainer(event_data_stream)

            finally:
                test_store.Close()

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=True)

            try:
                containers = list(
                    test_store.GetAttributeContainers(event_data_stream.CONTAINER_TYPE)
                )
                self.assertEqual(len(containers), 3)
                self.assertEqual(
                    containers[0].md5_hash, "8f0bf95a7959baad9666b21a7feed79d"
                )

            finally:
                test_store.Close()

            # The in-memory database is written to the storage file on close, also if it
            # exceeds the maximum in-memory size.
            test_path = os.path.join(temp_directory, "plaso2.sqlite")
            test_store = _TestSQLiteStorageFileWithoutInMemorySize()
            test_store.Open(in_memory=True, path=test_path, read_only=False)

            try:
                for _ in range(2):
                    test_store.AddAttributeContainer(events.EventDataStream())

            finally:
                test_store.Close()

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=True)

            try:
                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 2)

            finally:
                test_store.Close()

    def testMoveInMemoryDatabaseToFileJournalMode(self):
        """Tests the journal mode after the in-memory database was moved to file."""
        with shared_test_lib.TempDirectory() as temp_directory:
            journal_modes = []
            for in_memory in (False, True):
                test_path = os.path.join(temp_directory, f"{in_memory!s}.sqlite")
                test_store = _TestSQLiteStorageFileWithoutInMemorySize()
                test_store.Open(in_memory=in_memory, path=test_path, read_only=False)

                try:
                    test_store.AddAttributeContainer(events.EventDataStream())
                    test_store._Flush()
                    self.assertIsNone(test_store._in_memory_path)

                    cursor = test_store._connection.execute("PRAGMA journal_mode")
                    journal_modes.append(cursor.fetchone()[0])

                    test_store.AddAttributeContainer(events.EventDataStream())

                finally:
                    test_store.Close()

                connection = sqlite3.connect(test_path)
                try:
                    cursor = connection.execute("PRAGMA journal_mode")
                    self.assertEqual(cursor.fetchone()[0], "delete")
                finally:
                    connection.close()

            # The journal mode should be that of a store that is opened from file.
            self.assertEqual(journal_modes[1], journal_modes[0])

            # Test with an error on close.
            test_path = os.path.join(temp_directory, "error.sqlite")
            test_store = _TestSQLiteStorageFileWithoutInMemorySize()
            test_store.Open(in_memory=True, path=test_path, read_only=False)

            test_store.AddAttributeContainer(events.EventDataStream())
            test_store._Flush()
            test_store.AddAttributeContainer(events.EventDataStream())
            test_store._cursor = _FailingSQLiteCursor()

            with self.assertRaises(OSError):
                test_store.Close()

            # No write-ahead log or shared memory files should remain.
            self.assertEqual(
                sorted(os.listdir(temp_directory)),
                ["False.sqlite", "True.sqlite", "error.sqlite"],
            )

    def testMoveInMemoryDatabaseToFileWithError(self):
        """Tests the _MoveInMemoryDatabaseToFile function with a failing backup."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = _TestSQLiteStorageFileWithoutInMemorySize()
            test_store.Open(in_memory=True, path=test_path, read_only=False)

            connection = _TestSQLiteConnection(":memory:")
            test_store._connection.backup(connection)
            test_store._connection.close()
            test_store._connection = connection
            test_store._cursor = connection.cursor()

            try:
                for _ in range(2):
                    test_store.AddAttributeContainer(events.EventDataStream())

                with self.assertRaises(OSError):
                    test_store._Flush()

                self.assertFalse(os.path.exists(test_path))
                self.assertIsNotNone(connection.backup_connection)

                # The connection to the storage file should be closed.
                with self.assertRaises(sqlite3.ProgrammingError):
                    connection.backup_connection.cursor()

                # The in-memory database should remain in use.
                self.assertIs(test_store._connection, connection)
                self.assertEqual(test_store._in_memory_path, test_path)

            finally:
                test_store.Close()

            # The attribute containers should be written only once.
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=True)

            try:
                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    events.EventDataStream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 2)

            finally:
                test_store.Close()

    def testMoveInMemoryDatabaseToFileWithErrorOnAdd(self):
        """Tests adding containers when the in-memory database cannot be moved."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_directory = os.path.join(temp_directory, "missing")
            test_path = os.path.join(test_directory, "plaso.sqlite")
            test_store = _TestSQLiteStorageFileWithoutCacheSize()
            test_store.Open(in_memory=True, path=test_path, read_only=False)

            try:
                test_store.AddAttributeContainer(events.EventDataStream())

                with self.assertRaises(OSError):
                    test_store.AddAttributeContainer(events.EventDataStream())

                os.mkdir(test_directory)

                event_data_stream = events.EventDataStream()
                event_data_stream.md5_hash = "8f0bf95a7959baad9666b21a7feed79d"
                test_store.AddAttributeContainer(event_data_stream)

            finally:
                test_store.Close()

            # The identifier should match the attribute container in the file.
            identifier = event_data_stream.GetIdentifier()

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=True)

            try:
                container = test_store.GetAttributeContainerByIdentifier(
                    event_data_stream.CONTAINER_TYPE, identifier
                )
                self.assertEqual(container.md5_hash, "8f0bf95a7959baad9666b21a7feed79d")

                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 2)

            finally:
                test_store.Close()

    def testGetSortedEvents(self):
        """Tests the GetSortedEvents function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                for (
                    event,
                    event_data,
                    event_data_stream,
                ) in containers_test_lib.CreateEventsFromValues(self._TEST_EVENTS):
                    test_store.AddAttributeContainer(event_data_stream)

                    event_data.SetEventDataStreamIdentifier(
                        event_data_stream.GetIdentifier()
                    )
                    test_store.AddAttributeContainer(event_data)

                    event.SetEventDataIdentifier(event_data.GetIdentifier())
                    test_store.AddAttributeContainer(event)

            finally:
                test_store.Close()

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path)

            try:
                test_events = list(test_store.GetSortedEvents())
                self.assertEqual(len(test_events), 4)

                time_range = storage_time_range.TimeRange(
                    1334940286000000, 1334961526929596
                )
                test_events = list(test_store.GetSortedEvents(time_range=time_range))
                timestamps = [event.timestamp for event in test_events]
                self.assertEqual(timestamps, [1334940286000000, 1334961526929596])

            finally:
                test_store.Close()

    def testHasAttributeContainers(self):
        """Tests the HasAttributeContainers function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                result = test_store.HasAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertFalse(result)

                test_store.AddAttributeContainer(event_data_stream)

                result = test_store.HasAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertTrue(result)

                result = test_store.HasAttributeContainers("bogus")
                self.assertFalse(result)

            finally:
                test_store.Close()

    # TODO: add tests for Open and Close

    def testPrefetchAttributeContainers(self):
        """Tests the PrefetchAttributeContainers function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                test_store.AddAttributeContainer(event_data_stream)
                for data_type in ("test:event1", "test:event2", "test:event3"):
                    event_data = events.EventData(data_type=data_type)
                    test_store.AddAttributeContainer(event_data)
            finally:
                test_store.Close()

            # Prefetch on empty store with no EventData containers.
            empty_path = os.path.join(temp_directory, "empty.sqlite")
            empty_store = sqlite_file.SQLiteStorageFile()
            empty_store.Open(path=empty_path, read_only=False)
            try:
                empty_store.PrefetchAttributeContainers(
                    events.EventData.CONTAINER_TYPE, [0]
                )
            finally:
                empty_store.Close()

            profiling_configuration = configurations.ProfilingConfiguration()
            profiling_configuration.directory = temp_directory
            storage_profiler = profilers.StorageProfiler(
                "test", profiling_configuration
            )
            storage_profiler.Start()

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.SetStorageProfiler(storage_profiler)
            test_store.Open(path=test_path)

            try:
                test_store.PrefetchAttributeContainers(
                    event_data_stream.CONTAINER_TYPE, [0]
                )
                container = test_store._GetCachedAttributeContainer(
                    event_data_stream.CONTAINER_TYPE, 0
                )
                self.assertIsNone(container)

                test_store.PrefetchAttributeContainers(
                    events.EventData.CONTAINER_TYPE, []
                )

                test_store.PrefetchAttributeContainers(
                    events.EventData.CONTAINER_TYPE, [2, 0, 99]
                )

                container = test_store._GetCachedAttributeContainer(
                    events.EventData.CONTAINER_TYPE, 0
                )
                self.assertIsNotNone(container)
                self.assertEqual(container.data_type, "test:event1")

                identifier = container.GetIdentifier()
                self.assertEqual(identifier.sequence_number, 1)

                container = test_store._GetCachedAttributeContainer(
                    events.EventData.CONTAINER_TYPE, 1
                )
                self.assertIsNone(container)

                container = test_store._GetCachedAttributeContainer(
                    events.EventData.CONTAINER_TYPE, 2
                )
                self.assertIsNotNone(container)
                self.assertEqual(container.data_type, "test:event3")

                container = test_store.GetAttributeContainerByIndex(
                    events.EventData.CONTAINER_TYPE, 2
                )
                self.assertEqual(container.data_type, "test:event3")

                # Already cached indexes return early.
                test_store.PrefetchAttributeContainers(
                    events.EventData.CONTAINER_TYPE, [0, 2]
                )

                # SQLite query failure raises OSError.
                original_cursor = test_store._cursor
                test_store._cursor = _FailingSQLiteCursor()
                try:
                    with self.assertRaises(OSError):
                        test_store.PrefetchAttributeContainers(
                            events.EventData.CONTAINER_TYPE, [1]
                        )
                finally:
                    test_store._cursor = original_cursor

            finally:
                test_store.Close()
                storage_profiler.Stop()

    def testUpdateAttributeContainer(self):
        """Tests the UpdateAttributeContainer function."""
        event_data_stream = events.EventDataStream()

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)

            try:
                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 0)

                test_store.AddAttributeContainer(event_data_stream)

                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 1)

                test_store.UpdateAttributeContainer(event_data_stream)

                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 1)

                # Exercise _WriteExistingAttributeContainer for non-schema
                # EventData (both zlib and uncompressed, profiler, errors).
                event_data = events.EventData(data_type="test:event")
                test_store.AddAttributeContainer(event_data)
                event_data.data_type = "test:event:updated"

                profiling_configuration = configurations.ProfilingConfiguration()
                profiling_configuration.directory = temp_directory
                storage_profiler = profilers.StorageProfiler(
                    "test", profiling_configuration
                )
                storage_profiler.Start()
                test_store.SetStorageProfiler(storage_profiler)
                try:
                    test_store.UpdateAttributeContainer(event_data)
                    updated = test_store.GetAttributeContainerByIndex(
                        event_data.CONTAINER_TYPE, 0
                    )
                    self.assertEqual(updated.data_type, "test:event:updated")

                    # Uncompressed EventData update path.
                    original_compression = test_store.compression_format
                    test_store.compression_format = definitions.COMPRESSION_FORMAT_NONE
                    try:
                        event_data.data_type = "test:event:plain"
                        test_store.UpdateAttributeContainer(event_data)
                    finally:
                        test_store.compression_format = original_compression

                    # Missing sequence number / wrong container name raises OSError.
                    bad_event_data = events.EventData(data_type="test:bad")
                    with self.assertRaises(OSError):
                        test_store._WriteExistingAttributeContainer(bad_event_data)

                    # Non-existent row (rowcount == 0) raises OSError.
                    missing_event_data = events.EventData(data_type="test:missing")
                    missing_id = event_data.GetIdentifier()
                    missing_id.sequence_number = 999
                    missing_event_data.SetIdentifier(missing_id)
                    with self.assertRaises(OSError):
                        test_store._WriteExistingAttributeContainer(missing_event_data)

                    # Corrupt zlib data on read raises OSError.
                    with self.assertRaises(OSError):
                        test_store._CreateAttributeContainerFromRow(
                            events.EventData.CONTAINER_TYPE,
                            ["_data"],
                            (b"not-valid-zlib",),
                            0,
                        )

                    # Cursor error during UPDATE raises OSError.
                    original_cursor = test_store._cursor
                    test_store._cursor = _FailingSQLiteCursor()
                    try:
                        with self.assertRaises(OSError):
                            test_store._WriteExistingAttributeContainer(event_data)
                    finally:
                        test_store._cursor = original_cursor
                finally:
                    test_store.SetStorageProfiler(None)
                    storage_profiler.Stop()

            finally:
                test_store.Close()

    def testOpenCloseInMemory(self):
        """Tests the Open and Close functions with an in-memory database."""
        event_data_stream = events.EventDataStream()
        event_data_stream.md5_hash = "8f0bf95a7959baad9666b21a7feed79d"

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(in_memory=True, path=test_path, read_only=False)

            try:
                test_store.AddAttributeContainer(event_data_stream)

                event_data_stream.sha256_hash = (
                    "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
                )
                test_store.UpdateAttributeContainer(event_data_stream)

                # The in-memory database is only written to the storage file on
                # close.
                self.assertFalse(os.path.exists(test_path))

            finally:
                test_store.Close()

            self.assertTrue(os.path.exists(test_path))

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=True)

            try:
                containers = list(
                    test_store.GetAttributeContainers(event_data_stream.CONTAINER_TYPE)
                )
                self.assertEqual(len(containers), 1)
                self.assertEqual(
                    containers[0].md5_hash, "8f0bf95a7959baad9666b21a7feed79d"
                )
                self.assertEqual(
                    containers[0].sha256_hash,
                    "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                )

            finally:
                test_store.Close()

            # An existing storage file is opened instead of an in-memory database.
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(in_memory=True, path=test_path, read_only=False)

            try:
                self.assertIsNone(test_store._in_memory_path)

                test_store.AddAttributeContainer(events.EventDataStream())

            finally:
                test_store.Close()

            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=True)

            try:
                number_of_containers = test_store.GetNumberOfAttributeContainers(
                    event_data_stream.CONTAINER_TYPE
                )
                self.assertEqual(number_of_containers, 2)

            finally:
                test_store.Close()

    def testCloseInMemoryWithError(self):
        """Tests the Close function with an in-memory database that fails to write."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "missing", "plaso.sqlite")

            for test_store in (
                sqlite_file.SQLiteStorageFile(),
                _TestSQLiteStorageFileWithoutInMemorySize(),
            ):
                test_store.Open(in_memory=True, path=test_path, read_only=False)
                test_store.AddAttributeContainer(events.EventDataStream())

                connection = test_store._connection

                with self.assertRaises(OSError):
                    test_store.Close()

                self.assertFalse(test_store._is_open)
                self.assertIsNone(test_store._connection)
                self.assertIsNone(test_store._in_memory_path)
                self.assertEqual(test_store._write_cache, {})

                # The connection to the in-memory database should be closed.
                with self.assertRaises(sqlite3.ProgrammingError):
                    connection.cursor()

                with self.assertRaises(OSError):
                    test_store.Close()

    def testMoveInMemoryDatabaseToExistingFileWithError(self):
        """Tests that _MoveInMemoryDatabaseToFile keeps a file that already existed."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = _TestSQLiteStorageFileWithoutInMemorySize()
            test_store.Open(in_memory=True, path=test_path, read_only=False)

            file_data = b"This is not a storage file."
            with open(test_path, "wb") as file_object:
                file_object.write(file_data)

            try:
                with self.assertRaises(OSError):
                    test_store._MoveInMemoryDatabaseToFile()

            finally:
                # Prevent that the in-memory database is written on close.
                test_store._in_memory_path = None
                test_store.Close()

            with open(test_path, "rb") as file_object:
                self.assertEqual(file_object.read(), file_data)

    @unittest.skipUnless(
        hasattr(sqlite3.Connection, "serialize"), "requires Python 3.11 or later"
    )
    def testWriteInMemoryDatabaseWithError(self):
        """Tests the _WriteInMemoryDatabase function with errors."""

        def _OpenWithPermissionError(*unused_args, **unused_kwargs):
            raise PermissionError("Test error.")

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(in_memory=True, path=test_path, read_only=False)

            try:
                # Override the built-in open function in the module.
                setattr(sqlite_file, "open", _TestFileWithWriteError)
                try:
                    with self.assertRaisesRegex(OSError, "Test error."):
                        test_store._WriteInMemoryDatabase()

                    # The partially written file should be removed.
                    self.assertFalse(os.path.exists(test_path))

                    with open(test_path, "wb") as file_object:
                        file_object.write(b"test")

                    setattr(sqlite_file, "open", _OpenWithPermissionError)
                    with self.assertRaisesRegex(OSError, "Test error."):
                        test_store._WriteInMemoryDatabase()

                finally:
                    delattr(sqlite_file, "open")

                # A file that cannot be opened should not be removed.
                self.assertTrue(os.path.exists(test_path))

                test_store._connection.close()
                test_store._connection = _TestSQLiteConnectionWithSerializeError(
                    ":memory:"
                )
                with self.assertRaisesRegex(OSError, "Test error."):
                    test_store._WriteInMemoryDatabase()

                # The file should not be changed if the database cannot be serialized.
                with open(test_path, "rb") as file_object:
                    self.assertEqual(file_object.read(), b"test")

            finally:
                # Prevent that the in-memory database is written on close.
                test_store._in_memory_path = None
                test_store.Close()

    def testOpenInMemoryWithError(self):
        """Tests the Open function with an in-memory database that fails to open."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            test_store = _TestSQLiteStorageFileWithoutMetadata()

            with self.assertRaises(OSError):
                test_store.Open(in_memory=True, path=test_path, read_only=False)

            self.assertFalse(test_store._is_open)
            self.assertIsNone(test_store._connection)
            self.assertIsNone(test_store._cursor)
            self.assertIsNone(test_store._in_memory_path)

            self.assertFalse(os.path.exists(test_path))

    def testRemoveIncompleteStorageFile(self):
        """Tests the _RemoveIncompleteStorageFile function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "plaso.sqlite")
            with open(test_path, "wb") as file_object:
                file_object.write(b"SQLite format 3")

            test_store = sqlite_file.SQLiteStorageFile()
            test_store._in_memory_path = test_path

            test_store._RemoveIncompleteStorageFile()
            self.assertFalse(os.path.exists(test_path))

            # Test with a storage file that does not exist.
            test_store._RemoveIncompleteStorageFile()

    def testOpenWithUnsupportedStorage(self):
        """Tests the Open function with a storage file without metadata."""
        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "unsupported.sqlite")
            database_connection = sqlite3.connect(test_path)
            database_connection.execute("CREATE TABLE test (value TEXT)")
            database_connection.commit()
            database_connection.close()

            test_store = sqlite_file.SQLiteStorageFile()

            with self.assertRaises(OSError):
                test_store.Open(path=test_path, read_only=True)

            self.assertFalse(test_store._is_open)
            self.assertIsNone(test_store._connection)

            # The storage file should not be in use after the failed open.
            os.remove(test_path)
            self.assertFalse(os.path.exists(test_path))

    def testVersionCompatibility(self):
        """Tests the version compatibility methods."""
        with shared_test_lib.TempDirectory() as temp_directory:
            v1_storage_path = os.path.join(temp_directory, "v20220716.sqlite")
            v1_test_store = _TestSQLiteStorageFileV20220716()
            v1_test_store.Open(path=v1_storage_path, read_only=False)
            v1_test_store.Close()

            v2_test_store_rw = _TestSQLiteStorageFileV20221023()

            with self.assertRaises(OSError):
                v2_test_store_rw.Open(path=v1_storage_path, read_only=False)

            v2_test_store_ro = _TestSQLiteStorageFileV20221023()
            v2_test_store_ro.Open(path=v1_storage_path, read_only=True)
            v2_test_store_ro.Close()


if __name__ == "__main__":
    unittest.main()
