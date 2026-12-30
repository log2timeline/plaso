#!/usr/bin/env python3
"""Tests for the Google Chrome or Chromium session (SNSS) file parser."""

import struct
import unittest

from dfdatetime import webkit_time as dfdatetime_webkit_time

from dfvfs.helpers import fake_file_system_builder

from plaso.lib import errors
from plaso.parsers import chrome_snss

from tests.parsers import test_lib


class ChromeSNSSParserTest(test_lib.ParserTestCase):
    """Tests for the Google Chrome or Chromium session (SNSS) file parser."""

    # Set tab window command of window 1 and tab 2.
    _SET_TAB_WINDOW_COMMAND = b"\x09\x00\x00\x01\x00\x00\x00\x02\x00\x00\x00"

    # File header of format version 3.
    _FILE_HEADER = b"SNSS\x03\x00\x00\x00"

    def _GetNavigationPayload(self):
        """Retrieves the payload of an update tab navigation command.

        Returns:
          bytes: payload of the command in the session test file that corresponds to
              the navigation from page1.html to page2.html.
        """
        data = self._ReadTestFileData("Session_13440163903006940")

        file_offset = 8
        while file_offset < len(data):
            command_size, command_identifier = struct.unpack_from(
                "<HB", data, file_offset
            )
            payload = data[file_offset + 3 : file_offset + 2 + command_size]
            # The navigation index is preceded by the pickle payload size and the tab
            # identifier.
            if command_identifier == 6 and payload[8:12] == b"\x02\x00\x00\x00":
                return payload

            file_offset += 2 + command_size

        return None

    def _ParseData(self, data, filename="Session_13440163903006940"):
        """Parses data with the Chrome SNSS parser.

        Args:
          data (bytes): data to parse.
          filename (Optional[str]): name of the file that contains the data.

        Returns:
          FakeStorageWriter: storage writer.
        """
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(f"/{filename:s}", data)
        file_entry = file_system_builder.file_system.GetFileEntryByPath(
            f"/{filename:s}"
        )

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        parser = chrome_snss.ChromeSNSSParser()
        parser.Parse(parser_mediator, file_entry.GetFileObject())

        return storage_writer

    def _ReadTestFileData(self, filename):
        """Reads the data of a test file.

        Args:
          filename (str): name of the file in the Sessions test data directory.

        Returns:
          bytes: data of the test file.
        """
        test_file_path = self._GetTestFilePath(["chrome", "Sessions", filename])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            return file_object.read()

    def testParseFileObjectWithInvalidData(self):
        """Tests the ParseFileObject function with invalid data."""
        parser = chrome_snss.ChromeSNSSParser()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Test with invalid signature.
        file_object = self._CreateFileObject("snss", b"SSNS\x03\x00\x00\x00")

        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Test with unsupported, encrypted, format version.
        file_object = self._CreateFileObject("snss", b"SNSS\x04\x00\x00\x00")

        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(parser_mediator, file_object)

        # Test with a truncated command.
        file_object = self._CreateFileObject(
            "snss",
            b"".join([b"SNSS\x03\x00\x00\x00", self._SET_TAB_WINDOW_COMMAND[:-1]]),
        )
        parser.ParseFileObject(parser_mediator, file_object)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        # Test with a command size of 0.
        file_object = self._CreateFileObject(
            "snss",
            b"".join(
                [b"SNSS\x03\x00\x00\x00", b"\x00\x00\x00", self._SET_TAB_WINDOW_COMMAND]
            ),
        )
        parser.ParseFileObject(parser_mediator, file_object)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

    def testParseFileObjectWithLastActiveTime(self):
        """Tests the ParseFileObject function with last active time commands."""
        parser = chrome_snss.ChromeSNSSParser()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Format version 1 file with a last active time command written by Chrome
        # 130 or later and one written by an earlier version of Chrome, which
        # contains a monotonic time.
        file_object = self._CreateFileObject(
            "snss",
            b"".join(
                [
                    b"SNSS\x01\x00\x00\x00",
                    b"\x11\x00\x15\x02\x00\x00\x00\x00\x00\x00\x00",
                    b"\xcd\xf9\x16\x03\xc2\xbf\x2f\x00",
                    b"\x11\x00\x15\x03\x00\x00\x00\x00\x00\x00\x00",
                    b"\x00\x10\x00\x00\x00\x00\x00\x00",
                ]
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
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "chrome:session:tab_last_active",
            "last_active_time": "2026-11-26T10:51:41.798861+00:00",
            "tab_identifier": 2,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseFilename(self):
        """Tests the Parse function on tab restore files with different names."""
        data = self._ReadTestFileData("Tabs_13440163911400787")

        for filename in (
            "Current Tabs",
            "CURRENT TABS",
            "Last Tabs",
            "last tabs",
            "TABS_13440163911400787",
            "tabs_13440163911400787",
        ):
            storage_writer = self._ParseData(data, filename=filename)

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 8, filename)

    def testParseMalformedCommand(self):
        """Tests the Parse function on a malformed supported command."""
        # Tab closed command of which the payload only contains the tab identifier,
        # followed by a window closed command.
        storage_writer = self._ParseData(
            b"".join(
                [
                    self._FILE_HEADER,
                    b"\x05\x00\x10\x02\x00\x00\x00",
                    b"\x11\x00\x11\x01\x00\x00\x00\x00\x00\x00\x00",
                    b"\xcd\xf9\x16\x03\xc2\xbf\x2f\x00",
                ]
            )
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        extraction_warning = storage_writer.GetAttributeContainerByIndex(
            "extraction_warning", 0
        )
        self.assertTrue(
            extraction_warning.message.startswith(
                "unable to parse command: 16 at offset: 0x00000008 with error: "
            )
        )

        expected_event_values = {
            "close_time": "2026-11-26T10:51:41.798861+00:00",
            "data_type": "chrome:session:window_closed",
            "window_identifier": 1,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParseNavigationWithPartialExtension(self):
        """Tests the Parse function on navigations of older versions of Chrome."""
        referrer_url = "http://127.0.0.1:8765/page1.html"
        last_visited_time = "2026-11-26T10:51:46.329590+00:00"

        payload = self._GetNavigationPayload()

        date_time = dfdatetime_webkit_time.WebKitTime()
        date_time.CopyFromDateTimeString("2026-11-26 10:51:46.329590")
        timestamp_offset = payload.index(struct.pack("<q", date_time.timestamp))

        # The referrer URL is preceded by the type mask and the size of the URL.
        referrer_url_offset = payload.rindex(
            referrer_url.encode("utf-8"), 0, timestamp_offset
        )
        extension_offset = referrer_url_offset - 8

        for payload_size, expected_values in (
            # A navigation without extension fields.
            (extension_offset, (None, None, None)),
            # A navigation that ends in the referrer URL.
            (referrer_url_offset + 4, (None, None, None)),
            # A navigation that ends after the timestamp.
            (timestamp_offset + 8, (referrer_url, last_visited_time, None)),
            # A navigation that ends after the, empty, search terms.
            (timestamp_offset + 12, (referrer_url, last_visited_time, None)),
            # A navigation that ends after the HTTP status code.
            (timestamp_offset + 16, (referrer_url, last_visited_time, 200)),
        ):
            storage_writer = self._ParseData(
                b"".join(
                    [
                        self._FILE_HEADER,
                        struct.pack("<HBI", payload_size + 1, 6, payload_size - 4),
                        payload[4:payload_size],
                    ]
                )
            )

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 1)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            expected_event_values = {
                "data_type": "chrome:session:navigation",
                "http_status_code": expected_values[2],
                "last_visited_time": expected_values[1],
                "navigation_index": 2,
                "referrer_url": expected_values[0],
                "tab_identifier": 740591214,
                "url": "http://127.0.0.1:8765/page2.html",
            }

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, expected_event_values)

    def testParseNonSNSSFile(self):
        """Tests the Parse function on a file that is not a SNSS file."""
        parser = chrome_snss.ChromeSNSSParser()

        with self.assertRaises(errors.WrongParser):
            self._ParseFile(["chrome", "History"], parser)

    def testParseSession(self):
        """Tests the Parse function on a session file."""
        parser = chrome_snss.ChromeSNSSParser()
        storage_writer = self._ParseFile(
            ["chrome", "Sessions", "Session_13440163903006940"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 11)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "chrome:session:navigation",
            "http_status_code": 200,
            "last_visited_time": "2026-11-26T10:51:43.158970+00:00",
            "navigation_index": 1,
            "page_transition_type": 1,
            "referrer_url": None,
            "tab_identifier": 740591214,
            "title": "Plaso SNSS test page 1",
            "url": "http://127.0.0.1:8765/page1.html",
            "window_identifier": 740591213,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 4)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "chrome:session:navigation",
            "http_status_code": 200,
            "last_visited_time": "2026-11-26T10:51:46.329590+00:00",
            "navigation_index": 2,
            "page_transition_type": 0,
            "referrer_url": "http://127.0.0.1:8765/page1.html",
            "tab_identifier": 740591214,
            "title": None,
            "url": "http://127.0.0.1:8765/page2.html",
            "window_identifier": 740591213,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 5)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "close_time": "2026-11-26T10:51:48.900368+00:00",
            "data_type": "chrome:session:tab_closed",
            "tab_identifier": 740591215,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 9)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "chrome:session:tab_last_active",
            "last_active_time": "2026-11-26T10:51:48.912342+00:00",
            "tab_identifier": 740591214,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 10)
        self.CheckEventData(event_data, expected_event_values)

    def testParseTabRestore(self):
        """Tests the Parse function on a tab restore file."""
        parser = chrome_snss.ChromeSNSSParser()
        storage_writer = self._ParseFile(
            ["chrome", "Sessions", "Tabs_13440163911400787"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 8)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "close_time": "2026-11-26T10:51:48.899151+00:00",
            "data_type": "chrome:session:tab_closed",
            "tab_identifier": 740591216,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "chrome:session:navigation",
            "http_status_code": 200,
            "last_visited_time": "2026-11-26T10:51:47.795537+00:00",
            "navigation_index": 1,
            "page_transition_type": 1,
            "referrer_url": None,
            "tab_identifier": 740591216,
            "title": "Plaso SNSS test page 3",
            "url": "http://127.0.0.1:8765/page3.html",
            "window_identifier": None,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "close_time": "2026-11-26T10:51:52.168134+00:00",
            "data_type": "chrome:session:window_closed",
            "window_identifier": 740591217,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 3)
        self.CheckEventData(event_data, expected_event_values)

    def testParseTruncatedCommandHeader(self):
        """Tests the Parse function on a file with a truncated command header."""
        for trailing_data in (b"\x09", b"\x09\x00"):
            # Window closed command followed by a truncated command header.
            storage_writer = self._ParseData(
                b"".join(
                    [
                        self._FILE_HEADER,
                        b"\x11\x00\x11\x01\x00\x00\x00\x00\x00\x00\x00",
                        b"\xcd\xf9\x16\x03\xc2\xbf\x2f\x00",
                        trailing_data,
                    ]
                )
            )

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 1)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 1)

            extraction_warning = storage_writer.GetAttributeContainerByIndex(
                "extraction_warning", 0
            )
            self.assertTrue(
                extraction_warning.message.startswith(
                    "unable to parse command header at offset: 0x0000001b with error: "
                )
            )

            expected_event_values = {
                "close_time": "2026-11-26T10:51:41.798861+00:00",
                "data_type": "chrome:session:window_closed",
                "window_identifier": 1,
            }

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
