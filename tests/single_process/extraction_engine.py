#!/usr/bin/env python3
"""Tests the single process processing engine."""

import collections
import os
import pdb
import unittest

from dfvfs.helpers import file_system_searcher
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import context
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.containers import event_sources
from plaso.containers import events
from plaso.engine import configurations
from plaso.lib import definitions
from plaso.lib import errors
from plaso.parsers import mediator as parsers_mediator
from plaso.single_process import extraction_engine
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib


class _AttributePatch:
    """Context manager that temporarily replaces an attribute."""

    def __init__(self, target, attribute_name, value):
        """Initializes an attribute patch.

        Args:
          target (object): object or module whose attribute is replaced.
          attribute_name (str): name of the attribute to replace.
          value (object): temporary replacement value.
        """
        super().__init__()
        self._attribute_name = attribute_name
        self._had_attribute = False
        self._original_value = None
        self._target = target
        self._value = value

    def __enter__(self):
        """Replaces the attribute."""
        target_dict = getattr(self._target, "__dict__", None)
        if target_dict is not None:
            self._had_attribute = self._attribute_name in target_dict
            if self._had_attribute:
                self._original_value = target_dict[self._attribute_name]
        else:
            self._had_attribute = True
            self._original_value = getattr(self._target, self._attribute_name)
        setattr(self._target, self._attribute_name, self._value)

    def __exit__(self, unused_exception_type, unused_value, unused_traceback):
        """Restores the original attribute."""
        if self._had_attribute:
            setattr(self._target, self._attribute_name, self._original_value)
        else:
            delattr(self._target, self._attribute_name)


class TestEventDataTimeliner:
    """Event data timeliner stand-in for testing.

    Attributes:
      number_of_produced_events (int): number of produced events.
    """

    def __init__(self, on_process_event_data=None):
        """Initializes an event data timeliner stand-in.

        Args:
          on_process_event_data (Optional[function]): callback invoked by
              ProcessEventData.
        """
        super().__init__()
        self._on_process_event_data = on_process_event_data
        self.number_of_produced_events = 1

    # pylint: disable=unused-argument
    def ProcessEventData(self, storage_writer, event_data, event_data_stream):
        """Processes event data.

        Args:
          storage_writer (StorageWriter): storage writer.
          event_data (EventData): event data.
          event_data_stream (Optional[EventDataStream]): event data stream.
        """
        if self._on_process_event_data:
            self._on_process_event_data()


class TestExtractionWorker:
    """Event extraction worker stand-in for testing.

    Attributes:
      processed_file_entries (list[dfvfs.FileEntry]): file entries passed to
          ProcessFileEntry.
      processing_status (str): processing status indicator.
    """

    def __init__(self, processing_status=definitions.STATUS_INDICATOR_IDLE):
        """Initializes an extraction worker stand-in.

        Args:
          processing_status (Optional[str]): initial processing status.
        """
        super().__init__()
        self.processed_file_entries = []
        self.processing_status = processing_status

    # pylint: disable=unused-argument
    def ProcessFileEntry(self, parser_mediator, file_entry):
        """Records a processed file entry.

        Args:
          parser_mediator (ParserMediator): parser mediator.
          file_entry (dfvfs.FileEntry): file entry.
        """
        self.processed_file_entries.append(file_entry)


class TestProcessingProfiler:
    """Processing profiler for testing.

    Attributes:
      started_timings (list[str]): profile names passed to StartTiming.
      stopped_timings (list[str]): profile names passed to StopTiming.
    """

    def __init__(self):
        """Initializes a processing profiler for testing."""
        super().__init__()
        self.started_timings = []
        self.stopped_timings = []

    def StartTiming(self, profile_name):
        """Records the start of a timing measurement.

        Args:
          profile_name (str): name of the profile to sample.
        """
        self.started_timings.append(profile_name)

    def StopTiming(self, profile_name):
        """Records the end of a timing measurement.

        Args:
          profile_name (str): name of the profile to sample.
        """
        self.stopped_timings.append(profile_name)


