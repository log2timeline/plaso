"""Base class for a process that handles tasks used in multi-processing."""

import os

from plaso.lib import definitions
from plaso.multi_process import base_process
from plaso.storage import factory as storage_factory

try:
    # pylint: disable=ungrouped-imports
    import redis
    from plaso.storage.redis import redis_store
except ModuleNotFoundError:
    redis = None
    redis_store = None


class MultiProcessTaskProcess(base_process.MultiProcessBaseProcess):
    """Interface for multi-processing process that handles tasks."""

    # pylint: disable=abstract-method

    def __init__(
        self, processing_configuration, enable_sigsegv_handler=False, **kwargs
    ):
        """Initializes a process.

        Args:
          processing_configuration (ProcessingConfiguration): processing
              configuration.
          enable_sigsegv_handler (Optional[bool]): True if the SIGSEGV handler
              should be enabled.
          kwargs (dict[str,object]): keyword arguments to pass to
              multiprocessing.Process.
        """
        processed_task_storage_path = None
        if processing_configuration.task_storage_path:
            processed_task_storage_path = os.path.join(
                processing_configuration.task_storage_path, "processed"
            )

        super().__init__(
            processing_configuration,
            enable_sigsegv_handler=enable_sigsegv_handler,
            **kwargs,
        )
        self._processed_task_storage_path = processed_task_storage_path
        self._storage_factory = storage_factory.StorageFactory
        self._task_storage_path = processing_configuration.task_storage_path

    def _FinalizeTaskStorageWriter(self, task_storage_format, task):
        """Finalizes a storage writer for a task.

        Args:
          task_storage_format (str): storage format used to store task results.
          task (Task): task the storage changes are part of.

        Raises:
          OSError: if the SQLite task storage file cannot be renamed.
        """
        if task.storage_format == definitions.STORAGE_FORMAT_REDIS and redis_store:
            url = redis_store.RedisAttributeContainerStore.DEFAULT_REDIS_URL
            redis_client = redis.from_url(url=url, socket_timeout=60)
            try:
                try:
                    redis_client.client_setname("task_process")
                except redis.exceptions.ResponseError:
                    pass

                redis_hash_name = self._GetProcessedRedisHashName(
                    task.session_identifier
                )
                redis_client.hset(redis_hash_name, key=task.identifier, value=b"true")
            finally:
                close_method = getattr(redis_client, "close", None)
                if close_method:
                    close_method()
                connection_pool = getattr(redis_client, "connection_pool", None)
                if connection_pool:
                    connection_pool.disconnect()

        elif task.storage_format == definitions.STORAGE_FORMAT_SQLITE:
            storage_file_path = self._GetTaskStorageFilePath(task_storage_format, task)
            processed_storage_file_path = self._GetProcessedStorageFilePath(
                task_storage_format, task
            )

            try:
                os.rename(storage_file_path, processed_storage_file_path)
            except OSError as exception:
                raise OSError(
                    f"Unable to rename task storage file: {storage_file_path:s} with "
                    f"error: {exception!s}"
                )

    def _GetProcessedRedisHashName(self, session_identifier):
        """Retrieves the Redis hash name of a processed task store.

        Args:
          session_identifier (str): the identifier of the session the tasks are
              part of.

        Returns:
          str: Redis hash name of a task store.
        """
        return f"{session_identifier:s}-processed"

    def _GetProcessedStorageFilePath(self, task_storage_format, task):
        """Retrieves the path of a task storage file in the processed directory.

        Args:
          task_storage_format (str): storage format used to store task results.
          task (Task): task the storage changes are part of.

        Returns:
          str: path of a task storage file in the processed directory or None if
              not est.
        """
        if task_storage_format == definitions.STORAGE_FORMAT_SQLITE:
            return os.path.join(
                self._processed_task_storage_path, f"{task.identifier:s}.plaso"
            )

        return None

    def _GetTaskStorageFilePath(self, task_storage_format, task):
        """Retrieves the path of a task storage file in the temporary directory.

        Args:
          task_storage_format (str): storage format used to store task results.
          task (Task): task the storage changes are part of.

        Returns:
          str: path of a task storage file in the temporary directory or None if
              not set.
        """
        if task_storage_format == definitions.STORAGE_FORMAT_SQLITE:
            return os.path.join(self._task_storage_path, f"{task.identifier:s}.plaso")

        return None
