#!/usr/bin/env python3
"""Tests for the multi-processing task process base class."""

import os
import unittest

from plaso.containers import tasks
from plaso.engine import configurations
from plaso.lib import definitions
from plaso.multi_process import task_process

from tests import test_lib as shared_test_lib
from tests.storage.redis import test_lib as redis_test_lib


class _TestTaskProcess(task_process.MultiProcessTaskProcess):
    """Concrete task process implementation for testing."""

    def _GetStatus(self):
        """Returns an empty status dictionary."""
        return {}

    def _Main(self):
        """No-op main loop."""
        return

    def SignalAbort(self):
        """No-op abort handler."""
        return


class _DisconnectableFakeRedisClient(redis_test_lib.FakeRedisClient):
    """Fake Redis client that tracks close and connection pool disconnect."""

    def __init__(self):
        """Initializes a disconnectable fake Redis client."""
        super().__init__()
        self.closed = False
        self.disconnected = False
        self.connection_pool = self

    # pylint: disable=invalid-name
    def close(self):
        """Records that close was called."""
        self.closed = True

    def disconnect(self):
        """Records that disconnect was called."""
        self.disconnected = True


class MultiProcessTaskProcessTest(shared_test_lib.BaseTestCase):
    """Tests for the MultiProcessTaskProcess class."""

    # pylint: disable=protected-access

    def testGetStorageFilePaths(self):
        """Tests _GetTaskStorageFilePath, _GetProcessedStorageFilePath, and hash."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            process = _TestTaskProcess(configuration)
            task = tasks.Task(session_identifier="session-1")

            sqlite_path = process._GetTaskStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            self.assertEqual(
                sqlite_path, os.path.join(temp_directory, f"{task.identifier:s}.plaso")
            )

            processed_path = process._GetProcessedStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            self.assertEqual(
                processed_path,
                os.path.join(temp_directory, "processed", f"{task.identifier:s}.plaso"),
            )

            self.assertIsNone(
                process._GetTaskStorageFilePath(definitions.STORAGE_FORMAT_REDIS, task)
            )
            self.assertIsNone(
                process._GetProcessedStorageFilePath(
                    definitions.STORAGE_FORMAT_REDIS, task
                )
            )
            self.assertEqual(
                process._GetProcessedRedisHashName("session-1"), "session-1-processed"
            )

    def testFinalizeTaskStorageWriterSQLite(self):
        """Tests _FinalizeTaskStorageWriter for SQLite storage and rename errors."""
        with shared_test_lib.TempDirectory() as temp_directory:
            os.makedirs(os.path.join(temp_directory, "processed"))

            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            process = _TestTaskProcess(configuration)
            task = tasks.Task(session_identifier="session-1")
            task.storage_format = definitions.STORAGE_FORMAT_SQLITE

            source_path = process._GetTaskStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            with open(source_path, "wb") as file_object:
                file_object.write(b"sqlite")

            process._FinalizeTaskStorageWriter(definitions.STORAGE_FORMAT_SQLITE, task)

            processed_path = process._GetProcessedStorageFilePath(
                definitions.STORAGE_FORMAT_SQLITE, task
            )
            self.assertFalse(os.path.exists(source_path))
            self.assertTrue(os.path.isfile(processed_path))

            # Renaming a missing file raises OSError.
            with self.assertRaises(OSError):
                process._FinalizeTaskStorageWriter(
                    definitions.STORAGE_FORMAT_SQLITE, task
                )

    def testFinalizeTaskStorageWriterRedis(self):
        """Tests _FinalizeTaskStorageWriter for Redis task storage."""
        if task_process.redis is None:
            self.skipTest("redis module not installed")

        configuration = configurations.ProcessingConfiguration()
        process = _TestTaskProcess(configuration)
        task = tasks.Task(session_identifier="session-redis")
        task.storage_format = definitions.STORAGE_FORMAT_REDIS

        fake_client = _DisconnectableFakeRedisClient()
        original_from_url = task_process.redis.from_url
        task_process.redis.from_url = lambda **unused_kwargs: fake_client
        try:
            process._FinalizeTaskStorageWriter(definitions.STORAGE_FORMAT_REDIS, task)
        finally:
            task_process.redis.from_url = original_from_url

        self.assertEqual(fake_client.client_getname(), b"task_process")
        self.assertEqual(
            fake_client.hget("session-redis-processed", task.identifier), b"true"
        )
        self.assertTrue(fake_client.closed)
        self.assertTrue(fake_client.disconnected)

        # ResponseError from client_setname is ignored and task is still finalized.
        fake_client = _DisconnectableFakeRedisClient()

        def _RaiseResponseError(unused_name):
            raise task_process.redis.exceptions.ResponseError("CLIENT SETNAME disabled")

        fake_client.client_setname = _RaiseResponseError
        task_process.redis.from_url = lambda **unused_kwargs: fake_client
        try:
            process._FinalizeTaskStorageWriter(definitions.STORAGE_FORMAT_REDIS, task)
        finally:
            task_process.redis.from_url = original_from_url

        self.assertEqual(
            fake_client.hget("session-redis-processed", task.identifier), b"true"
        )
        self.assertTrue(fake_client.closed)
        self.assertTrue(fake_client.disconnected)


if __name__ == "__main__":
    unittest.main()
