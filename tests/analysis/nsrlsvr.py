#!/usr/bin/env python3
"""Tests for the nsrlsvr analysis plugin."""

import collections
import socket
import unittest

from dfvfs.path import fake_path_spec

from plaso.analysis import nsrlsvr
from plaso.containers import events
from plaso.containers import reports
from plaso.lib import definitions

from tests.analysis import test_lib


class _FakeNsrlsvrSocket:
    """Fake socket object for testing."""

    _EXPECTED_DATA = b"QUERY d41d8cd98f00b204e9800998ecf8427e\n"

    def __init__(self):
        """Initializes a fake socket."""
        super().__init__()
        self._data = None

    # Note: that the following functions do not follow the style guide
    # because they are part of the socket interface.
    # pylint: disable=invalid-name

    # pylint: disable=unused-argument
    def recv(self, buffer_size):
        """Simulates the socket.recv method."""
        expected_data = self._data == self._EXPECTED_DATA
        self._data = None

        if expected_data:
            return b"OK 1\n"

        return b"OK 0\n"

    def sendall(self, data):
        """Simulates the socket.sendall method."""
        self._data = data

    def close(self):
        """Simulates the socket.close method."""
        return


class TestNsrlsvrAnalysisPlugin(nsrlsvr.NsrlsvrAnalysisPlugin):
    """Nsrlsvr analysis plugin using a fake socket for testing."""

    def _GetSocket(self):
        """Retrieves a fake socket.

        Returns:
          _FakeNsrlsvrSocket: fake socket connected to an nsrlsvr instance.
        """
        return _FakeNsrlsvrSocket()


