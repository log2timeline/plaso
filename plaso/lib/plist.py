"""The plist file object."""

import binascii
import plistlib
import struct
from xml.parsers import expat


class PlistFile:
    """Class that defines a plist file.

    Attributes:
      root_key (dict): the plist root key.
    """

    # 50 MB is 10x larger than any plist file seen to date.
    _MAXIMUM_FILE_SIZE = 50000000

    def __init__(self):
        """Initializes the plist file object."""
        super().__init__()
        self.root_key = None

    def GetValueByPath(self, path_segments):
        """Retrieves a plist value by path.

        Args:
          path_segments (list[str]): path segment strings relative to the root
              of the plist.

        Returns:
          object: The value of the key specified by the path or None.
        """
        key = self.root_key
        for path_segment in path_segments:
            if isinstance(key, dict):
                try:
                    key = key[path_segment]
                except KeyError:
                    return None

            elif isinstance(key, list):
                try:
                    list_index = int(path_segment, 10)
                    key = key[list_index]
                except (IndexError, ValueError):
                    return None

            else:
                return None

            if key is None:
                return None

        return key

    def Read(self, file_object):
        """Reads a plist from a file-like object.

        Args:
          file_object (dfvfs.FileIO): a file-like object containing plist data.

        Raises:
          OSError: if the plist file-like object cannot be read.
        """
        get_size = getattr(file_object, "get_size", None)
        if callable(get_size):
            file_size = get_size()
            if file_size > self._MAXIMUM_FILE_SIZE:
                raise OSError(
                    f"Plist file size: {file_size:d} exceeds maximum supported "
                    f"size: {self._MAXIMUM_FILE_SIZE:d}."
                )

        plist_data = file_object.read(self._MAXIMUM_FILE_SIZE + 1)
        if len(plist_data) > self._MAXIMUM_FILE_SIZE:
            raise OSError(
                f"Plist data size exceeds maximum supported size: "
                f"{self._MAXIMUM_FILE_SIZE:d}."
            )

        try:
            self.root_key = plistlib.loads(plist_data)

        except (
            AttributeError,
            binascii.Error,
            expat.ExpatError,
            LookupError,
            OverflowError,
            plistlib.InvalidFileException,
            RecursionError,
            struct.error,
            TypeError,
            ValueError,
        ) as exception:
            raise OSError(exception)
