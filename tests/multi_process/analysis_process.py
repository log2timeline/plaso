#!/usr/bin/env python3
"""Tests for the multi-processing analysis process."""

import os
import threading
import unittest

from plaso.analysis import interface as analysis_interface
from plaso.analysis import mediator as analysis_mediator
from plaso.containers import events
from plaso.engine import configurations
from plaso.engine import process_info
from plaso.lib import definitions
from plaso.lib import errors
from plaso.multi_process import analysis_process
from plaso.multi_process import plaso_queue
from plaso.multi_process import zeromq_queue
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib
from tests.multi_process import test_lib


class TestAnalysisPlugin(analysis_interface.AnalysisPlugin):
    """Analysis plugin for testing.

    Attributes:
      examined_events (list[tuple[EventObject, EventData, EventDataStream]]):
          events examined by the plugin.
    """

    NAME = "test_plugin"

    def __init__(self):
        """Initializes an analysis plugin for testing."""
        super().__init__()
        self.examined_events = []

    # pylint: disable=arguments-renamed
    # pylint: disable=unused-argument
    def CompileReport(self, mediator):
        """Compiles a report of the analysis.

        After the plugin has received every copy of an event to
        analyze this function will be called so that the report
        can be assembled.

        Args:
          mediator (AnalysisMediator): mediates interactions between
              analysis plugins and other components, such as storage and dfVFS.
        """
        return

    def ExamineEvent(self, mediator, event, event_data, event_data_stream):
        """Analyzes an event.

        Args:
          mediator (AnalysisMediator): mediates interactions between analysis
              plugins and other components, such as storage and dfVFS.
          event (EventObject): event.
          event_data (EventData): event data.
          event_data_stream (EventDataStream): event data stream.
        """
        self.examined_events.append((event, event_data, event_data_stream))


class TestFailingAnalysisPlugin(TestAnalysisPlugin):
    """Analysis plugin that fails to examine events for testing.

    Attributes:
      error_message (str): message of the error that is raised.
    """

    NAME = "test_failing_plugin"

    def __init__(self):
        """Initializes an analysis plugin for testing."""
        super().__init__()
        self.error_message = "Unable to examine event."

    def ExamineEvent(self, mediator, event, event_data, event_data_stream):
        """Analyzes an event.

        Args:
          mediator (AnalysisMediator): mediates interactions between analysis
              plugins and other components, such as storage and dfVFS.
          event (EventObject): event.
          event_data (EventData): event data.
          event_data_stream (EventDataStream): event data stream.

        Raises:
          RuntimeError: always.
        """
        raise RuntimeError(self.error_message)


class TestEventQueue(plaso_queue.Queue):
    """Event queue for testing.

    Attributes:
      close_calls (list[bool]): abort values passed to Close.
    """

    def __init__(self, items=None, pop_error=None, close_error=None):
        """Initializes an event queue for testing.

        Args:
          items (Optional[list[object]]): items to return from PopItem.
          pop_error (Optional[Exception]): exception to raise from PopItem.
          close_error (Optional[Exception]): exception to raise from Close.
        """
        super().__init__()
        self._close_error = close_error
        self._items = list(items) if items is not None else []
        self._pop_error = pop_error
        self.close_calls = []

    def Close(self, abort=False):
        """Closes the queue.

        Args:
          abort (Optional[bool]): whether the Close is the result of an abort
              condition. If True, queue contents may be lost.
        """
        self.close_calls.append(abort)
        if self._close_error is not None:
            raise self._close_error

    def IsEmpty(self):
        """Determines if the queue is empty.

        Returns:
          bool: True if the queue is empty.
        """
        return not self._items

    def Open(self):
        """Opens the queue."""
        return

    def PopItem(self):
        """Pops an item off the queue.

        Returns:
          object: item from the queue.

        Raises:
          QueueEmpty: when the queue is empty.
        """
        if self._pop_error is not None:
            raise self._pop_error
        if not self._items:
            raise errors.QueueEmpty()
        return self._items.pop(0)

    def PushItem(self, item, block=True):  # pylint: disable=unused-argument
        """Pushes an item onto the queue.

        Args:
          item (object): item to add.
          block (Optional[bool]): whether to block if the queue is full.
        """
        self._items.append(item)


class TestMemoryProfiler:
    """Memory profiler for testing.

    Attributes:
      samples (list[tuple[str, int]]): recorded (profile_name, used_memory)
          samples.
    """

    def __init__(self):
        """Initializes a memory profiler for testing."""
        super().__init__()
        self.samples = []

    def Sample(self, profile_name, used_memory):
        """Takes a sample for profiling.

        Args:
          profile_name (str): name of the profile to sample.
          used_memory (int): amount of used memory in bytes.
        """
        self.samples.append((profile_name, used_memory))


