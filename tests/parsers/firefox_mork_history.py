#!/usr/bin/env python3
"""Tests for the Mozilla Firefox history Mork file parser."""

import collections
import unittest

from plaso.lib import errors
from plaso.parsers import firefox_mork_history

from tests.parsers import test_lib


class SearchCountingString(str):
    """String that counts the number of searches per substring."""

    def __init__(self, *unused_arguments):
        """Initializes a string that counts searches."""
        super().__init__()
        self.number_of_searches = collections.Counter()

    def find(self, sub, start=None, end=None, /):
        """Finds a substring.

        Args:
          sub (str): substring to find.
          start (Optional[int]): offset to start searching from.
          end (Optional[int]): offset to stop searching at.

        Returns:
          int: offset of the substring or -1 if not found.
        """
        self.number_of_searches[sub] += 1
        return super().find(sub, start, end)


class MorkReaderTest(test_lib.ParserTestCase):
    """Tests for the Mork file reader."""

    # pylint: disable=protected-access

    def testReadGroupMarker(self):
        """Tests the _ReadGroupMarker function."""
        # Test that the group end is searched once if there is none.
        text = SearchCountingString("@$${1{@" * 4)
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader._text = text

        position = 0
        while position < len(text):
            position = mork_reader._ReadGroupMarker(position)

        self.assertEqual(text.number_of_searches["@$$}"], 1)

    def testReadData(self):
        """Tests the ReadData function."""
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(
            b"< <(a=c)> (80=URL)(81=Name)>\n"
            b"<(90=https://www.example.com/)>\n"
            b"{1:^80 [1(^80^90)(^81=a\\)b$41)]}\n"
        )

        self.assertEqual(
            mork_reader.rows,
            {"1": {"Name": b"a)bA", "URL": b"https://www.example.com/"}},
        )

        # Test with a committed group that updates a row.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(
            b"[1(URL=https://www.example.com/)(VisitCount=1)]\n"
            b"@$${1{@[1(VisitCount=2)]@$$}1}@\n"
        )

        self.assertEqual(mork_reader.rows["1"]["VisitCount"], b"2")

        # Test with an aborted group that updates a row.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(
            b"[1(URL=https://www.example.com/)(VisitCount=1)]\n"
            b"@$${1{@[1(VisitCount=2)]@$$}~~}@\n"
        )

        self.assertEqual(mork_reader.rows["1"]["VisitCount"], b"1")

        # Test with a committed, an aborted and an unterminated group.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(
            b"@$${1{@[1(URL=a)]@$$}1}@\n"
            b"@$${2{@[1(URL=b)]@$$}~~}@\n"
            b"@$${3{@[1(VisitCount=3)]\n"
        )

        self.assertEqual(mork_reader.rows, {"1": {"URL": b"a", "VisitCount": b"3"}})

        # Test with a cut row that replaces all cells.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(
            b"[1(URL=https://www.example.com/)(VisitCount=1)]\n[-1(VisitCount=2)]\n"
        )

        self.assertEqual(mork_reader.rows["1"], {"VisitCount": b"2"})

        # Test with an unterminated literal value.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"[1(URL=https://www.example.com/")

        # Test with an invalid hexadecimal escape.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"[1(URL=$+1)]")

        # Test with nested row meta data.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"[1[2[3(URL=a)]]]")

        # Test with a cell without a value separator in a dictionary.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"<(80)>")

        # Test with an unsupported character in a dictionary.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"<x>")

        # Test with an unsupported character in dictionary meta data.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"< <x>>")

        # Test with dictionary meta data that does not define column names.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(b"< <(a=c)> (80=URL)>< <(a=b)> (80=x)>[1(^80^80)]")

        self.assertEqual(mork_reader.rows, {"1": {"URL": b"x"}})

        # Test with unterminated and unsupported group markers.
        for data in (b"@$${1", b"@$$}1", b"@x"):
            mork_reader = firefox_mork_history.MorkReader()
            with self.assertRaises(ValueError):
                mork_reader.ReadData(data)

        # Test with a value that is continued on the next line using CRLF.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(b"[1(URL=a\\\r\nb)]")

        self.assertEqual(mork_reader.rows["1"]["URL"], b"ab")

        # Test with a backslash at the end of the data.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"[1(URL=a\\")

        # Test with a row without an identifier.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"[(URL=a)]")

        # Test with a cut marker after the row identifier.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(b"[1 -(URL=a)]")

        self.assertEqual(mork_reader.rows["1"], {"URL": b"a"})

        # Test with an unterminated row cell column reference.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"[1(^82^8C")

        # Test with a row cell without a value.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(b"[1(URL)]")

        self.assertEqual(mork_reader.rows["1"], {"URL": b""})

        # Test with an unterminated row cell.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"[1(URL")

        # Test with a cut table, a cut marker, a row reference and a group.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(b"{-1 - 2 @$${1{@ [1(URL=a)] @$$}1}@ }")

        self.assertEqual(mork_reader.rows, {"1": {"URL": b"a"}})

        # Test with an unsupported character in a table.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"{1 )}")

        # Test with a vertical tab, which is not Mork whitespace, in a table.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"{1 \x0b}")

        # Test with an unsupported character in table meta data.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"{1 {x}}")

        # Test with a comment at the end of the data without a newline.
        mork_reader = firefox_mork_history.MorkReader()
        mork_reader.ReadData(b"[1(URL=a)] // end")

        self.assertEqual(mork_reader.rows["1"]["URL"], b"a")

        # Test with an unsupported character.
        mork_reader = firefox_mork_history.MorkReader()
        with self.assertRaises(ValueError):
            mork_reader.ReadData(b"x")


