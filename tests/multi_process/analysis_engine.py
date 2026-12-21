#!/usr/bin/env python3
"""Tests for the task-based multi-process processing analysis engine."""

import collections
import gzip
import logging
import multiprocessing
import os
import shutil
import time
import unittest
from unittest import mock

from plaso.analysis import tagging
from plaso.containers import counts
from plaso.containers import events
from plaso.containers import reports
from plaso.containers import sessions
from plaso.engine import configurations
from plaso.engine import process_info
from plaso.filters import event_filter
from plaso.lib import definitions
from plaso.lib import errors
from plaso.lib import loggers
from plaso.multi_process import analysis_engine
from plaso.multi_process import analysis_process
from plaso.multi_process import plaso_xmlrpc
from plaso.storage import factory as storage_factory
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib
from tests.containers import test_lib as containers_test_lib
from tests.filters import test_lib as filters_test_lib
from tests.multi_process import test_lib


class AnalysisEngineMultiProcessEngineTest(test_lib.MultiProcessingTestCase):
    """Tests for the task-based multi-process processing analysis engine."""

    # pylint: disable=protected-access

    def _CreateTestEngine(self):
        """Creates an engine with a registered and monitored analysis process.

        The RPC client of the analysis process connects to a port without a RPC
        server, therefore querying the process status via RPC fails.

        Returns:
          tuple[AnalysisMultiProcessEngine, TestProcess]: engine and analysis
              process.
        """
        pid = os.getpid()
        process = test_lib.TestProcess("tagging", pid)

        rpc_client = plaso_xmlrpc.XMLProcessStatusRPCClient()
        rpc_client.Open("localhost", process.rpc_port.value)

        test_engine = analysis_engine.AnalysisMultiProcessEngine(worker_memory_limit=0)
        test_engine._processes_per_pid[pid] = process
        test_engine._process_information_per_pid[pid] = process_info.ProcessInfo(pid)
        test_engine._rpc_clients_per_pid[pid] = rpc_client

        return test_engine, process

    def testInternalAnalyzeEvents(self):
        """Tests the _AnalyzeEvents function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        configuration = configurations.ProcessingConfiguration()
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, temp_file)

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            test_engine._processing_configuration = configuration
            test_engine._session = session

            test_engine._storage_file_path = temp_directory
            test_engine._StartTaskStorage(definitions.STORAGE_FORMAT_SQLITE)

            test_engine._StartAnalysisProcesses(analysis_plugins)

            storage_writer.Open(path=temp_file)

            try:
                events_counter = test_engine._AnalyzeEvents(
                    storage_writer, analysis_plugins
                )
            finally:
                storage_writer.Close()

            test_engine._StopAnalysisProcesses()

        self.assertIsNotNone(events_counter)
        self.assertEqual(events_counter["Events filtered"], 0)
        self.assertEqual(events_counter["Events processed"], 38)

    def testInternalCheckStatusAnalysisProcessWithRPCError(self):
        """Tests the _CheckStatusAnalysisProcess function with a RPC error."""
        test_engine, process = self._CreateTestEngine()

        test_engine._CheckStatusAnalysisProcess(process.pid)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(worker_status.status, "RPC error")
        self.assertEqual(test_engine._rpc_errors_per_pid[process.pid], 1)
        self.assertFalse(process.terminated)

    def testInternalCheckStatusAnalysisProcessWithMaximumRPCErrors(self):
        """Tests the _CheckStatusAnalysisProcess function with too many RPC errors."""
        test_engine, process = self._CreateTestEngine()
        test_engine._rpc_errors_per_pid[process.pid] = test_engine._MAXIMUM_RPC_ERRORS

        test_engine._CheckStatusAnalysisProcess(process.pid)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(worker_status.status, definitions.STATUS_INDICATOR_KILLED)
        self.assertTrue(process.terminated)

    def testInternalCheckStatusAnalysisProcessCompleted(self):
        """Tests the _CheckStatusAnalysisProcess function on a completed process."""
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        with self.assertRaises(KeyError):
            test_engine._CheckStatusAnalysisProcess(1)

        process = multiprocessing.Process(name="Worker_00")
        test_engine._processes_per_pid[1] = process
        test_engine._process_information_per_pid[1] = None
        test_engine._completed_analysis_processes.add(1)

        test_engine._CheckStatusAnalysisProcess(1)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(worker_status.identifier, "Worker_00")
        self.assertEqual(worker_status.pid, 1)
        self.assertEqual(worker_status.status, definitions.STATUS_INDICATOR_COMPLETED)
        self.assertEqual(worker_status.used_memory, 0)

        self.assertIn(1, test_engine._process_information_per_pid)

    # TODO: add test for _StartAnalysisProcesses.

    def testInternalStatusUpdateThreadMain(self):
        """Tests the _StatusUpdateThreadMain function."""
        processing_status_updates = []

        def _StatusUpdateCallback(processing_status):
            """Records the processing status and stops the status updates.

            Args:
              processing_status (ProcessingStatus): processing status.
            """
            processing_status_updates.append(processing_status)
            test_engine._status_update_active = False

        test_engine = analysis_engine.AnalysisMultiProcessEngine()
        test_engine._status_update_active = True
        test_engine._status_update_callback = _StatusUpdateCallback
        test_engine._status_update_interval = 0.01

        test_engine._StatusUpdateThreadMain()

        self.assertEqual(len(processing_status_updates), 1)

        foreman_status = processing_status_updates[0].foreman_status
        self.assertIsNotNone(foreman_status)
        self.assertEqual(foreman_status.identifier, "Main")
        self.assertEqual(foreman_status.status, definitions.STATUS_INDICATOR_IDLE)

    # TODO: add test for _StopAnalysisProcesses.

    def testAnalyzeEvents(self):
        """Tests the AnalyzeEvents function."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        data_location = ""

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        configuration = configurations.ProcessingConfiguration()
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, temp_file)

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)

            try:
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 2)

                test_engine.AnalyzeEvents(
                    session,
                    storage_writer,
                    data_location,
                    analysis_plugins,
                    configuration,
                    storage_file_path=temp_directory,
                )
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 3)

            finally:
                storage_writer.Close()

    def testAnalyzeEventsWithCompressedLog(self):
        """Tests that analysis processes do not corrupt a compressed log file."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        data_location = ""

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        original_handlers = list(logging.root.handlers)
        for handler in original_handlers:
            logging.root.removeHandler(handler)

        with shared_test_lib.TempDirectory() as temp_directory:
            try:
                temp_file = os.path.join(temp_directory, "storage.plaso")
                shutil.copyfile(test_file_path, temp_file)

                log_file = os.path.join(temp_directory, "test.log.gz")
                loggers.ConfigureLogging(filename=log_file)

                configuration = configurations.ProcessingConfiguration()
                configuration.log_filename = log_file

                storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                    definitions.DEFAULT_STORAGE_FORMAT
                )
                storage_writer.Open(path=temp_file)

                logging.warning("before analysis")

                try:
                    test_engine.AnalyzeEvents(
                        session,
                        storage_writer,
                        data_location,
                        analysis_plugins,
                        configuration,
                        storage_file_path=temp_directory,
                    )
                finally:
                    storage_writer.Close()

                logging.warning("after analysis")

                for handler in list(logging.root.handlers):
                    logging.root.removeHandler(handler)
                    handler.close()

                with gzip.open(log_file, "rt", encoding="utf-8") as file_object:
                    log_text = file_object.read()

            finally:
                for handler in list(logging.root.handlers):
                    logging.root.removeHandler(handler)
                    handler.close()
                for handler in original_handlers:
                    logging.root.addHandler(handler)

        self.assertIn("before analysis", log_text)
        self.assertIn("after analysis", log_text)

    def testAnalyzeEventsWithoutParserCount(self):
        """Tests the AnalyzeEvents function on a storage file without counts."""
        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        data_location = ""

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        configuration = configurations.ProcessingConfiguration()
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)

            try:
                # A storage file of an extraction that generated no events has no
                # parser count attribute containers.
                storage_writer.AddAttributeContainer(session)

                has_parser_count = storage_writer.HasAttributeContainers("parser_count")
                self.assertFalse(has_parser_count)

                test_engine.AnalyzeEvents(
                    session,
                    storage_writer,
                    data_location,
                    analysis_plugins,
                    configuration,
                    storage_file_path=temp_directory,
                )
                self.assertEqual(test_engine._events_status.total_number_of_events, 0)

            finally:
                storage_writer.Close()

    def testAnalyzeEventsWithEventFilter(self):
        """Tests the AnalyzeEvents function with an event filter."""
        test_file_path = self._GetTestFilePath(["psort_test.plaso"])
        self._SkipIfPathNotExists(test_file_path)

        test_tagging_file_path = self._GetTestFilePath(["tagging_file", "valid.txt"])
        self._SkipIfPathNotExists(test_tagging_file_path)

        session = sessions.Session()

        data_location = ""

        analysis_plugin = tagging.TaggingAnalysisPlugin()
        analysis_plugin.SetAndLoadTagFile(test_tagging_file_path)

        analysis_plugins = {"tagging": analysis_plugin}

        configuration = configurations.ProcessingConfiguration()
        test_engine = analysis_engine.AnalysisMultiProcessEngine()
        test_filter = filters_test_lib.TestEventFilter()

        with shared_test_lib.TempDirectory() as temp_directory:
            temp_file = os.path.join(temp_directory, "storage.plaso")
            shutil.copyfile(test_file_path, temp_file)

            storage_writer = storage_factory.StorageFactory.CreateStorageWriter(
                definitions.DEFAULT_STORAGE_FORMAT
            )
            storage_writer.Open(path=temp_file)

            try:
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 2)

                test_engine.AnalyzeEvents(
                    session,
                    storage_writer,
                    data_location,
                    analysis_plugins,
                    configuration,
                    event_filter=test_filter,
                    storage_file_path=temp_directory,
                )
                number_of_reports = storage_writer.GetNumberOfAttributeContainers(
                    "analysis_report"
                )
                self.assertEqual(number_of_reports, 3)

            finally:
                storage_writer.Close()

    def testInternalUpdateProcessingStatus(self):
        """Tests the _UpdateProcessingStatus function."""
        # The worker timeout is specified in minutes.
        test_engine = analysis_engine.AnalysisMultiProcessEngine(worker_timeout=5.0)

        process = multiprocessing.Process(name="Worker_00")
        test_engine._processes_per_pid[1] = process
        test_engine._process_information_per_pid[1] = None

        process_status = {
            "last_activity_timestamp": time.time() - 60.0,
            "processing_status": definitions.STATUS_INDICATOR_RUNNING,
        }
        test_engine._UpdateProcessingStatus(1, process_status, 0)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(worker_status.status, definitions.STATUS_INDICATOR_RUNNING)

        process_status = {
            "last_activity_timestamp": time.time() - 600.0,
            "processing_status": definitions.STATUS_INDICATOR_RUNNING,
        }
        test_engine._UpdateProcessingStatus(1, process_status, 0)

        worker_status = test_engine._processing_status.workers_status[0]
        self.assertEqual(
            worker_status.status, definitions.STATUS_INDICATOR_NOT_RESPONDING
        )

        # Empty process_status returns early without error.
        test_engine._UpdateProcessingStatus(1, None, 0)

    def testInternalAnalyzeEventsFilterLimitNoStreamAndAbort(self):
        """Tests _AnalyzeEvents with filter, limit, no stream, and abort."""
        test_events = [
            {
                "data_type": "test:event",
                "text": "skip",
                "timestamp": 1000,
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
            {
                "data_type": "test:event",
                "text": "match",
                "timestamp": 2000,
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
            {
                "data_type": "test:event",
                "text": "match",
                "timestamp": 3000,
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
        ]
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            for (
                event,
                event_data,
                _,
            ) in containers_test_lib.CreateEventsFromValues(test_events):
                storage_writer.AddAttributeContainer(event_data)
                event.SetEventDataIdentifier(event_data.GetIdentifier())
                storage_writer.AddAttributeContainer(event)

            test_filter = event_filter.EventObjectFilter()
            test_filter.CompileFilter('text is "match"')
            test_filter.limit = 1

            fake_queue = mock.MagicMock()
            test_engine = analysis_engine.AnalysisMultiProcessEngine()
            test_engine._event_queues = {"test_plugin": fake_queue}

            events_counter = test_engine._AnalyzeEvents(
                storage_writer, {}, event_filter=test_filter
            )

            self.assertEqual(events_counter["Events filtered"], 1)
            self.assertEqual(events_counter["Events processed"], 1)

            # Now test hitting `if self._abort: break` inside `while plugin_names:`.
            class _ToggleAbortEngine(analysis_engine.AnalysisMultiProcessEngine):
                """Engine whose _abort flag is True once then False."""

                def __init__(self):
                    super().__init__()
                    self._abort_reads = 0

                @property
                def _abort(self):
                    self._abort_reads += 1
                    return self._abort_reads == 1

                @_abort.setter
                def _abort(self, value):
                    del value

            empty_writer = fake_writer.FakeStorageWriter()
            empty_writer.Open()
            try:
                toggle_engine = _ToggleAbortEngine()
                toggle_engine._event_queues = {"p1": mock.MagicMock()}
                with (
                    mock.patch.object(
                        toggle_engine, "_CheckTaskReadyForMerge", return_value=True
                    ),
                    mock.patch.object(toggle_engine, "_PrepareMergeTaskStorage"),
                    mock.patch.object(
                        toggle_engine,
                        "_GetMergeTaskStorage",
                        return_value=mock.MagicMock(),
                    ),
                    mock.patch.object(
                        toggle_engine, "_MergeAttributeContainers", return_value=0
                    ),
                    mock.patch.object(toggle_engine, "_RemoveMergeTaskStorage"),
                ):
                    toggle_engine._AnalyzeEvents(empty_writer, {"p1": object()})
                self.assertGreaterEqual(toggle_engine._abort_reads, 2)
            finally:
                empty_writer.Close()
        finally:
            storage_writer.Close()

    def testInternalCheckStatusAnalysisProcessMemoryLimit(self):
        """Tests _CheckStatusAnalysisProcess kills process exceeding memory limit."""
        test_engine, process = self._CreateTestEngine()
        test_engine._worker_memory_limit = 100

        with (
            mock.patch.object(
                test_engine._process_information_per_pid[process.pid],
                "GetUsedMemory",
                return_value=500,
            ),
            mock.patch.object(
                test_engine,
                "_QueryProcessStatus",
                return_value={
                    "processing_status": definitions.STATUS_INDICATOR_RUNNING
                },
            ),
            mock.patch.object(test_engine, "_KillProcess") as mock_kill,
        ):
            test_engine._CheckStatusAnalysisProcess(process.pid)

        mock_kill.assert_called_once_with(process.pid)

    def testInternalMergeAttributeContainersWithEventTagAndReport(self):
        """Tests _MergeAttributeContainers with EventTag and AnalysisReport."""
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            event = events.EventObject()
            storage_writer.AddAttributeContainer(event)

            event_tag = events.EventTag()
            event_tag.SetEventIdentifier(event.GetIdentifier())
            event_tag.AddLabel("important")

            report = reports.AnalysisReport(plugin_name="test", text="report")

            merge_helper = mock.MagicMock()
            merge_helper.GetAttributeContainer.side_effect = [event_tag, report, None]

            test_engine = analysis_engine.AnalysisMultiProcessEngine()
            test_engine._event_labels_counter = collections.Counter()

            count = test_engine._MergeAttributeContainers(storage_writer, merge_helper)
            self.assertEqual(count, 2)
            self.assertEqual(test_engine._number_of_produced_event_tags, 1)
            self.assertEqual(test_engine._number_of_produced_analysis_reports, 1)
            self.assertEqual(test_engine._event_labels_counter["important"], 1)
            self.assertEqual(test_engine._event_labels_counter["total"], 1)
        finally:
            storage_writer.Close()

    def testInternalStartAndStopAnalysisProcessesErrors(self):
        """Tests _StartAnalysisProcesses, _StartWorkerProcess, and stop paths."""
        test_engine = analysis_engine.AnalysisMultiProcessEngine()

        # Missing plugin in _StartWorkerProcess returns None.
        self.assertIsNone(test_engine._StartWorkerProcess("missing_plugin"))

        # _StartAnalysisProcesses logs error when _StartWorkerProcess returns None.
        fake_plugin = mock.MagicMock()
        fake_plugin.NAME = "fake_plugin"
        with mock.patch.object(test_engine, "_StartWorkerProcess", return_value=None):
            test_engine._StartAnalysisProcesses({"fake_plugin": fake_plugin})

        # _StartWorkerProcess handles _StartMonitoringProcess raising OSError.
        test_engine._analysis_plugins = {"fake_plugin": fake_plugin}
        test_engine._processing_configuration = configurations.ProcessingConfiguration()
        mock_proc = mock.MagicMock()
        mock_proc.pid = 99999

        try:
            with (
                mock.patch.object(
                    analysis_process, "AnalysisProcess", return_value=mock_proc
                ),
                mock.patch.object(loggers, "ConfigureLogging"),
                mock.patch.object(
                    test_engine,
                    "_StartMonitoringProcess",
                    side_effect=OSError("monitor fail"),
                ),
            ):
                result = test_engine._StartWorkerProcess("fake_plugin")

            self.assertIsNone(result)
            mock_proc.terminate.assert_called_once()
        finally:
            for queue_obj in test_engine._event_queues.values():
                queue_obj.Close(abort=True)
                if queue_obj._zmq_socket:
                    queue_obj._zmq_socket.close(0)
                if queue_obj._zmq_context:
                    queue_obj._zmq_context.term()
            test_engine._event_queues.clear()

        # _StopAnalysisProcesses with abort=True and abort=False.
        for abort_flag in (True, False):
            mock_queue = mock.MagicMock()
            test_engine._event_queues = {"p1": mock_queue}
            with (
                mock.patch.object(test_engine, "_StopMonitoringProcesses"),
                mock.patch.object(test_engine, "_AbortTerminate") as mock_term,
                mock.patch.object(test_engine, "_AbortJoin"),
                mock.patch.object(test_engine, "_AbortKill") as mock_kill,
            ):
                test_engine._StopAnalysisProcesses(abort=abort_flag)
            mock_queue.PushItem.assert_called_once()
            mock_term.assert_called_once()
            if abort_flag:
                mock_kill.assert_called_once()
                mock_queue.Close.assert_called_once_with(abort=True)
            else:
                self.assertEqual(mock_queue.Close.call_count, 2)

    def testAnalyzeEventsEdgeCasesAndErrorPaths(self):
        """Tests AnalyzeEvents missing plugins, labels, QueueFull, and interrupts."""
        session = sessions.Session()
        configuration = configurations.ProcessingConfiguration()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        try:
            test_engine = analysis_engine.AnalysisMultiProcessEngine()

            # 1. Missing analysis plugins raises ValueError.
            with self.assertRaises(ValueError):
                test_engine.AnalyzeEvents(
                    session, storage_writer, "", {}, configuration
                )

            # 2. Existing and new event_label_count updated/added cleanly.
            existing_count = counts.EventLabelCount(
                label="existing", number_of_events=2
            )
            storage_writer.AddAttributeContainer(existing_count)

            def _PopulateLabels(*args, **kwargs):
                del args, kwargs
                test_engine._event_labels_counter["existing"] += 3
                test_engine._event_labels_counter["new_label"] += 1
                return collections.Counter()

            with (
                mock.patch.object(test_engine, "_StartTaskStorage"),
                mock.patch.object(test_engine, "_StartAnalysisProcesses"),
                mock.patch.object(test_engine, "_StartStatusUpdateThread"),
                mock.patch.object(test_engine, "_StopStatusUpdateThread"),
                mock.patch.object(test_engine, "_StopAnalysisProcesses"),
                mock.patch.object(test_engine, "_StopTaskStorage"),
                mock.patch.object(
                    test_engine, "_AnalyzeEvents", side_effect=_PopulateLabels
                ),
            ):
                test_engine.AnalyzeEvents(
                    session, storage_writer, "", {"p1": object()}, configuration
                )

            label_counts = {
                container.label: container.number_of_events
                for container in storage_writer.GetAttributeContainers(
                    "event_label_count"
                )
            }
            self.assertEqual(label_counts["existing"], 5)
            self.assertEqual(label_counts["new_label"], 1)

            # 3. QueueFull -> abort_kill, _KillProcess, and _StopTaskStorage OSError.
            test_engine = analysis_engine.AnalysisMultiProcessEngine()
            with (
                mock.patch.object(test_engine, "_StartTaskStorage"),
                mock.patch.object(test_engine, "_StartAnalysisProcesses"),
                mock.patch.object(test_engine, "_StartStatusUpdateThread"),
                mock.patch.object(test_engine, "_StopStatusUpdateThread"),
                mock.patch.object(test_engine, "_AbortKill") as mock_abort_kill,
                mock.patch.object(test_engine, "_KillProcess") as mock_kill_proc,
                mock.patch.object(
                    test_engine,
                    "_StopTaskStorage",
                    side_effect=OSError("stop storage failed"),
                ),
                mock.patch.object(
                    test_engine, "_AnalyzeEvents", side_effect=errors.QueueFull
                ),
            ):
                status = test_engine.AnalyzeEvents(
                    session, storage_writer, "", {"p1": object()}, configuration
                )
            self.assertTrue(status.aborted)
            mock_abort_kill.assert_called_once()
            mock_kill_proc.assert_called_once_with(os.getpid())

            # 4. KeyboardInterrupt in _AnalyzeEvents and _StopAnalysisProcesses.
            test_engine = analysis_engine.AnalysisMultiProcessEngine()
            with (
                mock.patch.object(test_engine, "_StartTaskStorage"),
                mock.patch.object(test_engine, "_StartAnalysisProcesses"),
                mock.patch.object(test_engine, "_StartStatusUpdateThread"),
                mock.patch.object(test_engine, "_StopStatusUpdateThread"),
                mock.patch.object(
                    test_engine,
                    "_AnalyzeEvents",
                    side_effect=KeyboardInterrupt,
                ),
                mock.patch.object(
                    test_engine,
                    "_StopAnalysisProcesses",
                    side_effect=KeyboardInterrupt,
                ),
                mock.patch.object(test_engine, "_AbortKill") as mock_abort_kill,
                mock.patch.object(test_engine, "_KillProcess") as mock_kill_proc,
                mock.patch.object(test_engine, "_StopTaskStorage"),
            ):
                with self.assertRaises(KeyboardInterrupt):
                    test_engine.AnalyzeEvents(
                        session, storage_writer, "", {"p1": object()}, configuration
                    )
            mock_abort_kill.assert_called_once()
            mock_kill_proc.assert_called_once_with(os.getpid())
        finally:
            storage_writer.Close()


if __name__ == "__main__":
    unittest.main()
