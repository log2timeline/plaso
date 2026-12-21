#!/usr/bin/env python3
"""Tests for the multi-processing base process."""

import os
import signal
import sys
import unittest
from unittest import mock

from plaso.engine import configurations
from plaso.multi_process import base_process
from plaso.multi_process import plaso_xmlrpc

from tests import test_lib as shared_test_lib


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

        with (
            mock.patch("signal.signal") as mock_signal,
            mock.patch("os.kill") as mock_kill,
        ):
            test_process._SigSegvHandler(signal.SIGSEGV, None)

        self.assertTrue(test_process.critical_error_handled)
        mock_signal.assert_called_once_with(signal.SIGSEGV, signal.SIG_DFL)
        mock_kill.assert_called_once_with(12345, signal.SIGSEGV)

    def testStartProcessStatusRPCServerPidPortAndRetries(self):
        """Tests _StartProcessStatusRPCServer with PID port, retry, and failure."""
        configuration = configurations.ProcessingConfiguration()

        # PID in [1024, 60000] uses PID as port first, retries on failure, succeeds.
        test_process = TestProcess(configuration, name="TestBase")
        test_process._pid = 20000

        mock_server = mock.MagicMock()
        mock_server.Start.side_effect = [False, False, True]

        with (
            mock.patch.object(
                plaso_xmlrpc, "XMLProcessStatusRPCServer", return_value=mock_server
            ),
            mock.patch("random.randint", return_value=30000),
        ):
            test_process._StartProcessStatusRPCServer()

        self.assertIs(test_process._rpc_server, mock_server)
        self.assertEqual(test_process.rpc_port.value, 30000)

        # All attempts fail -> _rpc_server reset to None.
        test_process_fail = TestProcess(configuration, name="TestBaseFail")
        test_process_fail._pid = 100
        mock_server_fail = mock.MagicMock()
        mock_server_fail.Start.return_value = False

        with mock.patch.object(
            plaso_xmlrpc, "XMLProcessStatusRPCServer", return_value=mock_server_fail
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
        mock_server = mock.MagicMock()
        test_process._rpc_server = mock_server
        test_process.rpc_port.value = 12345

        with mock.patch.object(test_process, "_WaitForStatusNotRunning") as mock_wait:
            test_process._StopProcessStatusRPCServer()

        mock_wait.assert_called_once()
        mock_server.Stop.assert_called_once()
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

        with mock.patch("time.sleep") as mock_sleep:
            test_process._status_is_running = False
            test_process._WaitForStatusNotRunning()
            mock_sleep.assert_called_once_with(2.0)

        with mock.patch("time.sleep") as mock_sleep:
            test_process._status_is_running = True
            test_process._WaitForStatusNotRunning()
            # 2.0 + 6 * 0.5 = 5.0 == _PROCESS_JOIN_TIMEOUT
            self.assertGreater(mock_sleep.call_count, 1)

    def testRunAndRunProcess(self):
        """Tests the run and _RunProcess functions."""
        configuration = configurations.ProcessingConfiguration()
        test_process = TestProcess(
            configuration, enable_sigsegv_handler=True, name="TestBase"
        )

        with (
            mock.patch("signal.signal") as mock_signal,
            mock.patch("plaso.lib.loggers.ConfigureLogging") as mock_config_logging,
            mock.patch("logging.shutdown") as mock_shutdown,
            mock.patch.object(
                test_process, "_StartProcessStatusRPCServer"
            ) as mock_start_rpc,
            mock.patch.object(
                test_process, "_StopProcessStatusRPCServer"
            ) as mock_stop_rpc,
            mock.patch.object(test_process, "_Main") as mock_main,
        ):
            test_process.run()

        self.assertEqual(mock_signal.call_count, 3)
        mock_config_logging.assert_called_once()
        mock_start_rpc.assert_called_once()
        mock_main.assert_called_once()
        mock_stop_rpc.assert_called_once()
        mock_shutdown.assert_called_once()
        self.assertFalse(test_process._status_is_running)

        # Test run() when _lsprof is in sys.modules (cProfile path).
        mock_profile_instance = mock.MagicMock()
        mock_cprofile = mock.MagicMock()
        mock_cprofile.Profile.return_value = mock_profile_instance

        with (
            mock.patch.dict(
                sys.modules, {"_lsprof": mock.MagicMock(), "cProfile": mock_cprofile}
            ),
            mock.patch.object(test_process, "_RunProcess") as mock_run_process,
        ):
            test_process.run()

        mock_profile_instance.enable.assert_called_once()
        mock_profile_instance.runcall.assert_called_once_with(mock_run_process)
        mock_profile_instance.disable.assert_called_once()
        mock_profile_instance.dump_stats.assert_called_once_with(
            "TestBase-profile.output"
        )


if __name__ == "__main__":
    unittest.main()
