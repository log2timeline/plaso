#!/usr/bin/env python3
"""Tests for the FreeDesktop.org Trash info text parser plugin."""

import io
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import trash_info

from tests.parsers.text_plugins import test_lib


class TrashInfoTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for the FreeDesktop.org Trash info text parser plugin."""

    def _CheckRequiredFormat(self, plugin, data):
        """Checks the required format of data.

        Args:
          plugin (TrashInfoTextPlugin): plugin.
          data (bytes): data.

        Returns:
          bool: True if the data has the format required by the plugin.
        """
        parser_mediator = parsers_mediator.ParserMediator()

        file_object = io.BytesIO(data)
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        return plugin.CheckRequiredFormat(parser_mediator, text_reader)

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        plugin = trash_info.TrashInfoTextPlugin()

        result = self._CheckRequiredFormat(
            plugin,
            b"[Trash Info]\n"
            b"Path=/home/user/notes.txt\n"
            b"DeletionDate=2022-08-19T14:05:31\n",
        )
        self.assertTrue(result)

        # Check a Trash info file with the deletion date before the path.
        result = self._CheckRequiredFormat(
            plugin,
            b"[Trash Info]\n"
            b"DeletionDate=2022-08-19T14:05:31\n"
            b"Path=/home/user/notes.txt\n",
        )
        self.assertTrue(result)

        # Check a Trash info file with other lines before the path.
        result = self._CheckRequiredFormat(
            plugin,
            b"[Trash Info]\n"
            b"X-Desktop-Label=Work\n"
            b"\n"
            b"# Comment\n"
            b"Path=/home/user/notes.txt\n"
            b"DeletionDate=2022-08-19T14:05:31\n",
        )
        self.assertTrue(result)

        # Check a desktop entry file, which has a similar format.
        result = self._CheckRequiredFormat(
            plugin, b"[Desktop Entry]\nType=Application\nPath=/home/user\n"
        )
        self.assertFalse(result)

        # Check a file where the Trash info group is not on the first line.
        result = self._CheckRequiredFormat(
            plugin,
            b"# Comment\n"
            b"[Trash Info]\n"
            b"Path=/home/user/notes.txt\n"
            b"DeletionDate=2022-08-19T14:05:31\n",
        )
        self.assertFalse(result)

        # Check a file with a Trash info group without Path or DeletionDate.
        result = self._CheckRequiredFormat(plugin, b"[Trash Info]\nName=notes.txt\n")
        self.assertFalse(result)

        result = self._CheckRequiredFormat(plugin, b"[Trash Info]\nX-Path=/home/user\n")
        self.assertFalse(result)

        # Check a file with a deletion date in an unsupported format.
        result = self._CheckRequiredFormat(
            plugin, b"[Trash Info]\nDeletionDate=19/08/2022 14:05:31\n"
        )
        self.assertFalse(result)

        # Check a file with a deletion date on the next line.
        result = self._CheckRequiredFormat(
            plugin, b"[Trash Info]\nDeletionDate=\n2022-08-19T14:05:31\n"
        )
        self.assertFalse(result)

        # Check a file with a deletion date that contains white space.
        result = self._CheckRequiredFormat(
            plugin, b"[Trash Info]\nDeletionDate=2022 - 08 - 19 T 14 : 05 : 31\n"
        )
        self.assertFalse(result)

        # Check a file with a path in another group.
        result = self._CheckRequiredFormat(
            plugin, b"[Trash Info]\n[Other Group]\nPath=/home/user/notes.txt\n"
        )
        self.assertFalse(result)

        # Check non-matching format.
        result = self._CheckRequiredFormat(
            plugin,
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in image.dd.\n",
        )
        self.assertFalse(result)

    def testProcess(self):
        """Tests the Process function."""
        plugin = trash_info.TrashInfoTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["meeting_notes.txt.trashinfo"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "linux:trash_info:entry",
            "deletion_time": "2022-08-19T14:05:31",
            "original_path": "/home/user/Documents/meeting notes été.txt",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithGioTrashFiles(self):
        """Tests the Process function with files created by gio trash."""
        plugin = trash_info.TrashInfoTextPlugin()

        # Note that the path is percent-encoded and the deletion date is in
        # local time.
        storage_writer = self._ParseTextFileWithPlugin(
            ["gio_trash_unicode.txt.trashinfo"], plugin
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
            "data_type": "linux:trash_info:entry",
            "deletion_time": "2026-11-14T11:33:22",
            "original_path": "/home/labadmin/r\u00e9sum\u00e9 \u00fcn\u00ef.txt",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        storage_writer = self._ParseTextFileWithPlugin(
            ["gio_trash_directory.trashinfo"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        expected_event_values = {
            "data_type": "linux:trash_info:entry",
            "deletion_time": "2026-11-14T11:33:22",
            "original_path": "/home/labadmin/old projects",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithInvalidDeletionDate(self):
        """Tests the Process function with an invalid deletion date."""
        plugin = trash_info.TrashInfoTextPlugin()

        for deletion_date_line in (
            b"DeletionDate=2022-13-45T14:05:31\n",
            b"DeletionDate=19/08/2022 14:05:31\n",
            b"DeletionDate=2022 - 08 - 19 T 14 : 05 : 31\n",
            b"DeletionDate=bad Path=/home/user/other.txt\n",
            b"DeletionDate=bad\t\nName=notes.txt\n",
            b"DeletionDate=\n",
        ):
            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            file_object = self._CreateFileObject(
                "notes.txt.trashinfo",
                b"[Trash Info]\n" + deletion_date_line + b"Path=/home/user/notes.txt\n",
            )
            plugin.Process(parser_mediator, file_object=file_object)

            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 1)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 1)

            expected_event_values = {
                "data_type": "linux:trash_info:entry",
                "deletion_time": None,
                "original_path": "/home/user/notes.txt",
            }

            event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
            self.CheckEventData(event_data, expected_event_values)
            self.assertTrue(getattr(event_data, "_corrupted"))

        # Check that the corrupted state is not kept for the next file.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "notes.txt.trashinfo", b"[Trash Info]\nPath=/home/user/notes.txt\n"
        )
        plugin.Process(parser_mediator, file_object=file_object)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertFalse(getattr(event_data, "_corrupted"))

    def testProcessWithInvalidPath(self):
        """Tests the Process function with a path that is not valid UTF-8."""
        plugin = trash_info.TrashInfoTextPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "resume.txt.trashinfo",
            b"[Trash Info]\n"
            b"Path=/home/user/r%E9sum%E9.txt\n"
            b"DeletionDate=2022-08-19T14:05:31\n",
        )
        plugin.Process(parser_mediator, file_object=file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        expected_event_values = {
            "data_type": "linux:trash_info:entry",
            "deletion_time": "2022-08-19T14:05:31",
            "original_path": "/home/user/r\\xe9sum\\xe9.txt",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)
        self.assertTrue(getattr(event_data, "_corrupted"))

    def testProcessWithOtherGroup(self):
        """Tests the Process function with keys in another group."""
        plugin = trash_info.TrashInfoTextPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "notes.txt.trashinfo",
            b"[Trash Info]\n"
            b"Path=/home/user/notes.txt\n"
            b"\n"
            b"[Other Group]\n"
            b"DeletionDate=2022-08-19T14:05:31\n"
            b"DeletionDate=bad\n",
        )
        plugin.Process(parser_mediator, file_object=file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "linux:trash_info:entry",
            "deletion_time": None,
            "original_path": "/home/user/notes.txt",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithOtherLines(self):
        """Tests the Process function with other lines, which must be ignored."""
        plugin = trash_info.TrashInfoTextPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "notes.txt.trashinfo",
            b"[Trash Info]\n"
            b"X-Desktop-Label=Work\n"
            b"X-Path=/home/user/other.txt\n"
            b"\n"
            b"# Path=/home/user/comment.txt\n"
            b"Path=/home/user/notes.txt\n"
            b"X-DeletionDate=2022-10-11T14:05:31\n"
            b"DeletionDate=2022-10-12T14:05:31\n"
            b"X-Desktop-Label=Home",
        )
        plugin.Process(parser_mediator, file_object=file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "linux:trash_info:entry",
            "deletion_time": "2022-10-12T14:05:31",
            "original_path": "/home/user/notes.txt",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithRepeatedKeys(self):
        """Tests the Process function with keys that occur several times."""
        plugin = trash_info.TrashInfoTextPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "notes.txt.trashinfo",
            b"[Trash Info]\n"
            b"Path=/home/user/notes.txt\n"
            b"DeletionDate=2022-10-12T14:05:31\n"
            b"Path=/home/user/other.txt\n"
            b"DeletionDate=2022-10-13T14:05:31\n"
            b"DeletionDate=bad\n",
        )
        plugin.Process(parser_mediator, file_object=file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "linux:trash_info:entry",
            "deletion_time": "2022-10-12T14:05:31",
            "original_path": "/home/user/notes.txt",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessWithUnsupportedLines(self):
        """Tests the Process function with unsupported header and path lines."""
        plugin = trash_info.TrashInfoTextPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = self._CreateFileObject(
            "notes.txt.trashinfo",
            b"Path=/home/user/other.txt\n"
            b"[Trash Info]\n"
            b"Path=/home/user/notes.txt\n"
            b"[Trash Info]\n"
            b"DeletionDate=2022-04-12T14:05:31\n",
        )
        plugin.Process(parser_mediator, file_object=file_object)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

        expected_event_values = {
            "data_type": "linux:trash_info:entry",
            "deletion_time": "2022-04-12T14:05:31",
            "original_path": "/home/user/notes.txt",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
