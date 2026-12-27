#!/usr/bin/env python3
"""Tests for the Bencode file parser."""

import unittest

from plaso.lib import errors
from plaso.parsers import bencode_parser
from plaso.parsers import bencode_plugins  # pylint: disable=unused-import

from tests.parsers import test_lib


class BencodeTest(test_lib.ParserTestCase):
    """Tests for the Bencode file parser."""

    # pylint: disable=protected-access

    def testEnablePlugins(self):
        """Tests the EnablePlugins function."""
        parser = bencode_parser.BencodeParser()

        number_of_plugins = len(parser._plugin_classes)

        parser.EnablePlugins([])
        self.assertEqual(len(parser._plugins_per_name), 0)

        parser.EnablePlugins(parser.ALL_PLUGINS)
        self.assertEqual(len(parser._plugins_per_name), number_of_plugins)

        parser.EnablePlugins(["bencode_transmission"])
        self.assertEqual(len(parser._plugins_per_name), 1)

    def testBencodeValuesAndFile(self):
        """Tests BencodeValues and BencodeFile parsing and error handling."""
        bencode_file = bencode_parser.BencodeFile()

        file_object = self._CreateFileObject(
            "valid.bencode", b"d3:key5:value4:listli1e3:twoe4:timei1600000000ee"
        )
        bencode_file.Open(file_object)
        self.assertEqual(bencode_file.keys, {"key", "list", "time"})
        bencode_values = bencode_file.GetValues()
        self.assertEqual(bencode_values.GetDecodedValue("key"), "value")
        self.assertEqual(bencode_values.GetDecodedValue("list"), [1, "two"])
        self.assertIsNone(bencode_values.GetDecodedValue("missing"))
        self.assertIsNotNone(bencode_values.GetDateTimeValue("time"))
        self.assertIsNone(bencode_values.GetDateTimeValue("key"))
        self.assertEqual(
            dict(bencode_values.GetValues()),
            {"key": "value", "list": [1, "two"], "time": 1600000000},
        )
        bencode_file.Close()

        # Opening non-bencode data raises OSError.
        invalid_file = bencode_parser.BencodeFile()
        with self.assertRaises(OSError):
            invalid_file.Open(self._CreateFileObject("invalid.bin", b"not bencode"))

        # Parsing non-bencode data via BencodeParser raises WrongParser.
        parser = bencode_parser.BencodeParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("invalid.bin", b"not bencode")
            )


if __name__ == "__main__":
    unittest.main()
