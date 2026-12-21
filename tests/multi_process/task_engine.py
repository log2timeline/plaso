#!/usr/bin/env python3
"""Tests for the task-based multi-process processing engine."""

import os
import unittest
from unittest import mock

from plaso.containers import sessions
from plaso.containers import tasks
from plaso.engine import configurations
from plaso.lib import definitions
from plaso.multi_process import task_engine
from plaso.storage import factory as storage_factory

from tests import test_lib as shared_test_lib


class _FakeRedisTimeoutError(Exception):
    """Fake Redis TimeoutError for testing."""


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
            with mock.patch.object(
                test_engine, "_GetMergeTaskStorageFilePath", return_value="/nonexistent"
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

                # Prepare merge (os.rename failure raises OSError).
                with mock.patch("os.rename", side_effect=OSError("rename failed")):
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
                with mock.patch("os.remove", side_effect=OSError("remove failed")):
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

                with mock.patch("os.remove", side_effect=OSError("remove failed")):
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
        """Tests Redis task storage helper methods with mocked Redis client."""
        session = sessions.Session()
        task = tasks.Task(session_identifier=session.identifier)

        test_engine = task_engine.TaskMultiProcessEngine()
        mock_redis_client = mock.MagicMock()

        mock_redis_module = mock.MagicMock()
        mock_redis_module.exceptions.TimeoutError = _FakeRedisTimeoutError
        mock_redis_module.from_url.return_value = mock_redis_client

        mock_redis_store = mock.MagicMock()
        mock_redis_store.RedisAttributeContainerStore.DEFAULT_REDIS_URL = (
            "redis://localhost:6379/0"
        )

        with (
            mock.patch.object(task_engine, "redis", mock_redis_module),
            mock.patch.object(task_engine, "redis_store", mock_redis_store),
        ):
            # Start Redis task storage.
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_REDIS)
            self.assertIs(test_engine._redis_client, mock_redis_client)
            mock_redis_client.client_setname.assert_called_once_with("task_engine")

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
            mock_redis_client.hkeys.return_value = [task.identifier.encode("utf-8")]
            identifiers = test_engine._GetProcessedTaskIdentifiers(
                definitions.STORAGE_FORMAT_REDIS, session.identifier
            )
            self.assertEqual(identifiers, [task.identifier])

            mock_redis_client.hkeys.side_effect = _FakeRedisTimeoutError("timeout")
            identifiers = test_engine._GetProcessedTaskIdentifiers(
                definitions.STORAGE_FORMAT_REDIS, session.identifier
            )
            self.assertEqual(identifiers, [])
            mock_redis_client.hkeys.side_effect = None

            # _PrepareMergeTaskStorage: not processed -> OSError.
            mock_redis_client.hdel.return_value = 0
            with self.assertRaises(OSError):
                test_engine._PrepareMergeTaskStorage(
                    definitions.STORAGE_FORMAT_REDIS, task
                )

            # _PrepareMergeTaskStorage: success.
            mock_redis_client.hdel.return_value = 1
            test_engine._PrepareMergeTaskStorage(definitions.STORAGE_FORMAT_REDIS, task)
            self.assertEqual(task.storage_file_size, 1000)
            mock_redis_client.hset.assert_called_once()

            # _RemoveMergeTaskStorage and _RemoveProcessedTaskStorage.
            mock_redis_client.keys.return_value = [b"hash1", b"hash2"]
            test_engine._RemoveMergeTaskStorage(definitions.STORAGE_FORMAT_REDIS, task)
            self.assertEqual(mock_redis_client.delete.call_count, 2)

            mock_redis_client.delete.reset_mock()
            test_engine._RemoveProcessedTaskStorage(
                definitions.STORAGE_FORMAT_REDIS, task
            )
            self.assertEqual(mock_redis_client.delete.call_count, 2)

            # _StopTaskStorage.
            mock_redis_client.delete.reset_mock()
            test_engine._StopTaskStorage(
                definitions.STORAGE_FORMAT_REDIS, session.identifier
            )
            self.assertEqual(mock_redis_client.delete.call_count, 2)
            self.assertIsNone(test_engine._redis_client)


if __name__ == "__main__":
    unittest.main()