class FirefoxMorkHistoryParserTest(test_lib.ParserTestCase):
    """Tests for the Mozilla Firefox history Mork file parser."""

    def testGetFormatSpecification(self):
        """Tests the GetFormatSpecification function."""
        format_specification = (
            firefox_mork_history.FirefoxMorkHistoryParser.GetFormatSpecification()
        )
        self.assertIsNotNone(format_specification)

    def testParse(self):
        """Tests the Parse function."""
        parser = firefox_mork_history.FirefoxMorkHistoryParser()
        storage_writer = self._ParseFile(["firefox_history.dat"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # The last visited time and visit count are updated by a committed group.
        expected_event_values = {
            "data_type": "firefox:mork:history_entry",
            "first_visited_time": "2007-12-13T16:10:00.000000+00:00",
            "hidden": False,
            "hostname": "www.example.com",
            "last_visited_time": "2007-12-14T16:00:00.000000+00:00",
            "referrer": None,
            "title": "Example Domain",
            "typed": True,
            "url": "https://www.example.com/",
            "visit_count": 3,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        # The update in an aborted group is ignored.
        expected_event_values = {
            "data_type": "firefox:mork:history_entry",
            "first_visited_time": "2007-12-13T16:13:20.000000+00:00",
            "hidden": True,
            "hostname": "plaso.example.org",
            "last_visited_time": "2007-12-13T16:13:20.000000+00:00",
            "referrer": "https://www.example.com/",
            "title": "Plaso )",
            "typed": False,
            "url": "https://plaso.example.org/docs/index.html",
            "visit_count": 1,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        # A title without NUL bytes is decoded with the byte order of the file.
        expected_event_values = {
            "data_type": "firefox:mork:history_entry",
            "last_visited_time": "2007-12-13T16:15:00.000000+00:00",
            "title": "\u65e5\u672c",
            "url": "https://www.example.jp/",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "firefox:mork:history_entry",
            "first_visited_time": None,
            "last_visited_time": None,
            "url": "https://broken.example.net/",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

    def testParseFileObjectWithBigEndianByteOrder(self):
        """Tests the ParseFileObject function with a big-endian byte order."""
        parser = firefox_mork_history.FirefoxMorkHistoryParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "history.dat",
            (
                b'// <!-- <mdb:mork:z v="1.4"/> -->\n'
                b"{1 {[1(ByteOrder=BE)]} [2(URL=a)(Name=$65$E5$67$2C)]}\n"
            ),
        )
        parser.ParseFileObject(parser_mediator, file_object)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.title, "\u65e5\u672c")

    def testParseFileObjectWithInvalidVisitCount(self):
        """Tests the ParseFileObject function with an invalid visit count."""
        parser = firefox_mork_history.FirefoxMorkHistoryParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # The first visit count is a superscript two, the last two are not a number
        # and a negative number.
        file_object = self._CreateFileObject(
            "history.dat",
            (
                b'// <!-- <mdb:mork:z v="1.4"/> -->\n'
                b"[1(URL=a)(VisitCount=$C2$B2)][2(URL=b)(VisitCount=2)]\n"
                b"[3(URL=c)(VisitCount=abc)][4(URL=d)(VisitCount=-1)]\n"
            ),
        )
        parser.ParseFileObject(parser_mediator, file_object)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 3)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.url, "a")
        self.assertIsNone(event_data.visit_count)
        self.assertTrue(getattr(event_data, "_corrupted"))

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.assertEqual(event_data.url, "b")
        self.assertEqual(event_data.visit_count, 2)
        self.assertFalse(getattr(event_data, "_corrupted"))

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.assertEqual(event_data.url, "c")
        self.assertIsNone(event_data.visit_count)
        self.assertTrue(getattr(event_data, "_corrupted"))

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.assertEqual(event_data.url, "d")
        self.assertIsNone(event_data.visit_count)
        self.assertTrue(getattr(event_data, "_corrupted"))

    def testParseFileObjectOnNearMisses(self):
        """Tests the ParseFileObject function on data that is not supported."""
        parser = firefox_mork_history.FirefoxMorkHistoryParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Test with a comment that is not a Mork header.
        file_object = self._CreateFileObject(
            "history.dat", b"// <!-- <mdb:mork:y/> -->\n< <(a=c)> (80=URL)>\n"
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Test with an unsupported Mork version.
        file_object = self._CreateFileObject(
            "history.dat", b'// <!-- <mdb:mork:z v="1.3"/> -->\n'
        )
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Test with a Mork file without history rows, such as form history.
        file_object = self._CreateFileObject(
            "formhistory.dat",
            (
                b'// <!-- <mdb:mork:z v="1.4"/> -->\n'
                b"< <(a=c)> (80=Name)(81=Value)>\n"
                b"{1:^80 [1(^80=q)(^81=plaso)]}\n"
            ),
        )
        parser.ParseFileObject(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test with truncated Mork data.
        file_object = self._CreateFileObject(
            "history.dat",
            (
                b'// <!-- <mdb:mork:z v="1.4"/> -->\n'
                b"< <(a=c)> (80=URL)>\n"
                b"{1:^80 [1(^80=https://www.example.com/)] [2(^80=https://www"
            ),
        )
        parser.ParseFileObject(parser_mediator, file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        # Test with a file that exceeds the maximum supported size.
        file_object = self._CreateFileObject(
            "history.dat",
            b'// <!-- <mdb:mork:z v="1.4"/> -->\n' + b" " * (64 * 1024 * 1024),
        )
        parser.ParseFileObject(parser_mediator, file_object)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)


if __name__ == "__main__":
    unittest.main()