class NsrlSvrTest(test_lib.AnalysisPluginTestCase):
    """Tests for the nsrlsvr analysis plugin."""

    # pylint: disable=protected-access

    _EVENT_1_HASH = "d41d8cd98f00b204e9800998ecf8427e"

    _EVENT_2_HASH = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

    _TEST_EVENTS = [
        {
            "_parser_chain": "filestat",
            "data_type": "fs:stat",
            "path_spec": fake_path_spec.FakePathSpec(
                location="C:\\WINDOWS\\system32\\good.exe"
            ),
            "md5_hash": _EVENT_1_HASH,
            "timestamp": "2015-01-01 17:00:00",
            "timestamp_desc": definitions.TIME_DESCRIPTION_CREATION,
        },
        {
            "_parser_chain": "filestat",
            "data_type": "fs:stat:ntfs",
            "path_spec": fake_path_spec.FakePathSpec(
                location="C:\\WINDOWS\\system32\\evil.exe"
            ),
            "md5_hash": _EVENT_2_HASH,
            "timestamp": "2016-01-01 17:00:00",
            "timestamp_desc": definitions.TIME_DESCRIPTION_CREATION,
        },
    ]

    def testExamineEventAndCompileReport(self):
        """Tests the ExamineEvent and CompileReport functions."""
        plugin = TestNsrlsvrAnalysisPlugin()
        plugin.SetHost("localhost")
        plugin.SetPort(9120)
        plugin.SetLabel("nsrl_present")

        storage_writer = self._AnalyzeEvents(self._TEST_EVENTS, plugin)

        number_of_reports = storage_writer.GetNumberOfAttributeContainers(
            "analysis_report"
        )
        self.assertEqual(number_of_reports, 1)

        analysis_report = storage_writer.GetAttributeContainerByIndex(
            reports.AnalysisReport.CONTAINER_TYPE, 0
        )
        self.assertIsNotNone(analysis_report)

        self.assertEqual(analysis_report.plugin_name, "nsrlsvr")

        expected_analysis_counter = collections.Counter({"nsrl_present": 1})
        self.assertEqual(analysis_report.analysis_counter, expected_analysis_counter)

        number_of_event_tags = storage_writer.GetNumberOfAttributeContainers(
            "event_tag"
        )
        self.assertEqual(number_of_event_tags, 1)

        labels = []
        for event_tag in storage_writer.GetAttributeContainers(
            events.EventTag.CONTAINER_TYPE
        ):
            labels.extend(event_tag.labels)
        self.assertEqual(len(labels), 1)

        expected_labels = ["nsrl_present"]
        self.assertEqual(labels, expected_labels)

    def testQueryHashEdgeCasesAndTestConnection(self):
        """Tests _QueryHash protocol errors, injection guard, and TestConnection."""
        plugin = TestNsrlsvrAnalysisPlugin()
        plugin.SetHost("localhost")
        plugin.SetPort(9120)
        self.assertTrue(plugin.TestConnection())

        plugin.SetLookupHash("sha1")
        self.assertEqual(plugin._lookup_hash, "sha1")

        # Reject whitespace/newline protocol injection in digest.
        fake_socket = _FakeNsrlsvrSocket()
        with self.assertLogs("analysis", level="ERROR"):
            self.assertIsNone(plugin._QueryHash(fake_socket, "abc\nQUERY def"))

        # Unexpected server response raises socket.error so _Analyze stops
        # reusing the socket.
        class _ErrorSocket(_FakeNsrlsvrSocket):
            """Socket returning a protocol error."""

            # pylint: disable=invalid-name
            def recv(self, buffer_size):
                """Returns NOT OK."""
                return b"NOT OK\n"

        with self.assertLogs("analysis", level="ERROR"):
            with self.assertRaises(socket.error):
                plugin._QueryHash(_ErrorSocket(), "d41d8cd98f00b204e9800998ecf8427e")

        # Fragmented TCP response is reassembled until newline.
        class _FragmentedSocket(_FakeNsrlsvrSocket):
            """Socket delivering a response across multiple recv calls."""

            def __init__(self):
                """Initializes a fragmented fake socket."""
                super().__init__()
                self._chunks = [b"OK", b" 1\r\n"]

            # pylint: disable=invalid-name
            def recv(self, buffer_size):
                """Returns the next response fragment."""
                if self._chunks:
                    return self._chunks.pop(0)
                return b""

        self.assertTrue(
            plugin._QueryHash(_FragmentedSocket(), "d41d8cd98f00b204e9800998ecf8427e")
        )

        # Oversized response without newline raises socket.error instead of
        # looping forever.
        class _UnboundedSocket(_FakeNsrlsvrSocket):
            """Socket returning chunks without a newline."""

            # pylint: disable=invalid-name
            def recv(self, buffer_size):
                """Returns a chunk without a newline."""
                return b"A" * 1024

        with self.assertLogs("analysis", level="ERROR"):
            with self.assertRaises(socket.error):
                plugin._QueryHash(
                    _UnboundedSocket(), "d41d8cd98f00b204e9800998ecf8427e"
                )

    def testAnalyzeStopsReusingSocketAfterTimeout(self):
        """Tests _Analyze does not reuse a socket after a timeout error."""

        class _TimeoutThenStaleSocket(_FakeNsrlsvrSocket):
            """Socket that times out on first hash and has a stale OK 1 queued."""

            def __init__(self):
                """Initializes a fake socket."""
                super().__init__()
                self.closed = False
                self.queries = []

            # pylint: disable=invalid-name
            def sendall(self, data):
                """Records sent queries."""
                self.queries.append(data)

            # pylint: disable=invalid-name
            def recv(self, buffer_size):
                """Times out on first call and returns stale OK 1 on second."""
                if len(self.queries) == 1:
                    raise socket.timeout("timed out")
                return b"OK 1\n"

            # pylint: disable=invalid-name
            def close(self):
                """Records socket close."""
                self.closed = True

        fake_socket = _TimeoutThenStaleSocket()

        class _TimeoutNsrlsvrPlugin(nsrlsvr.NsrlsvrAnalysisPlugin):
            """Nsrlsvr plugin returning a controlled fake socket."""

            def _GetSocket(self):
                """Returns the controlled fake socket."""
                return fake_socket

        plugin = _TimeoutNsrlsvrPlugin()
        plugin.SetHost("localhost")
        plugin.SetPort(9120)

        with self.assertLogs("analysis", level="ERROR"):
            analyses = plugin._Analyze([self._EVENT_1_HASH, self._EVENT_2_HASH])

        self.assertEqual(analyses, [])
        self.assertEqual(len(fake_socket.queries), 1)
        self.assertTrue(fake_socket.closed)


if __name__ == "__main__":
    unittest.main()
