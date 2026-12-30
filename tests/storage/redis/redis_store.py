#!/usr/bin/env python3
"""Tests for the Redis storage."""

import contextlib
import json
import unittest

try:
    # pylint: disable=ungrouped-imports
    import redis
    from plaso.storage.redis import redis_store
except ModuleNotFoundError:
    redis = None

from plaso.containers import events
from plaso.containers import sessions
from plaso.containers import tasks
from plaso.engine import configurations
from plaso.engine import profilers
from plaso.storage import time_range as storage_time_range

from tests import test_lib as shared_test_lib
from tests.containers import test_lib as containers_test_lib
from tests.storage import test_lib
from tests.storage.redis import test_lib as redis_test_lib


@contextlib.contextmanager
def _PatchAttribute(target, attribute_name, replacement):
    """Temporarily replaces an attribute on a target object or module.

    Args:
      target (object): object or module to modify.
      attribute_name (str): name of the attribute to replace.
      replacement (object): temporary replacement value.

    Yields:
      None: control back to the context block.
    """
    target_dict = getattr(target, "__dict__", None)
    if target_dict is not None:
        has_own_attribute = attribute_name in target_dict
        original_value = target_dict[attribute_name] if has_own_attribute else None
    else:
        has_own_attribute = True
        original_value = getattr(target, attribute_name)

    setattr(target, attribute_name, replacement)
    try:
        yield
    finally:
        if has_own_attribute:
            setattr(target, attribute_name, original_value)
        else:
            delattr(target, attribute_name)


class _FailingRedisClient:
    """Fake Redis client whose client_setname raises redis.ResponseError."""

    # pylint: disable=invalid-name
    def client_setname(self, unused_name):
        """Raises redis.ResponseError.

        Raises:
          redis.ResponseError: always raised.
        """
        raise redis.ResponseError("unsupported")


