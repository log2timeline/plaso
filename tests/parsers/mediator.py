#!/usr/bin/env python3
"""Tests for the parsers mediator."""

import os
import tempfile
import types
import unittest

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.containers import artifacts
from plaso.containers import event_sources
from plaso.containers import events
from plaso.engine import configurations
from plaso.engine import process_info
from plaso.lib import errors
from plaso.parsers import mediator
from plaso.storage.fake import writer as fake_writer

from tests.parsers import test_lib


class ParsersMediatorTest(test_lib.ParserTestCase):
    """Tests for the parsers mediator."""

    # pylint: disable=protected-access

    def testAppendToParserChain(self):
        """Tests the AppendToParserChain function."""
        parser_mediator = mediator.ParserMediator()

        parser_mediator.AppendToParserChain("parser")
        self.assertEqual(parser_mediator.GetParserChain(), "parser")

        parser_mediator.AppendToParserChain("plugin")
        self.assertEqual(parser_mediator.GetParserChain(), "parser/plugin")

    def testClearParserChain(self):
        """Tests the ClearParserChain function."""
        parser_mediator = mediator.ParserMediator()

        parser_mediator.AppendToParserChain("parser")
        parser_mediator.AppendToParserChain("plugin")
        self.assertEqual(parser_mediator.GetParserChain(), "parser/plugin")

        parser_mediator.ClearParserChain()
        self.assertEqual(parser_mediator.GetParserChain(), "")

        parser_mediator.AppendToParserChain("other")
        self.assertEqual(parser_mediator.GetParserChain(), "other")

    def testGetCodePage(self):
        """Tests the GetCodePage function."""
        parser_mediator = mediator.ParserMediator()

        code_page = parser_mediator.GetCodePage()
        self.assertEqual(code_page, "cp1252")

        parser_mediator.SetPreferredCodepage("UTF-8")
        code_page = parser_mediator.GetCodePage()
        self.assertEqual(code_page, "utf-8")

        parser_mediator.SetPreferredCodepage(None)
        code_page = parser_mediator.GetCodePage()
        self.assertEqual(code_page, "cp1252")

    def testGetDisplayName(self):
        """Tests the GetDisplayName function."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        with self.assertRaises(ValueError):
            parser_mediator.GetDisplayName(file_entry=None)

        test_file_path = self._GetTestFilePath(["syslog.gz"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(os_path_spec)

        display_name = parser_mediator.GetDisplayName(file_entry=file_entry)

        self.assertEqual(display_name, f"OS:{test_file_path:s}")

        gzip_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_GZIP, parent=os_path_spec
        )
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(gzip_path_spec)

        display_name = parser_mediator.GetDisplayName(file_entry=file_entry)

        self.assertEqual(display_name, f"GZIP:{test_file_path:s}")

        test_file_path = self._GetTestFilePath(["vsstest.qcow2"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        qcow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=os_path_spec
        )
        vshadow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_VSHADOW,
            location="/vss2",
            store_index=1,
            parent=qcow_path_spec,
        )
        tsk_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            inode=35,
            location="/syslog.gz",
            parent=vshadow_path_spec,
        )

        file_entry = path_spec_resolver.Resolver.OpenFileEntry(tsk_path_spec)

        display_name = parser_mediator.GetDisplayName(file_entry=file_entry)

        self.assertEqual(display_name, "VSS2:TSK:/syslog.gz")

        # TODO: add test with relative path.

    def testGetDisplayNameForPathSpec(self):
        """Tests the GetDisplayNameForPathSpec function."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        test_file_path = self._GetTestFilePath(["syslog.gz"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )

        display_name = parser_mediator.GetDisplayNameForPathSpec(os_path_spec)
        self.assertEqual(display_name, f"OS:{test_file_path:s}")

    def testGetFileEntry(self):
        """Tests the GetFileEntry function."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        file_entry = parser_mediator.GetFileEntry()
        self.assertIsNone(file_entry)

    def testGetFilename(self):
        """Tests the GetFilename function."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        filename = parser_mediator.GetFilename()
        self.assertIsNone(filename)

    def testGetLanguageTag(self):
        """Tests the GetLanguageTag function."""
        parser_mediator = mediator.ParserMediator()

        language_tag = parser_mediator.GetLanguageTag()
        self.assertEqual(language_tag, "en-us")

        parser_mediator.SetPreferredLanguage("is-IS")
        language_tag = parser_mediator.GetLanguageTag()
        self.assertEqual(language_tag, "is-is")

        parser_mediator.SetPreferredLanguage(None)
        language_tag = parser_mediator.GetLanguageTag()
        self.assertEqual(language_tag, "en-us")

        with self.assertRaises(ValueError):
            parser_mediator.SetPreferredLanguage("bogus")

    def testGetParserChain(self):
        """Tests the GetParserChain function."""
        parser_mediator = mediator.ParserMediator()

        parser_chain = parser_mediator.GetParserChain()
        self.assertEqual(parser_chain, "")

        parser_mediator.AppendToParserChain("parser")
        parser_mediator.AppendToParserChain("plugin")

        parser_chain = parser_mediator.GetParserChain()
        self.assertEqual(parser_chain, "parser/plugin")

        # Test that the cached parser chain is returned on subsequent calls.
        parser_chain = parser_mediator.GetParserChain()
        self.assertEqual(parser_chain, "parser/plugin")

    def testGetRelativePathForPathSpec(self):
        """Tests the GetRelativePathForPathSpec function."""
        parser_mediator = mediator.ParserMediator()

        test_file_path = self._GetTestFilePath(["syslog.gz"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )

        relative_path = parser_mediator.GetRelativePathForPathSpec(os_path_spec)
        self.assertEqual(relative_path, test_file_path)

        gzip_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_GZIP, parent=os_path_spec
        )

        relative_path = parser_mediator.GetRelativePathForPathSpec(gzip_path_spec)
        self.assertEqual(relative_path, test_file_path)

        relative_path = parser_mediator.GetRelativePathForPathSpec(None)
        self.assertIsNone(relative_path)

    def testPopFromParserChain(self):
        """Tests the PopFromParserChain function."""
        parser_mediator = mediator.ParserMediator()

        parser_mediator.AppendToParserChain("parser")
        parser_mediator.AppendToParserChain("plugin")
        self.assertEqual(parser_mediator.GetParserChain(), "parser/plugin")

        parser_mediator.PopFromParserChain()
        self.assertEqual(parser_mediator.GetParserChain(), "parser")

        parser_mediator.PopFromParserChain()
        self.assertEqual(parser_mediator.GetParserChain(), "")

        with self.assertRaises(IndexError):
            parser_mediator.PopFromParserChain()

    def testProduceDefinitionFileWarning(self):
        """Tests the ProduceDefinitionFileWarning function."""
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        error = errors.MalformedDefinitionFileError("test.yaml is malformed")
        for name in ("test1", "test2", "test1"):
            parser_mediator.ProduceDefinitionFileWarning(name, error)

        warnings = list(storage_writer.GetAttributeContainers("extraction_warning"))
        self.assertEqual(
            [warning.message for warning in warnings],
            [
                "test1 skipped, test.yaml is malformed",
                "test2 skipped, test.yaml is malformed",
            ],
        )

    def testProduceEventData(self):
        """Tests the ProduceEventData method."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        storage_writer.Open()

        event_data_stream = events.EventDataStream()
        parser_mediator.ProduceEventDataStream(event_data_stream)

        event_data = events.EventData()
        event_data._parser_chain = "test_parser"
        event_data.data_type = "test"

        parser_mediator.ProduceEventData(event_data)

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

    # TODO: add tests for ProduceEventDataStream.

    def testProduceEventSource(self):
        """Tests the ProduceEventSource method."""
        parser_mediator = mediator.ParserMediator()

        test_file_path = self._GetTestFilePath(["syslog.gz"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        event_source = event_sources.EventSource(path_spec=os_path_spec)

        with self.assertRaises(RuntimeError):
            parser_mediator.ProduceEventSource(event_source)

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        storage_writer.Open()

        try:
            parser_mediator.ProduceEventSource(event_source)

            number_of_event_sources = storage_writer.GetNumberOfAttributeContainers(
                "event_source"
            )
            self.assertEqual(number_of_event_sources, 1)
            self.assertEqual(parser_mediator.number_of_produced_event_sources, 1)

            stored_event_source = storage_writer.GetAttributeContainerByIndex(
                "event_source", 0
            )
            self.assertEqual(stored_event_source.path_spec, os_path_spec)

        finally:
            storage_writer.Close()

    def testProduceWarning(self):
        """Tests the ProduceWarning method."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        storage_writer.Open()

        try:
            parser_mediator.ProduceWarning("test")

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 1)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "recovery_warning"
            )
            self.assertEqual(number_of_warnings, 0)

        finally:
            storage_writer.Close()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        storage_writer.Open()

        try:
            parser_mediator.ProduceWarning("test", recovered=True)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "recovery_warning"
            )
            self.assertEqual(number_of_warnings, 1)

        finally:
            storage_writer.Close()

    def testResetFileEntry(self):
        """Tests the ResetFileEntry function."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        parser_mediator.ResetFileEntry()

    def testSetFileEntry(self):
        """Tests the SetFileEntry function."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        parser_mediator.SetFileEntry(None)

    def testSetStorageWriter(self):
        """Tests the SetStorageWriter function."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        parser_mediator.SetStorageWriter(None)

    def testSignalAbort(self):
        """Tests the SignalAbort function."""
        parser_mediator = mediator.ParserMediator()

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        parser_mediator.SignalAbort()
        self.assertTrue(parser_mediator.abort)

    def testPropertiesAndSimpleHelpers(self):
        """Tests mediator properties, getters, setters, and error handling."""
        parser_mediator = mediator.ParserMediator()

        self.assertEqual(parser_mediator.number_of_produced_extraction_warnings, 0)
        self.assertEqual(parser_mediator.number_of_produced_event_data, 0)
        self.assertIsNone(parser_mediator.resolver_context)
        self.assertIsNone(parser_mediator.GetRelativePath())

        parser_mediator.SetExtractWinEvtResources(False)
        self.assertFalse(parser_mediator.extract_winevt_resources)

        parser_mediator.SetExtractWinRegBinaryValues(True)
        self.assertTrue(parser_mediator.extract_winreg_binary_values)

        parser_mediator.SetTemporaryDirectory("/tmp")
        self.assertEqual(parser_mediator.temporary_directory, "/tmp")

        self.assertIsInstance(parser_mediator.GetCurrentYear(), int)

        # GetDisplayName fallback when path_spec has no relative path.
        fake_file_entry = types.SimpleNamespace(path_spec=None, name="fallback_name")
        self.assertEqual(
            parser_mediator.GetDisplayName(file_entry=fake_file_entry), "fallback_name"
        )

        # GetFilename with data_stream attribute on path_spec.
        fake_path_spec = types.SimpleNamespace(data_stream="Zone.Identifier")
        fake_file_entry.path_spec = fake_path_spec
        fake_file_entry.name = "download.exe"
        parser_mediator.SetFileEntry(fake_file_entry)
        self.assertEqual(parser_mediator.GetFilename(), "download.exe:Zone.Identifier")

        # Produce methods raise RuntimeError when storage_writer is not set.
        with self.assertRaises(RuntimeError):
            parser_mediator.ProduceEventData(events.EventData())

        with self.assertRaises(RuntimeError):
            parser_mediator.ProduceEventDataStream(events.EventDataStream())

        with self.assertRaises(RuntimeError):
            parser_mediator.ProduceWarning("warning")

        # ProduceEventDataStream with None resets active stream.
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)
        storage_writer.Open()
        try:
            parser_mediator.ProduceEventDataStream(None)
            self.assertIsNone(parser_mediator._event_data_stream)
            self.assertIsNone(parser_mediator._event_data_stream_identifier)

            event_data_stream = events.EventDataStream()
            parser_mediator.ProduceEventDataStream(event_data_stream)
            date_less_log_helper = events.DateLessLogHelper()
            parser_mediator.AddDateLessLogHelper(date_less_log_helper)
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("date_less_log_helper"),
                1,
            )

            self.assertEqual(parser_mediator.GetCodePage(), "cp1252")

            test_path = os.path.abspath(os.path.join(os.sep, "tmp", "test.log"))
            os_path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=test_path
            )
            fake_file_entry.path_spec = os_path_spec
            parser_mediator.SetFileEntry(fake_file_entry)
            self.assertEqual(parser_mediator.GetRelativePath(), test_path)

            parser_mediator.ProduceWarning("warning")
            self.assertEqual(parser_mediator.number_of_produced_extraction_warnings, 1)
        finally:
            storage_writer.Close()

    def testGetWindowsEventLogMessageFile(self):
        """Tests GetWindowsEventLogMessageFile and environment variable lookup."""
        env_var = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="SystemRoot", value="\\Windows"
        )
        parent_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/disk.raw"
        )
        sys_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_NTFS,
            location="\\Windows",
            parent=parent_path_spec,
        )
        sys_config = artifacts.SystemConfigurationArtifact()
        sys_config.environment_variables = [env_var]
        sys_config.path_specs = [sys_path_spec]

        parser_mediator = mediator.ParserMediator(system_configurations=[sys_config])

        # Without active file entry returns None.
        self.assertIsNone(parser_mediator.GetWindowsEventLogMessageFile())

        # File entry without matching environment variables returns None.
        orphan_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/orphan.dll"
        )
        fake_file_entry = types.SimpleNamespace(path_spec=orphan_path_spec)
        parser_mediator.SetFileEntry(fake_file_entry)
        self.assertIsNone(parser_mediator.GetWindowsEventLogMessageFile())

        provider = artifacts.WindowsEventLogProviderArtifact(
            event_message_files=["%SystemRoot%\\System32\\test.dll"],
            parameter_message_files=["%SystemRoot%\\System32\\param.dll"],
        )
        parser_mediator.SetWindowsEventLogProviders([provider])

        # Language-specific MUI file in en-US subdirectory.
        mui_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_NTFS,
            location="\\Windows\\System32\\en-US\\test.dll.mui",
            parent=parent_path_spec,
        )
        fake_file_entry.path_spec = mui_path_spec
        parser_mediator.SetFileEntry(fake_file_entry)

        message_file = parser_mediator.GetWindowsEventLogMessageFile()
        self.assertIsNotNone(message_file)
        self.assertEqual(message_file.windows_path, "\\windows\\system32\\test.dll")

        # ExpandWindowsPath using system_configurations environment variables.
        expanded = parser_mediator.ExpandWindowsPath("%SystemRoot%\\System32")
        self.assertEqual(expanded, "\\Windows\\System32")

        # MUN file in SystemResources directory.
        mun_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_NTFS,
            location="\\Windows\\SystemResources\\test.dll.mun",
            parent=parent_path_spec,
        )
        fake_file_entry.path_spec = mun_path_spec
        parser_mediator.SetFileEntry(fake_file_entry)

        message_file = parser_mediator.GetWindowsEventLogMessageFile()
        self.assertIsNotNone(message_file)
        self.assertEqual(message_file.windows_path, "\\Windows\\System32\\test.dll")

    def testProfiling(self):
        """Tests StartProfiling, StopProfiling, and Sample* methods."""
        parser_mediator = mediator.ParserMediator()

        # Calling StartProfiling with None is a no-op.
        parser_mediator.StartProfiling(None, "test", None)
        self.assertIsNone(parser_mediator._format_checks_cpu_time_profiler)

        with tempfile.TemporaryDirectory() as temporary_directory:
            profiling_config = configurations.ProfilingConfiguration()
            profiling_config.directory = temporary_directory
            profiling_config.profilers = {"format_checks", "parsers"}

            process_information = process_info.ProcessInfo(os.getpid())

            parser_mediator.StartProfiling(
                profiling_config, "test", process_information
            )
            self.assertIsNotNone(parser_mediator._format_checks_cpu_time_profiler)
            self.assertIsNotNone(parser_mediator._parsers_cpu_time_profiler)
            self.assertIsNotNone(parser_mediator._parsers_memory_profiler)

            parser_mediator.SampleFormatCheckStartTiming("test_parser")
            parser_mediator.SampleFormatCheckStopTiming("test_parser")
            parser_mediator.SampleStartTiming("test_parser")
            parser_mediator.SampleMemoryUsage("test_parser")
            parser_mediator.SampleStopTiming("test_parser")

            parser_mediator.StopProfiling()
            self.assertIsNone(parser_mediator._format_checks_cpu_time_profiler)
            self.assertIsNone(parser_mediator._parsers_cpu_time_profiler)
            self.assertIsNone(parser_mediator._parsers_memory_profiler)
            self.assertIsNone(parser_mediator._process_information)


if __name__ == "__main__":
    unittest.main()
