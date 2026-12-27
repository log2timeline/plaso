#!/usr/bin/env python3
"""Tests for the hash tagging analysis plugin."""

import collections
import unittest

import requests

from dfvfs.path import fake_path_spec

from plaso.analysis import hash_tagging
from plaso.analysis import mediator as analysis_mediator
from plaso.containers import events
from plaso.containers import reports
from plaso.lib import definitions
from plaso.lib import errors
from plaso.storage.fake import writer as fake_writer

from tests.analysis import test_lib
from tests.containers import test_lib as containers_test_lib


class _FakeHTTPResponse:
    """Fake HTTP response for testing."""

    def __init__(self, json_data=None, status_error=None):
        """Initializes a fake HTTP response.

        Args:
          json_data (Optional[dict[str, object]]): JSON data to return.
          status_error (Optional[Exception]): error raised by raise_for_status.
        """
        self._json_data = json_data
        self._status_error = status_error

    # pylint: disable=invalid-name
    def json(self):
        """Returns the decoded JSON response body.

        Returns:
          dict[str, object]: decoded JSON data.
        """
        return self._json_data

    # pylint: disable=invalid-name
    def raise_for_status(self):
        """Raises the configured HTTP error, if any.

        Raises:
          Exception: configured status error.
        """
        if self._status_error:
            raise self._status_error


class TestHashTaggingAnalysisPlugin(hash_tagging.HashTaggingAnalysisPlugin):
    """Hash tagging analysis plugin for testing."""

    DATA_TYPES = frozenset(["fs:stat", "fs:stat:ntfs"])

    SUPPORTED_HASHES = frozenset(["md5", "sha256"])

    NAME = "hash_tagging_test"

    _TEST_HASH_SET = frozenset(
        ["2d79fcc6b02a2e183a0cb30e0e25d103f42badda9fbf86bbee06f93aa3855aff"]
    )

    def _Analyze(self, hashes):
        """Analyzes a list of hashes.

        Args:
          hashes (list[str]): list of hashes to look up.

        Returns:
          list[HashAnalysis]: list of results of analyzing the hashes.
        """
        hash_analyses = []
        for digest in hashes:
            response = bool(digest in self._TEST_HASH_SET)
            hash_analysis = hash_tagging.HashAnalysis(digest, response)
            hash_analyses.append(hash_analysis)

        return hash_analyses

    def _GenerateLabels(self, hash_information):
        """Generates a labels that will be used in the event tag.

        Args:
          hash_information (bool): True if the analyzer received a response from
              the test hash analyzer indicating that the hash was present in the
              test hash set.

        Returns:
          list[str]: labels to use in the event tag.
        """
        if hash_information:
            return ["hashtag"]
        return []