@unittest.skipIf(redis is None, "missing redis support")
class RedisAttributeContainerStoreTest(test_lib.StorageTestCase):
    """Tests for the Redis storage object."""

    # pylint: disable=protected-access

    _REDIS_URL = "redis://127.0.0.1/0"

    def _CreateRedisClient(self):
        """Creates a Redis client for testing.

        This method will attempt to use a Redis server listening on localhost and
        fallback to a fake Redis client if no server is available or the connection
        timed out.

        Returns:
          Redis: a Redis client.
        """
        return redis_test_lib.CreateRedisClient(redis_url=self._REDIS_URL)

    def _RemoveSessionData(self, redis_client, session_identifier):
        """Removes the session data after testing.

        Args:
          redis_client (Redis): an open Redis client.
          session_identifier (str): the identifier of the session the tasks are
              part of.
        """
        for redis_hash_name in redis_client.keys(f"{session_identifier:s}-*"):
            redis_client.delete(redis_hash_name)

    def testGetRedisHashName(self):
        """Tests the _GetRedisHashName function."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        event_data_stream = events.EventDataStream()

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            redis_hash_name = test_store._GetRedisHashName(
                event_data_stream.CONTAINER_TYPE
            )

            expected_redis_hash_name = (
                f"{task.session_identifier:s}-{task.identifier:s}-"
                f"{event_data_stream.CONTAINER_TYPE:s}"
            )
            self.assertEqual(redis_hash_name, expected_redis_hash_name)

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

    def testRaiseIfNotReadable(self):
        """Tests the _RaiseIfNotReadable function."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()

        with self.assertRaises(OSError):
            test_store._RaiseIfNotReadable()

        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            test_store._RaiseIfNotReadable()

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

        with self.assertRaises(OSError):
            test_store._RaiseIfNotReadable()

    def testRaiseIfNotWritable(self):
        """Tests the _RaiseIfNotWritable function."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()

        with self.assertRaises(OSError):
            test_store._RaiseIfNotWritable()

        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            test_store._RaiseIfNotWritable()

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

        with self.assertRaises(OSError):
            test_store._RaiseIfNotWritable()

    def testSetClientName(self):
        """Tests the _SetClientName function."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()

        client_name = f"{session.identifier:s}-test"
        redis_store.RedisAttributeContainerStore._SetClientName(
            redis_client, client_name
        )

        result = redis_client.client_getname()
        if isinstance(result, bytes):
            result = result.decode("utf-8")
        self.assertEqual(result, client_name)

        # Test that redis.ResponseError is caught and logged.
        failing_client = _FailingRedisClient()
        redis_store.RedisAttributeContainerStore._SetClientName(
            failing_client, client_name
        )

    def testWriteExistingAttributeContainer(self):
        """Tests the _WriteExistingAttributeContainer function."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=session.identifier,
            task_identifier=task.identifier,
        )

        try:
            event_data_stream = events.EventDataStream()

            number_of_containers = test_store.GetNumberOfAttributeContainers(
                event_data_stream.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 0)

            test_store._WriteNewAttributeContainer(event_data_stream)

            number_of_containers = test_store.GetNumberOfAttributeContainers(
                event_data_stream.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 1)

            test_store._WriteExistingAttributeContainer(event_data_stream)

            number_of_containers = test_store.GetNumberOfAttributeContainers(
                event_data_stream.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 1)

            def _RaiseTypeError(*unused_args, **unused_kwargs):
                raise TypeError("not serializable")

            with _PatchAttribute(json, "dumps", _RaiseTypeError):
                with self.assertRaises(OSError):
                    test_store._WriteExistingAttributeContainer(event_data_stream)

            with _PatchAttribute(
                json, "dumps", lambda *unused_args, **unused_kwargs: ""
            ):
                with self.assertRaises(OSError):
                    test_store._WriteExistingAttributeContainer(event_data_stream)

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

    def testWriteNewAttributeContainer(self):
        """Tests the _WriteNewAttributeContainer method."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            event_data_stream = events.EventDataStream()

            number_of_containers = test_store.GetNumberOfAttributeContainers(
                event_data_stream.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 0)

            test_store._WriteNewAttributeContainer(event_data_stream)

            number_of_containers = test_store.GetNumberOfAttributeContainers(
                event_data_stream.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 1)

            def _RaiseTypeError(*unused_args, **unused_kwargs):
                raise TypeError("not serializable")

            with _PatchAttribute(json, "dumps", _RaiseTypeError):
                with self.assertRaises(OSError):
                    test_store._WriteNewAttributeContainer(events.EventDataStream())

            with _PatchAttribute(
                json, "dumps", lambda *unused_args, **unused_kwargs: ""
            ):
                with self.assertRaises(OSError):
                    test_store._WriteNewAttributeContainer(events.EventDataStream())

            # Test non-schema EventData container with and without stream identifier.
            event_data = events.EventData(data_type="test:event")
            stream_identifier = event_data_stream.GetIdentifier()
            event_data.SetEventDataStreamIdentifier(stream_identifier)
            test_store._WriteNewAttributeContainer(event_data)
            self.assertEqual(
                event_data.GetEventDataStreamIdentifier(), stream_identifier
            )
            test_store._WriteExistingAttributeContainer(event_data)
            self.assertEqual(
                event_data.GetEventDataStreamIdentifier(), stream_identifier
            )

            number_of_containers = test_store.GetNumberOfAttributeContainers(
                event_data.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 1)

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

    def testAddAttributeContainer(self):
        """Tests the AddAttributeContainer method."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            event_data_stream = events.EventDataStream()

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

            self._RemoveSessionData(redis_client, session.identifier)

        with self.assertRaises(OSError):
            test_store.AddAttributeContainer(event_data_stream)

    def testWriteStorageMetadata(self):
        """Tests the _WriteStorageMetadata function."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            metadata_key = test_store._GetRedisHashName("metadata")
            redis_client.delete(metadata_key)
            self.assertFalse(redis_client.exists(metadata_key))

            test_store._WriteStorageMetadata()

            metadata_values = redis_client.hgetall(metadata_key)
            self.assertEqual(
                metadata_values,
                {
                    b"format_version": f"{test_store._FORMAT_VERSION:d}".encode(
                        "utf-8"
                    ),
                    b"serialization_format": b"json",
                },
            )

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

    def testGetAttributeContainerByIdentifier(self):
        """Tests the GetAttributeContainerByIdentifier method."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            event_data_stream = events.EventDataStream()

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

            self._RemoveSessionData(redis_client, session.identifier)

    def testGetAttributeContainerByIndex(self):
        """Tests the GetAttributeContainerByIndex function."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            event_data_stream = events.EventDataStream()

            container = test_store.GetAttributeContainerByIndex(
                event_data_stream.CONTAINER_TYPE, 0
            )
            self.assertIsNone(container)

            test_store.AddAttributeContainer(event_data_stream)

            container = test_store.GetAttributeContainerByIndex(
                event_data_stream.CONTAINER_TYPE, 0
            )
            self.assertIsNotNone(container)

            # Test non-schema EventData container.
            container = test_store.GetAttributeContainerByIndex(
                events.EventData.CONTAINER_TYPE, 0
            )
            self.assertIsNone(container)

            event_data = events.EventData(data_type="test:event")
            event_data.SetEventDataStreamIdentifier(event_data_stream.GetIdentifier())
            test_store.AddAttributeContainer(event_data)

            container = test_store.GetAttributeContainerByIndex(
                events.EventData.CONTAINER_TYPE, 0
            )
            self.assertIsNotNone(container)
            self.assertEqual(container.data_type, "test:event")
            stream_identifier = container.GetEventDataStreamIdentifier()
            self.assertIsNotNone(stream_identifier)
            self.assertEqual(
                stream_identifier.sequence_number,
                event_data_stream.GetIdentifier().sequence_number,
            )

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

    def testGetAttributeContainers(self):
        """Tests the GetAttributeContainers method."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            event_data_stream = events.EventDataStream()
            event_data_stream.md5_hash = "8f0bf95a7959baad9666b21a7feed79d"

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

            # Test non-schema EventData container.
            event_data = events.EventData(data_type="test:event")
            event_data.SetEventDataStreamIdentifier(event_data_stream.GetIdentifier())
            test_store.AddAttributeContainer(event_data)

            containers = list(
                test_store.GetAttributeContainers(events.EventData.CONTAINER_TYPE)
            )
            self.assertEqual(len(containers), 1)
            self.assertEqual(containers[0].data_type, "test:event")
            self.assertIsNotNone(containers[0].GetEventDataStreamIdentifier())

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

    def testGetNumberOfAttributeContainers(self):
        """Tests the GetNumberOfAttributeContainers function."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            event_data_stream = events.EventDataStream()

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

            self._RemoveSessionData(redis_client, session.identifier)

    def testGetSortedEvents(self):
        """Tests the GetSortedEvents method."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            for event, _, _ in containers_test_lib.CreateEventsFromValues(
                self._TEST_EVENTS
            ):
                test_store.AddAttributeContainer(event)

            retrieved_events = list(test_store.GetSortedEvents())
            self.assertEqual(len(retrieved_events), 4)

            time_range = storage_time_range.TimeRange(0, 100)
            with self.assertRaises(RuntimeError):
                list(test_store.GetSortedEvents(time_range=time_range))

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

    def testHasAttributeContainers(self):
        """Tests the HasAttributeContainers method."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            event_data_stream = events.EventDataStream()

            result = test_store.HasAttributeContainers(event_data_stream.CONTAINER_TYPE)
            self.assertFalse(result)

            test_store.AddAttributeContainer(event_data_stream)

            result = test_store.HasAttributeContainers(event_data_stream.CONTAINER_TYPE)
            self.assertTrue(result)

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)

    def testOpenAndClose(self):
        """Tests the Open and Close methods."""
        redis_client = self._CreateRedisClient()
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()

        with self.assertRaises(OSError):
            test_store.Close()

        from_url_calls = []

        def _FakeFromURL(*args, **kwargs):
            from_url_calls.append((args, kwargs))
            return redis_client

        with _PatchAttribute(redis, "from_url", _FakeFromURL):
            test_store.Open(
                session_identifier=session.identifier,
                task_identifier=task.identifier,
            )
            self.assertEqual(
                from_url_calls,
                [((), {"url": test_store.DEFAULT_REDIS_URL, "socket_timeout": 60})],
            )

        try:
            with self.assertRaises(OSError):
                test_store.Open(redis_client=redis_client)
        finally:
            test_store.Close()

        # Reopen when metadata already exists.
        test_store.Open(
            redis_client=redis_client,
            session_identifier=session.identifier,
            task_identifier=task.identifier,
        )
        try:
            self.assertIsNotNone(test_store._redis_client)
        finally:
            test_store.Close()
            self._RemoveSessionData(redis_client, session.identifier)

    def testSerializeAndDeserializeAttributeContainer(self):
        """Tests _SerializeAttributeContainer and _DeserializeAttributeContainer."""
        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory
            serializers_profiler = profilers.SerializersProfiler(
                "test", profiling_configuration
            )
            serializers_profiler.Start()

            try:
                test_store = redis_store.RedisAttributeContainerStore()
                test_store.SetSerializersProfiler(serializers_profiler)

                event_data = events.EventData(data_type="test:event")
                serialized_data = test_store._SerializeAttributeContainer(event_data)
                self.assertIsInstance(serialized_data, str)

                container = test_store._DeserializeAttributeContainer(
                    event_data.CONTAINER_TYPE, serialized_data.encode("utf-8")
                )
                self.assertIsNotNone(container)
                self.assertEqual(container.data_type, "test:event")

                self.assertIsNone(
                    test_store._DeserializeAttributeContainer(
                        event_data.CONTAINER_TYPE, b""
                    )
                )

                with self.assertRaises(OSError):
                    test_store._DeserializeAttributeContainer(
                        event_data.CONTAINER_TYPE, b"\xff\xfe"
                    )

                with self.assertRaises(OSError):
                    test_store._DeserializeAttributeContainer(
                        event_data.CONTAINER_TYPE, b"{bogus"
                    )

                with _PatchAttribute(
                    test_store._serializer,
                    "WriteSerialized",
                    lambda unused_container: "",
                ):
                    with self.assertRaises(OSError):
                        test_store._SerializeAttributeContainer(event_data)
            finally:
                serializers_profiler.Stop()

    def testNonSchemaAttributeContainerRoundTrip(self):
        """Tests writing and reading containers without a schema."""
        redis_client = self._CreateRedisClient()
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=session.identifier,
            task_identifier=task.identifier,
        )
        try:
            event_data_stream = events.EventDataStream()
            test_store.AddAttributeContainer(event_data_stream)

            with _PatchAttribute(
                test_store, "_GetAttributeContainerSchema", lambda unused_type: None
            ):
                self.assertIsNone(
                    test_store.GetAttributeContainerByIndex(
                        events.EventData.CONTAINER_TYPE, 0
                    )
                )

                event_data = events.EventData(data_type="test:event")
                event_data.SetEventDataStreamIdentifier(
                    event_data_stream.GetIdentifier()
                )
                test_store.AddAttributeContainer(event_data)

                container = test_store.GetAttributeContainerByIndex(
                    events.EventData.CONTAINER_TYPE, 0
                )
                self.assertIsNotNone(container)
                self.assertEqual(container.data_type, "test:event")
                stream_id = container.GetEventDataStreamIdentifier()
                self.assertIsNotNone(stream_id)
                self.assertEqual(
                    stream_id.sequence_number,
                    event_data_stream.GetIdentifier().sequence_number,
                )

                containers = list(
                    test_store.GetAttributeContainers(events.EventData.CONTAINER_TYPE)
                )
                self.assertEqual(len(containers), 1)
                self.assertEqual(containers[0].data_type, "test:event")
                self.assertIsNotNone(containers[0].GetEventDataStreamIdentifier())
        finally:
            test_store.Close()
            self._RemoveSessionData(redis_client, session.identifier)

    def testUpdateAttributeContainer(self):
        """Tests the UpdateAttributeContainer function."""
        redis_client = self._CreateRedisClient()

        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_store = redis_store.RedisAttributeContainerStore()
        test_store.Open(
            redis_client=redis_client,
            session_identifier=task.session_identifier,
            task_identifier=task.identifier,
        )

        try:
            event_data_stream = events.EventDataStream()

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

        finally:
            test_store.Close()

            self._RemoveSessionData(redis_client, session.identifier)


if __name__ == "__main__":
    unittest.main()
