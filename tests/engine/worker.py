#!/usr/bin/env python3
"""Tests the event extraction worker."""

import collections
import contextlib
import os
import types
import unittest

try:
    import yara
except ModuleNotFoundError:
    yara = None

from dfvfs.analyzer import analyzer as dfvfs_analyzer
from dfvfs.helpers import fake_file_system_builder
from dfvfs.helpers import file_system_searcher
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.lib import errors as dfvfs_errors
from dfvfs.path import factory as path_spec_factory
from dfvfs.path import fake_path_spec
from dfvfs.resolver import context
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.analyzers import manager as analyzers_manager
from plaso.containers import events
from plaso.containers import sessions
from plaso.engine import configurations
from plaso.engine import profilers
from plaso.engine import worker
from plaso.lib import definitions
from plaso.lib import errors
from plaso.parsers import mediator as parsers_mediator
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib
from tests.analyzers import manager as analyzers_manager_test


@contextlib.contextmanager
def _PatchAttribute(target, attribute_name, replacement):
    """Temporarily replaces an attribute on a target object, class, or module.

    Args:
      target (object): object, class, or module to modify.
      attribute_name (str): name of the attribute to replace.
      replacement (object): temporary replacement value.

    Yields:
      None: control back to the context block.
    """
    target_dict = getattr(target, "__dict__", None)
    if target_dict is not None:
        has_own_attribute = attribute_name in target_dict
        original_value = target_dict[attribute_name] if has_own_attribute else None
    else:
        has_own_attribute = True
        original_value = getattr(target, attribute_name)

    setattr(target, attribute_name, replacement)
    try:
        yield
    finally:
        if has_own_attribute:
            setattr(target, attribute_name, original_value)
        else:
            delattr(target, attribute_name)


class _FakeDataStream:
    """Fake dfVFS data stream for testing.

    Attributes:
      name (str): name of the data stream.
    """

    def __init__(self, is_default=True, name=""):
        """Initializes a fake data stream.

        Args:
          is_default (Optional[bool]): True if this is the default data stream.
          name (Optional[str]): name of the data stream.
        """
        self._is_default = is_default
        self.name = name

    def IsDefault(self):
        """Determines if the data stream is the default data stream.

        Returns:
          bool: True if the data stream is the default data stream.
        """
        return self._is_default


class _FakeFileEntry:
    """Fake dfVFS file entry for testing worker edge cases.

    Attributes:
      data_streams (list[object]): data streams of the file entry.
      entry_type (str): dfVFS file entry type.
      name (str): name of the file entry.
      path_spec (dfvfs.PathSpec): path specification of the file entry.
      sub_file_entries (list[object]): sub file entries.
      type_indicator (str): dfVFS type indicator.
    """

    def __init__(
        self,
        name="",
        path_spec=None,
        type_indicator=dfvfs_definitions.TYPE_INDICATOR_OS,
        is_allocated=True,
        is_file=True,
        is_root=False,
    ):
        """Initializes a fake file entry.

        Args:
          name (Optional[str]): name of the file entry.
          path_spec (Optional[dfvfs.PathSpec]): path specification.
          type_indicator (Optional[str]): dfVFS type indicator.
          is_allocated (Optional[bool]): True if the file entry is allocated.
          is_file (Optional[bool]): True if the file entry is a file.
          is_root (Optional[bool]): True if the file entry is the root.
        """
        self._file_object = None
        self._is_allocated = is_allocated
        self._is_allocated_error = None
        self._is_file = is_file
        self._is_root = is_root
        self.data_streams = []
        self.entry_type = dfvfs_definitions.FILE_ENTRY_TYPE_FILE
        self.name = name
        self.path_spec = path_spec
        self.sub_file_entries = []
        self.type_indicator = type_indicator

    def GetFileObject(self, data_stream_name=""):
        """Retrieves the file-like object.

        Args:
          data_stream_name (Optional[str]): name of the data stream.

        Returns:
          object: configured file object or None.
        """
        _ = data_stream_name
        return self._file_object

    def IsAllocated(self):
        """Determines if the file entry is allocated.

        Returns:
          bool: True if the file entry is allocated.

        Raises:
          Exception: configured allocation error if set.
        """
        if self._is_allocated_error:
            raise self._is_allocated_error
        return self._is_allocated

    def IsFile(self):
        """Determines if the file entry is a file.

        Returns:
          bool: True if the file entry is a file.
        """
        return self._is_file

    def IsRoot(self):
        """Determines if the file entry is the root.

        Returns:
          bool: True if the file entry is the root.
        """
        return self._is_root


class _RecordingProfiler:
    """Fake processing profiler that records StartTiming and StopTiming calls.

    Attributes:
      started (list[str]): timing names passed to StartTiming.
      stopped (list[str]): timing names passed to StopTiming.
    """

    def __init__(self):
        """Initializes a recording profiler."""
        self.started = []
        self.stopped = []

    def StartTiming(self, name):
        """Records a StartTiming call.

        Args:
          name (str): timing phase name.
        """
        self.started.append(name)

    def StopTiming(self, name):
        """Records a StopTiming call.

        Args:
          name (str): timing phase name.
        """
        self.stopped.append(name)


class _FakeArchiveTypeScanner:
    """Fake pysigscan archive type scanner for testing."""

    # pylint: disable=invalid-name
    def scan_file_object(self, unused_scan_state, unused_file_object):
        """No-op scan_file_object implementation."""
        return