class HashTaggingAnalysisPluginTest(test_lib.AnalysisPluginTestCase):
    """Tests for the hash tagging analysis plugin."""

    _EVENT_1_HASH = "2d79fcc6b02a2e183a0cb30e0e25d103f42badda9fbf86bbee06f93aa3855aff"

    _EVENT_2_HASH = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"

    _TEST_EVENTS = [
        {
            "_parser_chain": "filestat",
            "data_type": "fs:stat",
            "path_spec": fake_path_spec.FakePathSpec(
                location="C:\\WINDOWS\\system32\\good.exe"
            ),
            "sha256_hash": _EVENT_1_HASH,
            "timestamp": "2015-01-01 17:00:00",
            "timestamp_desc": definitions.TIME_DESCRIPTION_CREATION,
        },
        {
            "_parser_chain": "filestat",
            "data_type": "fs:stat:ntfs",
            "path_spec": fake_path_spec.FakePathSpec(
                location="C:\\WINDOWS\\system32\\evil.exe"
            ),
            "sha256_hash": _EVENT_2_HASH,
            "timestamp": "2016-01-01 17:00:00",
            "timestamp_desc": definitions.TIME_DESCRIPTION_CREATION,
        },
    ]

    def testExamineEventAndCompileReport(self):
        """Tests the ExamineEvent and CompileReport functions."""
        plugin = TestHashTaggingAnalysisPlugin()

        storage_writer = self._AnalyzeEvents(self._TEST_EVENTS, plugin)

        number_of_reports = storage_writer.GetNumberOfAttributeContainers(
            "analysis_report"
        )
        self.assertEqual(number_of_reports, 1)

        analysis_report = storage_writer.GetAttributeContainerByIndex(
            reports.AnalysisReport.CONTAINER_TYPE, 0
        )
        self.assertIsNotNone(analysis_report)

        self.assertEqual(analysis_report.plugin_name, "hash_tagging_test")

        expected_analysis_counter = collections.Counter({"hashtag": 1})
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

        expected_labels = ["hashtag"]
        self.assertEqual(labels, expected_labels)

        # Tests a hash that is not set.
        plugin = TestHashTaggingAnalysisPlugin()
        plugin.SetLookupHash("md5")

        storage_writer = self._AnalyzeEvents(self._TEST_EVENTS, plugin)

        number_of_reports = storage_writer.GetNumberOfAttributeContainers(
            "analysis_report"
        )
        self.assertEqual(number_of_reports, 1)

        analysis_report = storage_writer.GetAttributeContainerByIndex(
            reports.AnalysisReport.CONTAINER_TYPE, 0
        )
        self.assertIsNotNone(analysis_report)

        self.assertEqual(analysis_report.plugin_name, "hash_tagging_test")

        expected_analysis_counter = collections.Counter({})
        self.assertEqual(analysis_report.analysis_counter, expected_analysis_counter)

        number_of_event_tags = storage_writer.GetNumberOfAttributeContainers(
            "event_tag"
        )
        self.assertEqual(number_of_event_tags, 0)

        labels = []
        for event_tag in storage_writer.GetAttributeContainers(
            events.EventTag.CONTAINER_TYPE
        ):
            labels.extend(event_tag.labels)
        self.assertEqual(len(labels), 0)

    def testExamineEventWithMultipleEventsPerDataStream(self):
        """Tests the ExamineEvent function with multiple events per data stream."""
        plugin = TestHashTaggingAnalysisPlugin()

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        storage_writer.AddAttributeContainer(event_data_stream)

        event_data.SetEventDataStreamIdentifier(event_data_stream.GetIdentifier())
        storage_writer.AddAttributeContainer(event_data)

        event.SetEventDataIdentifier(event_data.GetIdentifier())
        storage_writer.AddAttributeContainer(event)

        # A second event, such as a modification time event, of the same file.
        second_event = events.EventObject()
        second_event.timestamp = event.timestamp + 1
        second_event.timestamp_desc = definitions.TIME_DESCRIPTION_MODIFICATION
        second_event.SetEventDataIdentifier(event_data.GetIdentifier())
        storage_writer.AddAttributeContainer(second_event)

        mediator = analysis_mediator.AnalysisMediator()
        mediator.SetStorageWriter(storage_writer)

        plugin.ExamineEvent(mediator, event, event_data, event_data_stream)
        plugin.ExamineEvent(mediator, second_event, event_data, event_data_stream)

        analysis_report = plugin.CompileReport(mediator)

        expected_analysis_counter = collections.Counter({"hashtag": 2})
        self.assertEqual(analysis_report.analysis_counter, expected_analysis_counter)

        number_of_event_tags = storage_writer.GetNumberOfAttributeContainers(
            "event_tag"
        )
        self.assertEqual(number_of_event_tags, 2)

        event_identifiers = set()
        for event_tag in storage_writer.GetAttributeContainers(
            events.EventTag.CONTAINER_TYPE
        ):
            self.assertEqual(event_tag.labels, ["hashtag"])
            event_identifier = event_tag.GetEventIdentifier()
            event_identifiers.add(event_identifier.CopyToString())

        expected_event_identifiers = {
            event.GetIdentifier().CopyToString(),
            second_event.GetIdentifier().CopyToString(),
        }
        self.assertEqual(event_identifiers, expected_event_identifiers)

    def testSetLookupHash(self):
        """Tests the SetLookupHash function."""
        plugin = TestHashTaggingAnalysisPlugin()

        plugin.SetLookupHash("md5")

        with self.assertRaises(ValueError):
            plugin.SetLookupHash("bogus")

    def testMakeRequestAndDecodeJSON(self):
        """Tests the _MakeRequestAndDecodeJSON function."""
        # pylint: disable=protected-access
        plugin = TestHashTaggingAnalysisPlugin()

        with self.assertRaises(ValueError):
            plugin._MakeRequestAndDecodeJSON("https://example.com", "DELETE")

        fake_response = _FakeHTTPResponse(json_data={"status": "ok"})
        http_error_response = _FakeHTTPResponse(status_error=requests.HTTPError("500"))
        get_calls = []
        post_calls = []

        def _FakeGet(url, **kwargs):
            get_calls.append((url, kwargs))
            return fake_response

        def _FakePost(url, **kwargs):
            post_calls.append((url, kwargs))
            return fake_response

        def _RaiseConnectionError(unused_url, **unused_kwargs):
            raise requests.ConnectionError("connection failed")

        def _ReturnHTTPErrorResponse(unused_url, **unused_kwargs):
            return http_error_response

        original_get = requests.get
        original_post = requests.post
        try:
            requests.get = _FakeGet
            result = plugin._MakeRequestAndDecodeJSON("https://example.com", "GET")
            self.assertEqual(result, {"status": "ok"})
            self.assertEqual(len(get_calls), 1)

            requests.post = _FakePost
            result = plugin._MakeRequestAndDecodeJSON(
                "https://example.com", "post", json={"a": 1}
            )
            self.assertEqual(result, {"status": "ok"})
            self.assertEqual(len(post_calls), 1)

            requests.get = _RaiseConnectionError
            with self.assertRaises(errors.ConnectionError):
                plugin._MakeRequestAndDecodeJSON("https://example.com", "GET")

            requests.post = _ReturnHTTPErrorResponse
            with self.assertRaises(errors.ConnectionError):
                plugin._MakeRequestAndDecodeJSON("https://example.com", "POST")
        finally:
            requests.get = original_get
            requests.post = original_post

    def testProduceEventTagInvalidLabelAndUnknownHash(self):
        """Tests invalid label fallback, unknown hash handling, and batch flush."""
        # pylint: disable=protected-access
        plugin = TestHashTaggingAnalysisPlugin()
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        mediator = analysis_mediator.AnalysisMediator()
        mediator.SetStorageWriter(storage_writer)

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        storage_writer.AddAttributeContainer(event_data_stream)
        event_data.SetEventDataStreamIdentifier(event_data_stream.GetIdentifier())
        storage_writer.AddAttributeContainer(event_data)
        event.SetEventDataIdentifier(event_data.GetIdentifier())
        storage_writer.AddAttributeContainer(event)

        # Invalid label falls back to error_<plugin_name>.
        with self.assertLogs("analysis", level="ERROR"):
            labels = plugin._ProduceEventTag(
                mediator, event.GetIdentifier(), ["invalid label!"], self._EVENT_1_HASH
            )
        self.assertEqual(labels, ["error_hash_tagging_test"])

        # Unknown hash in _ProcessHashAnalysis logs an error without crashing.
        unknown_analysis = hash_tagging.HashAnalysis("unknown_digest", True)
        with self.assertLogs("analysis", level="ERROR"):
            plugin._ProcessHashAnalysis(mediator, unknown_analysis)

        # Remaining batch of hashes is flushed during CompileReport.
        plugin = TestHashTaggingAnalysisPlugin()
        plugin._hashes_per_batch = 10
        storage_writer = self._AnalyzeEvents(self._TEST_EVENTS, plugin)
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_tag"), 1)

        # Missing path_spec and missing hash logs warning without crashing.
        plugin = TestHashTaggingAnalysisPlugin()
        plugin.SetLookupHash("md5")
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        mediator = analysis_mediator.AnalysisMediator()
        mediator.SetStorageWriter(storage_writer)

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event_data_stream.path_spec = None
        storage_writer.AddAttributeContainer(event_data_stream)
        event_data.SetEventDataStreamIdentifier(event_data_stream.GetIdentifier())
        storage_writer.AddAttributeContainer(event_data)
        event.SetEventDataIdentifier(event_data.GetIdentifier())
        storage_writer.AddAttributeContainer(event)

        with self.assertLogs("analysis", level="WARNING"):
            plugin.ExamineEvent(mediator, event, event_data, event_data_stream)

        # Non-string label in _ProduceEventTag falls back to error label.
        with self.assertLogs("analysis", level="ERROR"):
            labels = plugin._ProduceEventTag(
                mediator, event.GetIdentifier(), [123], self._EVENT_1_HASH
            )
        self.assertEqual(labels, ["error_hash_tagging_test"])

        # _AnalyzeBatch releases pending hash state even when _Analyze raises.
        class _FailingHashPlugin(TestHashTaggingAnalysisPlugin):
            """Hash plugin whose _Analyze raises."""

            def _Analyze(self, hashes):
                """Raises RuntimeError."""
                raise RuntimeError("lookup failed")

        failing_plugin = _FailingHashPlugin()
        failing_plugin._hashes_per_batch = 1
        with self.assertRaises(RuntimeError):
            failing_plugin.ExamineEvent(mediator, event, event_data, event_data_stream)
        self.assertEqual(len(failing_plugin._data_streams_by_hash), 0)
        self.assertEqual(len(failing_plugin._event_identifiers_by_data_stream), 0)


if __name__ == "__main__":
    unittest.main()
