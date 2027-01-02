"""SQLite parser plugin for Mozilla Firefox IndexedDB database files."""

import dataclasses
import datetime
import io
import itertools
import json
import math
import struct

from dfdatetime import time_elements as dfdatetime_time_elements

try:
    from dfindexeddb import errors as dfindexeddb_errors
    from dfindexeddb.indexeddb import types as dfindexeddb_types
    from dfindexeddb.indexeddb.firefox import definitions as dfindexeddb_definitions
    from dfindexeddb.indexeddb.firefox import gecko as dfindexeddb_gecko
except ImportError:
    dfindexeddb_definitions = None
    dfindexeddb_errors = None
    dfindexeddb_gecko = None
    dfindexeddb_types = None

from plaso.containers import events
from plaso.lib import errors
from plaso.parsers import sqlite
from plaso.parsers.sqlite_plugins import interface


class FirefoxJavaScriptArrayElements:
    """Elements and named properties of a JavaScript array."""

    def __init__(self, array):
        """Initializes the elements of a JavaScript array.

        Args:
          array (JSArray): array.
        """
        super().__init__()
        self._array = array

    def __setitem__(self, key, value):
        """Sets an element or a named property.

        Args:
          key (int|str): index of the element or name of the property.
          value (object): value.
        """
        if isinstance(key, str):
            self._array.properties[key] = value
        else:
            self._array.values[key] = value


class FirefoxJavaScriptDate:
    """JavaScript Date that is invalid or not supported by datetime.

    Attributes:
      timestamp (float): number of milliseconds since January 1, 1970, or NaN if
          the date is invalid.
    """

    def __init__(self, timestamp):
        """Initializes a JavaScript Date.

        Args:
          timestamp (float): number of milliseconds since January 1, 1970.
        """
        super().__init__()
        self.timestamp = timestamp


class FirefoxJavaScriptMap:
    """JavaScript Map, of which the keys can be of any type.

    Attributes:
      items (list[tuple[object, object]]): keys and values.
    """

    def __init__(self):
        """Initializes a JavaScript Map."""
        super().__init__()
        self.items = []

    def __setitem__(self, key, value):
        """Adds a key and value.

        Args:
          key (object): key.
          value (object): value.
        """
        self.items.append((key, value))


class FirefoxJavaScriptSetValues(list):
    """Values of a JavaScript Set, which can be of any type."""

    def add(self, value):  # pylint: disable=invalid-name
        """Adds a value.

        Args:
          value (object): value.
        """
        self.append(value)


