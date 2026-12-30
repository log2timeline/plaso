#!/usr/bin/env python3
"""Tests for the Mozilla Firefox IndexedDB database plugin."""

import datetime
import io
import sqlite3
import struct
import unittest

from plaso.lib import errors
from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import sqlite
from plaso.parsers.sqlite_plugins import firefox_indexeddb

from tests.parsers.sqlite_plugins import test_lib


class FirefoxIndexedDBTestPlugin(firefox_indexeddb.FirefoxIndexedDBPlugin):
    """Firefox IndexedDB plugin with a larger maximum string length for testing."""

    _MAXIMUM_STRING_LENGTH = 50000


@unittest.skipIf(
    firefox_indexeddb.dfindexeddb_gecko is None, "missing dfindexeddb support"
)
class FirefoxIndexedDBPluginTest(test_lib.SQLitePluginTestCase):
    """Tests for the Mozilla Firefox IndexedDB database plugin."""

    # pylint: disable=protected-access

    def _CreateEncodedValue(self, *pairs):
        """Creates an encoded value.

        Args:
          pairs (tuple[int, int]): tag and data of the structured clone data after
              the header.

        Returns:
          str: hexadecimal representation of the encoded value.
        """
        value_data = b"".join(
            [struct.pack("<II", data, tag) for tag, data in ((0xFFF10000, 0), *pairs)]
        )
        # Snappy data that consists of the uncompressed size, stored as 3 groups of 7
        # bits, and a single literal of up to 65536 bytes.
        value_data_size = len(value_data)
        snappy_header = struct.pack(
            "<BBBBH",
            0x80 | (value_data_size & 0x7F),
            0x80 | ((value_data_size >> 7) & 0x7F),
            value_data_size >> 14,
            0xF4,
            value_data_size - 1,
        )
        return (snappy_header + value_data).hex()

    def _ParseRecordRow(self, encoded_key, encoded_value):
        """Parses a row of a record.

        Args:
          encoded_key (int|str): hexadecimal representation of the encoded key or
              an integer to test an unsupported key.
          encoded_value (float|int|str): identifier of an external file,
              the hexadecimal representation of the encoded value or
              a floating-point number to test an unsupported value.

        Returns:
          FakeStorageWriter: storage writer.
        """
        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()

        storage_writer = self._CreateStorageWriter()

        parser_mediator = parsers_mediator.ParserMediator()
        parser_mediator.SetStorageWriter(storage_writer)

        if isinstance(encoded_key, str):
            encoded_key = f"X'{encoded_key:s}'"

        if isinstance(encoded_value, str):
            encoded_value = f"X'{encoded_value:s}'"

        query = (
            f"SELECT 'testdb' AS database_name, 'http://127.0.0.1' AS origin, "
            f"'notes' AS object_store_name, {encoded_key!s} AS key, "
            f"{encoded_value!s} AS data"
        )

        database = sqlite3.connect(":memory:")
        try:
            database.row_factory = sqlite3.Row
            row = database.execute(query).fetchone()

            plugin.ParseRecordRow(parser_mediator, query, row)
        finally:
            database.close()

        return storage_writer

    def testCheckRequiredTablesAndColumns(self):
        """Tests the CheckRequiredTablesAndColumns function."""
        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()

        _, database = self._OpenDatabaseFile(["firefox", "indexeddb.sqlite"])
        try:
            result = plugin.CheckRequiredTablesAndColumns(database)
            self.assertTrue(result)

            result = plugin.CheckSchema(database)
            self.assertTrue(result)
        finally:
            database.Close()

        for path_segments in (
            ["chrome", "History"],
            ["firefox", "firefox_10_cookies.sqlite"],
            ["firefox", "places.sqlite"],
            ["safari", "History.db"],
        ):
            _, database = self._OpenDatabaseFile(path_segments)
            try:
                result = plugin.CheckRequiredTablesAndColumns(database)
                self.assertFalse(result)
            finally:
                database.Close()

    def testDecodeTypedArraysWithSameBuffer(self):
        """Tests that typed arrays with the same buffer do not copy the buffer."""
        # An array with Uint8Array values of 4096 - index bytes. The first contains
        # the buffer and the others a reference to it.
        pairs = [(0xFFF10000, 0), (0xFFFF0007, 100)]
        for index in range(100):
            pairs.extend([(0xFFFF0003, index), (0xFFFF0020, 1), (0, 4096 - index)])
            if index == 0:
                pairs.extend([(0xFFFF001F, 0), (0, 4096), *([(0, 0)] * 512)])
            else:
                pairs.append((0xFFFF000D, 2))
            pairs.append((0, index))
        pairs.append((0xFFFF0013, 0))

        value_data = b"".join([struct.pack("<II", data, tag) for tag, data in pairs])
        value = firefox_indexeddb.FirefoxStructuredCloneDecoder.FromStream(
            io.BytesIO(value_data)
        )

        self.assertEqual(len(value.values), 100)

        array_buffer = value.values[0].obj
        self.assertEqual(len(array_buffer), 4096)
        for typed_array in value.values:
            self.assertIs(typed_array.obj, array_buffer)

        plugin = FirefoxIndexedDBTestPlugin()
        formatted_value = plugin._FormatJavaScriptValue(value, [], set())

        expected_formatted_value = ", ".join(
            [f"<{4096 - index:d} bytes>" for index in range(100)]
        )
        self.assertEqual(formatted_value, f"[{expected_formatted_value:s}]")

    def testDecodeWithArrayLength(self):
        """Tests the length of arrays that is supported."""

        class TestDecoder(firefox_indexeddb.FirefoxStructuredCloneDecoder):
            """Structured clone decoder with a smaller maximum for testing."""

            _MAXIMUM_NUMBER_OF_EMPTY_ELEMENTS = 8

        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()

        end_of_keys = (0xFFFF0013, 0)

        # Two arrays of 4 elements without a value, in an array of 2 elements.
        nested_arrays = [(0xFFFF0007, 2)]
        for index in range(2):
            nested_arrays.extend([(0xFFFF0003, index), (0xFFFF0007, 4), end_of_keys])
        nested_arrays.append(end_of_keys)

        # An array of which all 20 elements have a value.
        filled_array = [(0xFFFF0007, 20)]
        for index in range(20):
            filled_array.extend([(0xFFFF0003, index), (0xFFFF0003, 1)])
        filled_array.append(end_of_keys)

        empty_array = ", ".join(["<empty>"] * 4)
        for pairs, expected_value in (
            ([(0xFFFF0007, 4), end_of_keys], f"[{empty_array:s}]"),
            (nested_arrays, f"[[{empty_array:s}], [{empty_array:s}]]"),
            (filled_array, "[" + ", ".join(["1"] * 20) + "]"),
        ):
            encoded_value = bytes.fromhex(self._CreateEncodedValue(*pairs))
            value = plugin._DecodeJavaScriptValue(TestDecoder, encoded_value, [])
            self.assertEqual(value, expected_value)

        # Three arrays of 6 elements without a value, in an array of 3 elements.
        nested_arrays = [(0xFFFF0007, 3)]
        for index in range(3):
            nested_arrays.extend([(0xFFFF0003, index), (0xFFFF0007, 6), end_of_keys])
        nested_arrays.append(end_of_keys)

        for pairs in ([(0xFFFF0007, 20), end_of_keys], nested_arrays):
            encoded_value = bytes.fromhex(self._CreateEncodedValue(*pairs))
            with self.assertRaises(errors.ParseError):
                plugin._DecodeJavaScriptValue(TestDecoder, encoded_value, [])

    def testDecodeWithUncompressedSize(self):
        """Tests the uncompressed size of a value that is supported."""

        class TestDecoder(firefox_indexeddb.FirefoxStructuredCloneDecoder):
            """Structured clone decoder with a smaller maximum for testing."""

            _MAXIMUM_UNCOMPRESSED_SIZE = 32

        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()

        frame_header = b"\xff\x06\x00\x00sNaPpY"

        for number_of_values, expected_value in ((1, "[null]"), (2, None)):
            # A Set of null values, which is 32 bytes with 1 value and 40 with 2.
            pairs = [(0xFFFF0012, 0), *([(0xFFFF0000, 0)] * number_of_values)]
            pairs.append((0xFFFF0013, 0))
            compressed_data = bytes.fromhex(self._CreateEncodedValue(*pairs))

            # The same value in the framed format, as a compressed block of the header
            # and an uncompressed block of the Set.
            framed_data = [frame_header]
            for block_type, block_data in (
                (0, bytes.fromhex(self._CreateEncodedValue())),
                (1, compressed_data[14:]),
            ):
                block_header = struct.pack(
                    "<I", (len(block_data) + 4) << 8 | block_type
                )
                framed_data.extend([block_header, bytes(4), block_data])

            for encoded_value in (compressed_data, b"".join(framed_data)):
                if expected_value:
                    value = plugin._DecodeJavaScriptValue(
                        TestDecoder, encoded_value, []
                    )
                    self.assertEqual(value, expected_value)
                else:
                    with self.assertRaisesRegex(errors.ParseError, "Uncompressed size"):
                        plugin._DecodeJavaScriptValue(TestDecoder, encoded_value, [])

        # Data without a complete uncompressed size.
        for encoded_value in (b"", b"\x80", b"\xff" * 6, frame_header + bytes(4)):
            with self.assertRaisesRegex(
                errors.ParseError, "Unsupported uncompressed size"
            ):
                plugin._DecodeJavaScriptValue(TestDecoder, encoded_value, [])

    def testFormatJavaScriptValueWithDates(self):
        """Tests the _FormatJavaScriptValue function with datetime values."""
        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()

        time_zone = datetime.timezone(datetime.timedelta(hours=2))
        for tzinfo, expected_value in (
            (None, "2026-11-26T01:30:00.000Z"),
            (datetime.timezone.utc, "2026-11-26T01:30:00.000Z"),
            (time_zone, "2026-11-25T23:30:00.000Z"),
        ):
            value = datetime.datetime(2026, 11, 26, 1, 30, tzinfo=tzinfo)
            javascript_dates = []
            formatted_value = plugin._FormatJavaScriptValue(
                value, javascript_dates, set()
            )
            self.assertEqual(formatted_value, expected_value)

            date_time = plugin._GetDateTimeValue(javascript_dates[0])
            self.assertEqual(
                date_time.CopyToDateTimeString(),
                expected_value.replace("T", " ").replace("Z", "000"),
            )

    def testFormatJavaScriptValueWithLongValues(self):
        """Tests the _FormatJavaScriptValue function with long values."""
        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()

        date_time = datetime.datetime(2026, 11, 26, tzinfo=datetime.timezone.utc)

        for value in (
            ["A" * 5000] * 3 + [date_time],
            {"a": ["A" * 5000] * 3, "b": date_time},
            [["<", ["A" * 100] * 30], date_time],
        ):
            javascript_dates = []
            formatted_value = plugin._FormatJavaScriptValue(
                value, javascript_dates, set()
            )
            self.assertEqual(javascript_dates, [date_time])
            self.assertLess(len(formatted_value), 1200)

            # The part that is used does not depend on the maximum string length.
            other_plugin = FirefoxIndexedDBTestPlugin()
            other_formatted_value = other_plugin._FormatJavaScriptValue(
                value, [], set()
            )
            self.assertGreater(len(other_formatted_value), 3000)
            self.assertEqual(
                plugin._TruncateString(formatted_value),
                plugin._TruncateString(other_formatted_value),
            )

    def testParseRecordRowWithDates(self):
        """Tests the ParseRecordRow function with a Date next to unusual values."""
        for pairs, expected_value in (
            # An invalid Date.
            (
                [
                    (0xFFFF0007, 2),
                    (0xFFFF0003, 0),
                    (0xFFFF0005, 0),
                    (0x7FF80000, 0),
                    (0xFFFF0003, 1),
                    (0xFFFF0005, 0),
                    (0, 0),
                    (0xFFFF0013, 0),
                ],
                "[Invalid Date, 1970-01-01T00:00:00.000Z]",
            ),
            # A Date of the year 275760 and references to both Date values.
            (
                [
                    (0xFFFF0007, 4),
                    (0xFFFF0003, 0),
                    (0xFFFF0005, 0),
                    (0x433EB208, 0xC2DC0000),
                    (0xFFFF0003, 1),
                    (0xFFFF0005, 0),
                    (0, 0),
                    (0xFFFF0003, 2),
                    (0xFFFF000D, 1),
                    (0xFFFF0003, 3),
                    (0xFFFF000D, 2),
                    (0xFFFF0013, 0),
                ],
                (
                    "[Date(8640000000000000), 1970-01-01T00:00:00.000Z, "
                    "Date(8640000000000000), 1970-01-01T00:00:00.000Z]"
                ),
            ),
            # A string that ends with an unpaired surrogate.
            (
                [
                    (0xFFFF0007, 2),
                    (0xFFFF0003, 0),
                    (0xFFFF0004, 2),
                    (0, 0xD83D0061),
                    (0xFFFF0003, 1),
                    (0xFFFF0005, 0),
                    (0, 0),
                    (0xFFFF0013, 0),
                ],
                '["a\\ud83d", 1970-01-01T00:00:00.000Z]',
            ),
            # An array with a named property.
            (
                [
                    (0xFFFF0007, 1),
                    (0xFFFF0003, 0),
                    (0xFFFF0005, 0),
                    (0, 0),
                    (0xFFFF0004, 0x80000005),
                    (0x78, 0x65646E69),
                    (0xFFFF0003, 3),
                    (0xFFFF0013, 0),
                ],
                '[1970-01-01T00:00:00.000Z, "index": 3]',
            ),
        ):
            encoded_value = self._CreateEncodedValue(*pairs)
            storage_writer = self._ParseRecordRow("306c33", encoded_value)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            number_of_dates = expected_value.count("1970-01-01T00:00:00.000Z")
            expected_event_values = {
                "javascript_dates": ["1970-01-01T00:00:00.000000+00:00"]
                * number_of_dates,
                "value": expected_value,
            }

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, expected_event_values)

    def testParseRecordRowWithExternalValue(self):
        """Tests the ParseRecordRow function with a value in an external file."""
        for encoded_value in (0, 0x100000001):
            storage_writer = self._ParseRecordRow("306c33", encoded_value)

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 1)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            expected_event_values = {
                "data_type": "firefox:indexeddb:record",
                "is_external_value": True,
                "javascript_dates": None,
                "key": '"k2"',
                "value": None,
            }

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, expected_event_values)

    def testParseRecordRowWithKeys(self):
        """Tests the ParseRecordRow function with different types of keys."""
        for encoded_key, expected_key in (
            ("104008", "-1.5"),
            ("1080", "0"),
            ("100010", "-Infinity"),
            ("20c27a2174c357b0", "2026-11-26T10:00:00.123Z"),
            ("203d33be76e994", "0001-01-01T00:00:00.000Z"),
            ("20c2e9388cf9208f60", "9000-01-01T00:00:00.123Z"),
            ("30", '""'),
            ("3062800063", '"a\x7fb"'),
            ("30806a", '"\xe9"'),
            ("308082", '"\u0101"'),
            ("3083bb83bc83cf83c8", '"\u043a\u043b\u044e\u0447"'),
            ("30bfffd01fc0", '"\u407e\u407f"'),
            ("30d97940d9cb00e2a780", '"\u65e5\u672c\u8a9e"'),
            ("30ffffc0", '"\uffff"'),
            ("3062f60f40f7800063", '"a\U0001f600b"'),
            ("3062f60f40", '"a\\ud83d"'),
            ("30f7800063", '"\\ude00b"'),
            ("30e0", '"\u8000"'),
            ("4080", "<1 bytes>"),
            ("4001010101", "<4 bytes>"),
            ("50", "[]"),
            ("800030", '["", ""]'),
            (
                "80806a0010bff00000000000003083bb83bc83cf83c80040808001",
                '["\xe9", 1, "\u043a\u043b\u044e\u0447", <2 bytes>]',
            ),
            ("a030677070", '[[], "foo"]'),
            ("f0", "[[[]]]"),
            ("f030677070", '[[["foo"]]]'),
            (
                "f030806a0010bff00000000000000010c0000000000000000010c008",
                '[[["\xe9", 1], 2], 3]',
            ),
            ("f08062000010bff0", '[[[["a"], 1]]]'),
            # Nested arrays up to the maximum recursion depth.
            ("8000" + "f0" * 21, '["", ' + "[" * 32 + "..." + "]" * 33),
        ):
            encoded_value = self._CreateEncodedValue((0xFFFF0000, 0))
            storage_writer = self._ParseRecordRow(encoded_key, encoded_value)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, {"key": expected_key})

            # Ensure the key can be written as UTF-8.
            event_data.key.encode("utf-8")

    def testParseRecordRowWithMaximumDepth(self):
        """Tests the ParseRecordRow function with deeply nested arrays."""
        for number_of_arrays, expected_value in (
            (32, "[" * 32 + "1" + "]" * 32),
            (33, "[" * 33 + "..." + "]" * 33),
            (40, "[" * 33 + "..." + "]" * 33),
        ):
            pairs = [(0xFFFF0007, 1), (0xFFFF0003, 0)] * number_of_arrays
            pairs.append((0xFFFF0003, 1))
            pairs.extend([(0xFFFF0013, 0)] * number_of_arrays)

            encoded_value = self._CreateEncodedValue(*pairs)
            storage_writer = self._ParseRecordRow("306c33", encoded_value)

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, {"value": expected_value})

    def testParseRecordRowWithNumbers(self):
        """Tests the ParseRecordRow function with number values."""
        for pairs, expected_value in (
            # 32-bit integers.
            ([(0xFFFF0003, 0)], "0"),
            ([(0xFFFF0003, 0x7FFFFFFF)], "2147483647"),
            ([(0xFFFF0003, 0x80000000)], "-2147483648"),
            ([(0xFFFF0003, 0xFFFFFFFF)], "-1"),
            # The object: {"x": -1}
            (
                [
                    (0xFFFF0008, 0),
                    (0xFFFF0004, 0x80000001),
                    (0, 0x78),
                    (0xFFFF0003, 0xFFFFFFFF),
                    (0xFFFF0013, 0),
                ],
                '{"x": -1}',
            ),
            # The floating-point values 4294967295 and -1.5
            ([(0x41EFFFFF, 0xFFE00000)], "4294967295"),
            ([(0xBFF80000, 0)], "-1.5"),
            # BigInt values, of which the most significant bit of the data is the sign.
            ([(0xFFFF001D, 0)], "0"),
            ([(0xFFFF001D, 1), (0, 0xFFFFFFFF)], "4294967295"),
            ([(0xFFFF001D, 0x80000001), (0, 5)], "-5"),
            (
                [(0xFFFF001D, 0x80000001), (0xFFFFFFFF, 0xFFFFFFFF)],
                "-18446744073709551615",
            ),
            (
                [(0xFFFF001D, 0x80000002), (0, 0), (0, 1)],
                "-18446744073709551616",
            ),
            # BigInt objects.
            ([(0xFFFF001E, 1), (0, 5)], "5"),
            ([(0xFFFF001E, 0x80000001), (0, 5)], "-5"),
        ):
            encoded_value = self._CreateEncodedValue(*pairs)
            storage_writer = self._ParseRecordRow("306c33", encoded_value)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, {"value": expected_value})

    def testParseRecordRowWithInvalidKey(self):
        """Tests the ParseRecordRow function with a key that cannot be decoded."""
        test_file_path = self._GetTestFilePath(["firefox", "indexeddb.sqlite"])
        self._SkipIfPathNotExists(test_file_path)

        # Use the value of the record that contains a JavaScript Date.
        database = sqlite3.connect(test_file_path)
        try:
            query = "SELECT hex(data) FROM object_data ORDER BY key"
            (encoded_value,) = database.execute(query).fetchone()
        finally:
            database.close()

        # A Date key of the year 275760, which is not supported, and a value that cannot
        # be decoded.
        for value, expected_date_times, expected_value, expected_warnings in (
            (
                encoded_value,
                ["2026-11-26T10:00:00.000000+00:00"],
                '{"id": 1, "title": "hello", "created": 2026-11-26T10:00:00.000Z}',
                1,
            ),
            ("00", None, None, 2),
        ):
            storage_writer = self._ParseRecordRow("20c33eb208c2dc", value)

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 1)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, expected_warnings)

            expected_event_values = {
                "data_type": "firefox:indexeddb:record",
                "database_name": "testdb",
                "javascript_dates": expected_date_times,
                "key": "0x20c33eb208c2dc",
                "object_store_name": "notes",
                "origin": "http://127.0.0.1",
                "value": expected_value,
            }

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, expected_event_values)

    def testParseRecordRowWithInvalidValue(self):
        """Tests the ParseRecordRow function with a value that cannot be decoded."""
        storage_writer = self._ParseRecordRow("306c33", "00")

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        expected_event_values = {
            "data_type": "firefox:indexeddb:record",
            "database_name": "testdb",
            "javascript_dates": None,
            "key": '"k2"',
            "object_store_name": "notes",
            "origin": "http://127.0.0.1",
            "value": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseRecordRowWithReferences(self):
        """Tests the ParseRecordRow function with references to objects."""
        for pairs, expected_value in (
            # An object with itself as property "a".
            (
                [
                    (0xFFFF0008, 0),
                    (0xFFFF0004, 0x80000001),
                    (0, 0x61),
                    (0xFFFF000D, 0),
                    (0xFFFF0013, 0),
                ],
                '{"a": <object reference>}',
            ),
            # An array with an array that contains the first array.
            (
                [
                    (0xFFFF0007, 1),
                    (0xFFFF0003, 0),
                    (0xFFFF0007, 1),
                    (0xFFFF0003, 0),
                    (0xFFFF000D, 0),
                    (0xFFFF0013, 0),
                    (0xFFFF0013, 0),
                ],
                "[[<object reference>]]",
            ),
        ):
            encoded_value = self._CreateEncodedValue(*pairs)
            storage_writer = self._ParseRecordRow("306c33", encoded_value)

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, {"value": expected_value})

    def testParseRecordRowWithTruncatedValues(self):
        """Tests the ParseRecordRow function with a long key and value."""
        # The maximum length of 1024 includes the quotes.
        for string_length, expected_string in (
            (1022, '"' + "A" * 1022 + '"'),
            (1023, '"' + "A" * 1020 + "..."),
            (5000, '"' + "A" * 1020 + "..."),
        ):
            encoded_key = "30" + "42" * string_length

            encoded_string = b"A" * string_length
            encoded_string += b"\0" * (-string_length % 8)
            pairs = [(0xFFFF0004, 0x80000000 | string_length)]
            pairs.extend(
                (tag, data) for data, tag in struct.iter_unpack("<II", encoded_string)
            )
            encoded_value = self._CreateEncodedValue(*pairs)
            storage_writer = self._ParseRecordRow(encoded_key, encoded_value)

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            expected_event_values = {"key": expected_string, "value": expected_string}
            self.CheckEventData(event_data, expected_event_values)

    def testParseRecordRowWithUnsupportedKeys(self):
        """Tests the ParseRecordRow function with keys that are not supported."""
        encoded_value = self._CreateEncodedValue((0xFFFF0003, 1))

        for encoded_key, expected_number_of_event_data, expected_key in (
            # A key that is not binary data.
            (1, 0, None),
            # An empty key, a key of an unknown type and arrays with one.
            ("", 1, "0x"),
            ("05", 1, "0x05"),
            ("7005", 1, "0x7005"),
            ("8062000501", 1, "0x8062000501"),
            # Nested arrays that exceed the maximum recursion depth.
            ("d000" + "f0" * 21, 1, "0xd000" + "f0" * 21),
        ):
            storage_writer = self._ParseRecordRow(encoded_key, encoded_value)

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, expected_number_of_event_data)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 1)

            if expected_key:
                event_data = storage_writer.GetAttributeContainerByIndex(
                    "event_data", 0
                )
                self.CheckEventData(event_data, {"key": expected_key, "value": "1"})

    def testParseRecordRowWithUnsupportedValueType(self):
        """Tests the ParseRecordRow function with a value that is not binary data."""
        storage_writer = self._ParseRecordRow("306c33", 1.5)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        expected_event_values = {
            "is_external_value": False,
            "key": '"k2"',
            "value": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseRecordRowWithUnsupportedValues(self):
        """Tests the ParseRecordRow function with values that are not supported."""
        for pairs in (
            # A typed array in the version 1 format.
            [(0xFFFF0101, 0x8), (0, 0)],
            # A typed array of 16 bytes in the version 1 format.
            [(0xFFFF0101, 0x10), (0x40000000, 0x0), (0, 0)],
            # A typed array with more elements than its buffer.
            [(0xFFFF0020, 1), (0, 9), (0xFFFF001F, 0), (0, 8), (0, 0), (0, 0)],
            # A typed array with an offset after its buffer.
            [(0xFFFF0020, 1), (0, 0), (0xFFFF001F, 0), (0, 8), (0, 0), (0, 9)],
            # A typed array with a very large number of elements.
            [
                (0xFFFF0020, 1),
                (0xFFFFFFFF, 0xFFFFFFFE),
                (0xFFFF001F, 0),
                (0, 8),
                (0, 0),
                (0, 0),
            ],
            # A typed array with a very large offset.
            [
                (0xFFFF0020, 1),
                (0, 1),
                (0xFFFF001F, 0),
                (0, 8),
                (0, 0),
                (0xFFFFFFFF, 0xFFFFFFFF),
            ],
            # A typed array without a length and with an offset after its buffer.
            [
                (0xFFFF0020, 1),
                (0xFFFFFFFF, 0xFFFFFFFF),
                (0xFFFF001F, 0),
                (0, 8),
                (0, 0),
                (0, 9),
            ],
            # A typed array of which the buffer is a number.
            [(0xFFFF0020, 1), (0, 1), (0xFFFF0003, 1), (0, 0)],
            # A Date with a value that is not valid in JavaScript.
            [(0xFFFF0005, 0), (0x7FF00000, 0)],
            # Typed arrays with a typed array as buffer.
            [(0xFFFF0020, 1), (0, 1)] * 1000,
            # A DataView.
            [
                (0xFFFF0021, 0x0),
                (0, 3),
                (0xFFFF001F, 0x0),
                (0, 3),
                (0x0, 0x636261),
                (0, 0),
            ],
            # An Error.
            [
                (0xFFFF0022, 0x0),
                (0xFFFF0004, 0x80000001),
                (0x0, 0x6D),
                (0xFFFF0002, 0x0),
                (0xFFFF0004, 0x80000001),
                (0x0, 0x66),
                (0xFFFF0003, 0x1),
                (0xFFFF0003, 0x1),
                (0xFFFF0000, 0x0),
                (0xFFFF0000, 0x0),
                (0xFFFF0000, 0x0),
                (0xFFFF0013, 0x0),
            ],
            # A DOMRect.
            [
                (0xFFFF8010, 0x0),
                (0x3FF00000, 0x0),
                (0x40000000, 0x0),
                (0x40080000, 0x0),
                (0x40100000, 0x0),
            ],
            # A FileList with a Blob instead of a File.
            [(0xFFFF8003, 1), (0xFFFF8001, 0), (0, 3), (0, 0)],
            # A number followed by other data.
            [(0xFFFF0003, 0x1), (0xFFFF0003, 0x2)],
        ):
            encoded_value = self._CreateEncodedValue(*pairs)
            storage_writer = self._ParseRecordRow("306c33", encoded_value)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 1)

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, {"key": '"k2"', "value": None})

    def testParseRecordRowWithValues(self):
        """Tests the ParseRecordRow function with different types of values."""
        for pairs, expected_value in (
            # The number NaN.
            ([(0x7FF80000, 0x0)], "NaN"),
            # The number Infinity.
            ([(0x7FF00000, 0x0)], "Infinity"),
            # The number -Infinity.
            ([(0xFFF00000, 0x0)], "-Infinity"),
            # A Date of the year 999.
            ([(0xFFFF0005, 0x0), (0xC2BBDE57, 0x38580000)], "0999-01-01T00:00:00.000Z"),
            # A Date of the year 9000.
            ([(0xFFFF0005, 0x0), (0x42E9388C, 0xF9208F60)], "9000-01-01T00:00:00.123Z"),
            # The regular expression /a+/gi.
            (
                [(0xFFFF0006, 0x3), (0xFFFF0004, 0x80000002), (0x0, 0x2B61)],
                'RegExp(pattern: "a+", flags: "gi")',
            ),
            # An array of which the first element has no value.
            (
                [
                    (0xFFFF0007, 0x2),
                    (0xFFFF0003, 0x1),
                    (0xFFFF0003, 0x7),
                    (0xFFFF0013, 0x0),
                ],
                "[<empty>, 7]",
            ),
            # A Map with null as a key.
            (
                [
                    (0xFFFF0011, 0x0),
                    (0xFFFF0000, 0x0),
                    (0xFFFF0003, 0x1),
                    (0xFFFF0004, 0x80000001),
                    (0x0, 0x62),
                    (0xFFFF0003, 0x2),
                    (0xFFFF0013, 0x0),
                ],
                '{null: 1, "b": 2}',
            ),
            # A Map with 1 and true as keys.
            (
                [
                    (0xFFFF0011, 0x0),
                    (0xFFFF0003, 0x1),
                    (0xFFFF0004, 0x80000001),
                    (0x0, 0x61),
                    (0xFFFF0002, 0x1),
                    (0xFFFF0004, 0x80000001),
                    (0x0, 0x62),
                    (0xFFFF0013, 0x0),
                ],
                '{1: "a", true: "b"}',
            ),
            # A Map with an object as key.
            (
                [
                    (0xFFFF0011, 0x0),
                    (0xFFFF0008, 0x0),
                    (0xFFFF0003, 0x1),
                    (0xFFFF0004, 0x80000001),
                    (0x0, 0x61),
                    (0xFFFF0003, 0x2),
                    (0xFFFF0013, 0x0),
                    (0xFFFF0013, 0x0),
                ],
                '{{"a": 2}: 1}',
            ),
            # A Set of strings.
            (
                [
                    (0xFFFF0012, 0x0),
                    (0xFFFF0004, 0x80000001),
                    (0x0, 0x62),
                    (0xFFFF0004, 0x80000001),
                    (0x0, 0x61),
                    (0xFFFF0013, 0x0),
                ],
                '["b", "a"]',
            ),
            # A Set with 0, false, the BigInt 5 and 5.
            (
                [
                    (0xFFFF0012, 0x0),
                    (0xFFFF0003, 0x0),
                    (0xFFFF0002, 0x0),
                    (0xFFFF001D, 0x1),
                    (0, 5),
                    (0xFFFF0003, 0x5),
                    (0xFFFF0013, 0x0),
                ],
                "[0, false, 5, 5]",
            ),
            # A Set with null.
            (
                [
                    (0xFFFF0012, 0x0),
                    (0xFFFF0000, 0x0),
                    (0xFFFF0003, 0x1),
                    (0xFFFF0013, 0x0),
                ],
                "[null, 1]",
            ),
            # A Uint8Array of 2 bytes of a buffer.
            (
                [
                    (0xFFFF0020, 0x1),
                    (0, 2),
                    (0xFFFF001F, 0x0),
                    (0, 8),
                    (0x68676665, 0x64636261),
                    (0, 4),
                ],
                "<2 bytes>",
            ),
            # A Uint8Array of which the length depends on the buffer.
            (
                [
                    (0xFFFF0020, 0x1),
                    (0xFFFFFFFF, 0xFFFFFFFF),
                    (0xFFFF001F, 0x0),
                    (0, 8),
                    (0x68676665, 0x64636261),
                    (0, 2),
                ],
                "<6 bytes>",
            ),
            # A typed array in the version 2 format.
            (
                [(0xFFFF0010, 0x3), (0, 1), (0xFFFF0009, 0x3), (0x0, 0x636261), (0, 0)],
                "<3 bytes>",
            ),
            # Two typed arrays with the same buffer.
            (
                [
                    (0xFFFF0007, 0x2),
                    (0xFFFF0003, 0x0),
                    (0xFFFF0020, 0x1),
                    (0, 8),
                    (0xFFFF001F, 0x0),
                    (0, 8),
                    (0, 0),
                    (0, 0),
                    (0xFFFF0003, 0x1),
                    (0xFFFF0020, 0x1),
                    (0, 2),
                    (0xFFFF000D, 0x2),
                    (0, 0),
                    (0xFFFF0013, 0x0),
                ],
                "[<8 bytes>, <2 bytes>]",
            ),
            # An array with a Blob and 2 references to the same Date.
            (
                [
                    (0xFFFF0007, 0x3),
                    (0xFFFF0003, 0x0),
                    (0xFFFF8001, 0x0),
                    (0, 3),
                    (0, 0),
                    (0xFFFF0003, 0x1),
                    (0xFFFF0005, 0x0),
                    (0, 0),
                    (0xFFFF0003, 0x2),
                    (0xFFFF000D, 0x2),
                    (0xFFFF0013, 0x0),
                ],
                (
                    '[Blob(index: 0, size: 3, type: ""), '
                    "1970-01-01T00:00:00.000Z, 1970-01-01T00:00:00.000Z]"
                ),
            ),
            # A File.
            (
                [
                    (0xFFFF8005, 0x0),
                    (0, 3),
                    (0x0, 0xA),
                    (0x616C702F, 0x74786574),
                    (0x0, 0x6E69),
                    (0x1A2, 0x174C357B),
                    (0, 5),
                    (0x74, 0x78742E61),
                ],
                (
                    'File(index: 0, size: 3, type: "text/plain", name: "a.txt", '
                    "last_modified: 1795687200123)"
                ),
            ),
            # A File last modified before 1970.
            (
                [
                    (0xFFFF8005, 0x0),
                    (0, 3),
                    (0, 0),
                    (0xFFFFFFFF, 0xFFFFFFFB),
                    (0, 1),
                    (0x0, 0x61),
                ],
                'File(index: 0, size: 3, type: "", name: "a", last_modified: -5)',
            ),
            # A File without a last modified date.
            (
                [(0xFFFF8002, 0x0), (0, 3), (0, 0), (0, 1), (0x0, 0x61)],
                'File(index: 0, size: 3, type: "", name: "a", last_modified: null)',
            ),
            # A FileList.
            (
                [
                    (0xFFFF8003, 0x1),
                    (0xFFFF8005, 0x0),
                    (0, 3),
                    (0, 3),
                    (0x0, 0x622F61),
                    (0, 5),
                    (0, 1),
                    (0x0, 0x61),
                ],
                (
                    'FileList(files: [File(index: 0, size: 3, type: "a/b", name: '
                    '"a", last_modified: 5)])'
                ),
            ),
            # A MutableFile.
            (
                [(0xFFFF8004, 0x0), (0, 3), (0x0, 0x622F61), (0, 1), (0x0, 0x6E)],
                'MutableFile(name: "n", type: "a/b")',
            ),
            # A WebAssembly module.
            ([(0xFFFF8006, 0x0), (1, 2)], "WasmModule(unused1: 1, unused2: 2)"),
            # URL search parameters.
            (
                [
                    (0xFFFF8014, 0x0),
                    (2, 0),
                    (1, 0),
                    (0x0, 0x61),
                    (4, 0),
                    (0x447044E, 0x43B043A),
                    (2, 0),
                    (0x0, 0x630062),
                    (0, 0),
                ],
                (
                    'URLSearchParams(params: [["a", "\u043a\u043b\u044e\u0447"], '
                    '["bc", ""]])'
                ),
            ),
        ):
            encoded_value = self._CreateEncodedValue(*pairs)
            storage_writer = self._ParseRecordRow("306c33", encoded_value)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, {"value": expected_value})

    def testPluginRegistration(self):
        """Tests that the plugin is registered with the SQLite parser."""
        plugin_names = sqlite.SQLiteParser.GetPluginNames()
        self.assertIn("firefox_indexeddb", plugin_names)

    def testProcess(self):
        """Tests the Process function on a Firefox IndexedDB database."""
        plugin = firefox_indexeddb.FirefoxIndexedDBPlugin()
        storage_writer = self._ParseDatabaseFileWithPlugin(
            ["firefox", "indexeddb.sqlite"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "firefox:indexeddb:record",
            "database_name": "testdb",
            "is_external_value": False,
            "javascript_dates": ["2026-11-26T10:00:00.000000+00:00"],
            "key": "1",
            "object_store_name": "notes",
            "origin": "http://127.0.0.1:34591",
            "value": (
                '{"id": 1, "title": "hello", "created": 2026-11-26T10:00:00.000Z}'
            ),
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "firefox:indexeddb:record",
            "database_name": "testdb",
            "is_external_value": False,
            "javascript_dates": None,
            "key": '"k2"',
            "object_store_name": "notes",
            "origin": "http://127.0.0.1:34591",
            "value": (
                '{"id": "k2", "title": "world", "blob": Blob(index: 0, size: 3, '
                'type: "text/plain")}'
            ),
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
