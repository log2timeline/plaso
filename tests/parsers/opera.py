#!/usr/bin/env python3
"""Tests for the Opera browser history parsers."""

import unittest

from dfvfs.helpers import text_file

from plaso.lib import errors
from plaso.parsers import opera

from tests.parsers import test_lib


class OperaTypedParserTest(test_lib.ParserTestCase):
    """Tests for the Opera Typed History parser."""

    def testParse(self):
        """Tests the Parse function."""
        parser = opera.OperaTypedHistoryParser()
        storage_writer = self._ParseFile(["typed_history.xml"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "opera:history:typed_entry",
            "entry_selection": "Filled from autocomplete.",
            "last_typed_time": "2013-11-11T23:45:27+00:00",
            "url": "plaso.kiddaland.net",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseErrorsAndMalformedItems(self):
        """Tests ParseFileObject error handling and malformed XML entries."""
        parser = opera.OperaTypedHistoryParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator, self._CreateFileObject("typed.xml", b"not xml")
            )

        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator,
                self._CreateFileObject(
                    "typed.xml", b'<?xml version="1.0"?>\n<other_root/>\n'
                ),
            )

        malformed_xml = (
            b'<?xml version="1.0" encoding="utf-8"?>\n'
            b"<typed_history>\n"
            b'  <typed_history_item content="example.com" type="text"/>\n'
            b'  <typed_history_item content="bad.com" last_typed="invalid" '
            b'type="selected"/>\n'
            b"</typed_history>\n"
        )
        parser.ParseFileObject(
            parser_mediator, self._CreateFileObject("typed.xml", malformed_xml)
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)


class _TestOperaGlobalHistoryParser(opera.OperaGlobalHistoryParser):
    """Test Opera global history parser with no default encoding."""

    _ENCODING = None


class OperaGlobalParserTest(test_lib.ParserTestCase):
    """Tests for the Opera Global History parser."""

    # pylint: disable=protected-access

    def testParseFile(self):
        """Read a history file and run a few tests."""
        parser = opera.OperaGlobalHistoryParser()
        storage_writer = self._ParseFile(["global_history.dat"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 37)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "opera:history:entry",
            "description": "First and Only Visit",
            "last_visited_time": "2013-11-11T22:45:46+00:00",
            "title": "Karl Bretaprins fær ellilífeyri - mbl.is",
            "url": (
                "http://www.mbl.is/frettir/erlent/2013/11/11/"
                "karl_bretaprins_faer_ellilifeyri/"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

    def testParseRecordErrors(self):
        """Tests _ParseRecord decode and conversion error handling."""
        parser = opera.OperaGlobalHistoryParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        def _MakeTextFile(data):
            file_object = self._CreateFileObject("global_history.dat", data)
            return text_file.TextFile(file_object, encoding="utf-8")

        # Invalid UTF-8 in title, url, timestamp, popularity_index.
        self.assertFalse(
            parser._ParseRecord(parser_mediator, _MakeTextFile(b"\xff\xfe\n"))
        )
        self.assertFalse(
            parser._ParseRecord(parser_mediator, _MakeTextFile(b"Title\n\xff\xfe\n"))
        )
        self.assertFalse(
            parser._ParseRecord(
                parser_mediator,
                _MakeTextFile(b"Title\nhttp://example.com\n\xff\xfe\n"),
            )
        )
        self.assertFalse(
            parser._ParseRecord(
                parser_mediator,
                _MakeTextFile(b"Title\nhttp://example.com\n1384209946\n\xff\xfe\n"),
            )
        )
        # Invalid timestamp integer.
        self.assertTrue(
            parser._ParseRecord(
                parser_mediator,
                _MakeTextFile(b"Title\nhttp://example.com\nnot_int\n1\n"),
            )
        )
        # Invalid popularity_index integer produces warning.
        self.assertTrue(
            parser._ParseRecord(
                parser_mediator,
                _MakeTextFile(b"Title\nhttp://example.com\n1384209946\nnot_int\n"),
            )
        )
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 6)

    def testParseAndValidateRecordAndCodePage(self):
        """Tests _ParseAndValidateRecord edge cases and code page fallback."""
        parser = opera.OperaGlobalHistoryParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        def _MakeTextFile(data):
            file_object = self._CreateFileObject("global_history.dat", data)
            return text_file.TextFile(file_object, encoding="utf-8")

        long_line = b"a" * 512 + b"\n"

        self.assertFalse(
            parser._ParseAndValidateRecord(
                parser_mediator,
                _MakeTextFile(b"Title\n" + long_line + b"1384209946\n1\n"),
            )
        )
        self.assertFalse(
            parser._ParseAndValidateRecord(
                parser_mediator,
                _MakeTextFile(b"Title\nhttp://example.com\n" + long_line + b"1\n"),
            )
        )
        self.assertFalse(
            parser._ParseAndValidateRecord(
                parser_mediator,
                _MakeTextFile(b"Title\nhttp://example.com\n1384209946\n" + long_line),
            )
        )
        self.assertFalse(
            parser._ParseAndValidateRecord(
                parser_mediator,
                _MakeTextFile(b"Title\nhttp://example.com\nnot_int\n1\n"),
            )
        )
        self.assertFalse(
            parser._ParseAndValidateRecord(
                parser_mediator,
                _MakeTextFile(b"Title\nhttp://example.com\n1384209946\nnot_int\n"),
            )
        )
        # Valid first record with distinct title, negative popularity index,
        # and fallback to parser_mediator.GetCodePage() when _ENCODING is None.
        valid_record = b"Custom Title\nhttp://example.com\n1384209946\n-1\n"
        test_parser = _TestOperaGlobalHistoryParser()
        test_parser.ParseFileObject(
            parser_mediator,
            self._CreateFileObject("global_history.dat", valid_record),
        )
        # Valid first record with non-negative popularity index ("Last Visit").
        self.assertTrue(
            parser._ParseAndValidateRecord(
                parser_mediator,
                _MakeTextFile(
                    b"http://example.com\nhttp://example.com\n1384209946\n1\n"
                ),
            )
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(
            event_data,
            {
                "description": "First and Only Visit",
                "title": "Custom Title",
                "url": "http://example.com",
            },
        )

        # Malformed bracketed IPv6 URL returns False instead of raising ValueError.
        self.assertFalse(parser._IsValidUrl("http://[invalid/"))
        self.assertFalse(parser._IsValidUrl("// comment [note]"))


if __name__ == "__main__":
    unittest.main()