if dfindexeddb_gecko:

    # The classes below correct values that dfindexeddb 20260210 decodes differently
    # than Firefox, see dom/indexedDB/Key.cpp, dom/indexedDB/IndexedDatabase.cpp and
    # js/src/vm/StructuredClone.cpp in the Firefox source code.

    class FirefoxKeyDecoder(dfindexeddb_gecko.KeyDecoder):
        """Decodes an encoded key."""

        _MAXIMUM_TYPE_OFFSET = (
            dfindexeddb_definitions.IndexedDBKeyType.ARRAY
            * dfindexeddb_definitions.MAX_ARRAY_COLLAPSE
        )

        @classmethod
        def FromBytes(cls, encoded_data):
            """Decodes a key.

            Args:
              encoded_data (bytes): encoded key.

            Returns:
              object: decoded key.
            """
            _, _, value = cls(io.BytesIO(encoded_data)).DecodeKey()
            return value

        def _DecodeJSValInternal(self, key_type, type_offset=0, recursion_depth=0):
            """Decodes a key or an element of an array key.

            Args:
              key_type (int): key type, which includes the type offset.
              type_offset (Optional[int]): offset that was added to the key type for
                  the arrays that start at the same position.
              recursion_depth (Optional[int]): current recursion depth.

            Returns:
              object: decoded key.

            Raises:
              ParserError: if the key cannot be decoded.
            """
            element_type = key_type - type_offset
            if element_type == dfindexeddb_definitions.IndexedDBKeyType.STRING:
                code_units = self._DecodeCodeUnits()
                encoded_string = struct.pack(f"<{len(code_units):d}H", *code_units)
                return encoded_string.decode("utf-16-le", "surrogatepass")

            if element_type == dfindexeddb_definitions.IndexedDBKeyType.BINARY:
                return bytes(self._DecodeCodeUnits(is_binary=True))

            array_offset = type_offset + dfindexeddb_definitions.IndexedDBKeyType.ARRAY
            if key_type < array_offset or array_offset != self._MAXIMUM_TYPE_OFFSET:
                return super()._DecodeJSValInternal(
                    key_type, type_offset, recursion_depth
                )

            # The type of the third nested array is not combined with the type of its
            # first element.
            if recursion_depth >= dfindexeddb_definitions.MAX_RECURSION_DEPTH:
                raise dfindexeddb_errors.ParserError("Reached maximum recursion depth")

            self.DecodeUint8()

            values = []
            while self.NumRemainingBytes():
                _, key_type_data = self.PeekBytes(1)
                if not key_type_data[0]:
                    self.DecodeUint8()
                    break

                values.append(
                    self._DecodeJSValInternal(key_type_data[0], 0, recursion_depth + 1)
                )

            return values

        def _DecodeCodeUnits(self, is_binary=False):
            """Decodes the UTF-16 code units of a string or the bytes of binary data.

            Args:
              is_binary (Optional[bool]): True if the data is binary, which has no
                  values that are stored as 3 bytes.

            Returns:
              list[int]: UTF-16 code units or bytes.
            """
            self.DecodeUint8()

            values = []
            while self.NumRemainingBytes():
                _, value = self.DecodeUint8()
                if not value:
                    break

                # A value less than 0x7f is stored as 1 byte with 1 added, a value less
                # than 0x407f as 2 bytes with 0x7f81 added and other values as 3 bytes.
                if not value & 0x80:
                    value -= 1
                elif is_binary or not value & 0x40:
                    value = ((value << 8) | self._DecodeOptionalUint8()) - 0x7F81
                else:
                    value = (value << 8) | self._DecodeOptionalUint8()
                    value = (value << 8) | self._DecodeOptionalUint8()
                    value = (value >> 6) & 0xFFFF

                values.append(value)

            return values

        def _DecodeOptionalUint8(self):
            """Decodes a byte, where trailing 0 bytes of the key are not stored.

            Returns:
              int: value of the byte or 0 if at the end of the data.
            """
            if not self.NumRemainingBytes():
                return 0

            _, value = self.DecodeUint8()
            return value

    class FirefoxStructuredCloneDecoder(dfindexeddb_gecko.JSStructuredCloneDecoder):
        """Decodes a serialized JavaScript value."""

        # pylint: disable=abstract-method

        # Maximum number of array elements without a value in a serialized value.
        _MAXIMUM_NUMBER_OF_EMPTY_ELEMENTS = 100000

        # Maximum size of a serialized value after decompression. By default Firefox
        # stores a value of more than 1 MiB in an external file.
        _MAXIMUM_UNCOMPRESSED_SIZE = 16 * 1024 * 1024

        # Minimum size of an array element, which consists of an index and a value.
        _MINIMUM_ELEMENT_SIZE = 16

        _REGULAR_EXPRESSION_FLAGS = (
            (0x40, "d"),
            (0x02, "g"),
            (0x01, "i"),
            (0x04, "m"),
            (0x20, "s"),
            (0x10, "u"),
            (0x80, "v"),
            (0x08, "y"),
        )

        # Size of an element per type of typed array.
        _TYPED_ARRAY_ELEMENT_SIZES = (1, 1, 2, 2, 4, 4, 4, 8, 1, 8, 8, 2)

        def __init__(self, decoder):
            """Initializes a structured clone decoder.

            Args:
              decoder (StreamDecoder): stream decoder.
            """
            super().__init__(decoder)
            # Number of elements that the arrays in the value can have in total.
            self._number_of_available_elements = (
                self._MAXIMUM_NUMBER_OF_EMPTY_ELEMENTS
                + decoder.NumRemainingBytes() // self._MINIMUM_ELEMENT_SIZE
            )

        def _DecodeBigInt(self, data):
            """Decodes a BigInt.

            Args:
              data (int): sign, in the most significant bit, and number of 64-bit
                  digits.

            Returns:
              int: decoded BigInt.
            """
            # The digits contain the absolute value.
            value = super()._DecodeBigInt(data & 0x7FFFFFFF)
            return -value if data & 0x80000000 else value

        def _DecodeBlobOrFile(self, tag, index):
            """Decodes a Blob or File.

            Args:
              tag (int): tag.
              index (int): index of the file.

            Returns:
              Blob: decoded Blob or File.
            """
            clone_tags = dfindexeddb_definitions.StructuredCloneTags

            value = super()._DecodeBlobOrFile(tag, index)

            if tag == clone_tags.FILE_WITHOUT_LASTMODIFIEDDATE:
                value.last_modified = None
            elif tag == clone_tags.FILE and value.last_modified > 0x7FFFFFFFFFFFFFFF:
                value.last_modified -= 0x10000000000000000

            return value

        def _DecodeDate(self):
            """Decodes a Date.

            Returns:
              datetime.datetime|FirefoxJavaScriptDate: decoded Date.

            Raises:
              ParserError: if the Date cannot be decoded.
            """
            self._DecodeTagAndData()
            _, timestamp = self.decoder.DecodeDouble()

            if abs(timestamp) > 8.64e15:
                raise dfindexeddb_errors.ParserError("Unsupported Date")

            try:
                value = datetime.datetime(
                    1970, 1, 1, tzinfo=datetime.timezone.utc
                ) + datetime.timedelta(milliseconds=timestamp)
            except (OverflowError, ValueError):
                value = FirefoxJavaScriptDate(timestamp)

            self.all_objects.append(value)
            return value

        def _DecodeRegexp(self, flags):
            """Decodes a regular expression.

            Args:
              flags (int): flags.

            Returns:
              RegExp: decoded regular expression.
            """
            value = super()._DecodeRegexp(flags)
            value.flags = "".join(
                [
                    character
                    for flag, character in self._REGULAR_EXPRESSION_FLAGS
                    if flags & flag
                ]
            )
            return value

        def _DecodeString(self, data):
            """Decodes a string.

            Args:
              data (int): encoding, in the most significant bit, and number of
                  characters.

            Returns:
              str: decoded string, which can contain unpaired surrogates.
            """
            if data & 0x80000000:
                return super()._DecodeString(data)

            _, encoded_string = self.decoder.ReadBytes(data * 2)
            return encoded_string.decode("utf-16-le", "surrogatepass")

        def _DecodeStructuredCloneTypes(self, tag, data):
            """Decodes an object that is not a JavaScript built-in object.

            Args:
              tag (int): tag.
              data (int): data of the tag.

            Returns:
              object: decoded object.

            Raises:
              ParserError: if the object cannot be decoded.
            """
            number_of_objects = len(self.all_objects)

            if tag == dfindexeddb_definitions.StructuredCloneTags.FILELIST:
                value = dfindexeddb_gecko.FileList()
                for _ in range(data):
                    file_tag, index = self._DecodeTagAndData()
                    if file_tag != dfindexeddb_definitions.StructuredCloneTags.FILE:
                        raise dfindexeddb_errors.ParserError(
                            f"Unsupported tag in FileList: 0x{file_tag:08x}"
                        )
                    value.files.append(self._DecodeBlobOrFile(file_tag, index))

            elif tag == dfindexeddb_definitions.StructuredCloneTags.URLSEARCHPARAMS:
                value = dfindexeddb_gecko.URLSearchParams()
                number_of_parameters, _ = self._DecodeTagAndData()
                for _ in range(number_of_parameters):
                    name = self._DecodeUTF16String()
                    value.params.append((name, self._DecodeUTF16String()))

            elif tag == dfindexeddb_definitions.StructuredCloneTags.WASM_MODULE:
                value = dfindexeddb_gecko.WasmModule(*self._DecodeTagAndData())

            else:
                value = super()._DecodeStructuredCloneTypes(tag, data)

            # Back references refer to the index of the object.
            if len(self.all_objects) == number_of_objects:
                self.all_objects.append(value)

            return value

        def _DecodeTypedArray(self, array_type, number_elements, is_version1=False):
            """Decodes a typed array.

            Args:
              array_type (int): type of the typed array.
              number_elements (int): number of elements.
              is_version1 (Optional[bool]): True if the typed array is stored in
                  the version 1 format, which is not supported.

            Returns:
              memoryview: data of the elements in the buffer of the typed array.

            Raises:
              ParserError: if the typed array cannot be decoded.
            """
            if is_version1 or array_type >= len(self._TYPED_ARRAY_ELEMENT_SIZES):
                raise dfindexeddb_errors.ParserError(
                    f"Unsupported typed array type: 0x{array_type:x}"
                )

            element_size = self._TYPED_ARRAY_ELEMENT_SIZES[array_type]

            object_index = len(self.all_objects)
            self.all_objects.append(None)

            array_buffer = self._StartRead()
            _, byte_offset = self.decoder.DecodeUint64()

            if not isinstance(array_buffer, (bytes, bytearray)):
                raise dfindexeddb_errors.ParserError("Unsupported typed array buffer")

            # The number of elements is -1 if it depends on the size of the buffer.
            if number_elements == 0xFFFFFFFFFFFFFFFF:
                number_elements = max(0, len(array_buffer) - byte_offset)
                number_elements //= element_size

            end_offset = byte_offset + (number_elements * element_size)
            if end_offset > len(array_buffer):
                raise dfindexeddb_errors.ParserError(
                    "Typed array exceeds the size of its buffer"
                )

            # Multiple typed arrays can use the same buffer, hence do not copy it.
            value = memoryview(array_buffer)[byte_offset:end_offset]
            self.all_objects[object_index] = value
            return value

        def _DecodeUTF16String(self):
            """Decodes a UTF-16 string that is preceded by its number of characters.

            Returns:
              str: decoded string.
            """
            number_of_characters, _ = self._DecodeTagAndData()
            _, encoded_string = self.decoder.ReadBytes(number_of_characters * 2)
            self._ReadPadding()
            return encoded_string.decode("utf-16-le")

        @classmethod
        def _GetUncompressedSize(cls, compressed_data):
            """Retrieves the uncompressed size from the start of Snappy data.

            Args:
              compressed_data (bytes): Snappy compressed data.

            Returns:
              int: uncompressed size.

            Raises:
              ParserError: if the uncompressed size is missing or incomplete.
            """
            uncompressed_size = 0
            for index, value in enumerate(compressed_data[:5]):
                uncompressed_size |= (value & 0x7F) << (7 * index)
                if not value & 0x80:
                    return uncompressed_size

            raise dfindexeddb_errors.ParserError("Unsupported uncompressed size")

        def _ReadBlobString(self):
            """Reads a string of a Blob or File.

            Returns:
              str: string.
            """
            value = super()._ReadBlobString()
            self._ReadPadding()
            return value

        def _ReadPadding(self):
            """Reads the padding up to the next 64-bit boundary."""
            padding_size = -self.decoder.stream.tell() % 8
            if padding_size:
                self.decoder.ReadBytes(padding_size)

        def _StartRead(self):
            """Reads the start of a serialized value.

            Returns:
              object: decoded JavaScript value.

            Raises:
              ParserError: if the value cannot be decoded.
            """
            object_index = len(self.all_objects)

            tag, data = self._PeekTagAndData()
            if tag == dfindexeddb_definitions.StructuredDataType.DATE_OBJECT:
                return self._DecodeDate()

            if tag == dfindexeddb_definitions.StructuredDataType.ARRAY_OBJECT:
                self._number_of_available_elements -= data
                if self._number_of_available_elements < 0:
                    raise dfindexeddb_errors.ParserError(
                        "Array length exceeds the supported maximum"
                    )

            value = super()._StartRead()

            if tag == dfindexeddb_definitions.StructuredDataType.INT32:
                if value > 0x7FFFFFFF:
                    value -= 0x100000000

            elif tag == dfindexeddb_definitions.StructuredDataType.ARRAY_OBJECT:
                self._object_stack[-1] = FirefoxJavaScriptArrayElements(value)

            elif tag == dfindexeddb_definitions.StructuredDataType.MAP_OBJECT:
                value = FirefoxJavaScriptMap()
                self.all_objects[-1] = value
                self._object_stack[-1] = value

            elif tag == dfindexeddb_definitions.StructuredDataType.SET_OBJECT:
                value.values = FirefoxJavaScriptSetValues()

            elif (
                tag == dfindexeddb_definitions.StructuredDataType.TYPED_ARRAY_OBJECT_V2
            ):
                value = self.all_objects[object_index]

            return value

        def DecodeValue(self):
            """Decodes a serialized JavaScript value.

            Returns:
              object: decoded JavaScript value.

            Raises:
              ParserError: if the value cannot be decoded.
            """
            value = super().DecodeValue()

            # Firefox does not support data after the value either.
            if self.decoder.NumRemainingBytes():
                raise dfindexeddb_errors.ParserError("Unsupported data after value")

            return value

        @classmethod
        def FromBytes(cls, raw_data, base_offset=0):
            """Decodes a Snappy compressed serialized JavaScript value.

            Args:
              raw_data (bytes): compressed data.
              base_offset (Optional[int]): base offset.

            Returns:
              object: decoded JavaScript value.

            Raises:
              ParserError: if the value cannot be decoded.
            """
            frame_header = dfindexeddb_definitions.FRAME_HEADER
            if not raw_data.startswith(frame_header):
                uncompressed_size = cls._GetUncompressedSize(raw_data)
            else:
                uncompressed_size = 0
                data_offset = len(frame_header)
                while data_offset < len(raw_data):
                    # The block size includes the checksum of 4 bytes.
                    block_size = int.from_bytes(
                        raw_data[data_offset + 1 : data_offset + 4], "little"
                    )
                    end_offset = data_offset + 4 + block_size
                    block_data = raw_data[data_offset + 8 : end_offset]
                    if raw_data[data_offset]:
                        uncompressed_size += len(block_data)
                    else:
                        uncompressed_size += cls._GetUncompressedSize(block_data)

                    data_offset = end_offset

            if uncompressed_size > cls._MAXIMUM_UNCOMPRESSED_SIZE:
                raise dfindexeddb_errors.ParserError(
                    "Uncompressed size exceeds the supported maximum"
                )

            return super().FromBytes(raw_data, base_offset=base_offset)

