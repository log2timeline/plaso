#!/usr/bin/env python3
"""Tests the single process processing engine."""

import collections
import os
import unittest
from unittest import mock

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

            def _AbortingGenerator(*args, **kwargs):
                del args, kwargs
                test_engine._abort = True
                yield path_spec

            with mock.patch.object(
                test_engine._path_spec_extractor,
                "ExtractPathSpecs",
                side_effect=_AbortingGenerator,
            ):
                test_engine._CollectInitialEventSources(parser_mediator, [path_spec])
            self.assertEqual(parser_mediator.number_of_produced_event_sources, 0)

            # 3. Excluded path spec is skipped.
            test_engine = extraction_engine.SingleProcessEngine()
            test_engine._resolver_context = resolver_context
            with mock.patch.object(
                test_engine, "_CheckExcludedPathSpec", return_value=True
            ):
                test_engine._CollectInitialEventSources(parser_mediator, [path_spec])
            self.assertEqual(parser_mediator.number_of_produced_event_sources, 0)

            # 4. KeyboardInterrupt aborts and invokes callback.
            statuses = []
            test_engine = extraction_engine.SingleProcessEngine(
                status_update_callback=statuses.append
            )
            test_engine._resolver_context = resolver_context
            with mock.patch.object(
                path_spec_resolver.Resolver,
                "OpenFileSystem",
                side_effect=KeyboardInterrupt,
            ):
                test_engine._CollectInitialEventSources(parser_mediator, [path_spec])
            self.assertTrue(test_engine._abort)
            self.assertTrue(test_engine._processing_status.aborted)
            self.assertEqual(len(statuses), 1)

            # 5. Generic Exception produces warning.
            test_engine = extraction_engine.SingleProcessEngine()
            test_engine._resolver_context = resolver_context
            with mock.patch.object(
                path_spec_resolver.Resolver,
                "OpenFileSystem",
                side_effect=RuntimeError("boom"),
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
            test_engine._processing_profiler = mock.MagicMock()

            fake_timeliner = mock.MagicMock()
            fake_timeliner.number_of_produced_events = 1

            def _AbortAfterFirst(*args, **kwargs):
                del args, kwargs
                test_engine._abort = True

            fake_timeliner.ProcessEventData.side_effect = _AbortAfterFirst
            test_engine._event_data_timeliner = fake_timeliner

            test_engine._ProcessEventData()

            self.assertEqual(test_engine._number_of_consumed_event_data, 1)
            self.assertEqual(test_engine._status, definitions.STATUS_INDICATOR_ABORTED)
            self.assertGreater(
                test_engine._processing_profiler.StartTiming.call_count, 0
            )
            self.assertGreater(
                test_engine._processing_profiler.StopTiming.call_count, 0
            )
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
            test_engine._processing_profiler = mock.MagicMock()

            def _AbortAfterFirst(*args, **kwargs):
                del args, kwargs
                test_engine._abort = True

            with mock.patch.object(
                test_engine, "_ProcessPathSpec", side_effect=_AbortAfterFirst
            ):
                test_engine._ProcessEventSources(storage_writer, mock.MagicMock())

            self.assertEqual(test_engine._number_of_consumed_sources, 1)
            self.assertGreater(
                test_engine._processing_profiler.StartTiming.call_count, 0
            )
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

            # 1. OpenFileEntry returns None.
            test_engine = extraction_engine.SingleProcessEngine()
            with mock.patch.object(
                path_spec_resolver.Resolver, "OpenFileEntry", return_value=None
            ):
                test_engine._ProcessPathSpec(parser_mediator, path_spec)

            # 2. Excluded path spec returns early without calling worker.
            test_engine = extraction_engine.SingleProcessEngine()
            test_engine._extraction_worker = mock.MagicMock()
            with mock.patch.object(
                test_engine, "_CheckExcludedPathSpec", return_value=True
            ):
                test_engine._ProcessPathSpec(parser_mediator, path_spec)
            test_engine._extraction_worker.ProcessFileEntry.assert_not_called()

            # 3. KeyboardInterrupt sets abort and calls callback.
            statuses = []
            test_engine = extraction_engine.SingleProcessEngine(
                status_update_callback=statuses.append
            )
            with mock.patch.object(
                path_spec_resolver.Resolver,
                "OpenFileEntry",
                side_effect=KeyboardInterrupt,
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
            with (
                mock.patch.object(
                    path_spec_resolver.Resolver,
                    "OpenFileEntry",
                    side_effect=RuntimeError("boom"),
                ),
                mock.patch("pdb.post_mortem") as mock_post_mortem,
                mock.patch.object(
                    test_engine, "_StopStatusUpdateThread"
                ) as mock_stop_thread,
                mock.patch.object(
                    test_engine, "_StartStatusUpdateThread"
                ) as mock_start_thread,
            ):
                test_engine._ProcessPathSpec(parser_mediator, path_spec)

            mock_stop_thread.assert_called_once()
            mock_post_mortem.assert_called_once()
            mock_start_thread.assert_called_once()
        finally:
            storage_writer.Close()

    def testInternalProcessSourceWithProfilerAndAbort(self):
        """Tests _ProcessSource with profiler and abort set."""
        test_engine = extraction_engine.SingleProcessEngine()
        test_engine._processing_profiler = mock.MagicMock()
        test_engine._abort = True

        with mock.patch.object(test_engine, "_CollectInitialEventSources"):
            test_engine._ProcessSource(mock.MagicMock(), [])

        self.assertEqual(test_engine._status, definitions.STATUS_INDICATOR_ABORTED)
        test_engine._processing_profiler.StartTiming.assert_called_once_with(
            "process_source"
        )
        test_engine._processing_profiler.StopTiming.assert_called_once_with(
            "process_source"
        )

    def testUpdateStatusWithCallbackAndIdleFallback(self):
        """Tests _UpdateStatus with callback and IDLE -> RUNNING fallback."""
        statuses = []
        test_engine = extraction_engine.SingleProcessEngine(
            status_update_callback=statuses.append
        )
        test_engine._extraction_worker = mock.MagicMock()
        test_engine._extraction_worker.processing_status = (
            definitions.STATUS_INDICATOR_IDLE
        )
        test_engine._status = definitions.STATUS_INDICATOR_IDLE
        test_engine._parser_mediator = mock.MagicMock()
        test_engine._parser_mediator.number_of_produced_event_sources = 0
        test_engine._parser_mediator.number_of_produced_event_data = 0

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
            with mock.patch.object(
                test_engine,
                "BuildCollectionFilters",
                side_effect=errors.InvalidFilter("bad filter"),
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
