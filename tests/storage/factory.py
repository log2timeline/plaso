#!/usr/bin/env python3
"""Tests for the storage factory."""

import os
import shutil
import sqlite3
import unittest

try:
    import redis
except ModuleNotFoundError:
    redis = None

from plaso.containers import sessions
from plaso.containers import tasks
from plaso.lib import definitions
from plaso.storage import factory
from plaso.storage.sqlite import reader as sqlite_reader
from plaso.storage.sqlite import sqlite_file
from plaso.storage.sqlite import writer as sqlite_writer

from tests import test_lib as shared_test_lib
from tests.storage import test_lib
from tests.storage.redis import test_lib as redis_test_lib


class StorageFactoryTest(test_lib.StorageTestCase):
    """Tests for the storage factory."""

    def testCreateStorageFile(self):
        """Tests the CreateStorageFile function."""
        storage_file = factory.StorageFactory.CreateStorageFile(
            definitions.STORAGE_FORMAT_SQLITE
        )
        self.assertIsInstance(storage_file, sqlite_file.SQLiteStorageFile)

        storage_file = factory.StorageFactory.CreateStorageFile("bogus")
        self.assertIsNone(storage_file)

    def testCreateStorageReaderForFile(self):
        """Test the CreateStorageReaderForFile function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        storage_reader = factory.StorageFactory.CreateStorageReaderForFile(
            test_file_path
        )
        self.assertIsInstance(storage_reader, sqlite_reader.SQLiteStorageReader)

        storage_reader = factory.StorageFactory.CreateStorageReaderForFile(
            "/nonexistent/storage.plaso"
        )
        self.assertIsNone(storage_reader)

        # Test with a storage file that has supported metadata but cannot be opened.
        with shared_test_lib.TempDirectory() as temp_directory:
            storage_file_path = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, storage_file_path)

            connection = sqlite3.connect(storage_file_path)
            try:
                connection.execute("DROP TABLE event")
                connection.execute(
                    "CREATE TABLE event (_identifier INTEGER PRIMARY KEY) WITHOUT ROWID"
                )
                connection.commit()
            finally:
                connection.close()

            storage_reader = factory.StorageFactory.CreateStorageReaderForFile(
                storage_file_path
            )
            self.assertIsNone(storage_reader)

        # Test with a storage file that has supported metadata but a corrupt table.
        with shared_test_lib.TempDirectory() as temp_directory:
            storage_file_path = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, storage_file_path)

            connection = sqlite3.connect(storage_file_path)
            try:
                page_size = connection.execute("PRAGMA page_size").fetchone()[0]
                root_page = connection.execute(
                    "SELECT rootpage FROM sqlite_master WHERE name = 'event'"
                ).fetchone()[0]
            finally:
                connection.close()

            with open(storage_file_path, "r+b") as file_object:
                file_object.seek((root_page - 1) * page_size, os.SEEK_SET)
                file_object.write(b"\xff" * page_size)

            storage_reader = factory.StorageFactory.CreateStorageReaderForFile(
                storage_file_path
            )
            self.assertIsNone(storage_reader)

    def testCreateStorageWriter(self):
        """Tests the CreateStorageWriter function."""
        storage_writer = factory.StorageFactory.CreateStorageWriter(
            definitions.STORAGE_FORMAT_SQLITE
        )
        self.assertIsInstance(storage_writer, sqlite_writer.SQLiteStorageWriter)

        if factory.redis_writer is not None:
            storage_writer = factory.StorageFactory.CreateStorageWriter(
                definitions.STORAGE_FORMAT_REDIS
            )
            self.assertIsInstance(
                storage_writer, factory.redis_writer.RedisStorageWriter
            )

        storage_writer = factory.StorageFactory.CreateStorageWriter("bogus")
        self.assertIsNone(storage_writer)

    def testCreateStorageWriterForFile(self):
        """Test the CreateStorageWriterForFile function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        storage_writer = factory.StorageFactory.CreateStorageWriterForFile(
            test_file_path
        )
        self.assertIsInstance(storage_writer, sqlite_writer.SQLiteStorageWriter)

        storage_writer = factory.StorageFactory.CreateStorageWriterForFile(
            "/nonexistent/storage.plaso"
        )
        self.assertIsNone(storage_writer)

    def testCreateTaskStorageReader(self):
        """Tests the CreateTaskStorageReader function."""
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        with shared_test_lib.TempDirectory() as temp_directory:
            test_path = os.path.join(temp_directory, "task.plaso")
            test_store = sqlite_file.SQLiteStorageFile()
            test_store.Open(path=test_path, read_only=False)
            test_store.Close()

            storage_reader = factory.StorageFactory.CreateTaskStorageReader(
                definitions.STORAGE_FORMAT_SQLITE, task, test_path
            )
            self.assertIsInstance(storage_reader, sqlite_reader.SQLiteStorageReader)
            storage_reader.Close()

        if factory.redis_reader is not None and redis is not None:
            fake_redis_client = redis_test_lib.FakeRedisClient()
            original_from_url = redis.from_url
            redis.from_url = lambda *unused_args, **unused_kwargs: fake_redis_client
            try:
                storage_reader = factory.StorageFactory.CreateTaskStorageReader(
                    definitions.STORAGE_FORMAT_REDIS, task, None
                )
                self.assertIsInstance(
                    storage_reader, factory.redis_reader.RedisStorageReader
                )
                storage_reader.Close()
            finally:
                redis.from_url = original_from_url

        storage_reader = factory.StorageFactory.CreateTaskStorageReader(
            "bogus", task, None
        )
        self.assertIsNone(storage_reader)

    def testCreateTaskStorageWriter(self):
        """Tests the CreateTaskStorageWriter function."""
        storage_writer = factory.StorageFactory.CreateTaskStorageWriter(
            definitions.STORAGE_FORMAT_SQLITE
        )
        self.assertIsInstance(storage_writer, sqlite_writer.SQLiteStorageWriter)

        if factory.redis_writer is not None:
            storage_writer = factory.StorageFactory.CreateTaskStorageWriter(
                definitions.STORAGE_FORMAT_REDIS
            )
            self.assertIsInstance(
                storage_writer, factory.redis_writer.RedisStorageWriter
            )

        storage_writer = factory.StorageFactory.CreateTaskStorageWriter("bogus")
        self.assertIsNone(storage_writer)


if __name__ == "__main__":
    unittest.main()
