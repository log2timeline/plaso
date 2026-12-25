"""The in-memory file-like object."""

import os

from dfvfs.file_io import file_io


class MemoryFileIO(file_io.FileIO):
    """In-memory file-like object of the data of another file-like object.

    Note that the other file-like object is kept, so that a dfVFS resolver context can
    reuse it, instead of opening it again.
    """

    def __init__(self, file_object, data):
        """Initializes an in-memory file-like object.

        Args:
          file_object (dfvfs.FileIO): file-like object the data was read from.
          data (bytes): all data of the file-like object.
        """
        super().__init__(None, None)
        self._current_offset = 0
        self._data = data
        self._file_object = file_object
        self._size = len(data)

    def _Close(self):
        """Closes the file-like object."""
        self._file_object = None

    def _Open(self):
        """Opens the file-like object.

        Note that the data is provided when the file-like object is created.
        """

    # Note: that the following functions do not follow the style guide
    # because they are part of the file-like object interface.
    # pylint: disable=invalid-name

    def read(self, size=None):
        """Reads a byte string from the file-like object at the current offset.

        The function will read a byte string of the specified size or
        all of the remaining data if no size was specified.

        Args:
          size (Optional[int]): number of bytes to read, where None or a negative
              value is all remaining data.

        Returns:
          bytes: data read.
        """
        if size is None or size < 0:
            size = self._size

        data = self._data[self._current_offset : self._current_offset + size]
        self._current_offset += len(data)
        return data

    def seek(self, offset, whence=os.SEEK_SET):
        """Seeks to an offset within the file-like object.

        Note that the offset can be larger than the size of the data and is not limited
        to 64-bit, since it can originate from a corrupt file.

        Args:
          offset (int): offset to seek to.
          whence (Optional(int)): value that indicates whether offset is an absolute
              or relative position within the file.

        Raises:
          OSError: if the seek failed.
        """
        if whence == os.SEEK_CUR:
            offset += self._current_offset
        elif whence == os.SEEK_END:
            offset += self._size
        elif whence != os.SEEK_SET:
            raise OSError("Unsupported whence.")

        if offset < 0:
            raise OSError("Invalid offset value less than zero.")

        self._current_offset = offset

    def get_offset(self):
        """Retrieves the current offset into the file-like object.

        Returns:
          int: current offset into the file-like object.
        """
        return self._current_offset

    def get_size(self):
        """Retrieves the size of the file-like object.

        Returns:
          int: size of the file-like object data.
        """
        return self._size
