"""Redis storage related functions and classes for testing."""

import fnmatch

try:
    import fakeredis
except ModuleNotFoundError:
    fakeredis = None

try:
    import redis
except ModuleNotFoundError:
    redis = None


class FakeRedisClient:
    """In-memory fake Redis client for testing without a Redis server."""

    def __init__(self):
        """Initializes a fake Redis client."""
        super().__init__()
        self._client_name = None
        self._hashes = {}
        self._sorted_sets = {}

    def _ToBytes(self, value):
        """Converts a value to bytes.

        Args:
          value (object): value to convert.

        Returns:
          bytes: value encoded as UTF-8 bytes.
        """
        if isinstance(value, bytes):
            return value
        return f"{value!s}".encode("utf-8")

    # pylint: disable=invalid-name

    def client_getname(self):
        """Retrieves the current client name.

        Returns:
          bytes: client name or None if not set.
        """
        return self._client_name

    def client_setname(self, name):
        """Sets the current client name.

        Args:
          name (str): client name.

        Returns:
          bool: True.
        """
        self._client_name = self._ToBytes(name)
        return True

    def close(self):
        """Closes the fake Redis client."""
        return

    def delete(self, *names):
        """Deletes one or more keys.

        Args:
          *names (tuple[str|bytes]): key names to delete.

        Returns:
          int: number of keys deleted.
        """
        deleted = 0
        for name in names:
            key = self._ToBytes(name)
            removed = False
            if key in self._hashes:
                del self._hashes[key]
                removed = True
            if key in self._sorted_sets:
                del self._sorted_sets[key]
                removed = True
            if removed:
                deleted += 1
        return deleted

    def exists(self, *names):
        """Checks whether one or more keys exist.

        Args:
          *names (tuple[str|bytes]): key names to check.

        Returns:
          int: number of existing keys.
        """
        count = 0
        for name in names:
            key = self._ToBytes(name)
            if key in self._hashes or key in self._sorted_sets:
                count += 1
        return count

    def hget(self, name, key):
        """Retrieves the value of a hash field.

        Args:
          name (str|bytes): hash name.
          key (str|bytes): field name.

        Returns:
          bytes: field value or None if not found.
        """
        hash_dict = self._hashes.get(self._ToBytes(name))
        if not hash_dict:
            return None
        return hash_dict.get(self._ToBytes(key))

    def hgetall(self, name):
        """Retrieves all fields and values of a hash.

        Args:
          name (str|bytes): hash name.

        Returns:
          dict[bytes, bytes]: mapping of field names to values.
        """
        hash_dict = self._hashes.get(self._ToBytes(name))
        if not hash_dict:
            return {}
        return dict(hash_dict)

    def hlen(self, name):
        """Retrieves the number of fields in a hash.

        Args:
          name (str|bytes): hash name.

        Returns:
          int: number of fields in the hash.
        """
        hash_dict = self._hashes.get(self._ToBytes(name))
        if not hash_dict:
            return 0
        return len(hash_dict)

    def hmget(self, name, keys):
        """Retrieves values for multiple fields in a hash.

        Args:
          name (str): hash name.
          keys (list[str]): field names.

        Returns:
          list[bytes]: field values in the same order as keys.
        """
        hash_dict = self._hashes.get(self._ToBytes(name)) or {}
        return [hash_dict.get(self._ToBytes(key)) for key in keys]

    def hscan_iter(self, name, match=None):
        """Iterates over field-value pairs in a hash.

        Args:
          name (str): hash name.
          match (Optional[str]): glob pattern to filter field names.

        Yields:
          tuple[bytes, bytes]: field name and value.
        """
        hash_dict = self._hashes.get(self._ToBytes(name))
        if not hash_dict:
            return

        match_str = match.decode("utf-8") if isinstance(match, bytes) else match
        for field_key, field_value in list(hash_dict.items()):
            if match_str is None or fnmatch.fnmatch(
                field_key.decode("utf-8"), match_str
            ):
                yield field_key, field_value

    def hset(self, name, key=None, value=None, mapping=None):
        """Sets field values in a hash.

        Args:
          name (str): hash name.
          key (Optional[str]): field name.
          value (Optional[object]): field value.
          mapping (Optional[dict[object, object]]): mapping of field names to values.

        Returns:
          int: number of fields added.
        """
        hash_dict = self._hashes.setdefault(self._ToBytes(name), {})
        added = 0
        if key is not None:
            key_bytes = self._ToBytes(key)
            if key_bytes not in hash_dict:
                added += 1
            hash_dict[key_bytes] = self._ToBytes(value)
        if mapping:
            for map_key, map_value in mapping.items():
                key_bytes = self._ToBytes(map_key)
                if key_bytes not in hash_dict:
                    added += 1
                hash_dict[key_bytes] = self._ToBytes(map_value)
        return added

    def hsetnx(self, name, key, value):
        """Sets a hash field only if it does not already exist.

        Args:
          name (str): hash name.
          key (str): field name.
          value (object): field value.

        Returns:
          int: 1 if the field was set, 0 if it already existed.
        """
        hash_dict = self._hashes.setdefault(self._ToBytes(name), {})
        key_bytes = self._ToBytes(key)
        if key_bytes in hash_dict:
            return 0
        hash_dict[key_bytes] = self._ToBytes(value)
        return 1

    def hvals(self, name):
        """Retrieves all values in a hash.

        Args:
          name (str|bytes): hash name.

        Returns:
          list[bytes]: hash values.
        """
        hash_dict = self._hashes.get(self._ToBytes(name))
        if not hash_dict:
            return []
        return list(hash_dict.values())

    def keys(self, pattern="*"):
        """Retrieves all keys matching a pattern.

        Args:
          pattern (Optional[str|bytes]): glob pattern.

        Returns:
          list[bytes]: matching keys.
        """
        pattern_str = pattern.decode("utf-8") if isinstance(pattern, bytes) else pattern
        all_keys = set(self._hashes.keys()) | set(self._sorted_sets.keys())
        return [
            key
            for key in sorted(all_keys)
            if fnmatch.fnmatch(key.decode("utf-8"), pattern_str)
        ]

    def ping(self):
        """Responds to a ping request.

        Returns:
          bool: True.
        """
        return True

    def zadd(self, name, mapping):
        """Sets member scores in a sorted set.

        Args:
          name (str): sorted set name.
          mapping (dict[str, float]): member-to-score mapping.

        Returns:
          int: number of new members added.
        """
        sorted_set = self._sorted_sets.setdefault(self._ToBytes(name), {})
        added = 0
        for value, score in mapping.items():
            member = self._ToBytes(value)
            if member not in sorted_set:
                added += 1
            sorted_set[member] = float(score)
        return added

    def zincrby(self, name, amount, value):
        """Increments the score of a member in a sorted set.

        Args:
          name (str|bytes): sorted set name.
          amount (float|int): score increment.
          value (str|bytes): member name.

        Returns:
          float: new score of the member.
        """
        sorted_set = self._sorted_sets.setdefault(self._ToBytes(name), {})
        member = self._ToBytes(value)
        sorted_set[member] = sorted_set.get(member, 0.0) + float(amount)
        return sorted_set[member]

    def zrange(self, name, start, end):
        """Retrieves a range of members in a sorted set in ascending score order.

        Args:
          name (str): sorted set name.
          start (int): start index (inclusive).
          end (int): end index (inclusive, or -1 for end of set).

        Returns:
          list[bytes]: member names in ascending score order.
        """
        sorted_set = self._sorted_sets.get(self._ToBytes(name))
        if not sorted_set:
            return []

        ordered_members = [
            member
            for member, _ in sorted(
                sorted_set.items(), key=lambda item: (item[1], item[0])
            )
        ]
        if end < 0:
            end = len(ordered_members) + end
        return ordered_members[start : end + 1]

    def zscan_iter(self, name):
        """Iterates over member-score pairs in a sorted set in ascending score order.

        Args:
          name (str|bytes): sorted set name.

        Yields:
          tuple[bytes, float]: member name and score.
        """
        sorted_set = self._sorted_sets.get(self._ToBytes(name))
        if not sorted_set:
            return

        for member, score in sorted(
            sorted_set.items(), key=lambda item: (item[1], item[0])
        ):
            yield member, score


def CreateRedisClient(redis_url="redis://127.0.0.1/0"):
    """Creates a Redis client for testing.

    Attempts to connect to a local Redis server, falling back to fakeredis if
    installed or an in-memory FakeRedisClient.

    Args:
      redis_url (Optional[str]): URL for a Redis database.

    Returns:
      Redis|FakeRedisClient: a Redis client.
    """
    if redis is not None:
        try:
            redis_client = redis.from_url(redis_url, socket_timeout=1)
            redis_client.ping()
            return redis_client
        except redis.exceptions.ConnectionError:
            pass

    if fakeredis is not None:
        return fakeredis.FakeStrictRedis()

    return FakeRedisClient()