class EventExtractionWorkerTest(shared_test_lib.BaseTestCase):
    """Tests for the event extraction worker."""

    # pylint: disable=protected-access

    def _CreateParserMediator(self, storage_writer):
        """Creates a parser mediator.

        Args:
          storage_writer (StorageWriter): storage writer.

        Returns:
          ParserMediator: parser mediator.
        """
        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )
        parser_mediator.SetStorageWriter(storage_writer)

        return parser_mediator

    def _GetEventDataOfEvent(self, storage_writer, event):
        """Retrieves the event data of an event.

        Args:
          storage_writer (FakeStorageWriter): storage writer.
          event (EventObject): event.

        Return:
          EventData: event data corresponding to the event.
        """
        event_data_identifier = event.GetEventDataIdentifier()
        return storage_writer.GetAttributeContainerByIdentifier(
            events.EventData.CONTAINER_TYPE, event_data_identifier
        )

    def _GetEventDataStreamOfEventData(self, storage_writer, event_data):
        """Retrieves the event data stream of event data.

        Args:
          storage_writer (FakeStorageWriter): storage writer.
          event_data (EventData): event data.

        Return:
          EventDataStream: event data stream corresponding to the event data.
        """
        event_data_stream_identifier = event_data.GetEventDataStreamIdentifier()
        return storage_writer.GetAttributeContainerByIdentifier(
            events.EventDataStream.CONTAINER_TYPE, event_data_stream_identifier
        )

    def _GetFakeFileEntry(self, location, file_data):
        """Retrieves a file entry of a file in a fake file system.

        Args:
          location (str): location of the file in the fake file system.
          file_data (bytes): data of the file.

        Returns:
          dfvfs.FileEntry: file entry.
        """
        file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
        file_system_builder.AddFile(location, file_data)

        path_spec = fake_path_spec.FakePathSpec(location=location)
        return file_system_builder.file_system.GetFileEntryByPathSpec(path_spec)

    def _GetHashesOfProcessedFileEntry(self, extraction_worker, file_entry):
        """Processes a file entry and retrieves the hashes of its event data stream.

        Args:
          extraction_worker (EventExtractionWorker): worker to process the file
              entry.
          file_entry (dfvfs.FileEntry): file entry.

        Returns:
          list[str]: MD5 hashes of the event data streams of the produced event
              data, where None represents an event data stream without a hash.
        """
        session = sessions.Session()

        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        storage_writer.Open()

        try:
            storage_writer.AddAttributeContainer(session)

            extraction_worker.ProcessFileEntry(parser_mediator, file_entry)

            md5_hashes = []
            for event_data in storage_writer.GetAttributeContainers("event_data"):
                event_data_stream = self._GetEventDataStreamOfEventData(
                    storage_writer, event_data
                )
                md5_hashes.append(getattr(event_data_stream, "md5_hash", None))

        finally:
            storage_writer.Close()

        return md5_hashes

    def _GetEventSourceLocations(self, storage_writer):
        """Retrieves the locations of the event sources.

        Args:
          storage_writer (FakeStorageWriter): storage writer.

        Returns:
          list[str]: sorted locations of the path specifications of the event
              sources.
        """
        return sorted(
            event_source.path_spec.location
            for event_source in storage_writer.GetAttributeContainers("event_source")
        )

    def _ProcessDirectoryTree(self, extraction_worker, path_spec):
        """Processes a directory tree with an extraction worker.

        Args:
          extraction_worker (EventExtractionWorker): extraction worker.
          path_spec (dfvfs.PathSpec): path specification of the root directory.

        Returns:
          collections.Counter: number of event data per data type.
        """
        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        parser_mediator.SetStorageWriter(storage_writer)

        extraction_worker.ProcessPathSpec(parser_mediator, path_spec)

        local_directory_path_spec = extraction_worker.PopLocalDirectoryPathSpec()
        while local_directory_path_spec:
            extraction_worker.ProcessPathSpec(
                parser_mediator, local_directory_path_spec
            )
            local_directory_path_spec = extraction_worker.PopLocalDirectoryPathSpec()

        event_source = storage_writer.GetFirstWrittenEventSource()
        while event_source:
            extraction_worker.ProcessPathSpec(parser_mediator, event_source.path_spec)
            event_source = storage_writer.GetNextWrittenEventSource()

        event_data_counts = collections.Counter(
            event_data.data_type
            for event_data in storage_writer.GetAttributeContainers("event_data")
        )

        storage_writer.Close()

        return event_data_counts

    def _GetTestFilePathSpec(self, path_segments):
        """Retrieves a path specification of a test file in the test data directory.

        Args:
          path_segments (list[str]): components of a path to a test file, relative
              to the test_data directory.

        Returns:
          dfvfs.PathSpec: path specification.

        Raises:
          SkipTest: if the path inside the test data directory does not exist and
              the test should be skipped.
        """
        test_file_path = self._GetTestFilePath(path_segments)
        self._SkipIfPathNotExists(test_file_path)

        return path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )

    def _GetTestNTFSFileEntry(self, parser_mediator, location):
        """Retrieves a file entry of the NTFS file system in a test image.

        Args:
          parser_mediator (ParserMediator): parser mediator.
          location (str): location of the file entry in the NTFS file system.

        Returns:
          dfvfs.FileEntry: file entry.

        Raises:
          SkipTest: if the path inside the test data directory does not exist and
              the test should be skipped.
        """
        # Note that the image file is a RAW (VMDK flat) image.
        path_spec = self._GetTestFilePathSpec(["multi_partition_image.vmdk"])
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK_PARTITION,
            location="/p1",
            part_index=2,
            start_offset=0x00010000,
            parent=path_spec,
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location=location, parent=path_spec
        )

        return path_spec_resolver.Resolver.OpenFileEntry(
            path_spec, resolver_context=parser_mediator.resolver_context
        )

    def _TestProcessPathSpec(
        self,
        storage_writer,
        path_spec,
        expected_event_data_counts,
        archive_types_string=None,
        extraction_worker=None,
    ):
        """Tests processing a path specification.

        Args:
          storage_writer (StorageWriter): storage writer.
          path_spec (dfvfs.PathSpec): path specification.
          expected_event_data_counts (dict[str, int|list[int]]): expected counts
              of number of event data containers per data type.
          archive_types_string (Optional[str]): comma separated archive types for
              which embedded file entries should be processed.
          extraction_worker (Optional[EventExtractionWorker]): worker to process
              the path specification. If None, a new worker will be created.
        """
        session = sessions.Session()

        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )

        parser_mediator.SetStorageWriter(storage_writer)

        if not extraction_worker:
            configuration = configurations.ExtractionConfiguration()
            configuration.archive_types_string = archive_types_string

            extraction_worker = worker.EventExtractionWorker()
            extraction_worker.SetExtractionConfiguration(configuration)

        storage_writer.Open()

        try:
            storage_writer.AddAttributeContainer(session)

            extraction_worker.ProcessPathSpec(parser_mediator, path_spec)
            event_source = storage_writer.GetFirstWrittenEventSource()
            while event_source:
                extraction_worker.ProcessPathSpec(
                    parser_mediator, event_source.path_spec
                )
                event_source = storage_writer.GetNextWrittenEventSource()

            storage_writer.UpdateAttributeContainer(session)

            if expected_event_data_counts:
                self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

        finally:
            storage_writer.Close()

    def CheckEventDataCounts(self, storage_writer, expected_event_data_counts):
        """Asserts that the number of events per data type matches.

        Args:
          storage_writer (FakeStorageWriter): storage writer.
          expected_event_data_counts (dict[str, int|list[int]]): expected counts
              of number of event data containers per data type.
        """
        event_counters = collections.Counter()
        for event_data in storage_writer.GetAttributeContainers("event_data"):
            event_counters[event_data.data_type] += 1

        for data_type, expected_event_count in expected_event_data_counts.items():
            event_count = event_counters.pop(data_type, 0)
            if isinstance(expected_event_count, list):
                self.assertIn(event_count, expected_event_count)
            else:
                self.assertEqual(
                    event_count,
                    expected_event_count,
                    (f'data type: "{data_type:s}" does not match expected value'),
                )

        # Ensure there are no events left unaccounted for.
        self.assertEqual(event_counters, collections.Counter())

    def testAnalyzeDataStream(self):
        """Tests the _AnalyzeDataStream function."""
        session = sessions.Session()

        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        extraction_worker = worker.EventExtractionWorker()

        test_analyzer = analyzers_manager_test.TestAnalyzer()
        self.assertEqual(len(test_analyzer.GetResults()), 0)

        extraction_worker._analyzers = [test_analyzer]

        storage_writer.Open()

        storage_writer.AddAttributeContainer(session)

        file_entry = self._GetTestFileEntry(["syslog.tgz"])
        parser_mediator.SetFileEntry(file_entry)

        display_name = parser_mediator.GetDisplayName()
        event_data_stream = events.EventDataStream()

        extraction_worker._AnalyzeDataStream(
            file_entry, "", display_name, event_data_stream
        )

        storage_writer.UpdateAttributeContainer(session)

        storage_writer.Close()

        self.assertIsNotNone(event_data_stream)

        event_attribute = getattr(event_data_stream, "test_result", None)
        self.assertEqual(event_attribute, "is_vegetable")

    def testAnalyzeFileObject(self):
        """Tests the _AnalyzeFileObject function."""
        session = sessions.Session()

        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        extraction_worker = worker.EventExtractionWorker()

        test_analyzer = analyzers_manager_test.TestAnalyzer()
        self.assertEqual(len(test_analyzer.GetResults()), 0)

        extraction_worker._analyzers = [test_analyzer]

        storage_writer.Open()

        storage_writer.AddAttributeContainer(session)

        file_entry = self._GetTestFileEntry(["syslog.tgz"])
        parser_mediator.SetFileEntry(file_entry)

        file_object = file_entry.GetFileObject()
        display_name = parser_mediator.GetDisplayName()
        event_data_stream = events.EventDataStream()

        extraction_worker._AnalyzeFileObject(
            file_object, display_name, event_data_stream
        )

        storage_writer.UpdateAttributeContainer(session)

        storage_writer.Close()

        self.assertIsNotNone(event_data_stream)

        event_attribute = getattr(event_data_stream, "test_result", None)
        self.assertEqual(event_attribute, "is_vegetable")

    def testCanSkipDataStream(self):
        """Tests the _CanSkipDataStream function."""
        extraction_worker = worker.EventExtractionWorker()

        file_entry = self._GetTestFileEntry(["syslog.tgz"])

        result = extraction_worker._CanSkipDataStream(file_entry, None)
        self.assertFalse(result)

    def testCanSkipContentExtraction(self):
        """Tests the _CanSkipContentExtraction function."""
        extraction_worker = worker.EventExtractionWorker()

        file_entry = self._GetTestFileEntry(["syslog.tgz"])

        result = extraction_worker._CanSkipContentExtraction(file_entry)
        self.assertFalse(result)

        file_entry = self._GetFakeFileEntry("/pagefile.sys", b"pagefile")

        result = extraction_worker._CanSkipContentExtraction(file_entry)
        self.assertTrue(result)

        file_entry = self._GetFakeFileEntry("/Windows/pagefile.sys", b"pagefile")

        result = extraction_worker._CanSkipContentExtraction(file_entry)
        self.assertFalse(result)

    def testExtractContentFromDataStream(self):
        """Tests the _ExtractContentFromDataStream function."""
        session = sessions.Session()

        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat,text/syslog_traditional"
        )

        test_analyzer = analyzers_manager_test.TestAnalyzer()
        self.assertEqual(len(test_analyzer.GetResults()), 0)

        extraction_worker._analyzers = [test_analyzer]

        storage_writer.Open()

        storage_writer.AddAttributeContainer(session)

        file_entry = self._GetTestFileEntry(["syslog", "syslog"])
        parser_mediator.SetFileEntry(file_entry)

        extraction_worker._ExtractContentFromDataStream(parser_mediator, file_entry, "")

        storage_writer.UpdateAttributeContainer(session)

        # Only the content is extracted, so no file system metadata is expected.
        expected_event_data_counts = {"syslog:cron:task_run": 3, "syslog:line": 13}
        self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

        self.assertEqual(
            extraction_worker.processing_status,
            definitions.STATUS_INDICATOR_RUNNING,
        )

        storage_writer.Close()

    def testExtractMetadataFromFileEntry(self):
        """Tests the _ExtractMetadataFromFileEntry function."""
        session = sessions.Session()

        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat,text/syslog_traditional"
        )

        test_analyzer = analyzers_manager_test.TestAnalyzer()
        self.assertEqual(len(test_analyzer.GetResults()), 0)

        extraction_worker._analyzers = [test_analyzer]

        storage_writer.Open()

        storage_writer.AddAttributeContainer(session)

        file_entry = self._GetTestFileEntry(["syslog", "syslog"])
        parser_mediator.SetFileEntry(file_entry)

        extraction_worker._ExtractMetadataFromFileEntry(parser_mediator, file_entry, "")

        storage_writer.UpdateAttributeContainer(session)

        # Only the file system metadata is extracted, so no content is expected.
        expected_event_data_counts = {"fs:stat": 1}
        self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

        self.assertEqual(
            extraction_worker.processing_status,
            definitions.STATUS_INDICATOR_RUNNING,
        )

        storage_writer.Close()

    def testGetCompressedStreamTypes(self):
        """Tests the _GetCompressedStreamTypes function."""
        session = sessions.Session()

        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator.SetStorageWriter(storage_writer)

        extraction_worker = worker.EventExtractionWorker()

        test_analyzer = analyzers_manager_test.TestAnalyzer()
        self.assertEqual(len(test_analyzer.GetResults()), 0)

        extraction_worker._analyzers = [test_analyzer]

        storage_writer.Open()

        storage_writer.AddAttributeContainer(session)

        extraction_worker = worker.EventExtractionWorker()

        path_spec = self._GetTestFilePathSpec(["syslog.tgz"])

        type_indicators = extraction_worker._GetCompressedStreamTypes(
            parser_mediator, path_spec
        )
        self.assertEqual(type_indicators, [dfvfs_definitions.TYPE_INDICATOR_GZIP])

        storage_writer.UpdateAttributeContainer(session)

        storage_writer.Close()

    def testIsMetadataFile(self):
        """Tests the _IsMetadataFile function."""
        extraction_worker = worker.EventExtractionWorker()

        file_entry = self._GetTestFileEntry(["syslog.tgz"])

        result = extraction_worker._IsMetadataFile(file_entry)
        self.assertFalse(result)

    def testProcessArchiveType(self):
        """Tests the _ProcessArchiveType function."""
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )

        path_spec = self._GetTestFilePathSpec(["syslog.tar"])

        storage_writer.Open()

        try:
            extraction_worker._ProcessArchiveType(
                parser_mediator, path_spec, dfvfs_definitions.TYPE_INDICATOR_TAR
            )

            event_sources = list(storage_writer.GetAttributeContainers("event_source"))
            self.assertEqual(len(event_sources), 1)

            event_source_path_spec = event_sources[0].path_spec
            self.assertEqual(
                event_source_path_spec.type_indicator,
                dfvfs_definitions.TYPE_INDICATOR_TAR,
            )
            self.assertEqual(event_source_path_spec.location, "/syslog")
            self.assertEqual(event_source_path_spec.parent, path_spec)

            self.assertEqual(
                extraction_worker.processing_status,
                definitions.STATUS_INDICATOR_COLLECTING,
            )

            # Test with a data stream that does not contain the archive type.
            path_spec = self._GetTestFilePathSpec(["syslog", "syslog"])

            extraction_worker._ProcessArchiveType(
                parser_mediator, path_spec, dfvfs_definitions.TYPE_INDICATOR_TAR
            )

            number_of_event_sources = storage_writer.GetNumberOfAttributeContainers(
                "event_source"
            )
            self.assertEqual(number_of_event_sources, 1)

        finally:
            storage_writer.Close()

    def testProcessCompressedStreamTypes(self):
        """Tests the _ProcessCompressedStreamTypes function."""
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )

        path_spec = self._GetTestFilePathSpec(["syslog.bz2"])
        file_entry = self._GetTestFileEntry(["syslog.bz2"])
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            # Test without type indicators.
            extraction_worker._ProcessCompressedStreamTypes(
                parser_mediator, path_spec, []
            )

            number_of_event_sources = storage_writer.GetNumberOfAttributeContainers(
                "event_source"
            )
            self.assertEqual(number_of_event_sources, 0)

            self.assertEqual(
                extraction_worker.processing_status, definitions.STATUS_INDICATOR_IDLE
            )

            type_indicators = [
                dfvfs_definitions.TYPE_INDICATOR_BZIP2,
                dfvfs_definitions.TYPE_INDICATOR_GZIP,
                dfvfs_definitions.TYPE_INDICATOR_XZ,
                "bogus",
            ]
            extraction_worker._ProcessCompressedStreamTypes(
                parser_mediator, path_spec, type_indicators
            )

            self.assertEqual(
                extraction_worker.processing_status,
                definitions.STATUS_INDICATOR_COLLECTING,
            )

            event_sources = list(storage_writer.GetAttributeContainers("event_source"))
            self.assertEqual(len(event_sources), 3)

            event_source_path_spec = event_sources[0].path_spec
            self.assertEqual(
                event_source_path_spec.type_indicator,
                dfvfs_definitions.TYPE_INDICATOR_COMPRESSED_STREAM,
            )
            self.assertEqual(
                event_source_path_spec.compression_method,
                dfvfs_definitions.COMPRESSION_METHOD_BZIP2,
            )
            self.assertEqual(event_source_path_spec.parent, path_spec)

            event_source_path_spec = event_sources[1].path_spec
            self.assertEqual(
                event_source_path_spec.type_indicator,
                dfvfs_definitions.TYPE_INDICATOR_GZIP,
            )
            self.assertEqual(event_source_path_spec.parent, path_spec)

            event_source_path_spec = event_sources[2].path_spec
            self.assertEqual(
                event_source_path_spec.type_indicator,
                dfvfs_definitions.TYPE_INDICATOR_COMPRESSED_STREAM,
            )
            self.assertEqual(
                event_source_path_spec.compression_method,
                dfvfs_definitions.COMPRESSION_METHOD_XZ,
            )

            # The unsupported type indicator should result in a warning.
            warnings = list(storage_writer.GetAttributeContainers("extraction_warning"))
            self.assertEqual(len(warnings), 1)
            self.assertIn("bogus", warnings[0].message)

        finally:
            storage_writer.Close()

    def testProcessDirectory(self):
        """Tests the _ProcessDirectory function."""
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )

        file_entry = self._GetTestFileEntry(["testdir"])
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            extraction_worker._ProcessDirectory(parser_mediator, file_entry)

            self.assertEqual(
                extraction_worker.processing_status,
                definitions.STATUS_INDICATOR_RUNNING,
            )

            file_names = sorted(
                [
                    os.path.basename(event_source.path_spec.location)
                    for event_source in storage_writer.GetAttributeContainers(
                        "event_source"
                    )
                ]
            )
            self.assertEqual(
                file_names, ["filter2.txt", "filter_1.txt", "filter_3.txt"]
            )

            # The directory itself is collected but not parsed.
            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 0)

        finally:
            storage_writer.Close()

    def testProcessFileEntry(self):
        """Tests the _ProcessFileEntry function."""
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat,mft,text/syslog_traditional"
        )

        # Test a regular file.
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_entry = self._GetTestFileEntry(["syslog", "syslog"])
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            extraction_worker._ProcessFileEntry(parser_mediator, file_entry)

            expected_event_data_counts = {
                "fs:stat": 1,
                "syslog:cron:task_run": 3,
                "syslog:line": 13,
            }
            self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

            number_of_event_data_streams = (
                storage_writer.GetNumberOfAttributeContainers("event_data_stream")
            )
            self.assertEqual(number_of_event_data_streams, 1)

        finally:
            storage_writer.Close()

        # Test a directory, of which only the metadata is extracted.
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_entry = self._GetTestFileEntry(["testdir"])
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            extraction_worker._ProcessFileEntry(parser_mediator, file_entry)

            expected_event_data_counts = {"fs:stat": 1}
            self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

            number_of_event_sources = storage_writer.GetNumberOfAttributeContainers(
                "event_source"
            )
            self.assertEqual(number_of_event_sources, 0)

        finally:
            storage_writer.Close()

        # Test a NTFS metadata file.
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_entry = self._GetTestNTFSFileEntry(parser_mediator, "/$MFT")
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            extraction_worker._ProcessFileEntry(parser_mediator, file_entry)

            expected_event_data_counts = {"fs:stat": 1, "fs:stat:ntfs": 44}
            self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

        finally:
            storage_writer.Close()

    def testProcessFileEntryDataStream(self):
        """Tests the _ProcessFileEntryDataStream function."""
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat,text/syslog_traditional"
        )

        file_entry = self._GetTestFileEntry(["syslog", "syslog"])

        # Test with the default data stream.
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            extraction_worker._ProcessFileEntryDataStream(
                parser_mediator, file_entry, file_entry.GetDataStream("")
            )

            expected_event_data_counts = {
                "fs:stat": 1,
                "syslog:cron:task_run": 3,
                "syslog:line": 13,
            }
            self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

            event_data_streams = list(
                storage_writer.GetAttributeContainers("event_data_stream")
            )
            self.assertEqual(len(event_data_streams), 1)
            self.assertEqual(event_data_streams[0].path_spec, file_entry.path_spec)

        finally:
            storage_writer.Close()

        # Test without a data stream, of which only the metadata is extracted.
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            extraction_worker._ProcessFileEntryDataStream(
                parser_mediator, file_entry, None
            )

            expected_event_data_counts = {"fs:stat": 1}
            self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

            number_of_event_data_streams = (
                storage_writer.GetNumberOfAttributeContainers("event_data_stream")
            )
            self.assertEqual(number_of_event_data_streams, 0)

        finally:
            storage_writer.Close()

    def testProcessMetadataFile(self):
        """Tests the _ProcessMetadataFile function."""
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat,mft"
        )

        # Test a $MFT metadata file, which is parsed by the MFT parser.
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_entry = self._GetTestNTFSFileEntry(parser_mediator, "/$MFT")
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            extraction_worker._ProcessMetadataFile(parser_mediator, file_entry)

            expected_event_data_counts = {"fs:stat": 1, "fs:stat:ntfs": 44}
            self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

            number_of_event_data_streams = (
                storage_writer.GetNumberOfAttributeContainers("event_data_stream")
            )
            self.assertEqual(number_of_event_data_streams, 1)

            self.assertEqual(
                extraction_worker.processing_status,
                definitions.STATUS_INDICATOR_EXTRACTING,
            )

        finally:
            storage_writer.Close()

        # Test a $BadClus metadata file, which has 2 data streams but is not
        # parsed further.
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_entry = self._GetTestNTFSFileEntry(parser_mediator, "/$BadClus")
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            extraction_worker._ProcessMetadataFile(parser_mediator, file_entry)

            expected_event_data_counts = {"fs:stat": 1}
            self.CheckEventDataCounts(storage_writer, expected_event_data_counts)

            data_stream_names = sorted(
                [
                    getattr(event_data_stream.path_spec, "data_stream", None) or ""
                    for event_data_stream in storage_writer.GetAttributeContainers(
                        "event_data_stream"
                    )
                ]
            )
            self.assertEqual(data_stream_names, ["", "$Bad"])

        finally:
            storage_writer.Close()

    # TODO: add tests for _SetHashers
    # TODO: add tests for _SetYaraRules
    # TODO: add tests for GetAnalyzerNames

    def testProcessPathSpecFile(self):
        """Tests the ProcessPathSpec function on a file."""
        path_spec = self._GetTestFilePathSpec(["syslog", "syslog"])
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {
            "fs:stat": 1,
            "syslog:cron:task_run": 3,
            "syslog:line": 13,
        }

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

    def testProcessPathSpecCompressedFileGZIP(self):
        """Tests the ProcessPathSpec function on a gzip compressed file."""
        path_spec = self._GetTestFilePathSpec(["syslog.gz"])
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {
            "fs:stat": 2,
            "syslog:cron:task_run": 3,
            "syslog:line": 9,
        }

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

    def testProcessPathSpecCompressedFileBZIP2(self):
        """Tests the ProcessPathSpec function on a bzip2 compressed file."""
        path_spec = self._GetTestFilePathSpec(["syslog.bz2"])
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {
            "fs:stat": 1,
            "syslog:cron:task_run": 3,
            "syslog:line": 9,
        }

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

    def testProcessPathSpecCompressedFileXZ(self):
        """Tests the ProcessPathSpec function on a xz compressed file."""
        path_spec = self._GetTestFilePathSpec(["syslog.xz"])
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {
            "fs:stat": 1,
            "syslog:cron:task_run": 3,
            "syslog:line": 9,
        }

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

    def testProcessPathSpec(self):
        """Tests the ProcessPathSpec function on an archive file."""
        test_file_path = self._GetTestFilePath(["syslog.tar"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TAR, location="/syslog", parent=path_spec
        )

        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {
            "fs:stat": 1,
            "syslog:cron:task_run": 3,
            "syslog:line": 9,
        }

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

        # Process an archive file without "process archive files" mode.
        path_spec = self._GetTestFilePathSpec(["syslog.tar"])
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {"fs:stat": 1}

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

        # Process an archive file with "process archive files" mode.
        path_spec = self._GetTestFilePathSpec(["syslog.tar"])
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {
            "fs:stat": 2,
            "syslog:cron:task_run": 3,
            "syslog:line": 9,
        }

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            archive_types_string="tar,zip",
        )

    def testProcessPathSpecCompressedArchive(self):
        """Tests the ProcessPathSpec function on a compressed archive file."""
        test_file_path = self._GetTestFilePath(["syslog.tgz"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_GZIP, parent=path_spec
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TAR, location="/syslog", parent=path_spec
        )

        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {
            "fs:stat": 1,
            "syslog:cron:task_run": 3,
            "syslog:line": 9,
        }

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

        # Process an archive file with "process archive files" mode.
        path_spec = self._GetTestFilePathSpec(["syslog.tgz"])
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {
            "fs:stat": 3,
            "syslog:cron:task_run": 3,
            "syslog:line": 9,
        }

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            archive_types_string="tar,zip",
        )

    def testProcessPathSpecWithLocalDirectoryProcessing(self):
        """Tests the ProcessPathSpec function with local directory processing."""
        test_file_path = self._GetTestFilePath(["ext4.raw"])
        self._SkipIfPathNotExists(test_file_path)

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_EXT, location="/", parent=os_path_spec
        )

        resolver_context = context.Context()
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=resolver_context
        )

        # Sub directories are produced as event sources by default.
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        parser_mediator.SetStorageWriter(storage_writer)

        extraction_worker = worker.EventExtractionWorker()
        extraction_worker.ProcessPathSpec(parser_mediator, path_spec)

        self.assertEqual(
            self._GetEventSourceLocations(storage_writer),
            ["/a_directory", "/a_link", "/lost+found", "/passwords.txt"],
        )
        self.assertIsNone(extraction_worker.PopLocalDirectoryPathSpec())

        storage_writer.Close()

        # Sub directories are processed locally.
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        parser_mediator.SetStorageWriter(storage_writer)

        extraction_worker = worker.EventExtractionWorker()
        extraction_worker.SetLocalDirectoryProcessing(True)
        extraction_worker.ProcessPathSpec(parser_mediator, path_spec)

        self.assertEqual(
            self._GetEventSourceLocations(storage_writer),
            ["/a_link", "/passwords.txt"],
        )

        local_directory_locations = []
        local_directory_path_spec = extraction_worker.PopLocalDirectoryPathSpec()
        while local_directory_path_spec:
            local_directory_locations.append(local_directory_path_spec.location)
            extraction_worker.ProcessPathSpec(
                parser_mediator, local_directory_path_spec
            )
            local_directory_path_spec = extraction_worker.PopLocalDirectoryPathSpec()

        self.assertEqual(
            sorted(local_directory_locations), ["/a_directory", "/lost+found"]
        )
        self.assertEqual(
            self._GetEventSourceLocations(storage_writer),
            [
                "/a_directory/a_file",
                "/a_directory/another_file",
                "/a_link",
                "/passwords.txt",
            ],
        )

        storage_writer.Close()

        # Excluded sub directories are produced as event sources.
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        parser_mediator.SetStorageWriter(storage_writer)

        find_spec = file_system_searcher.FindSpec(
            case_sensitive=False, location="/a_directory", location_separator="/"
        )
        extraction_worker = worker.EventExtractionWorker()
        extraction_worker.SetLocalDirectoryProcessing(
            True, excluded_find_specs=[find_spec]
        )
        extraction_worker.ProcessPathSpec(parser_mediator, path_spec)

        self.assertEqual(
            self._GetEventSourceLocations(storage_writer),
            ["/a_directory", "/a_link", "/passwords.txt"],
        )

        local_directory_path_spec = extraction_worker.PopLocalDirectoryPathSpec()
        self.assertEqual(local_directory_path_spec.location, "/lost+found")
        self.assertIsNone(extraction_worker.PopLocalDirectoryPathSpec())

        storage_writer.Close()

        # Sub directories that were not processed are produced as event sources.
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        parser_mediator.SetStorageWriter(storage_writer)

        extraction_worker = worker.EventExtractionWorker()
        extraction_worker.SetLocalDirectoryProcessing(True)
        extraction_worker.ProcessPathSpec(parser_mediator, path_spec)
        extraction_worker.ProduceLocalDirectoryEventSources(parser_mediator)

        self.assertEqual(
            self._GetEventSourceLocations(storage_writer),
            ["/a_directory", "/a_link", "/lost+found", "/passwords.txt"],
        )
        for event_source in storage_writer.GetAttributeContainers("event_source"):
            if event_source.path_spec.location in ("/a_directory", "/lost+found"):
                self.assertEqual(
                    event_source.file_entry_type,
                    dfvfs_definitions.FILE_ENTRY_TYPE_DIRECTORY,
                )

        self.assertIsNone(extraction_worker.PopLocalDirectoryPathSpec())

        storage_writer.Close()

        # The same event data is extracted with and without local directory
        # processing.
        extraction_worker = worker.EventExtractionWorker()
        expected_event_data_counts = self._ProcessDirectoryTree(
            extraction_worker, path_spec
        )
        self.assertEqual(expected_event_data_counts["fs:stat"], 6)

        extraction_worker = worker.EventExtractionWorker()
        extraction_worker.SetLocalDirectoryProcessing(True)
        event_data_counts = self._ProcessDirectoryTree(extraction_worker, path_spec)

        self.assertEqual(event_data_counts, expected_event_data_counts)

    def testProcessPathSpecWithLocalDirectoryProcessingAndMountPoint(self):
        """Tests the ProcessPathSpec function with an excluded sub directory."""
        parser_mediator = parsers_mediator.ParserMediator(
            resolver_context=context.Context()
        )

        with shared_test_lib.TempDirectory() as temp_directory:
            a_directory = os.path.join(temp_directory, "a_directory")
            another_directory = os.path.join(temp_directory, "another_directory")
            os.mkdir(a_directory)
            os.mkdir(another_directory)

            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=temp_directory
            )
            find_spec = file_system_searcher.FindSpec(
                case_sensitive=False, location="/a_directory", location_separator="/"
            )

            storage_writer = fake_writer.FakeStorageWriter()
            storage_writer.Open()
            parser_mediator.SetStorageWriter(storage_writer)

            extraction_worker = worker.EventExtractionWorker()
            extraction_worker.SetLocalDirectoryProcessing(
                True, excluded_find_specs=[find_spec], mount_points=[path_spec]
            )
            extraction_worker.ProcessPathSpec(parser_mediator, path_spec)

            # The excluded sub directory is produced as an event source.
            self.assertEqual(
                self._GetEventSourceLocations(storage_writer), [a_directory]
            )

            local_directory_path_spec = extraction_worker.PopLocalDirectoryPathSpec()
            self.assertEqual(local_directory_path_spec.location, another_directory)
            self.assertIsNone(extraction_worker.PopLocalDirectoryPathSpec())

            storage_writer.Close()

    def testProcessPathSpecDMG(self):
        """Tests the ProcessPathSpec function on a DMG image."""
        test_file_path = self._GetTestFilePath(["hfsplus_zlib.dmg"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_MODI, parent=path_spec
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_GPT, location="/p1", parent=path_spec
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_HFS, location="/", parent=path_spec
        )
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {"fs:stat": 7}

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

    def testProcessPathSpecTarWithDMG(self):
        """Tests the ProcessPathSpec function on a TAR with a DMG image."""
        test_file_path = self._GetTestFilePath(["hfsplus_zlib.dmg.tar"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {"fs:stat": 2}

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            archive_types_string="tar",
        )

        expected_event_data_counts = {"fs:stat": 9}

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            archive_types_string="modi,tar",
        )

    def testProcessPathSpecISO(self):
        """Tests the ProcessPathSpec function on an ISO image."""
        test_file_path = self._GetTestFilePath(["iso9660.raw"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_RAW, parent=path_spec
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=path_spec
        )
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {"fs:stat": 5}

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

    def testProcessPathSpecTarWithISO(self):
        """Tests the ProcessPathSpec function on a TAR with an ISO image."""
        test_file_path = self._GetTestFilePath(["iso9660.raw.tar"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {"fs:stat": 2}

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            archive_types_string="tar",
        )

        expected_event_data_counts = {"fs:stat": 7}

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            archive_types_string="iso9660,tar",
        )

    def testProcessPathSpecVHD(self):
        """Tests the ProcessPathSpec function on a VHD image."""
        test_file_path = self._GetTestFilePath(["image.vhd"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_VHDI, parent=path_spec
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_EXT, location="/", parent=path_spec
        )
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {"fs:stat": 5}

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

    def testProcessPathSpecTarWithVHD(self):
        """Tests the ProcessPathSpec function on a TAR with a VHD image."""
        test_file_path = self._GetTestFilePath(["image.vhd.tar"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {"fs:stat": 2}

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            archive_types_string="tar",
        )

        expected_event_data_counts = {"fs:stat": 7}

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            archive_types_string="tar,vhdi",
        )

    def testProcessPathSpecVMDK(self):
        """Tests the ProcessPathSpec function on a VMDK with symbolic links."""
        test_file_path = self._GetTestFilePath(["image.vmdk"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_VMDK, parent=path_spec
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_EXT, location="/", parent=path_spec
        )
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {"fs:stat": 6}

        self._TestProcessPathSpec(storage_writer, path_spec, expected_event_data_counts)

    # TODO: add tests for SetExtractionConfiguration

    def testSetAnalyzersProfiler(self):
        """Tests the SetAnalyzersProfiler function."""
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )
        extraction_worker._analyzers = [analyzers_manager_test.TestAnalyzer()]

        file_entry = self._GetTestFileEntry(["syslog.tgz"])
        file_object = file_entry.GetFileObject()

        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            analyzers_profiler = profilers.AnalyzersProfiler(
                "test", profiling_configuration
            )
            analyzers_profiler.Start()

            try:
                extraction_worker.SetAnalyzersProfiler(analyzers_profiler)
                self.assertEqual(
                    extraction_worker._analyzers_profiler, analyzers_profiler
                )

                event_data_stream = events.EventDataStream()
                extraction_worker._AnalyzeFileObject(
                    file_object, "syslog.tgz", event_data_stream
                )

            finally:
                analyzers_profiler.Stop()

        self.assertEqual(
            list(analyzers_profiler._profile_measurements.keys()), ["testanalyze"]
        )

        extraction_worker.SetAnalyzersProfiler(None)
        self.assertIsNone(extraction_worker._analyzers_profiler)

    def testSetProcessingProfiler(self):
        """Tests the SetProcessingProfiler function."""
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )
        extraction_worker._analyzers = [analyzers_manager_test.TestAnalyzer()]

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_entry = self._GetTestFileEntry(["syslog.tgz"])
        parser_mediator.SetFileEntry(file_entry)

        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            processing_profiler = profilers.ProcessingProfiler(
                "test", profiling_configuration
            )
            processing_profiler.Start()

            storage_writer.Open()

            try:
                extraction_worker.SetProcessingProfiler(processing_profiler)
                self.assertEqual(
                    extraction_worker._processing_profiler, processing_profiler
                )

                extraction_worker._ProcessFileEntryDataStream(
                    parser_mediator, file_entry, file_entry.GetDataStream("")
                )

            finally:
                storage_writer.Close()
                processing_profiler.Stop()

        self.assertEqual(
            sorted(processing_profiler._profile_measurements.keys()),
            ["analyzing", "extracting"],
        )

        extraction_worker.SetProcessingProfiler(None)
        self.assertIsNone(extraction_worker._processing_profiler)

    def testSignalAbort(self):
        """Tests the SignalAbort function."""
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )
        self.assertFalse(extraction_worker._abort)

        extraction_worker.SignalAbort()
        self.assertTrue(extraction_worker._abort)

        # An aborted worker should no longer produce event sources.
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_entry = self._GetTestFileEntry(["testdir"])
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            extraction_worker._ProcessDirectory(parser_mediator, file_entry)

            number_of_event_sources = storage_writer.GetNumberOfAttributeContainers(
                "event_source"
            )
            self.assertEqual(number_of_event_sources, 0)

        finally:
            storage_writer.Close()

    def testExtractionWorkerHashing(self):
        """Test that the worker sets up and runs hashing code correctly."""
        extraction_worker = worker.EventExtractionWorker()

        extraction_worker._SetHashers("md5")
        self.assertIn("hashing", extraction_worker.GetAnalyzerNames())

        path_spec = self._GetTestFilePathSpec(["empty_file"])
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {"fs:stat": 1}

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            extraction_worker=extraction_worker,
        )

        storage_writer.Open()

        empty_file_md5 = "d41d8cd98f00b204e9800998ecf8427e"
        for event in storage_writer.GetSortedEvents():
            event_data = self._GetEventDataOfEvent(storage_writer, event)
            event_data_stream = self._GetEventDataStreamOfEventData(
                storage_writer, event_data
            )

            self.assertEqual(event_data_stream.md5_hash, empty_file_md5)

        storage_writer.Close()

    def testExtractionWorkerHashingSkipExcludedFiles(self):
        """Tests that the worker skips hashing of files excluded from extraction."""
        pagefile_md5 = "5df5c29e8a832e37deb6dfab14da9597"

        configuration = configurations.ExtractionConfiguration()
        configuration.hasher_names_string = "md5"

        extraction_worker = worker.EventExtractionWorker()
        extraction_worker.SetExtractionConfiguration(configuration)

        file_entry = self._GetFakeFileEntry("/pagefile.sys", b"pagefile")
        md5_hashes = self._GetHashesOfProcessedFileEntry(extraction_worker, file_entry)
        self.assertEqual(md5_hashes, [pagefile_md5])

        configuration.hasher_skip_excluded_files = True

        extraction_worker = worker.EventExtractionWorker()
        extraction_worker.SetExtractionConfiguration(configuration)

        file_entry = self._GetFakeFileEntry("/pagefile.sys", b"pagefile")
        md5_hashes = self._GetHashesOfProcessedFileEntry(extraction_worker, file_entry)
        self.assertEqual(md5_hashes, [None])

        # A file that is not excluded from content extraction is still hashed.
        file_entry = self._GetTestFileEntry(["empty_file"])
        md5_hashes = self._GetHashesOfProcessedFileEntry(extraction_worker, file_entry)
        self.assertEqual(md5_hashes, ["d41d8cd98f00b204e9800998ecf8427e"])

    @unittest.skipIf(yara is None, "missing yara support")
    def testExtractionWorkerHashingSkipExcludedFilesWithYara(self):
        """Tests that files excluded from extraction are still matched with Yara."""
        configuration = configurations.ExtractionConfiguration()
        configuration.hasher_names_string = "md5"
        configuration.hasher_skip_excluded_files = True
        configuration.yara_rules_string = (
            'rule test_pagefile { strings: $a = "pagefile" condition: $a }'
        )
        extraction_worker = worker.EventExtractionWorker()
        extraction_worker.SetExtractionConfiguration(configuration)

        file_entry = self._GetFakeFileEntry("/pagefile.sys", b"pagefile")

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        storage_writer.Open()

        try:
            extraction_worker.ProcessFileEntry(parser_mediator, file_entry)

            event_data_streams = list(
                storage_writer.GetAttributeContainers("event_data_stream")
            )
            self.assertEqual(len(event_data_streams), 1)
            self.assertIsNone(event_data_streams[0].md5_hash)
            self.assertEqual(event_data_streams[0].yara_match, ["test_pagefile"])

        finally:
            storage_writer.Close()

    def testProcessFileEntryDataStreamSkipHashers(self):
        """Tests that only the default data stream of an excluded file is not hashed."""
        configuration = configurations.ExtractionConfiguration()
        configuration.hasher_names_string = "md5"
        configuration.hasher_skip_excluded_files = True
        configuration.process_compressed_streams = False

        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )
        extraction_worker.SetExtractionConfiguration(configuration)

        skip_hashers_per_data_stream = {}

        def _AnalyzeDataStream(
            unused_file_entry, data_stream_name, *unused_args, skip_hashers=False
        ):
            skip_hashers_per_data_stream[data_stream_name] = skip_hashers

        setattr(extraction_worker, "_AnalyzeDataStream", _AnalyzeDataStream)
        setattr(
            extraction_worker,
            "_ExtractContentFromDataStream",
            lambda *unused_args: None,
        )

        file_entry = self._GetFakeFileEntry("/pagefile.sys", b"pagefile")

        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        parser_mediator.SetFileEntry(file_entry)

        storage_writer.Open()

        try:
            for name in ("", "test"):
                data_stream = _FakeDataStream(is_default=not name, name=name)
                extraction_worker._ProcessFileEntryDataStream(
                    parser_mediator, file_entry, data_stream
                )

        finally:
            storage_writer.Close()

        self.assertEqual(skip_hashers_per_data_stream, {"": True, "test": False})

        # Without the option an error while determining if the file is excluded should
        # not prevent the file from being hashed.
        extraction_worker._hasher_skip_excluded_files = False
        skip_hashers_per_data_stream.clear()

        def _CanSkipContentExtraction(*unused_args, **unused_kwargs):
            raise dfvfs_errors.BackEndError("test")

        setattr(
            extraction_worker, "_CanSkipContentExtraction", _CanSkipContentExtraction
        )

        storage_writer.Open()

        try:
            data_stream = _FakeDataStream(is_default=True, name="")
            with self.assertRaises(dfvfs_errors.BackEndError):
                extraction_worker._ProcessFileEntryDataStream(
                    parser_mediator, file_entry, data_stream
                )

        finally:
            storage_writer.Close()

        self.assertEqual(skip_hashers_per_data_stream, {"": False})

    def testSetYaraRulesWithoutYaraAnalyzer(self):
        """Tests _SetYaraRules when the Yara analyzer is not available."""
        extraction_worker = worker.EventExtractionWorker()

        yara_analyzer_class = analyzers_manager.AnalyzersManager._analyzer_classes.get(
            "yara"
        )
        if yara_analyzer_class:
            analyzers_manager.AnalyzersManager.DeregisterAnalyzer(yara_analyzer_class)

        try:
            with self.assertLogs("engine", level="WARNING") as log_context:
                extraction_worker._SetYaraRules("rule dummy { condition: true }")
        finally:
            if yara_analyzer_class:
                analyzers_manager.AnalyzersManager.RegisterAnalyzer(yara_analyzer_class)

        self.assertNotIn("yara", extraction_worker.GetAnalyzerNames())
        self.assertEqual(len(log_context.output), 1)
        self.assertIn("Missing optional dependency: yara", log_context.output[0])

    @unittest.skipIf(yara is None, "missing yara support")
    def testExtractionWorkerYara(self):
        """Tests that the worker applies Yara matching code correctly."""
        yara_rule_path = self._GetTestFilePath(["rules.yara"])
        self._SkipIfPathNotExists(yara_rule_path)

        with open(yara_rule_path, "r", encoding="utf-8") as file_object:
            rule_string = file_object.read()

        extraction_worker = worker.EventExtractionWorker()
        extraction_worker._SetYaraRules(rule_string)
        self.assertIn("yara", extraction_worker.GetAnalyzerNames())

        path_spec = self._GetTestFilePathSpec(["test_pe.exe"])
        storage_writer = fake_writer.FakeStorageWriter()

        expected_event_data_counts = {
            "fs:stat": 1,
            "pe_coff:dll_import": 2,
            "pe_coff:file": 1,
        }

        self._TestProcessPathSpec(
            storage_writer,
            path_spec,
            expected_event_data_counts,
            extraction_worker=extraction_worker,
        )

        storage_writer.Open()

        expected_yara_match = "PEfileBasic,PEfile"
        for event in storage_writer.GetSortedEvents():
            event_data = self._GetEventDataOfEvent(storage_writer, event)
            event_data_stream = self._GetEventDataStreamOfEventData(
                storage_writer, event_data
            )

            self.assertEqual(event_data_stream.yara_match, expected_yara_match)

        storage_writer.Close()

    def testAnalyzeDataStreamAndFileObjectEdgeCases(self):
        """Tests _AnalyzeDataStream missing object and _AnalyzeFileObject limits."""
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )

        # Missing file object raises RuntimeError.
        bad_entry = _FakeFileEntry()
        with self.assertRaises(RuntimeError):
            extraction_worker._AnalyzeDataStream(
                bad_entry, "", "missing", events.EventDataStream()
            )

        file_entry = self._GetTestFileEntry(["syslog", "syslog"])
        file_object = file_entry.GetFileObject()

        # Hashers-only early return when file exceeds hasher_file_size_limit.
        extraction_worker._SetHashers("md5")
        extraction_worker._hasher_file_size_limit = 1
        eds = events.EventDataStream()
        extraction_worker._AnalyzeFileObject(file_object, "syslog", eds)
        self.assertIsNone(getattr(eds, "md5_hash", None))

        # Mixed analyzers (hasher + non-incremental size-limited analyzer):
        # skips non-incremental analyzer over SIZE_LIMIT and skips hasher over limit.
        class _SmallNonIncrementalAnalyzer(analyzers_manager_test.TestAnalyzer):
            INCREMENTAL_ANALYZER = False
            SIZE_LIMIT = 1

        small_analyzer = _SmallNonIncrementalAnalyzer()
        normal_analyzer = analyzers_manager_test.TestAnalyzer()
        extraction_worker._analyzers = [
            extraction_worker._analyzers[0],
            small_analyzer,
            normal_analyzer,
        ]
        eds2 = events.EventDataStream()
        extraction_worker._AnalyzeFileObject(file_object, "syslog", eds2)
        # Hasher was skipped so no empty-file MD5 hash should be recorded.
        self.assertIsNone(getattr(eds2, "md5_hash", None))
        self.assertEqual(getattr(eds2, "test_result", None), "is_vegetable")

        # The file is not read if there is no analyzer left to process it.
        extraction_worker._analyzers = extraction_worker._analyzers[:2]
        file_object.seek(0, os.SEEK_SET)
        extraction_worker._AnalyzeFileObject(
            file_object, "syslog", events.EventDataStream()
        )
        self.assertEqual(file_object.tell(), 0)

        # The data stream is not opened if only hashers are set and skipped.
        extraction_worker._analyzers = extraction_worker._analyzers[:1]
        extraction_worker._AnalyzeDataStream(
            bad_entry, "", "missing", events.EventDataStream(), skip_hashers=True
        )

        # Abort before loop (outer break) and abort mid-analyzers (inner break).
        extraction_worker._abort = True
        extraction_worker._AnalyzeFileObject(
            file_object, "syslog", events.EventDataStream()
        )

        class _AbortingAnalyzer(analyzers_manager_test.TestAnalyzer):
            def Analyze(self, data):
                extraction_worker.SignalAbort()

        extraction_worker._abort = False
        extraction_worker._analyzers = [_AbortingAnalyzer(), normal_analyzer]
        extraction_worker._AnalyzeFileObject(
            file_object, "syslog", events.EventDataStream()
        )

    def testCanSkipDataStreamAndContentExtraction(self):
        """Tests _CanSkipDataStream and _CanSkipContentExtraction edge cases."""
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )

        # _CanSkipDataStream for non-file entries (default vs alternate stream).
        non_file = _FakeFileEntry(is_file=False)
        default_ds = _FakeDataStream(is_default=True)
        alt_ds = _FakeDataStream(is_default=False)
        self.assertTrue(extraction_worker._CanSkipDataStream(non_file, default_ds))
        self.assertFalse(extraction_worker._CanSkipDataStream(non_file, alt_ds))

        # _CanSkipContentExtraction with force_parser=True.
        forced_worker = worker.EventExtractionWorker(
            force_parser=True, parser_filter_expression="filestat"
        )
        self.assertFalse(
            forced_worker._CanSkipContentExtraction(
                self._GetTestFileEntry(["syslog", "syslog"])
            )
        )

        # Build a fake file system with cache files, swap/hiberfil, and root.
        fs_builder = fake_file_system_builder.FakeFileSystemBuilder()
        fs_builder.AddFile("/chrome/index", b"idx")
        fs_builder.AddFile("/chrome/f_000001", b"data")
        fs_builder.AddFile("/ff1/_CACHE_MAP_", b"map")
        fs_builder.AddFile("/ff1/A/B/C/12345d01", b"data")
        fs_builder.AddFile("/ff2/index", b"idx")
        fs_builder.AddFile("/ff2/entries/" + ("a" * 40), b"data")
        fs_builder.AddFile("/hiberfil.sys", b"hiber")
        fs_builder.AddFile("/private/var/vm/sleepimage", b"sleep")
        fs = fs_builder.file_system

        for path in (
            "/chrome/f_000001",
            "/ff1/A/B/C/12345d01",
            "/ff2/entries/" + ("a" * 40),
            "/hiberfil.sys",
            "/private/var/vm/sleepimage",
        ):
            fe = fs.GetFileEntryByPathSpec(fake_path_spec.FakePathSpec(location=path))
            self.assertTrue(
                extraction_worker._CanSkipContentExtraction(fe), msg=f"path={path:s}"
            )

        # Root path (empty path_segments) -> False.
        root_fe = fs.GetFileEntryByPathSpec(fake_path_spec.FakePathSpec(location="/"))
        self.assertFalse(extraction_worker._CanSkipContentExtraction(root_fe))

        # Path spec with data_stream attribute -> False.
        ads_path_spec = fake_path_spec.FakePathSpec(location="/hiberfil.sys")
        ads_path_spec.data_stream = "ads"
        ads_fe = _FakeFileEntry(path_spec=ads_path_spec)
        self.assertFalse(extraction_worker._CanSkipContentExtraction(ads_fe))

        # _IsMetadataFile for NTFS metadata file.
        ntfs_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_NTFS,
            location="\\$MFT",
            parent=fake_path_spec.FakePathSpec(location="/disk.raw"),
        )
        ntfs_meta = _FakeFileEntry(
            path_spec=ntfs_path_spec,
            type_indicator=dfvfs_definitions.TYPE_INDICATOR_NTFS,
        )
        self.assertTrue(extraction_worker._IsMetadataFile(ntfs_meta))

    def testWorkerErrorPathsAbortAndArchiveHandling(self):
        """Tests error handling, abort checks, profilers, and archive branches."""
        storage_writer = fake_writer.FakeStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )

        storage_writer.Open()
        try:
            dummy_spec = self._GetTestFilePathSpec(["syslog", "syslog"])

            # _ExtractMetadataFromFileEntry skips non-default data stream.
            alt_ds = _FakeDataStream(is_default=False, name="alt")
            file_entry = self._GetTestFileEntry(["syslog", "syslog"])
            parser_mediator.SetFileEntry(file_entry)
            extraction_worker._ExtractMetadataFromFileEntry(
                parser_mediator, file_entry, alt_ds
            )
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("event_data"), 0
            )

            # _GetCompressedStreamTypes OSError produces warning.
            def _RaiseCompressError(*unused_args, **unused_kwargs):
                raise OSError("compress err")

            with _PatchAttribute(
                dfvfs_analyzer.Analyzer,
                "GetCompressedStreamTypeIndicators",
                staticmethod(_RaiseCompressError),
            ):
                res = extraction_worker._GetCompressedStreamTypes(
                    parser_mediator, dummy_spec
                )
            self.assertEqual(res, [])

            # _ProcessArchiveType abort and MaximumRecursionDepth warning.
            def _YieldThenRaise(*unused_args, **unused_kwargs):
                yield dummy_spec
                raise errors.MaximumRecursionDepth("too deep")

            with _PatchAttribute(
                extraction_worker._path_spec_extractor,
                "ExtractPathSpecs",
                _YieldThenRaise,
            ):
                extraction_worker._ProcessArchiveType(
                    parser_mediator, dummy_spec, dfvfs_definitions.TYPE_INDICATOR_TAR
                )

            extraction_worker.SignalAbort()
            with _PatchAttribute(
                extraction_worker._path_spec_extractor,
                "ExtractPathSpecs",
                lambda *unused_args, **unused_kwargs: iter([dummy_spec]),
            ):
                extraction_worker._ProcessArchiveType(
                    parser_mediator, dummy_spec, dfvfs_definitions.TYPE_INDICATOR_TAR
                )
            extraction_worker._abort = False

            # _ProcessStorageMediaImageType abort and ScannerError warning.
            def _RaiseScanError(*unused_args, **unused_kwargs):
                raise dfvfs_errors.ScannerError("scan fail")

            extraction_worker.SignalAbort()
            with _PatchAttribute(
                worker.EventExtractionWorkerVolumeScanner,
                "GetBasePathSpecs",
                lambda *unused_args, **unused_kwargs: [dummy_spec],
            ):
                extraction_worker._ProcessStorageMediaImageType(
                    parser_mediator, dummy_spec, dfvfs_definitions.TYPE_INDICATOR_MODI
                )
            extraction_worker._abort = False

            with _PatchAttribute(
                worker.EventExtractionWorkerVolumeScanner,
                "GetBasePathSpecs",
                _RaiseScanError,
            ):
                extraction_worker._ProcessStorageMediaImageType(
                    parser_mediator, dummy_spec, dfvfs_definitions.TYPE_INDICATOR_MODI
                )

            # _ProcessDirectory with profiler, unallocated, BackEndError, $OrphanFiles.
            unalloc_entry = _FakeFileEntry(is_allocated=False)

            err_entry = _FakeFileEntry(name="bad")
            err_entry._is_allocated_error = dfvfs_errors.BackEndError("dir err")

            orphan_entry = _FakeFileEntry(
                name="$OrphanFiles",
                type_indicator=dfvfs_definitions.TYPE_INDICATOR_TSK,
            )

            dir_entry = _FakeFileEntry(is_root=True, path_spec=dummy_spec)
            dir_entry.sub_file_entries = [unalloc_entry, err_entry, orphan_entry]

            recording_profiler = _RecordingProfiler()
            extraction_worker.SetProcessingProfiler(recording_profiler)
            extraction_worker._ProcessDirectory(parser_mediator, dir_entry)
            extraction_worker.SetProcessingProfiler(None)
            self.assertEqual(recording_profiler.started, ["collecting"])
            self.assertEqual(recording_profiler.stopped, ["collecting"])

            # _ProcessFileEntry skipping non-file default data stream and aborting.
            default_ds = _FakeDataStream(is_default=True, name="")
            non_file_entry = _FakeFileEntry(
                is_file=False, is_root=True, path_spec=dummy_spec
            )
            non_file_entry.data_streams = [default_ds]
            extraction_worker._ProcessFileEntry(parser_mediator, non_file_entry)

            extraction_worker.SignalAbort()
            extraction_worker._ProcessFileEntry(parser_mediator, non_file_entry)
            extraction_worker._abort = False

            # _ProcessFileEntryDataStream: skip content extraction (hiberfil.sys),
            # non-default data stream, OSError on archive scan, zip archive, and
            # multiple archive scan results.
            fs_builder = fake_file_system_builder.FakeFileSystemBuilder()
            fs_builder.AddFile("/hiberfil.sys", b"hiber")
            hiber_fe = fs_builder.file_system.GetFileEntryByPathSpec(
                fake_path_spec.FakePathSpec(location="/hiberfil.sys")
            )
            parser_mediator.SetFileEntry(hiber_fe)
            extraction_worker._ProcessFileEntryDataStream(
                parser_mediator, hiber_fe, hiber_fe.GetDataStream("")
            )
            self.assertEqual(
                extraction_worker.processing_status, definitions.STATUS_INDICATOR_IDLE
            )

            # Non-default data stream + OSError when GetFileObject runs for scanner.
            def _RaiseNoStream(*unused_args, **unused_kwargs):
                raise OSError("no stream")

            def _NoOp(*unused_args, **unused_kwargs):
                return

            parser_mediator.SetFileEntry(file_entry)
            with _PatchAttribute(file_entry, "GetFileObject", _RaiseNoStream):
                with _PatchAttribute(
                    extraction_worker, "_ExtractContentFromDataStream", _NoOp
                ):
                    extraction_worker._ProcessFileEntryDataStream(
                        parser_mediator, file_entry, alt_ds
                    )

            # Zip archive processing when "zip" is in archive_types.
            zip_spec = self._GetTestFilePathSpec(["syslog.zip"])
            zip_fe = self._GetTestFileEntry(["syslog.zip"])
            parser_mediator.SetFileEntry(zip_fe)
            extraction_worker._SetArchiveTypes("zip,tar")
            extraction_worker._ProcessFileEntryDataStream(
                parser_mediator, zip_fe, zip_fe.GetDataStream("")
            )
            self.assertIsNotNone(zip_spec)

            # Multiple archive scan results hits the len(results) > 1 debug branch.
            fake_scan_state = types.SimpleNamespace(
                scan_results=[
                    types.SimpleNamespace(identifier="tar"),
                    types.SimpleNamespace(identifier="zip"),
                ]
            )
            parser_mediator.SetFileEntry(file_entry)
            with _PatchAttribute(
                worker.pysigscan, "scan_state", lambda: fake_scan_state
            ):
                with _PatchAttribute(
                    extraction_worker,
                    "_archive_type_scanner",
                    _FakeArchiveTypeScanner(),
                ):
                    with _PatchAttribute(
                        extraction_worker, "_ExtractContentFromDataStream", _NoOp
                    ):
                        extraction_worker._ProcessFileEntryDataStream(
                            parser_mediator, file_entry, file_entry.GetDataStream("")
                        )

            # _ProcessMetadataFile abort inside data_streams loop.
            extraction_worker.SignalAbort()
            mft_fe = self._GetTestNTFSFileEntry(parser_mediator, "/$MFT")
            parser_mediator.SetFileEntry(mft_fe)
            extraction_worker._ProcessMetadataFile(parser_mediator, mft_fe)
            extraction_worker._abort = False

            # ProcessPathSpec when OpenFileEntry returns None logs warning.
            with _PatchAttribute(
                path_spec_resolver.Resolver,
                "OpenFileEntry",
                staticmethod(lambda *unused_args, **unused_kwargs: None),
            ):
                with self.assertLogs("engine", level="WARNING"):
                    extraction_worker.ProcessPathSpec(parser_mediator, dummy_spec)
            self.assertEqual(
                extraction_worker.processing_status, definitions.STATUS_INDICATOR_IDLE
            )

            # _AnalyzeFileObject resets analyzers even when read raises OSError.
            reset_calls = []

            class _TrackingAnalyzer:
                """Stub analyzer that records Reset calls."""

                NAME = "tracking"
                PROCESSING_STATUS_HINT = definitions.STATUS_INDICATOR_HASHING
                SIZE_LIMIT = 0
                INCREMENTAL_ANALYZER = True

                def Analyze(self, unused_data):
                    """Analyzes data."""
                    return

                def GetResults(self):
                    """Retrieves results."""
                    return []

                def Reset(self):
                    """Resets analyzer state."""
                    reset_calls.append(True)

            class _MidReadFailingFileObject:
                """Stub file-like object that fails on the second read."""

                def __init__(self):
                    """Initializes a stub file-like object."""
                    self._calls = 0

                # pylint: disable=invalid-name
                def get_size(self):
                    """Retrieves the file size."""
                    return 64

                # pylint: disable=invalid-name
                def seek(self, unused_offset, unused_whence=0):
                    """Seeks to an offset."""
                    return

                # pylint: disable=invalid-name
                def read(self, unused_size=-1):
                    """Reads data or raises OSError on the second call."""
                    self._calls += 1
                    if self._calls == 1:
                        return b"chunk"
                    raise OSError("mid-read failure")

            extraction_worker._analyzers = [_TrackingAnalyzer()]
            with self.assertRaises(OSError):
                extraction_worker._AnalyzeFileObject(
                    _MidReadFailingFileObject(),
                    "failing.bin",
                    events.EventDataStream(),
                )
            self.assertEqual(reset_calls, [True])
        finally:
            storage_writer.Close()

    def testProcessFileEntryDirectoryWithADSAndSkippedFilenameADS(self):
        """Tests directory metadata with ADS and ADS on skipped filenames."""
        extraction_worker = worker.EventExtractionWorker(
            parser_filter_expression="filestat"
        )
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            parser_mediator = parsers_mediator.ParserMediator()
            parser_mediator.SetStorageWriter(storage_writer)

            class _FakeDataStream:
                """Minimal data stream stub."""

                def __init__(self, name, is_default):
                    self.name = name
                    self._is_default = is_default

                def IsDefault(self):
                    """Returns whether the stream is the default stream."""
                    return self._is_default

            file_entry = self._GetTestFileEntry(["syslog", "syslog"])

            # Non-file entry with a named ADS must still extract metadata.
            metadata_calls = []
            original_extract_metadata = extraction_worker._ExtractMetadataFromFileEntry

            def _TrackMetadata(mediator, entry, data_stream):
                metadata_calls.append(data_stream)
                original_extract_metadata(mediator, entry, data_stream)

            class _DirWithADSEntry:
                """Minimal directory file entry with a named ADS."""

                type_indicator = file_entry.type_indicator
                path_spec = file_entry.path_spec
                data_streams = [_FakeDataStream("Zone.Identifier", False)]
                name = "secret_dir"
                number_of_sub_file_entries = 0

                def IsFile(self):
                    """Returns False for directory."""
                    return False

                def IsDirectory(self):
                    """Returns True for directory."""
                    return True

                def IsRoot(self):
                    """Returns False."""
                    return False

                def GetFileSystem(self):
                    """Returns underlying file system."""
                    return file_entry.GetFileSystem()

                def GetFileObject(self, data_stream_name=""):
                    """Returns a real file object for the synthetic ADS."""
                    if data_stream_name:
                        return file_entry.GetFileObject()
                    return None

                def __getattr__(self, name):
                    """Delegates metadata attributes to the underlying file entry."""
                    return getattr(file_entry, name)

            setattr(extraction_worker, "_ExtractMetadataFromFileEntry", _TrackMetadata)
            try:
                dir_entry = _DirWithADSEntry()
                parser_mediator.SetFileEntry(dir_entry)
                extraction_worker._ProcessFileEntry(parser_mediator, dir_entry)
            finally:
                setattr(
                    extraction_worker,
                    "_ExtractMetadataFromFileEntry",
                    original_extract_metadata,
                )

            # Metadata must be extracted with data_stream=None for the directory.
            self.assertIn(None, metadata_calls)

            # Named ADS on a normally-skipped filename (hiberfil.sys) must not
            # be skipped by _CanSkipContentExtraction.
            fs_builder = fake_file_system_builder.FakeFileSystemBuilder()
            fs_builder.AddFile("/hiberfil.sys", b"hiber")
            hiberfil_entry = fs_builder.file_system.GetFileEntryByPathSpec(
                fake_path_spec.FakePathSpec(location="/hiberfil.sys")
            )
            self.assertTrue(
                extraction_worker._CanSkipContentExtraction(
                    hiberfil_entry, data_stream=_FakeDataStream("", True)
                )
            )
            self.assertFalse(
                extraction_worker._CanSkipContentExtraction(
                    hiberfil_entry, data_stream=_FakeDataStream("evil", False)
                )
            )
        finally:
            storage_writer.Close()


if __name__ == "__main__":
    unittest.main()
