#!/usr/bin/env python3
"""Tests for the multi-processing base process."""

import logging
import os
import random
import signal
import sys
import time
import types
import unittest

from plaso.engine import configurations
from plaso.lib import loggers
from plaso.multi_process import base_process
from plaso.multi_process import plaso_xmlrpc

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


class TestProfile:
    """cProfile.Profile stand-in for testing.

    Attributes:
      disabled (bool): True if disable was called.
      dumped_paths (list[str]): paths passed to dump_stats.
      enabled (bool): True if enable was called.
      runcall_targets (list[object]): callables passed to runcall.
    """

    # The method names match those of cProfile.Profile.
    # pylint: disable=invalid-name

    def __init__(self):
        """Initializes a profile stand-in."""
        super().__init__()
        self.disabled = False
        self.dumped_paths = []
        self.enabled = False
        self.runcall_targets = []

    def disable(self):
        """Records disabling the profiler."""
        self.disabled = True

    def dump_stats(self, file_path):
        """Records dumping profile statistics.

        Args:
          file_path (str): path where statistics would be written.
        """
        self.dumped_paths.append(file_path)

    def enable(self):
        """Records enabling the profiler."""
        self.enabled = True

    def runcall(self, func, *unused_args, **unused_kwargs):
        """Records the callable passed to runcall.

        Args:
          func (function): function to run.
        """
        self.runcall_targets.append(func)


class TestRPCServer:
    """RPC server stand-in for testing.

    Attributes:
      start_calls (list[tuple[str, int]]): recorded (hostname, port) arguments
          passed to Start.
      stopped (bool): True if Stop was called.
    """

    def __init__(self, start_results=None):
        """Initializes an RPC server stand-in.

        Args:
          start_results (Optional[list[bool]]): sequence of return values for
              Start. When exhausted or None, Start returns False.
        """
        super().__init__()
        self._start_results = list(start_results) if start_results else []
        self.start_calls = []
        self.stopped = False

    def Start(self, hostname, port):
        """Records a start attempt and returns the next configured result.

        Args:
          hostname (str): hostname or IP address to bind to.
          port (int): port to bind to.

        Returns:
          bool: True if the server started successfully.
        """
        self.start_calls.append((hostname, port))
        if self._start_results:
            return self._start_results.pop(0)
        return False

    def Stop(self):
        """Records that the server was stopped."""
        self.stopped = True


class TestProcess(base_process.MultiProcessBaseProcess):
    """Implementation of the multi-processing base process for testing.

    Attributes:
      abort_signaled (bool): True if abort was signaled.
      critical_error_handled (bool): True if a critical error was handled.
    """

    def __init__(self, processing_configuration, **kwargs):
        """Initializes a process for testing.

        Args:
          processing_configuration (ProcessingConfiguration): processing
              configuration.
          kwargs (dict[str,object]): keyword arguments to pass to
              multiprocessing.Process.
        """
        super().__init__(processing_configuration, **kwargs)
        self.abort_signaled = False
        self.critical_error_handled = False

    def _GetStatus(self):
        """Returns status information.

        Returns:
          dict[str, object]: status attributes, indexed by name.
        """
        # TODO: implement.
        return {}

    def _Main(self):
        """The process main loop.

        This method is called when the process is ready to start. A sub class should
        override this method to do the necessary actions in the main loop.
        """
        # TODO: implement.
        return

    def _OnCriticalError(self):
        """The process on critical error handler."""
        self.critical_error_handled = True
        super()._OnCriticalError()

    def SignalAbort(self):
        """Signals the process to abort."""
        self.abort_signaled = True