class AnalysisProcessTest(test_lib.MultiProcessingTestCase):
    """Tests the multi-processing analysis process."""

    # pylint: disable=protected-access

    _PROCESS_JOIN_TIMEOUT = 60

    _QUEUE_TIMEOUT = 5

    def testInitialization(self):
        """Tests the initialization."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = analysis_process.AnalysisProcess(
                None, None, configuration, [], name="TestAnalysis"
            )
            self.assertIsNotNone(test_process)

    def testGetStatus(self):
        """Tests the _GetStatus function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = analysis_process.AnalysisProcess(
                None, None, configuration, [], name="TestAnalysis"
            )
            status_attributes = test_process._GetStatus()

            self.assertIsNotNone(status_attributes)
            self.assertEqual(status_attributes["identifier"], "TestAnalysis")
            self.assertIsNone(status_attributes["number_of_produced_reports"])

            # Test with an analysis mediator.
            test_mediator = analysis_mediator.AnalysisMediator()
            test_mediator.number_of_produced_analysis_reports = 1
            test_mediator.number_of_produced_event_tags = 5

            test_process._analysis_mediator = test_mediator

            status_attributes = test_process._GetStatus()

            self.assertIsNotNone(status_attributes)
            self.assertEqual(status_attributes["number_of_produced_event_tags"], 5)
            self.assertEqual(status_attributes["number_of_produced_reports"], 1)

    def testMain(self):
        """Tests the _Main function."""
        # The output event queue cannot push items before the analysis process
        # has started and connected to it, which can take a while.
        output_event_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="test output event queue", timeout_seconds=self._PROCESS_JOIN_TIMEOUT
        )
        output_event_queue.Open()

        input_event_queue = zeromq_queue.ZeroMQPullConnectQueue(
            name="test input event queue",
            delay_open=True,
            port=output_event_queue.port,
            timeout_seconds=self._QUEUE_TIMEOUT,
        )

        analysis_plugin = TestAnalysisPlugin()

        with shared_test_lib.TempDirectory() as temp_directory:
            # Set up the processed for the task storage file generated by the
            # analysis plugin.
            os.mkdir(os.path.join(temp_directory, "processed"))

            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = analysis_process.AnalysisProcess(
                input_event_queue,
                analysis_plugin,
                configuration,
                [],
                name="TestAnalysis",
            )

            setattr(test_process, "_FOREMAN_STATUS_WAIT", 1)

            test_process.start()
            try:
                output_event_queue.PushItem(plaso_queue.QueueAbort())

                # Wait for the process to exit, before the temporary directory
                # is removed.
                test_process.join(timeout=self._PROCESS_JOIN_TIMEOUT)
                self.assertFalse(test_process.is_alive())
                self.assertEqual(test_process.exitcode, 0)

            finally:
                if test_process.is_alive():
                    test_process.kill()
                    test_process.join()

                output_event_queue.Close(abort=True)

    def testProcessEventTriple(self):
        """Tests the _ProcessEventTriple function."""
        event_triple = events.EventTriple()
        event_triple.event = events.EventObject()
        event_triple.event_data = events.EventData()
        event_triple.event_data_stream = events.EventDataStream()

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        test_mediator = analysis_mediator.AnalysisMediator()
        test_mediator.SetStorageWriter(storage_writer)

        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            analysis_plugin = TestAnalysisPlugin()
            test_process = analysis_process.AnalysisProcess(
                None, analysis_plugin, configuration, [], name="TestAnalysis"
            )
            test_process._ProcessEventTriple(test_mediator, event_triple)

            self.assertEqual(
                analysis_plugin.examined_events,
                [
                    (
                        event_triple.event,
                        event_triple.event_data,
                        event_triple.event_data_stream,
                    )
                ],
            )
            self.assertGreater(test_mediator.last_activity_timestamp, 0.0)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "analysis_warning"
            )
            self.assertEqual(number_of_warnings, 0)

            # Test with an analysis plugin that raises an exception.
            analysis_plugin = TestFailingAnalysisPlugin()
            test_process = analysis_process.AnalysisProcess(
                None, analysis_plugin, configuration, [], name="TestAnalysis"
            )
            test_process._ProcessEventTriple(test_mediator, event_triple)

            warnings = list(storage_writer.GetAttributeContainers("analysis_warning"))
            self.assertEqual(len(warnings), 1)
            self.assertEqual(warnings[0].plugin_name, "test_failing_plugin")
            self.assertEqual(
                warnings[0].message,
                (
                    "Unhandled exception while processing event with error: "
                    "RuntimeError('Unable to examine event.')"
                ),
            )

            # Test that the same error is only stored once.
            test_process._ProcessEventTriple(test_mediator, event_triple)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "analysis_warning"
            )
            self.assertEqual(number_of_warnings, 1)

            # Test that the number of different errors that are stored is limited.
            maximum_number_of_warnings = test_process._MAXIMUM_NUMBER_OF_EVENT_WARNINGS

            for index in range(maximum_number_of_warnings + 5):
                analysis_plugin.error_message = f"Unable to examine event: {index:d}"
                test_process._ProcessEventTriple(test_mediator, event_triple)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "analysis_warning"
            )
            self.assertEqual(number_of_warnings, maximum_number_of_warnings)

        storage_writer.Close()

    def testSignalAbort(self):
        """Tests the SignalAbort function."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = analysis_process.AnalysisProcess(
                None, None, configuration, [], name="TestAnalysis"
            )
            test_process.SignalAbort()
            self.assertTrue(test_process._abort)

            # Test SignalAbort with wait event and mediator set.
            wait_event = threading.Event()
            test_mediator = analysis_mediator.AnalysisMediator()
            test_process._foreman_status_wait_event = wait_event
            test_process._analysis_mediator = test_mediator
            test_process.SignalAbort()
            self.assertTrue(wait_event.is_set())
            self.assertTrue(test_mediator._abort)

    def testGetStatusWithProcessInfoProfilerAndCompletion(self):
        """Tests _GetStatus with process info, memory profiler, and completion."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            test_process = analysis_process.AnalysisProcess(
                None, None, configuration, [], name="TestAnalysis"
            )
            memory_profiler = TestMemoryProfiler()
            test_process._process_information = process_info.ProcessInfo(os.getpid())
            test_process._memory_profiler = memory_profiler
            test_process._foreman_status_wait_event = threading.Event()
            test_process._status = definitions.STATUS_INDICATOR_COMPLETED

            status_attributes = test_process._GetStatus()

            self.assertEqual(
                status_attributes["processing_status"],
                definitions.STATUS_INDICATOR_COMPLETED,
            )
            self.assertEqual(len(memory_profiler.samples), 1)
            self.assertEqual(memory_profiler.samples[0][0], "main")
            self.assertTrue(test_process._foreman_status_wait_event.is_set())

    def testMainDirect(self):
        """Tests _Main directly in-process for normal, empty, and error paths."""
        event_triple = events.EventTriple()
        event_triple.event = events.EventObject()
        event_triple.event_data = events.EventData()
        event_triple.event_data_stream = events.EventDataStream()

        # 1. Normal execution with profilers, one event triple, then QueueAbort.
        with shared_test_lib.TempDirectory() as temp_directory:
            os.mkdir(os.path.join(temp_directory, "processed"))

            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory
            configuration.profiling.directory = temp_directory
            configuration.profiling.profilers = set(
                ["memory", "serializers", "storage"]
            )

            fake_queue = TestEventQueue(items=[event_triple, plaso_queue.QueueAbort()])

            analysis_plugin = TestAnalysisPlugin()
            test_process = analysis_process.AnalysisProcess(
                fake_queue, analysis_plugin, configuration, [], name="TestAnalysis"
            )
            test_process._pid = os.getpid()
            setattr(test_process, "_FOREMAN_STATUS_WAIT", 0.001)
            test_process._Main()

            self.assertEqual(test_process._number_of_consumed_events, 1)
            self.assertEqual(
                test_process._status, definitions.STATUS_INDICATOR_COMPLETED
            )
            self.assertEqual(fake_queue.close_calls, [False])

        # 2. QueueEmpty, OSError on finalize, and QueueAlreadyClosed on Close.
        with shared_test_lib.TempDirectory() as temp_directory:
            # Omit the processed subdirectory so finalization raises OSError.
            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            fake_queue = TestEventQueue(
                pop_error=errors.QueueEmpty(),
                close_error=errors.QueueAlreadyClosed(),
            )

            analysis_plugin = TestAnalysisPlugin()
            test_process = analysis_process.AnalysisProcess(
                fake_queue, analysis_plugin, configuration, [], name="TestAnalysis"
            )
            test_process._pid = os.getpid()
            setattr(test_process, "_FOREMAN_STATUS_WAIT", 0.001)
            test_process._Main()

            self.assertEqual(
                test_process._status, definitions.STATUS_INDICATOR_COMPLETED
            )
            self.assertEqual(fake_queue.close_calls, [False])

        # 3. Unhandled exception in loop -> abort path.
        with shared_test_lib.TempDirectory() as temp_directory:
            os.mkdir(os.path.join(temp_directory, "processed"))

            configuration = configurations.ProcessingConfiguration()
            configuration.task_storage_path = temp_directory

            fake_queue = TestEventQueue(pop_error=RuntimeError("unexpected boom"))

            analysis_plugin = TestAnalysisPlugin()
            test_process = analysis_process.AnalysisProcess(
                fake_queue, analysis_plugin, configuration, [], name="TestAnalysis"
            )
            test_process._pid = os.getpid()
            setattr(test_process, "_FOREMAN_STATUS_WAIT", 0.001)
            test_process._Main()

            self.assertTrue(test_process._abort)
            self.assertEqual(test_process._status, definitions.STATUS_INDICATOR_ABORTED)
            self.assertEqual(fake_queue.close_calls, [True])


if __name__ == "__main__":
    unittest.main()
