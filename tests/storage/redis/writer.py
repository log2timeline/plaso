#!/usr/bin/env python3
"""Tests for the Redis storage writer."""

import unittest

try:
    # pylint: disable=ungrouped-imports
    import redis
    from plaso.storage.redis import writer
except ModuleNotFoundError:
    redis = None

from plaso.containers import sessions
from plaso.containers import tasks
from plaso.engine import configurations
from plaso.engine import profilers

from tests import test_lib as shared_test_lib
from tests.storage import test_lib
from tests.storage.redis import test_lib as redis_test_lib


@unittest.skipIf(redis is None, "missing redis support")
class RedisStorageWriterTest(test_lib.StorageTestCase):
    """Tests for the Redis storage writer."""

    # pylint: disable=protected-access

    def _RemoveSessionData(self, redis_client, session_identifier):
        """Removes the session data after testing.

        Args:
          redis_client (Redis): an open Redis client.
          session_identifier (str): the identifier of the session the tasks are
              part of.
        """
        for redis_hash_name in redis_client.keys(f"{session_identifier:s}-*"):
            redis_client.delete(redis_hash_name)

    def testGetFirstAndNextWrittenEventData(self):
        """Tests the GetFirstWrittenEventData and GetNextWrittenEventData functions."""
        redis_client = redis_test_lib.CreateRedisClient()
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        storage_writer = writer.RedisStorageWriter()

        with self.assertRaises(OSError):
            storage_writer.GetFirstWrittenEventData()

        with self.assertRaises(OSError):
            storage_writer.GetNextWrittenEventData()

        storage_writer.Open(
            redis_client=redis_client,
            session_identifier=session.identifier,
            task_identifier=task.identifier,
        )
        try:
            self.assertIsNone(storage_writer.GetFirstWrittenEventData())
            self.assertIsNone(storage_writer.GetNextWrittenEventData())
        finally:
            storage_writer.Close()
            self._RemoveSessionData(redis_client, session.identifier)

    def testGetFirstAndNextWrittenEventSource(self):
        """Tests GetFirstWrittenEventSource and GetNextWrittenEventSource functions."""
        redis_client = redis_test_lib.CreateRedisClient()
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        storage_writer = writer.RedisStorageWriter()

        with self.assertRaises(OSError):
            storage_writer.GetFirstWrittenEventSource()

        with self.assertRaises(OSError):
            storage_writer.GetNextWrittenEventSource()

        storage_writer.Open(
            redis_client=redis_client,
            session_identifier=session.identifier,
            task_identifier=task.identifier,
        )
        try:
            self.assertIsNone(storage_writer.GetFirstWrittenEventSource())
            self.assertIsNone(storage_writer.GetNextWrittenEventSource())
        finally:
            storage_writer.Close()
            self._RemoveSessionData(redis_client, session.identifier)

    def testOpen(self):
        """Tests the Open function."""
        redis_client = redis_test_lib.CreateRedisClient()
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            serializers_profiler = profilers.SerializersProfiler(
                "test", profiling_configuration
            )
            storage_profiler = profilers.StorageProfiler(
                "test", profiling_configuration
            )

            storage_writer = writer.RedisStorageWriter()
            storage_writer.SetSerializersProfiler(serializers_profiler)
            storage_writer.SetStorageProfiler(storage_profiler)

            storage_writer.Open(
                redis_client=redis_client,
                session_identifier=session.identifier,
                task_identifier=task.identifier,
            )
            try:
                self.assertIsNotNone(storage_writer._store)
                self.assertIs(
                    storage_writer._store._serializers_profiler, serializers_profiler
                )
                self.assertIs(storage_writer._store._storage_profiler, storage_profiler)

                with self.assertRaises(OSError):
                    storage_writer.Open(
                        redis_client=redis_client,
                        session_identifier=session.identifier,
                        task_identifier=task.identifier,
                    )
            finally:
                storage_writer.Close()
                self._RemoveSessionData(redis_client, session.identifier)


if __name__ == "__main__":
    unittest.main()
