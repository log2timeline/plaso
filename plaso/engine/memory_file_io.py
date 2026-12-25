"""The in-memory file-like object."""

import io
import os


class MemoryFileIO(io.BytesIO):
    """In-memory file-like object of the data of another file-like object.

    The behavior is the same as that of a dfVFS file-like object (dfvfs.FileIO).

    Note that the other file-like object is kept, so that a dfVFS resolver context can
    reuse it, instead of opening it again.
    """

    def __init__(self, file_object, data):
        """Initializes an in-memory file-like object.

        Args:
          file_object (dfvfs.FileIO): file-like object the data was read from.
          data (bytes): all data of the file-like object.
        """
        super().__init__(data)
        self._file_object = file_object
        self._size = len(data)

    # Note: that the following functions do not follow the style guide
    # because they are part of the file-like object interface.
    # pylint: disable=invalid-name

    def close(self):
        """Closes the file-like object.

        Note that, as for a dfVFS file-like object, this function is a place holder for
        the file-like object interface.
        """
        return

    def seek(self, offset, whence=os.SEEK_SET):
        """Seeks to an offset within the file-like object.

        Args:
          offset (int): offset to seek to.
          whence (Optional(int)): value that indicates whether offset is an absolute
              or relative position within the file.

        Returns:
          int: current offset into the file-like object.

        Raises:
          OSError: if the seek failed.
        """
        if whence == os.SEEK_CUR:
            offset += self.tell()
        elif whence == os.SEEK_END:
            offset += self._size
        elif whence != os.SEEK_SET:
            raise OSError("Unsupported whence.")

        if offset < 0:
            raise OSError("Invalid offset value less than zero.")

        return super().seek(offset)

    def get_offset(self):
        """Retrieves the current offset into the file-like object.

        Returns:
          int: current offset into the file-like object.
        """
        return self.tell()

    def get_size(self):
        """Retrieves the size of the file-like object.

        Returns:
          int: size of the file-like object data.
        """
        return self._size
