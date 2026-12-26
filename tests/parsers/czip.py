#!/usr/bin/env python3
"""Tests for the compound ZIP archive parser."""

import io
import unittest
import zipfile

from dfvfs.helpers import fake_file_system_builder

from plaso.lib import errors
from plaso.parsers import czip
from plaso.parsers import czip_plugins  # pylint: disable=unused-import

from tests.parsers import test_lib


class CompoundZIPTest(test_lib.ParserTestCase):
    """Tests for the compound ZIP archive parser."""

    # pylint: disable=protected-access

    def testEnablePlugins(self):
        """Tests the EnablePlugins function."""
        parser = czip.CompoundZIPParser()

        number_of_plugins = len(parser._plugin_classes)

        parser.EnablePlugins([])
        self.assertEqual(len(parser._plugins_per_name), 0)

        parser.EnablePlugins(parser.ALL_PLUGINS)
        self.assertEqual(len(parser._plugins_per_name), number_of_plugins)

        parser.EnablePlugins(["oxml"])
        self.assertEqual(len(parser._plugins_per_name), 1)

    def testParse(self):
        """Tests the Parse function."""
        parser = czip.CompoundZIPParser()
        storage_writer = self._ParseFile(["syslog.zip"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Try parsing a file that is not a ZIP file.
        parser = czip.CompoundZIPParser()

        with self.assertRaises(errors.WrongParser):
            storage_writer = self._ParseFile(["syslog.xz"], parser)

        # Try parsing a file that is not a ZIP file but looks like one.
        parser = czip.CompoundZIPParser()

        with self.assertRaises(errors.WrongParser):
            storage_writer = self._ParseFile(["passes_is_zipfile.bin"], parser)

    def testParsePluginErrors(self):
        """Tests plugin check/process exception handling and abort."""
        parser = czip.CompoundZIPParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile("/test.zip", b"")
        parser_mediator.SetFileEntry(
            file_system_builder.file_system.GetFileEntryByPath("/test.zip")
        )

        class _CheckFailPlugin:
            """Plugin stub whose CheckRequiredPaths raises."""

            NAME = "check_fail"

            def CheckRequiredPaths(self, unused_zip_file):
                """Raises RuntimeError."""
                raise RuntimeError("check boom")

        class _ProcessFailPlugin:
            """Plugin stub whose UpdateChainAndProcess raises."""

            NAME = "process_fail"

            def CheckRequiredPaths(self, unused_zip_file):
                """Returns True."""
                return True

            def UpdateChainAndProcess(self, unused_mediator, zip_file=None):
                """Raises RuntimeError."""
                _ = zip_file
                raise RuntimeError("process boom")

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w") as zip_obj:
            zip_obj.writestr("a.txt", b"hello")
        zip_buffer.seek(0)

        parser._plugins_per_name = {
            "check_fail": _CheckFailPlugin(),
            "process_fail": _ProcessFailPlugin(),
        }
        parser.ParseFileObject(parser_mediator, zip_buffer)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )

        # Abort stops plugin iteration.
        zip_buffer.seek(0)
        parser_mediator.SignalAbort()
        parser.ParseFileObject(parser_mediator, zip_buffer)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )


if __name__ == "__main__":
    unittest.main()