class MultiProcessBaseProcessTest(shared_test_lib.BaseTestCase):
    """Tests the multi-processing base process."""

    # pylint: disable=protected-access

    def testInitialization(self):
        """Tests the initialization."""
        configuration = configurations.ProcessingConfiguration()

        test_process = TestProcess(configuration, name="TestBase")
        self.assertIsNotNone(test_process)

    def testName(self):
        """Tests the name property."""
        configuration = configurations.ProcessingConfiguration()

        test_process = TestProcess(configuration, name="TestBase")
        self.assertEqual(test_process.name, "TestBase")

    def testOnCriticalError(self):
        """Tests the _OnCriticalError function."""
        configuration = configurations.ProcessingConfiguration()

        test_process = TestProcess(configuration, name="TestBase")

        # The default critical error handler does not change the process state.
        result = base_process.MultiProcessBaseProcess._OnCriticalError(test_process)
        self.assertIsNone(result)

        self.assertFalse(test_process.abort_signaled)
        self.assertFalse(test_process.critical_error_handled)
        self.assertIsNone(test_process._rpc_server)

    def testSigSegvHandler(self):
        """Tests the _SigSegvHandler function."""
        configuration = configurations.ProcessingConfiguration()

        test_process = TestProcess(configuration, name="TestBase")

        # Without an original SIGSEGV handler the handler only invokes the critical
        # error handler.
        sigsegv_handler = signal.getsignal(signal.SIGSEGV)
        test_process._SigSegvHandler(signal.SIGSEGV, None)

        self.assertTrue(test_process.critical_error_handled)
        self.assertEqual(signal.getsignal(signal.SIGSEGV), sigsegv_handler)

    def testSigTermHandler(self):
        """Tests the _SigTermHandler function."""
        configuration = configurations.ProcessingConfiguration()

        test_process = TestProcess(configuration, name="TestBase")
        test_process._SigTermHandler(signal.SIGTERM, None)

        self.assertTrue(test_process.abort_signaled)
        self.assertFalse(test_process.critical_error_handled)

    def testStartProcessStatusRPCServer(self):
        """Tests the _StartProcessStatusRPCServer function."""
        configuration = configurations.ProcessingConfiguration()

        test_process = TestProcess(configuration, name="TestBase")
        test_process._pid = os.getpid()

        test_process._StartProcessStatusRPCServer()

        rpc_server = test_process._rpc_server
        try:
            self.assertIsNotNone(rpc_server)
            self.assertNotEqual(test_process.rpc_port.value, 0)

            # Test that a running RPC server is not replaced.
            test_process._StartProcessStatusRPCServer()
            self.assertIs(test_process._rpc_server, rpc_server)

            rpc_client = plaso_xmlrpc.XMLProcessStatusRPCClient()
            result = rpc_client.Open("localhost", test_process.rpc_port.value)
            self.assertTrue(result)

            process_status = rpc_client.CallFunction()
            rpc_client.Close()

        finally:
            rpc_server.Stop()

        self.assertEqual(process_status, {})

    def testInitializationWithLogFilename(self):
        """Tests initialization with a log filename configured."""
        configuration = configurations.ProcessingConfiguration()
        configuration.log_filename = os.path.join(os.sep, "tmp", "plaso.log")

        test_process = TestProcess(configuration, name="TestBase")
        expected_log_filename = os.path.join(os.sep, "tmp", "TestBase_plaso.log")
        self.assertEqual(test_process._log_filename, expected_log_filename)

    def testSigSegvHandlerWithOriginalHandler(self):
        """Tests _SigSegvHandler when an original handler is installed."""
        configuration = configurations.ProcessingConfiguration()
        test_process = TestProcess(configuration, name="TestBase")
        test_process._pid = 12345
        test_process._original_sigsegv_handler = signal.SIG_DFL

        signal_calls = []
        kill_calls = []

        def _RecordSignal(signal_number, handler):
            signal_calls.append((signal_number, handler))

        def _RecordKill(pid, signal_number):
            kill_calls.append((pid, signal_number))

        with (
            _AttributePatch(signal, "signal", _RecordSignal),
            _AttributePatch(os, "kill", _RecordKill),
        ):
            test_process._SigSegvHandler(signal.SIGSEGV, None)

        self.assertTrue(test_process.critical_error_handled)
        self.assertEqual(signal_calls, [(signal.SIGSEGV, signal.SIG_DFL)])
        self.assertEqual(kill_calls, [(12345, signal.SIGSEGV)])

    def testStartProcessStatusRPCServerPidPortAndRetries(self):
        """Tests _StartProcessStatusRPCServer with PID port, retry, and failure."""
        configuration = configurations.ProcessingConfiguration()

        # PID in [1024, 60000] uses PID as port first, retries on failure, succeeds.
        test_process = TestProcess(configuration, name="TestBase")
        test_process._pid = 20000

        fake_server = TestRPCServer(start_results=[False, False, True])

        def _CreateRPCServer(unused_callback):
            return fake_server

        def _FixedRandint(unused_low, unused_high):
            return 30000

        with (
            _AttributePatch(
                plaso_xmlrpc, "XMLProcessStatusRPCServer", _CreateRPCServer
            ),
            _AttributePatch(random, "randint", _FixedRandint),
        ):
            test_process._StartProcessStatusRPCServer()

        self.assertIs(test_process._rpc_server, fake_server)
        self.assertEqual(test_process.rpc_port.value, 30000)
        self.assertEqual(
            fake_server.start_calls,
            [("localhost", 20000), ("localhost", 30000), ("localhost", 30000)],
        )

        # All attempts fail -> _rpc_server reset to None.
        test_process_fail = TestProcess(configuration, name="TestBaseFail")
        test_process_fail._pid = 100
        fake_server_fail = TestRPCServer()

        def _CreateFailingRPCServer(unused_callback):
            return fake_server_fail

        with _AttributePatch(
            plaso_xmlrpc, "XMLProcessStatusRPCServer", _CreateFailingRPCServer
        ):
            test_process_fail._StartProcessStatusRPCServer()

        self.assertIsNone(test_process_fail._rpc_server)
        self.assertEqual(test_process_fail.rpc_port.value, 0)

    def testStopProcessStatusRPCServer(self):
        """Tests the _StopProcessStatusRPCServer function."""
        configuration = configurations.ProcessingConfiguration()
        test_process = TestProcess(configuration, name="TestBase")

        # Calling when no RPC server is running is a no-op.
        test_process._StopProcessStatusRPCServer()
        self.assertIsNone(test_process._rpc_server)

        # Calling when RPC server is running waits, stops, and resets state.
        fake_server = TestRPCServer()
        test_process._rpc_server = fake_server
        test_process.rpc_port.value = 12345

        wait_calls = []

        def _RecordWait():
            wait_calls.append(True)

        with _AttributePatch(test_process, "_WaitForStatusNotRunning", _RecordWait):
            test_process._StopProcessStatusRPCServer()

        self.assertEqual(len(wait_calls), 1)
        self.assertTrue(fake_server.stopped)
        self.assertIsNone(test_process._rpc_server)
        self.assertEqual(test_process.rpc_port.value, 0)

    def testStartAndStopProfiling(self):
        """Tests the _StartProfiling and _StopProfiling functions."""
        with shared_test_lib.TempDirectory() as temp_directory:
            configuration = configurations.ProcessingConfiguration()
            configuration.profiling.directory = temp_directory
            configuration.profiling.profilers = set(
                [
                    "analyzers",
                    "memory",
                    "processing",
                    "serializers",
                    "storage",
                    "tasks",
                ]
            )

            test_process = TestProcess(configuration, name="TestBase")

            # None configuration is a no-op.
            test_process._StartProfiling(None)
            self.assertIsNone(test_process._memory_profiler)

            test_process._StartProfiling(configuration.profiling)
            self.assertIsNotNone(test_process._memory_profiler)
            self.assertIsNotNone(test_process._analyzers_profiler)
            self.assertIsNotNone(test_process._processing_profiler)
            self.assertIsNotNone(test_process._serializers_profiler)
            self.assertIsNotNone(test_process._storage_profiler)
            self.assertIsNotNone(test_process._tasks_profiler)

            test_process._StopProfiling()
            self.assertIsNone(test_process._memory_profiler)
            self.assertIsNone(test_process._analyzers_profiler)
            self.assertIsNone(test_process._processing_profiler)
            self.assertIsNone(test_process._serializers_profiler)
            self.assertIsNone(test_process._storage_profiler)
            self.assertIsNone(test_process._tasks_profiler)

    def testWaitForStatusNotRunning(self):
        """Tests the _WaitForStatusNotRunning function."""
        configuration = configurations.ProcessingConfiguration()
        test_process = TestProcess(configuration, name="TestBase")

        sleep_calls = []

        def _RecordSleep(seconds):
            sleep_calls.append(seconds)

        with _AttributePatch(time, "sleep", _RecordSleep):
            test_process._status_is_running = False
            test_process._WaitForStatusNotRunning()
            self.assertEqual(sleep_calls, [2.0])

        sleep_calls = []
        with _AttributePatch(time, "sleep", _RecordSleep):
            test_process._status_is_running = True
            test_process._WaitForStatusNotRunning()
            # 2.0 + 6 * 0.5 = 5.0 == _PROCESS_JOIN_TIMEOUT
            self.assertGreater(len(sleep_calls), 1)

    def testRunAndRunProcess(self):
        """Tests the run and _RunProcess functions."""
        configuration = configurations.ProcessingConfiguration()
        test_process = TestProcess(
            configuration, enable_sigsegv_handler=True, name="TestBase"
        )

        signal_calls = []
        configure_logging_calls = []
        shutdown_calls = []
        start_rpc_calls = []
        stop_rpc_calls = []
        main_calls = []

        def _RecordSignal(signal_number, handler):
            signal_calls.append((signal_number, handler))

        def _RecordConfigureLogging(**kwargs):
            configure_logging_calls.append(kwargs)

        def _RecordShutdown():
            shutdown_calls.append(True)

        def _RecordStartRPC():
            start_rpc_calls.append(True)

        def _RecordStopRPC():
            stop_rpc_calls.append(True)

        def _RecordMain():
            main_calls.append(True)

        with (
            _AttributePatch(signal, "signal", _RecordSignal),
            _AttributePatch(loggers, "ConfigureLogging", _RecordConfigureLogging),
            _AttributePatch(logging, "shutdown", _RecordShutdown),
            _AttributePatch(
                test_process, "_StartProcessStatusRPCServer", _RecordStartRPC
            ),
            _AttributePatch(
                test_process, "_StopProcessStatusRPCServer", _RecordStopRPC
            ),
            _AttributePatch(test_process, "_Main", _RecordMain),
        ):
            test_process.run()

        self.assertEqual(len(signal_calls), 3)
        self.assertEqual(len(configure_logging_calls), 1)
        self.assertEqual(len(start_rpc_calls), 1)
        self.assertEqual(len(main_calls), 1)
        self.assertEqual(len(stop_rpc_calls), 1)
        self.assertEqual(len(shutdown_calls), 1)
        self.assertFalse(test_process._status_is_running)

        # Test run() when _lsprof is in sys.modules (cProfile path).
        fake_profile = TestProfile()

        def _CreateProfile():
            return fake_profile

        fake_cprofile = types.SimpleNamespace(Profile=_CreateProfile)

        def _RecordRunProcess():
            return

        sentinel = object()
        original_lsprof = sys.modules.get("_lsprof", sentinel)
        original_cprofile = sys.modules.get("cProfile", sentinel)
        sys.modules["_lsprof"] = types.SimpleNamespace()
        sys.modules["cProfile"] = fake_cprofile
        try:
            with _AttributePatch(test_process, "_RunProcess", _RecordRunProcess):
                test_process.run()
        finally:
            if original_lsprof is sentinel:
                sys.modules.pop("_lsprof", None)
            else:
                sys.modules["_lsprof"] = original_lsprof

            if original_cprofile is sentinel:
                sys.modules.pop("cProfile", None)
            else:
                sys.modules["cProfile"] = original_cprofile

        self.assertTrue(fake_profile.enabled)
        self.assertEqual(fake_profile.runcall_targets, [_RecordRunProcess])
        self.assertTrue(fake_profile.disabled)
        self.assertEqual(fake_profile.dumped_paths, ["TestBase-profile.output"])


if __name__ == "__main__":
    unittest.main()
