#!/usr/bin/env python3
"""Tests for the task-based multi-process processing engine."""

import contextlib
import os
import types
import unittest

from plaso.containers import sessions
from plaso.containers import tasks
from plaso.engine import configurations
from plaso.lib import definitions
from plaso.multi_process import task_engine
from plaso.storage import factory as storage_factory

from tests import test_lib as shared_test_lib


@contextlib.contextmanager
def _PatchAttribute(target, attribute_name, value):
    """Temporarily replaces an attribute on a target object.

    Args:
      target (object): object whose attribute should be replaced.
      attribute_name (str): name of the attribute to replace.
      value (object): replacement value.
    """
    target_dict = getattr(target, "__dict__", None)
    if target_dict is None:
        has_original = True
        original_value = getattr(target, attribute_name)
    elif attribute_name in target_dict:
        has_original = True
        original_value = target_dict[attribute_name]
    else:
        has_original = False
        original_value = None

    setattr(target, attribute_name, value)
    try:
        yield
    finally:
        if has_original:
            setattr(target, attribute_name, original_value)
        else:
            delattr(target, attribute_name)


class _FakeRedisResponseError(Exception):
    """Fake Redis ResponseError for testing."""


class _FakeRedisTimeoutError(Exception):
    """Fake Redis TimeoutError for testing."""


class _FakeRedisClient:
    """Fake Redis client for testing."""

    # Method names match the redis-py client API.
    # pylint: disable=invalid-name

    def __init__(self):
        """Initializes a fake Redis client."""
        super().__init__()
        self.client_names = []
        self.client_setname_error = None
        self.deleted_keys = []
        self.hdel_result = 0
        self.hkeys_error = None
        self.hkeys_result = []
        self.hset_calls = []
        self.keys_result = []

    def client_setname(self, name):
        """Sets the client name.

        Args:
          name (str): client name.
        """
        if self.client_setname_error is not None:
            raise self.client_setname_error
        self.client_names.append(name)

    def delete(self, key):
        """Deletes a key.

        Args:
          key (bytes): key to delete.
        """
        self.deleted_keys.append(key)

    def hdel(self, unused_name, unused_key):
        """Deletes a key from a hash.

        Returns:
          int: configured number of deleted keys.
        """
        return self.hdel_result

    def hkeys(self, unused_name):
        """Retrieves keys of a hash.

        Returns:
          list[bytes]: configured hash keys.
        """
        if self.hkeys_error is not None:
            raise self.hkeys_error
        return self.hkeys_result

    def hset(self, name, key=None, value=None):
        """Sets a key in a hash.

        Args:
          name (str): hash name.
          key (Optional[str]): key name.
          value (Optional[bytes]): value.
        """
        self.hset_calls.append((name, key, value))

    def keys(self, unused_pattern):
        """Retrieves keys matching a pattern.

        Returns:
          list[bytes]: configured keys.
        """
        return self.keys_result

    def scan_iter(self, match=None):
        """Iterates over keys matching a pattern.

        Args:
          match (Optional[str]): key match pattern.

        Yields:
          bytes: configured keys.
        """
        _ = match
        yield from self.keys_result