else:
    FirefoxKeyDecoder = None
    FirefoxStructuredCloneDecoder = None


class FirefoxIndexedDBRecordEventData(events.EventData):
    """Firefox IndexedDB record event data.

    Attributes:
      database_name (str): name of the IndexedDB database.
      is_external_value (bool): True if the value of the record is stored in
          an external file instead of in the database.
      javascript_dates (list[dfdatetime.DateTimeValues]): dates and times of
          the JavaScript Date objects stored in the key or value of the record.
      key (str): key of the record or the hexadecimal representation of
          the encoded key, such as "0x20c33eb208c2dc", if it cannot be decoded.
      object_store_name (str): name of the object store that contains the
          record.
      origin (str): origin, such as the URL of a web site, that owns the
          IndexedDB database.
      query (str): SQL query that was used to obtain the event data.
      value (str): value of the record.
    """

    DATA_TYPE = "firefox:indexeddb:record"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.database_name = None
        self.is_external_value = None
        self.javascript_dates = None
        self.key = None
        self.object_store_name = None
        self.origin = None
        self.query = None
        self.value = None


class FirefoxIndexedDBPlugin(interface.SQLitePlugin):
    """SQLite parser plugin for Mozilla Firefox IndexedDB database files.

    The Mozilla Firefox IndexedDB database files are typically stored in:
    storage/default/<origin>/idb/<identifier><name>.sqlite

    The keys and values of the records are decoded with dfindexeddb.
    """

    NAME = "firefox_indexeddb"
    DATA_FORMAT = "Mozilla Firefox IndexedDB SQLite database (idb/*.sqlite) file"

    REQUIRED_STRUCTURE = {
        "database": frozenset(
            ["last_analyze_time", "last_vacuum_time", "name", "origin", "version"]
        ),
        "object_data": frozenset(
            ["data", "file_ids", "index_data_values", "key", "object_store_id"]
        ),
        "object_store": frozenset(["auto_increment", "id", "key_path", "name"]),
    }

    QUERIES = [
        (
            (
                "SELECT database.name AS database_name, database.origin AS origin, "
                "object_store.name AS object_store_name, object_data.key AS key, "
                "object_data.data AS data FROM object_data JOIN object_store ON "
                "object_data.object_store_id = object_store.id JOIN database"
            ),
            "ParseRecordRow",
        )
    ]

    SCHEMAS = [
        {
            "database": (
                "CREATE TABLE database( name TEXT PRIMARY KEY, origin TEXT NOT "
                "NULL, version INTEGER NOT NULL DEFAULT 0, last_vacuum_time INTEGER "
                "NOT NULL DEFAULT 0, last_analyze_time INTEGER NOT NULL DEFAULT 0, "
                "last_vacuum_size INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID"
            ),
            "file": (
                "CREATE TABLE file (id INTEGER PRIMARY KEY, refcount INTEGER NOT "
                "NULL)"
            ),
            "index_data": (
                "CREATE TABLE index_data( index_id INTEGER NOT NULL, value BLOB NOT "
                "NULL, object_data_key BLOB NOT NULL, object_store_id INTEGER NOT "
                "NULL, value_locale BLOB, PRIMARY KEY (index_id, value, "
                "object_data_key), FOREIGN KEY (index_id) REFERENCES "
                "object_store_index(id) , FOREIGN KEY (object_store_id, "
                "object_data_key) REFERENCES object_data(object_store_id, key) ) "
                "WITHOUT ROWID"
            ),
            "object_data": (
                "CREATE TABLE object_data( object_store_id INTEGER NOT NULL, key "
                "BLOB NOT NULL, index_data_values BLOB DEFAULT NULL, file_ids TEXT, "
                "data BLOB NOT NULL, PRIMARY KEY (object_store_id, key), FOREIGN "
                "KEY (object_store_id) REFERENCES object_store(id) ) WITHOUT ROWID"
            ),
            "object_store": (
                "CREATE TABLE object_store( id INTEGER PRIMARY KEY, auto_increment "
                "INTEGER NOT NULL DEFAULT 0, name TEXT NOT NULL, key_path TEXT)"
            ),
            "object_store_index": (
                "CREATE TABLE object_store_index( id INTEGER PRIMARY KEY, "
                "object_store_id INTEGER NOT NULL, name TEXT NOT NULL, key_path "
                "TEXT NOT NULL, unique_index INTEGER NOT NULL, multientry INTEGER "
                "NOT NULL, locale TEXT, is_auto_locale BOOLEAN NOT NULL, FOREIGN "
                "KEY (object_store_id) REFERENCES object_store(id) )"
            ),
            "unique_index_data": (
                "CREATE TABLE unique_index_data( index_id INTEGER NOT NULL, value "
                "BLOB NOT NULL, object_store_id INTEGER NOT NULL, object_data_key "
                "BLOB NOT NULL, value_locale BLOB, PRIMARY KEY (index_id, value), "
                "FOREIGN KEY (index_id) REFERENCES object_store_index(id) , "
                "FOREIGN KEY (object_store_id, object_data_key) REFERENCES "
                "object_data(object_store_id, key) ) WITHOUT ROWID"
            ),
        }
    ]

    # Maximum depth of nested JavaScript values that is formatted.
    _MAXIMUM_DEPTH = 32

    # Maximum number of characters of a formatted key or value.
    _MAXIMUM_STRING_LENGTH = 1024

    def _DecodeJavaScriptValue(self, decoder_class, encoded_data, javascript_dates):
        """Decodes an encoded JavaScript value and formats it as a string.

        Args:
          decoder_class (type): dfindexeddb class to decode the data.
          encoded_data (bytes): encoded JavaScript value.
          javascript_dates (list[datetime.datetime]): JavaScript Date values
              found in the value.

        Returns:
          str: formatted JavaScript value.

        Raises:
          ParseError: if the JavaScript value cannot be decoded.
        """
        try:
            value = decoder_class.FromBytes(encoded_data)
            return self._FormatJavaScriptValue(value, javascript_dates, set())

        except (
            dfindexeddb_errors.DecoderError,
            dfindexeddb_errors.ParserError,
            IndexError,
            NotImplementedError,
            OSError,
            OverflowError,
            RecursionError,
            TypeError,
            ValueError,
            struct.error,
        ) as exception:
            raise errors.ParseError(exception)

    def _FormatJavaScriptItems(self, items, javascript_dates, visited, depth):
        """Formats keys and values of a decoded JavaScript value.

        Args:
          items (iterator[tuple[object, object]]): keys and values.
          javascript_dates (list[datetime.datetime]): JavaScript Date values
              found in the value.
          visited (set[int]): identifiers of the objects that have been
              formatted.
          depth (int): depth of the keys and values in the nested JavaScript
              values.

        Yields:
          str: formatted key and value.
        """
        for key, value in items:
            formatted_key = self._FormatJavaScriptValue(
                key, javascript_dates, visited, depth
            )
            formatted_value = self._FormatJavaScriptValue(
                value, javascript_dates, visited, depth
            )
            yield f"{formatted_key:s}: {formatted_value:s}"

    def _FormatJavaScriptValue(self, value, javascript_dates, visited, depth=0):
        """Formats a decoded JavaScript value as a string.

        Objects that are referenced more than once, such as circular references,
        are only formatted the first time they are encountered.

        Args:
          value (object): decoded JavaScript value.
          javascript_dates (list[datetime.datetime]): JavaScript Date values
              found in the value.
          visited (set[int]): identifiers of the objects that have been
              formatted.
          depth (Optional[int]): depth of the value in the nested JavaScript
              values.

        Returns:
          str: formatted JavaScript value.
        """
        if depth > self._MAXIMUM_DEPTH:
            return "..."

        if value is None or isinstance(value, dfindexeddb_types.Null):
            return "null"

        if isinstance(value, dfindexeddb_types.Undefined):
            return "undefined"

        if isinstance(value, bool):
            return "true" if value else "false"

        if isinstance(value, float):
            if math.isnan(value):
                return "NaN"

            if math.isinf(value):
                return "Infinity" if value > 0 else "-Infinity"

            if value.is_integer():
                return f"{value:.0f}"

        if isinstance(value, (float, int)):
            return f"{value!s}"

        if isinstance(value, str):
            # Only format the part of the string that can be in the event data.
            value = value[: self._MAXIMUM_STRING_LENGTH]

            # Escape surrogates that are not part of a pair, which cannot be encoded.
            json_string = json.dumps(value, ensure_ascii=False)
            return json_string.encode("utf-8", "backslashreplace").decode("utf-8")

        if isinstance(value, (bytes, bytearray, memoryview)):
            return f"<{len(value):d} bytes>"

        if isinstance(value, datetime.datetime):
            if value.tzinfo:
                value = value.astimezone(datetime.timezone.utc)

            # A JavaScript Date has a precision of milliseconds, a difference is due to
            # the floating-point conversion.
            value += datetime.timedelta(microseconds=500)
            value = value.replace(microsecond=value.microsecond // 1000 * 1000)

            javascript_dates.append(value)
            iso8601_string = value.replace(tzinfo=None).isoformat(
                timespec="milliseconds"
            )
            return f"{iso8601_string:s}Z"

        if isinstance(value, FirefoxJavaScriptDate):
            if math.isnan(value.timestamp):
                return "Invalid Date"

            return f"Date({value.timestamp:.0f})"

        if id(value) in visited:
            return "<object reference>"

        visited.add(id(value))

        if isinstance(value, dfindexeddb_types.JSArray):
            # An element without a value is None, where null is of type Null.
            formatted_elements = (
                (
                    "<empty>"
                    if element_value is None
                    else self._FormatJavaScriptValue(
                        element_value, javascript_dates, visited, depth + 1
                    )
                )
                for element_value in value.values
            )
            formatted_properties = self._FormatJavaScriptItems(
                value.properties.items(), javascript_dates, visited, depth + 1
            )
            formatted_values = self._JoinFormattedValues(
                itertools.chain(formatted_elements, formatted_properties)
            )
            return f"[{formatted_values:s}]"

        if isinstance(value, dfindexeddb_types.JSSet):
            value = value.values

        if isinstance(value, (dict, FirefoxJavaScriptMap)):
            items = value.items() if isinstance(value, dict) else value.items

            formatted_values = self._JoinFormattedValues(
                self._FormatJavaScriptItems(items, javascript_dates, visited, depth + 1)
            )
            return f"{{{formatted_values:s}}}"

        if isinstance(value, (list, tuple)):
            formatted_values = self._JoinFormattedValues(
                self._FormatJavaScriptValue(
                    element_value, javascript_dates, visited, depth + 1
                )
                for element_value in value
            )
            return f"[{formatted_values:s}]"

        if dataclasses.is_dataclass(value):
            formatted_values = []
            for field in dataclasses.fields(value):
                formatted_value = self._FormatJavaScriptValue(
                    getattr(value, field.name, None),
                    javascript_dates,
                    visited,
                    depth + 1,
                )
                formatted_values.append(f"{field.name:s}: {formatted_value:s}")

            formatted_values = ", ".join(formatted_values)
            return f"{type(value).__name__:s}({formatted_values:s})"

        return f"<{type(value).__name__:s}>"

    def _GetDateTimeValue(self, javascript_date):
        """Retrieves a date and time value from a JavaScript Date value.

        Args:
          javascript_date (datetime.datetime): JavaScript Date value.

        Returns:
          dfdatetime.TimeElementsInMicroseconds: date and time value.
        """
        date_time = dfdatetime_time_elements.TimeElementsInMicroseconds()
        date_time.CopyFromDatetime(javascript_date)
        return date_time

    def _JoinFormattedValues(self, formatted_values):
        """Joins formatted values.

        Args:
          formatted_values (iterator[str]): formatted values. Note that all values
              are read, since formatting a value also collects its dates.

        Returns:
          str: formatted values up to the first one that exceeds the maximum string
              length, separated by a comma.
        """
        joined_values = []
        joined_length = 0
        for formatted_value in formatted_values:
            if joined_length <= self._MAXIMUM_STRING_LENGTH + 2:
                joined_values.append(formatted_value)
                joined_length += len(formatted_value) + 2

        return ", ".join(joined_values)

    def _TruncateString(self, string):
        """Truncates a string to the maximum string length.

        Args:
          string (str): string.

        Returns:
          str: truncated string.
        """
        if len(string) > self._MAXIMUM_STRING_LENGTH:
            string = string[: self._MAXIMUM_STRING_LENGTH - 3] + "..."

        return string

    def ParseRecordRow(self, parser_mediator, query, row, **unused_kwargs):
        """Parses a record row.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          query (str): query that created the row.
          row (sqlite3.Row): row.
        """
        query_hash = hash(query)

        object_store_name = self._GetRowValue(query_hash, row, "object_store_name")

        javascript_dates = []

        encoded_key = self._GetRowValue(query_hash, row, "key")
        if not isinstance(encoded_key, bytes):
            parser_mediator.ProduceWarning(
                f"unsupported key of record in object store: {object_store_name!s}"
            )
            return

        try:
            key = self._DecodeJavaScriptValue(
                FirefoxKeyDecoder, encoded_key, javascript_dates
            )
        except errors.ParseError as exception:
            parser_mediator.ProduceWarning(
                f"unable to decode key of record in object store: "
                f"{object_store_name!s} with error: {exception!s}"
            )
            key = f"0x{encoded_key.hex():s}"

        key = self._TruncateString(key)

        encoded_value = self._GetRowValue(query_hash, row, "data")

        # Firefox stores a large value in an external file, in which case the data
        # is an integer that refers to the file.
        is_external_value = isinstance(encoded_value, int)

        value = None
        if not is_external_value:
            if not isinstance(encoded_value, bytes):
                encoded_value = b""

            try:
                value = self._DecodeJavaScriptValue(
                    FirefoxStructuredCloneDecoder, encoded_value, javascript_dates
                )
            except errors.ParseError as exception:
                parser_mediator.ProduceWarning(
                    f"unable to decode value of record with key: {key:s} in object "
                    f"store: {object_store_name!s} with error: {exception!s}"
                )

        event_data = FirefoxIndexedDBRecordEventData()
        event_data.database_name = self._GetRowValue(query_hash, row, "database_name")
        event_data.is_external_value = is_external_value
        event_data.javascript_dates = [
            self._GetDateTimeValue(javascript_date)
            for javascript_date in javascript_dates
        ] or None
        event_data.key = key
        event_data.object_store_name = object_store_name
        event_data.origin = self._GetRowValue(query_hash, row, "origin")
        event_data.query = query

        if value is not None:
            event_data.value = self._TruncateString(value)

        parser_mediator.ProduceEventData(event_data)


# The plugin is only registered if dfindexeddb is available.
if dfindexeddb_gecko:
    sqlite.SQLiteParser.RegisterPlugin(FirefoxIndexedDBPlugin)