class SingleProcessEngineTest(shared_test_lib.BaseTestCase):
    """Tests for the single process engine object."""

    # pylint: disable=protected-access

    def testProcessSource(self):
        """Tests the PreprocessSource and ProcessSource functions."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["ímynd.dd"])
        self._SkipIfPathNotExists(test_file_path)

        test_engine = extraction_engine.SingleProcessEngine()
        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)
        resolver_context = context.Context()

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=os_path_spec
        )

        processing_configuration = configurations.ProcessingConfiguration()
        processing_configuration.data_location = shared_test_lib.DATA_PATH
        processing_configuration.parser_filter_expression = "filestat"

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            system_configurations = test_engine.PreprocessSource(
                [source_path_spec], storage_writer
            )

            processing_status = test_engine.ProcessSource(
                storage_writer,
                resolver_context,
                processing_configuration,
                system_configurations,
                [source_path_spec],
            )

            number_of_events = storage_writer.GetNumberOfAttributeContainers("event")
            number_of_extraction_warnings = (
                storage_writer.GetNumberOfAttributeContainers("extraction_warning")
            )
            number_of_recovery_warnings = storage_writer.GetNumberOfAttributeContainers(
                "recovery_warning"
            )

            parsers_counter = collections.Counter(
                {
                    parser_count.name: parser_count.number_of_events
                    for parser_count in storage_writer.GetAttributeContainers(
                        "parser_count"
                    )
                }
            )

        finally:
            storage_writer.Close()

        self.assertFalse(processing_status.aborted)

        self.assertEqual(number_of_events, 15)
        self.assertEqual(number_of_extraction_warnings, 0)
        self.assertEqual(number_of_recovery_warnings, 0)

        expected_parsers_counter = collections.Counter({"filestat": 15, "total": 15})
        self.assertEqual(parsers_counter, expected_parsers_counter)

    def testProcessSourceDirectoryWithExcludeFilterFile(self):
        """Tests the ProcessSource function on a directory with an exclude filter."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_engine = extraction_engine.SingleProcessEngine()
        test_engine.BuildArtifactsRegistry(test_artifacts_path, None)
        resolver_context = context.Context()

        processing_configuration = configurations.ProcessingConfiguration()
        processing_configuration.data_location = shared_test_lib.DATA_PATH
        processing_configuration.parser_filter_expression = "filestat"

        with shared_test_lib.TempDirectory() as temp_directory:
            source_path = os.path.join(temp_directory, "source")
            for directory_name in ("a_directory", "another_directory"):
                os.makedirs(os.path.join(source_path, directory_name))

            for path_segments in (
                ("a_directory", "a_file"),
                ("a_directory", "another_file"),
                ("another_directory", "a_file"),
            ):
                path = os.path.join(source_path, *path_segments)
                with open(path, "w", encoding="utf-8") as file_object:
                    file_object.write("test")

            filter_file_path = os.path.join(temp_directory, "filter_file.yaml")
            with open(filter_file_path, "w", encoding="utf-8") as file_object:
                file_object.write(
                    "description: Exclude\n"
                    "type: exclude\n"
                    "paths:\n"
                    "- '/a_directory/a_file'\n"
                    "- '/another_directory'\n"
                )

            test_engine.BuildCollectionFilters(
                [], [], filter_file_path=filter_file_path
            )

            source_path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=source_path
            )

            storage_writer = fake_writer.FakeStorageWriter()
            storage_writer.Open()

            try:
                system_configurations = test_engine.PreprocessSource(
                    [source_path_spec], storage_writer
                )

                processing_status = test_engine.ProcessSource(
                    storage_writer,
                    resolver_context,
                    processing_configuration,
                    system_configurations,
                    [source_path_spec],
                )

                locations = set()
                for event_data_stream in storage_writer.GetAttributeContainers(
                    "event_data_stream"
                ):
                    location = event_data_stream.path_spec.location
                    location = location[len(source_path) :]
                    locations.add(location.replace(os.path.sep, "/"))

            finally:
                storage_writer.Close()

        self.assertFalse(processing_status.aborted)

        self.assertIn("/a_directory/another_file", locations)
        self.assertNotIn("/a_directory/a_file", locations)
        self.assertNotIn("/another_directory", locations)
        self.assertNotIn("/another_directory/a_file", locations)

    def testCacheFileSystem(self):
        """Tests the _CacheFileSystem function."""
        test_engine = extraction_engine.SingleProcessEngine()
        fs1, fs2, fs3, fs4 = object(), object(), object(), object()

        test_engine._CacheFileSystem(fs1)
        test_engine._CacheFileSystem(fs2)
        test_engine._CacheFileSystem(fs3)
        self.assertEqual(test_engine._file_system_cache, [fs1, fs2, fs3])

        # Re-caching an existing entry when full moves it to the end.
        test_engine._CacheFileSystem(fs1)
        self.assertEqual(test_engine._file_system_cache, [fs2, fs3, fs1])

        # Caching a new entry when full evicts the oldest entry.
        test_engine._CacheFileSystem(fs4)
        self.assertEqual(test_engine._file_system_cache, [fs3, fs1, fs4])

    def testCheckExcludedPathSpec(self):
        """Tests the _CheckExcludedPathSpec function."""
        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        resolver_context = context.Context()
        file_system = path_spec_resolver.Resolver.OpenFileSystem(
            path_spec, resolver_context=resolver_context
        )

        test_engine = extraction_engine.SingleProcessEngine()
        self.assertFalse(test_engine._CheckExcludedPathSpec(file_system, path_spec))

        test_engine._excluded_file_system_find_specs = [
            file_system_searcher.FindSpec(
                case_sensitive=False,
                location=test_file_path,
                location_separator=os.path.sep,
            )
        ]
        self.assertTrue(test_engine._CheckExcludedPathSpec(file_system, path_spec))

    def testCollectInitialEventSourcesWithExcludedDirectory(self):
        """Tests _CollectInitialEventSources with paths in an excluded directory."""
        test_file_path = self._GetTestFilePath(["ext4.raw"])
        self._SkipIfPathNotExists(test_file_path)

        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        with shared_test_lib.TempDirectory() as temp_directory:
            source_path = os.path.join(temp_directory, "source")
            for path_segments in (("passwords.txt",), ("a_directory", "a_file")):
                path = os.path.join(source_path, *path_segments)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as file_object:
                    file_object.write("test")

            filter_file_path = os.path.join(temp_directory, "filter_file.yaml")
            with open(filter_file_path, "w", encoding="utf-8") as file_object:
                file_object.write(
                    "type: include\n"
                    "paths: ['/a_directory', '/a_directory/.*', '/passwords.txt']\n"
                    "---\n"
                    "type: exclude\n"
                    "paths: ['/a_directory']\n"
                )

            image_path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
            )
            for path_spec in (
                path_spec_factory.Factory.NewPathSpec(
                    dfvfs_definitions.TYPE_INDICATOR_EXT,
                    location="/",
                    parent=image_path_spec,
                ),
                path_spec_factory.Factory.NewPathSpec(
                    dfvfs_definitions.TYPE_INDICATOR_OS, location=source_path
                ),
            ):
                with self.subTest(type_indicator=path_spec.type_indicator):
                    test_engine = extraction_engine.SingleProcessEngine()
                    test_engine._resolver_context = context.Context()
                    test_engine.BuildArtifactsRegistry(test_artifacts_path, None)
                    test_engine.BuildCollectionFilters(
                        [], [], filter_file_path=filter_file_path
                    )
                    test_engine._SetMountPointPathSpecs([path_spec])

                    storage_writer = fake_writer.FakeStorageWriter()
                    storage_writer.Open()
                    try:
                        parser_mediator = parsers_mediator.ParserMediator()
                        parser_mediator.SetStorageWriter(storage_writer)
                        test_engine._CollectInitialEventSources(
                            parser_mediator, [path_spec]
                        )
                        names = [
                            os.path.basename(event_source.path_spec.location)
                            for event_source in storage_writer.GetAttributeContainers(
                                "event_source"
                            )
                        ]
                    finally:
                        storage_writer.Close()

                    self.assertEqual(names, ["passwords.txt"])

    def testCollectInitialEventSourcesEdgeCases(self):
        """Tests _CollectInitialEventSources abort, exclusion, and error paths."""
        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        resolver_context = context.Context()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            parser_mediator = parsers_mediator.ParserMediator(
                resolver_context=resolver_context
            )
            parser_mediator.SetStorageWriter(storage_writer)

            # 1. Outer abort breaks immediately.
            test_engine = extraction_engine.SingleProcessEngine()
            test_engine._resolver_context = resolver_context
            test_engine._abort = True
            test_engine._CollectInitialEventSources(parser_mediator, [path_spec])
            self.assertEqual(parser_mediator.number_of_produced_event_sources, 0)

            # 2. Inner abort breaks inside path_spec_generator loop.
            test_engine = extraction_engine.SingleProcessEngine()
            test_engine._resolver_context = resolver_context

            def _AbortingGenerator(*unused_args, **unused_kwargs):
                test_engine._abort = True
                yield path_spec

            with _AttributePatch(
                test_engine._path_spec_extractor,
                "ExtractPathSpecs",
                _AbortingGenerator,
            ):
                test_engine._CollectInitialEventSources(parser_mediator, [path_spec])
            self.assertEqual(parser_mediator.number_of_produced_event_sources, 0)

            # 3. Excluded path spec is skipped.
            test_engine = extraction_engine.SingleProcessEngine()
            test_engine._resolver_context = resolver_context
            test_engine._excluded_file_system_find_specs = [
                file_system_searcher.FindSpec(
                    case_sensitive=False,
                    location=test_file_path,
                    location_separator=os.path.sep,
                )
            ]
            test_engine._CollectInitialEventSources(parser_mediator, [path_spec])
            self.assertEqual(parser_mediator.number_of_produced_event_sources, 0)

            # 4. KeyboardInterrupt aborts and invokes callback.
            statuses = []
            test_engine = extraction_engine.SingleProcessEngine(
                status_update_callback=statuses.append
            )
            test_engine._resolver_context = resolver_context

            def _RaiseKeyboardInterrupt(unused_path_spec, resolver_context=None):
                _ = resolver_context
                raise KeyboardInterrupt()

            with _AttributePatch(
                path_spec_resolver.Resolver,
                "OpenFileSystem",
                _RaiseKeyboardInterrupt,
            ):
                test_engine._CollectInitialEventSources(parser_mediator, [path_spec])
            self.assertTrue(test_engine._abort)
            self.assertTrue(test_engine._processing_status.aborted)
            self.assertEqual(len(statuses), 1)

            # 5. Generic Exception produces warning.
            test_engine = extraction_engine.SingleProcessEngine()
            test_engine._resolver_context = resolver_context

            def _RaiseRuntimeError(unused_path_spec, resolver_context=None):
                _ = resolver_context
                raise RuntimeError("boom")

            with _AttributePatch(
                path_spec_resolver.Resolver,
                "OpenFileSystem",
                _RaiseRuntimeError,
            ):
                test_engine._CollectInitialEventSources(parser_mediator, [path_spec])
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
            )
        finally:
            storage_writer.Close()

    def testProcessEventDataWithProfilerAndAbort(self):
        """Tests _ProcessEventData with profiling, data streams, and abort."""
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            stream = events.EventDataStream()
            storage_writer.AddAttributeContainer(stream)

            event_data1 = events.EventData()
            event_data1.SetEventDataStreamIdentifier(stream.GetIdentifier())
            storage_writer.AddAttributeContainer(event_data1)

            event_data2 = events.EventData()
            storage_writer.AddAttributeContainer(event_data2)

            test_engine = extraction_engine.SingleProcessEngine()
            test_engine._storage_writer = storage_writer
            processing_profiler = TestProcessingProfiler()
            test_engine._processing_profiler = processing_profiler

            def _AbortAfterFirst():
                test_engine._abort = True

            test_engine._event_data_timeliner = TestEventDataTimeliner(
                on_process_event_data=_AbortAfterFirst
            )

            test_engine._ProcessEventData()

            self.assertEqual(test_engine._number_of_consumed_event_data, 1)
            self.assertEqual(test_engine._status, definitions.STATUS_INDICATOR_ABORTED)
            self.assertGreater(len(processing_profiler.started_timings), 0)
            self.assertGreater(len(processing_profiler.stopped_timings), 0)
        finally:
            storage_writer.Close()

    def testProcessEventSourcesWithProfilerAndAbort(self):
        """Tests _ProcessEventSources with profiler and abort."""
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            storage_writer.AddAttributeContainer(event_sources.EventSource())
            storage_writer.AddAttributeContainer(event_sources.EventSource())

            test_engine = extraction_engine.SingleProcessEngine()
            processing_profiler = TestProcessingProfiler()
            test_engine._processing_profiler = processing_profiler
            parser_mediator = parsers_mediator.ParserMediator()

            def _AbortAfterFirst(unused_parser_mediator, unused_path_spec):
                test_engine._abort = True

            with _AttributePatch(test_engine, "_ProcessPathSpec", _AbortAfterFirst):
                test_engine._ProcessEventSources(storage_writer, parser_mediator)

            self.assertEqual(test_engine._number_of_consumed_sources, 1)
            self.assertGreater(len(processing_profiler.started_timings), 0)
        finally:
            storage_writer.Close()

    def testProcessPathSpecEdgeCases(self):
        """Tests _ProcessPathSpec for None, excluded, KeyboardInterrupt, debug."""
        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        resolver_context = context.Context()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            parser_mediator = parsers_mediator.ParserMediator(
                resolver_context=resolver_context
            )
            parser_mediator.SetStorageWriter(storage_writer)

            def _OpenNoneFileEntry(unused_path_spec, resolver_context=None):
                _ = resolver_context

            def _RaiseKeyboardInterrupt(unused_path_spec, resolver_context=None):
                _ = resolver_context
                raise KeyboardInterrupt()

            def _RaiseRuntimeError(unused_path_spec, resolver_context=None):
                _ = resolver_context
                raise RuntimeError("boom")

            # 1. OpenFileEntry returns None.
            test_engine = extraction_engine.SingleProcessEngine()
            with _AttributePatch(
                path_spec_resolver.Resolver, "OpenFileEntry", _OpenNoneFileEntry
            ):
                test_engine._ProcessPathSpec(parser_mediator, path_spec)

            # 2. Excluded path spec returns early without calling worker.
            test_engine = extraction_engine.SingleProcessEngine()
            extraction_worker = TestExtractionWorker()
            test_engine._extraction_worker = extraction_worker
            test_engine._excluded_file_system_find_specs = [
                file_system_searcher.FindSpec(
                    case_sensitive=False,
                    location=test_file_path,
                    location_separator=os.path.sep,
                )
            ]
            test_engine._ProcessPathSpec(parser_mediator, path_spec)
            self.assertEqual(extraction_worker.processed_file_entries, [])

            # 3. KeyboardInterrupt sets abort and calls callback.
            statuses = []
            test_engine = extraction_engine.SingleProcessEngine(
                status_update_callback=statuses.append
            )
            with _AttributePatch(
                path_spec_resolver.Resolver,
                "OpenFileEntry",
                _RaiseKeyboardInterrupt,
            ):
                test_engine._ProcessPathSpec(parser_mediator, path_spec)
            self.assertTrue(test_engine._abort)
            self.assertTrue(test_engine._processing_status.aborted)
            self.assertEqual(len(statuses), 1)

            # 4. Exception with debug_output=True invokes pdb.post_mortem.
            test_engine = extraction_engine.SingleProcessEngine()
            test_engine._processing_configuration = (
                configurations.ProcessingConfiguration()
            )
            test_engine._processing_configuration.debug_output = True

            post_mortem_calls = []
            stop_thread_calls = []
            start_thread_calls = []

            def _RecordPostMortem():
                post_mortem_calls.append(True)

            def _RecordStopThread():
                stop_thread_calls.append(True)

            def _RecordStartThread():
                start_thread_calls.append(True)

            with (
                _AttributePatch(
                    path_spec_resolver.Resolver,
                    "OpenFileEntry",
                    _RaiseRuntimeError,
                ),
                _AttributePatch(pdb, "post_mortem", _RecordPostMortem),
                _AttributePatch(
                    test_engine, "_StopStatusUpdateThread", _RecordStopThread
                ),
                _AttributePatch(
                    test_engine, "_StartStatusUpdateThread", _RecordStartThread
                ),
            ):
                test_engine._ProcessPathSpec(parser_mediator, path_spec)

            self.assertEqual(len(stop_thread_calls), 1)
            self.assertEqual(len(post_mortem_calls), 1)
            self.assertEqual(len(start_thread_calls), 1)
        finally:
            storage_writer.Close()

    def testInternalProcessSourceWithProfilerAndAbort(self):
        """Tests _ProcessSource with profiler and abort set."""
        test_engine = extraction_engine.SingleProcessEngine()
        processing_profiler = TestProcessingProfiler()
        test_engine._processing_profiler = processing_profiler
        test_engine._abort = True
        parser_mediator = parsers_mediator.ParserMediator()

        test_engine._ProcessSource(parser_mediator, [])

        self.assertEqual(test_engine._status, definitions.STATUS_INDICATOR_ABORTED)
        self.assertEqual(processing_profiler.started_timings, ["process_source"])
        self.assertEqual(processing_profiler.stopped_timings, ["process_source"])

    def testUpdateStatusWithCallbackAndIdleFallback(self):
        """Tests _UpdateStatus with callback and IDLE -> RUNNING fallback."""
        statuses = []
        test_engine = extraction_engine.SingleProcessEngine(
            status_update_callback=statuses.append
        )
        test_engine._extraction_worker = TestExtractionWorker(
            processing_status=definitions.STATUS_INDICATOR_IDLE
        )
        test_engine._status = definitions.STATUS_INDICATOR_IDLE
        test_engine._parser_mediator = parsers_mediator.ParserMediator()

        test_engine._UpdateStatus()
        self.assertEqual(len(statuses), 1)
        self.assertEqual(
            statuses[0].foreman_status.status, definitions.STATUS_INDICATOR_RUNNING
        )

    def testCreateParserMediatorInvalidFilter(self):
        """Tests _CreateParserMediator raises BadConfigOption on InvalidFilter."""
        test_engine = extraction_engine.SingleProcessEngine()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            configuration = configurations.ProcessingConfiguration()

            def _RaiseInvalidFilter(*unused_args, **unused_kwargs):
                raise errors.InvalidFilter("bad filter")

            with _AttributePatch(
                test_engine, "BuildCollectionFilters", _RaiseInvalidFilter
            ):
                with self.assertRaises(errors.BadConfigOption):
                    test_engine._CreateParserMediator(
                        storage_writer, context.Context(), configuration, [], []
                    )
        finally:
            storage_writer.Close()

    def testProcessSourceErrorsProfilersAndAbort(self):
        """Tests ProcessSource auto artifacts, bad timezone, profilers, and abort."""
        test_artifacts_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_artifacts_path)

        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )

        # 1. Invalid time zone raises BadConfigOption (and auto-builds artifacts).
        test_engine = extraction_engine.SingleProcessEngine()
        configuration = configurations.ProcessingConfiguration()
        configuration.artifact_definitions_path = test_artifacts_path
        configuration.data_location = shared_test_lib.DATA_PATH
        configuration.parser_filter_expression = "filestat"
        configuration.preferred_time_zone = "Invalid/Timezone_Name"

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            with self.assertRaises(errors.BadConfigOption):
                test_engine.ProcessSource(
                    storage_writer, context.Context(), configuration, [], [path_spec]
                )
        finally:
            storage_writer.Close()

        # 2. All profilers enabled + abort path.
        with shared_test_lib.TempDirectory() as temp_directory:
            statuses = []
            test_engine = extraction_engine.SingleProcessEngine(
                status_update_callback=statuses.append
            )
            test_engine.BuildArtifactsRegistry(test_artifacts_path, None)

            configuration = configurations.ProcessingConfiguration()
            configuration.data_location = shared_test_lib.DATA_PATH
            configuration.parser_filter_expression = "filestat"
            configuration.profiling.directory = temp_directory
            configuration.profiling.profilers = set(
                ["analyzers", "processing", "serializers", "storage"]
            )

            storage_writer = fake_writer.FakeStorageWriter()
            storage_writer.Open()
            try:
                test_engine._abort = True
                processing_status = test_engine.ProcessSource(
                    storage_writer, context.Context(), configuration, [], [path_spec]
                )
            finally:
                storage_writer.Close()

            self.assertTrue(processing_status.aborted)
            self.assertGreater(len(statuses), 0)


if __name__ == "__main__":
    unittest.main()