class TaskMultiProcessEngineTest(shared_test_lib.BaseTestCase):
    """Tests for the task-based multi-process processing engine."""

    # pylint: disable=protected-access

    def _CreateTestEngine(self, temp_directory):
        """Creates a TaskMultiProcessEngine configured for SQLite task storage.

        Args:
          temp_directory (str): path to a temporary directory.

        Returns:
          TaskMultiProcessEngine: task engine.
        """
        test_engine = task_engine.TaskMultiProcessEngine()
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        test_engine._storage_file_path = os.path.join(temp_directory, "storage.plaso")
        return test_engine

    def testSQLiteTaskStorageLifecycle(self):
        """Tests SQLite task storage start, prepare, merge, remove, and stop."""
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        with shared_test_lib.TempDirectory() as temp_directory:
            test_engine = self._CreateTestEngine(temp_directory)

            # _GetMergeTaskStorage raises OSError when merge path is not set.
            test_engine._merge_task_storage_path = None
            with _PatchAttribute(
                test_engine,
                "_GetMergeTaskStorageFilePath",
                lambda unused_format, unused_task: "/nonexistent",
            ):
                with self.assertRaises(OSError):
                    test_engine._GetMergeTaskStorage(
                        definitions.STORAGE_FORMAT_SQLITE, task
                    )

            # _GetProcessedTaskIdentifiers raises OSError when path is missing.
            with self.assertRaises(OSError):
                test_engine._GetProcessedTaskIdentifiers(
                    definitions.STORAGE_FORMAT_SQLITE, session.identifier
                )

            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            try:
                # Starting SQLite task storage twice raises OSError.
                with self.assertRaises(OSError):
                    test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

                # Non-SQLite format returns False / None.
                self.assertFalse(
                    test_engine._CheckTaskReadyForMerge(
                        definitions.STORAGE_FORMAT_REDIS, task
                    )
                )
                self.assertIsNone(
                    test_engine._GetMergeTaskStorageFilePath(
                        definitions.STORAGE_FORMAT_REDIS, task
                    )
                )

                # Task file does not exist yet.
                self.assertFalse(
                    test_engine._CheckTaskReadyForMerge(
                        definitions.STORAGE_FORMAT_SQLITE, task
                    )
                )

                # Merge task storage path is not a file yet.
                with self.assertRaises(OSError):
                    test_engine._GetMergeTaskStorage(
                        definitions.STORAGE_FORMAT_SQLITE, task
                    )

                # Create a processed SQLite task storage file.
                processed_path = test_engine._GetProcessedStorageFilePath(task)
                writer = storage_factory.StorageFactory.CreateTaskStorageWriter(
                    definitions.STORAGE_FORMAT_SQLITE
                )
                writer.Open(
                    path=processed_path,
                    session_identifier=session.identifier,
                    task_identifier=task.identifier,
                )
                writer.Close()

                self.assertTrue(
                    test_engine._CheckTaskReadyForMerge(
                        definitions.STORAGE_FORMAT_SQLITE, task
                    )
                )
                self.assertEqual(
                    test_engine._GetProcessedTaskIdentifiers(
                        definitions.STORAGE_FORMAT_SQLITE, session.identifier
                    ),
                    [task.identifier],
                )

                def _RaiseRenameError(*unused_args):
                    raise OSError("rename failed")

                def _RaiseRemoveError(*unused_args):
                    raise OSError("remove failed")

                # Prepare merge (os.rename failure raises OSError).
                with _PatchAttribute(os, "rename", _RaiseRenameError):
                    with self.assertRaises(OSError):
                        test_engine._PrepareMergeTaskStorage(
                            definitions.STORAGE_FORMAT_SQLITE, task
                        )

                # Prepare merge succeeds.
                test_engine._PrepareMergeTaskStorage(
                    definitions.STORAGE_FORMAT_SQLITE, task
                )

                reader = test_engine._GetMergeTaskStorage(
                    definitions.STORAGE_FORMAT_SQLITE, task
                )
                reader.Close()

                # Remove merge storage (os.remove failure raises OSError).
                with _PatchAttribute(os, "remove", _RaiseRemoveError):
                    with self.assertRaises(OSError):
                        test_engine._RemoveMergeTaskStorage(
                            definitions.STORAGE_FORMAT_SQLITE, task
                        )

                test_engine._RemoveMergeTaskStorage(
                    definitions.STORAGE_FORMAT_SQLITE, task
                )

                # Create another processed file and test _RemoveProcessedTaskStorage.
                with open(processed_path, "wb") as file_object:
                    file_object.write(b"test")

                with _PatchAttribute(os, "remove", _RaiseRemoveError):
                    with self.assertRaises(OSError):
                        test_engine._RemoveProcessedTaskStorage(
                            definitions.STORAGE_FORMAT_SQLITE, task
                        )

                test_engine._RemoveProcessedTaskStorage(
                    definitions.STORAGE_FORMAT_SQLITE, task
                )
            finally:
                test_engine._StopTaskStorage(
                    definitions.STORAGE_FORMAT_SQLITE, session.identifier, abort=False
                )

            self.assertIsNone(test_engine._task_storage_path)

            # Test _StopTaskStorage with abort=True cleans non-empty dirs.
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)
            with open(
                os.path.join(test_engine._merge_task_storage_path, "leftover"),
                "wb",
            ) as file_object:
                file_object.write(b"x")
            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_SQLITE, session.identifier, abort=True
            )
            self.assertIsNone(test_engine._task_storage_path)

    def testRedisTaskStorageOperations(self):
        """Tests Redis task storage helper methods with a fake Redis client."""
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_engine = task_engine.TaskMultiProcessEngine()
        fake_redis_client = _FakeRedisClient()

        fake_redis_module = types.SimpleNamespace(
            exceptions=types.SimpleNamespace(
                ResponseError=_FakeRedisResponseError,
                TimeoutError=_FakeRedisTimeoutError,
            ),
            from_url=lambda *unused_args, **unused_kwargs: fake_redis_client,
        )
        fake_redis_store = types.SimpleNamespace(
            RedisAttributeContainerStore=types.SimpleNamespace(
                DEFAULT_REDIS_URL="redis://localhost:6379/0"
            )
        )

        with (
            _PatchAttribute(task_engine, "redis", fake_redis_module),
            _PatchAttribute(task_engine, "redis_store", fake_redis_store),
        ):
            # Start Redis task storage.
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_REDIS)
            self.assertIs(test_engine._redis_client, fake_redis_client)
            self.assertEqual(fake_redis_client.client_names, ["task_engine"])

            # Start Redis task storage ignores ResponseError from client_setname.
            fake_redis_client.client_setname_error = _FakeRedisResponseError(
                "CLIENT SETNAME disabled"
            )
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_REDIS)
            self.assertIs(test_engine._redis_client, fake_redis_client)
            fake_redis_client.client_setname_error = None

            # Hash names.
            self.assertEqual(
                test_engine._GetMergeTaskStorageRedisHashName(task),
                f"{session.identifier:s}-merge",
            )
            self.assertEqual(
                test_engine._GetProcessedRedisHashName(session.identifier),
                f"{session.identifier:s}-processed",
            )

            # _GetProcessedTaskIdentifiers: normal and TimeoutError.
            fake_redis_client.hkeys_result = [task.identifier.encode("utf-8")]
            identifiers = test_engine._GetProcessedTaskIdentifiers(
                definitions.STORAGE_FORMAT_REDIS, session.identifier
            )
            self.assertEqual(identifiers, [task.identifier])

            fake_redis_client.hkeys_error = _FakeRedisTimeoutError("timeout")
            identifiers = test_engine._GetProcessedTaskIdentifiers(
                definitions.STORAGE_FORMAT_REDIS, session.identifier
            )
            self.assertEqual(identifiers, [])
            fake_redis_client.hkeys_error = None

            # _PrepareMergeTaskStorage: not processed -> OSError.
            fake_redis_client.hdel_result = 0
            with self.assertRaises(OSError):
                test_engine._PrepareMergeTaskStorage(
                    definitions.STORAGE_FORMAT_REDIS, task
                )

            # _PrepareMergeTaskStorage: success.
            fake_redis_client.hdel_result = 1
            test_engine._PrepareMergeTaskStorage(definitions.STORAGE_FORMAT_REDIS, task)
            self.assertEqual(task.storage_file_size, 1000)
            self.assertEqual(len(fake_redis_client.hset_calls), 1)

            # _RemoveMergeTaskStorage and _RemoveProcessedTaskStorage.
            fake_redis_client.keys_result = [b"hash1", b"hash2"]
            test_engine._RemoveMergeTaskStorage(definitions.STORAGE_FORMAT_REDIS, task)
            self.assertEqual(len(fake_redis_client.deleted_keys), 2)

            fake_redis_client.deleted_keys.clear()
            test_engine._RemoveProcessedTaskStorage(
                definitions.STORAGE_FORMAT_REDIS, task
            )
            self.assertEqual(len(fake_redis_client.deleted_keys), 2)

            # _StopTaskStorage.
            fake_redis_client.deleted_keys.clear()
            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_REDIS, session.identifier
            )
            self.assertEqual(len(fake_redis_client.deleted_keys), 2)
            self.assertIsNone(test_engine._redis_client)


if __name__ == "__main__":
    unittest.main()
