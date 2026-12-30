#!/usr/bin/env python3
"""Tests for the shared functionality for OpenSearch output modules."""

import os
import unittest

from acstore.containers import interface as containers_interface

from dfdatetime import posix_time as dfdatetime_posix_time
from dfvfs.path import fake_path_spec

from plaso.containers import events
from plaso.lib import definitions
from plaso.lib import errors
from plaso.output import shared_opensearch

from tests import test_lib as shared_test_lib
from tests.containers import test_lib as containers_test_lib
from tests.output import test_lib


class SharedOpenSearchFieldFormattingHelperTest(test_lib.OutputModuleTestCase):
    """Tests for the OpenSearch field formatting helper."""

    # pylint: disable=protected-access

    def testFormatInode(self):
        """Tests the _FormatInode function."""
        output_mediator = self._CreateOutputMediator()
        formatting_helper = shared_opensearch.SharedOpenSearchFieldFormattingHelper()

        event = events.EventObject()
        event_data = events.EventData(data_type="test:event")
        event_data_stream = events.EventDataStream()

        self.assertIsNone(
            formatting_helper._FormatInode(
                output_mediator, event, event_data, event_data_stream
            )
        )

        event_data.inode = 15
        self.assertEqual(
            formatting_helper._FormatInode(
                output_mediator, event, event_data, event_data_stream
            ),
            "15",
        )

    def testFormatYaraMatchAndGetFormattedField(self):
        """Tests _FormatYaraMatch and GetFormattedField."""
        output_mediator = self._CreateOutputMediator()
        formatting_helper = shared_opensearch.SharedOpenSearchFieldFormattingHelper()

        event = events.EventObject()
        event_data = events.EventData(data_type="test:event")
        event_data_stream = events.EventDataStream()

        self.assertEqual(
            formatting_helper._FormatYaraMatch(
                output_mediator, event, event_data, event_data_stream
            ),
            [],
        )

        event_data_stream.yara_match = ["rule_a"]
        event_data_stream.md5_hash = "d41d8cd98f00b204e9800998ecf8427e"

        self.assertEqual(
            formatting_helper.GetFormattedField(
                output_mediator,
                "yara_match",
                event,
                event_data,
                event_data_stream,
                None,
            ),
            ["rule_a"],
        )
        self.assertEqual(
            formatting_helper.GetFormattedField(
                output_mediator, "md5_hash", event, event_data, event_data_stream, None
            ),
            "d41d8cd98f00b204e9800998ecf8427e",
        )


class FakeOpenSearchIndices:
    """Fake OpenSearch indices client for testing.

    Attributes:
      create_calls (list[tuple[dict[str, object], str]]): recorded create calls
          as (body, index) tuples.
      create_error (Exception): exception to raise from create(), if set.
      exists_error (Exception): exception to raise from exists(), if set.
      exists_result (bool): return value for exists().
      require_positional_exists (bool): True to raise TypeError when exists()
          is called with keyword arguments.
    """

    def __init__(self):
        """Initializes a fake OpenSearch indices client."""
        super().__init__()
        self.create_calls = []
        self.create_error = None
        self.exists_error = None
        self.exists_result = False
        self.require_positional_exists = False

    # pylint: disable=invalid-name
    def create(self, body=None, index=None):
        """Records an index creation request.

        Args:
          body (Optional[dict[str, object]]): index configuration body.
          index (Optional[str]): index name.

        Raises:
          Exception: configured create_error if set.
        """
        if self.create_error:
            raise self.create_error
        self.create_calls.append((body, index))

    # pylint: disable=invalid-name
    def exists(self, *args, **kwargs):
        """Checks whether an index exists.

        Args:
          *args: positional arguments (index name).
          **kwargs: keyword arguments (index=index_name).

        Returns:
          bool: configured exists_result.

        Raises:
          Exception: configured exists_error if set.
          TypeError: if require_positional_exists is True and keyword
              arguments were passed.
        """
        if self.exists_error:
            raise self.exists_error
        if self.require_positional_exists and kwargs:
            raise TypeError("unexpected keyword argument 'index'")
        _ = args
        return self.exists_result


class FakeOpenSearchClient:
    """Fake OpenSearch client for testing.

    Attributes:
      bulk_calls (list[dict[str, object]]): recorded bulk call arguments.
      bulk_error (Exception): exception to raise from bulk(), if set.
      bulk_response (dict[str, object]): response returned by bulk().
      indices (FakeOpenSearchIndices): fake indices client.
    """

    def __init__(self):
        """Initializes a fake OpenSearch client."""
        super().__init__()
        self.bulk_calls = []
        self.bulk_error = None
        self.bulk_response = {"errors": False, "items": []}
        self.closed = False
        self.indices = FakeOpenSearchIndices()

    # pylint: disable=invalid-name
    def close(self):
        """Records that the client was closed."""
        self.closed = True

    # pylint: disable=invalid-name
    def bulk(self, body=None, index=None, request_timeout=None):
        """Records a bulk insert call and returns the configured response.

        Args:
          body (Optional[list[dict[str, object]]]): event documents.
          index (Optional[str]): index name.
          request_timeout (Optional[int]): request timeout in seconds.

        Returns:
          dict[str, object]: configured bulk_response.

        Raises:
          Exception: configured bulk_error if set.
        """
        self.bulk_calls.append(
            {
                "body": list(body) if body is not None else None,
                "index": index,
                "request_timeout": request_timeout,
            }
        )
        if self.bulk_error:
            raise self.bulk_error
        return self.bulk_response


class TestOpenSearchOutputModule(shared_opensearch.SharedOpenSearchOutputModule):
    """OpenSearch output module for testing."""

    def _Connect(self):
        """Connects to an OpenSearch server."""
        self._client = FakeOpenSearchClient()

    # pylint: disable=unused-argument

    def WriteFieldValues(self, output_mediator, field_values):
        """Writes field values to the output.

        Args:
          output_mediator (OutputMediator): mediates interactions between output
              modules and other components, such as storage and dfVFS.
          field_values (dict[str, str]): output field values per name.
        """
        return


class SharedOpenSearchOutputModuleTest(test_lib.OutputModuleTestCase):
    """Tests the shared functionality for OpenSearch output modules."""

    # pylint: disable=protected-access

    _TEST_EVENTS = [
        {
            "data_type": "syslog:line",
            "filename": "log/syslog.1",
            "hostname": "ubuntu",
            "my_number": 123,
            "some_additional_foo": True,
            "path_spec": fake_path_spec.FakePathSpec(location="log/syslog.1"),
            "text": (
                "Reporter <CRON> PID: 8442 (pam_unix(cron:session): session\n "
                "closed for user root)"
            ),
            "timestamp": "2012-06-27 18:17:01+00:00",
            "timestamp_desc": definitions.TIME_DESCRIPTION_WRITTEN,
        }
    ]

    def testConnect(self):
        """Tests the _Connect function.

        Raises:
          SkipTest: if opensearch-py is missing.
        """
        if shared_opensearch.opensearchpy is None:
            raise unittest.SkipTest("missing opensearch-py")

        output_module = TestOpenSearchOutputModule()

        self.assertIsNone(output_module._client)

        output_module._Connect()

        self.assertIsNotNone(output_module._client)

    def testBaseConnect(self):
        """Tests the SharedOpenSearchOutputModule._Connect function.

        Raises:
          SkipTest: if opensearch-py is missing.
        """
        if shared_opensearch.opensearchpy is None:
            raise unittest.SkipTest("missing opensearch-py")

        output_module = TestOpenSearchOutputModule()
        output_module.SetServerInformation("127.0.0.1", 9200)
        output_module.SetURLPrefix("/opensearch")
        output_module.SetUsername("admin")
        output_module.SetPassword("secret")
        output_module.SetUseSSL(True)

        connect_calls = []

        def _FakeOpenSearch(*args, **kwargs):
            connect_calls.append((args, kwargs))
            return object()

        original_opensearch = shared_opensearch.opensearchpy.OpenSearch
        shared_opensearch.opensearchpy.OpenSearch = _FakeOpenSearch
        try:
            shared_opensearch.SharedOpenSearchOutputModule._Connect(output_module)
        finally:
            shared_opensearch.opensearchpy.OpenSearch = original_opensearch

        self.assertEqual(
            connect_calls,
            [
                (
                    (
                        [
                            {
                                "host": "127.0.0.1",
                                "port": 9200,
                                "url_prefix": "/opensearch",
                            }
                        ],
                    ),
                    {
                        "http_auth": ("admin", "secret"),
                        "use_ssl": True,
                        "ca_certs": None,
                    },
                )
            ],
        )
        self.assertIsNotNone(output_module._client)

    def testCreateIndexIfNotExists(self):
        """Tests the _CreateIndexIfNotExists function.

        Raises:
          SkipTest: if opensearch-py is missing.
        """
        if shared_opensearch.opensearchpy is None:
            raise unittest.SkipTest("missing opensearch-py")

        output_module = TestOpenSearchOutputModule()

        output_module._Connect()
        output_module._CreateIndexIfNotExists("test", {})

        # Fallback to positional exists() when keyword argument raises TypeError,
        # and create index when it does not exist.
        output_module._client.indices.create_calls.clear()
        output_module._client.indices.require_positional_exists = True
        output_module._CreateIndexIfNotExists("new_index", {"properties": {}})
        self.assertEqual(
            output_module._client.indices.create_calls,
            [({"mappings": {"properties": {}}}, "new_index")],
        )
        output_module._client.indices.require_positional_exists = False

        # ConnectionError during index existence check raises RuntimeError.
        output_module._client.indices.exists_error = (
            shared_opensearch.opensearchpy.exceptions.ConnectionError(
                "N/A", "connection failed", Exception("failed")
            )
        )
        with self.assertRaises(RuntimeError):
            output_module._CreateIndexIfNotExists("new_index", {})

        output_module._client.indices.exists_error = None

        # ConnectionError during index creation raises RuntimeError.
        output_module._client.indices.create_error = (
            shared_opensearch.opensearchpy.exceptions.ConnectionError(
                "N/A", "connection failed", Exception("failed")
            )
        )
        with self.assertRaises(RuntimeError):
            output_module._CreateIndexIfNotExists("new_index", {})

    def testClose(self):
        """Tests the Close function.

        Raises:
          SkipTest: if opensearch-py is missing.
        """
        if shared_opensearch.opensearchpy is None:
            raise unittest.SkipTest("missing opensearch-py")

        output_module = TestOpenSearchOutputModule()

        output_module._Connect()
        fake_client = output_module._client

        self.assertIsNotNone(fake_client)

        output_module.Close()

        self.assertIsNone(output_module._client)
        self.assertTrue(fake_client.closed)

    def testFlushEvents(self):
        """Tests the _FlushEvents function.

        Raises:
          SkipTest: if opensearch-py is missing.
        """
        if shared_opensearch.opensearchpy is None:
            raise unittest.SkipTest("missing opensearch-py")

        output_module = TestOpenSearchOutputModule()

        output_module._Connect()
        output_module._client.bulk_response = {"errors": False, "items": []}

        output_module._event_documents = [{"index": {"_index": "test"}}, {}]
        output_module._number_of_buffered_events = 1

        with self.assertLogs("output", level="DEBUG") as log_context:
            output_module._FlushEvents()

        self.assertIn(
            "DEBUG:output:Inserted 1 events into OpenSearch", log_context.output
        )
        self.assertEqual(output_module._event_documents, [])
        self.assertEqual(output_module._number_of_buffered_events, 0)

    def testFlushEventsWithRejectedDocuments(self):
        """Tests the _FlushEvents function with rejected documents.

        Raises:
          SkipTest: if opensearch-py is missing.
        """
        if shared_opensearch.opensearchpy is None:
            raise unittest.SkipTest("missing opensearch-py")

        output_module = TestOpenSearchOutputModule()

        output_module._Connect()
        output_module._client.bulk_response = {
            "errors": True,
            "items": [
                {"index": {"_index": "test", "status": 201}},
                {
                    "index": {
                        "_index": "test",
                        "status": 400,
                        "error": {
                            "type": "mapper_parsing_exception",
                            "reason": "failed to parse field [my_number]",
                        },
                    }
                },
            ],
        }

        output_module._event_documents = [
            {"index": {"_index": "test"}},
            {"my_number": 1},
            {"index": {"_index": "test"}},
            {"my_number": "one"},
        ]
        output_module._number_of_buffered_events = 2

        with self.assertLogs("output", level="WARNING") as log_context:
            output_module._FlushEvents()

        self.assertEqual(len(log_context.output), 1)
        self.assertIn("1 of 2 events", log_context.output[0])
        self.assertIn("mapper_parsing_exception", log_context.output[0])
        self.assertIn("failed to parse field [my_number]", log_context.output[0])

    def testFlushEventsWithException(self):
        """Tests _FlushEvents when bulk raises an exception.

        Raises:
          SkipTest: if opensearch-py is missing.
        """
        if shared_opensearch.opensearchpy is None:
            raise unittest.SkipTest("missing opensearch-py")

        output_module = TestOpenSearchOutputModule()
        output_module._Connect()
        output_module._client.bulk_error = ValueError("serialization error")
        output_module._event_documents = [{"index": {"_index": "test"}}, {}]
        output_module._number_of_buffered_events = 1

        with self.assertLogs("output", level="WARNING") as log_context:
            output_module._FlushEvents()

        self.assertIn("serialization error", log_context.output[0])
        self.assertEqual(output_module._event_documents, [])
        self.assertEqual(output_module._number_of_buffered_events, 0)

        # Fatal connection and authentication errors raise RuntimeError instead
        # of silently dropping batches.
        output_module._client.bulk_error = (
            shared_opensearch.opensearchpy.exceptions.ConnectionError(
                "N/A", "connection lost", Exception("lost")
            )
        )
        output_module._event_documents = [{"index": {"_index": "test"}}, {}]
        output_module._number_of_buffered_events = 1
        with self.assertRaises(RuntimeError):
            output_module._FlushEvents()
        self.assertEqual(output_module._event_documents, [])
        self.assertEqual(output_module._number_of_buffered_events, 0)

    def testSanitizeField(self):
        """Tests the _SanitizeField function."""
        output_module = TestOpenSearchOutputModule()

        self.assertEqual(
            output_module._SanitizeField("test:event", "text", "plain"), "plain"
        )

        with self.assertLogs("output", level="WARNING"):
            sanitized = output_module._SanitizeField(
                "test:event", "raw_bytes", b"abc\xff"
            )
        self.assertEqual(sanitized, "abc\\xff")

        with self.assertLogs("output", level="WARNING"):
            sanitized_bytearray = output_module._SanitizeField(
                "test:event", "raw_bytes", bytearray(b"xyz\xff")
            )
        self.assertEqual(sanitized_bytearray, "xyz\\xff")

        self.assertEqual(
            output_module._SanitizeField("test:event", "value", float("nan")), "nan"
        )
        self.assertEqual(
            output_module._SanitizeField("test:event", "value", float("inf")), "inf"
        )
        self.assertEqual(
            output_module._SanitizeField("test:event", "tags", {"alpha"}), ["alpha"]
        )
        self.assertEqual(
            output_module._SanitizeField("test:event", "mapping", {1: "one"}),
            {"1": "one"},
        )

        # Nested bytes inside lists, tuples, and dicts are also sanitized.
        with self.assertLogs("output", level="WARNING"):
            sanitized_nested = output_module._SanitizeField(
                "windows:registry:key_value",
                "values",
                [("BinVal", "REG_BINARY", b"\x01\xff")],
            )
        self.assertEqual(sanitized_nested, [("BinVal", "REG_BINARY", "\x01\\xff")])

        # Out-of-range timestamps fall back to a valid ISO 8601 date string.
        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event.timestamp = -9223372036854775808
        helper = shared_opensearch.SharedOpenSearchFieldFormattingHelper()
        self.assertEqual(
            helper._FormatDateTime(None, event, event_data, event_data_stream),
            "0000-00-00T00:00:00.000000+00:00",
        )

    def testGetFieldValues(self):
        """Tests the GetFieldValues function."""
        output_mediator = self._CreateOutputMediator()

        formatters_directory_path = self._GetDataFilePath(["formatters"])
        output_mediator.ReadMessageFormattersFromDirectory(formatters_directory_path)

        output_module = TestOpenSearchOutputModule()

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )

        event_tag = events.EventTag()
        event_tag.AddLabel("Test")

        expected_field_values = {
            "data_type": "syslog:line",
            "datetime": "2012-06-27T18:17:01.000000+00:00",
            "display_name": "FAKE:log/syslog.1",
            "filename": "log/syslog.1",
            "hostname": "ubuntu",
            "message": "[",
            "my_number": 123,
            "path_spec": (
                '{"__type__": "PathSpec", "location": "log/syslog.1", '
                '"type_indicator": "FAKE"}'
            ),
            "some_additional_foo": True,
            "source_long": "Log File",
            "source_short": "LOG",
            "tag": ["Test"],
            "text": (
                "Reporter <CRON> PID: 8442 (pam_unix(cron:session): "
                "session\n closed for user root)"
            ),
            "timestamp": 1340821021000000,
            "timestamp_desc": "Content Modification Time",
        }

        field_values = output_module.GetFieldValues(
            output_mediator, event, event_data, event_data_stream, event_tag
        )

        self.assertEqual(field_values, expected_field_values)

    def testGetFieldValuesEdgeCases(self):
        """Tests GetFieldValues with skipped types, parser chain, custom fields."""
        output_mediator = self._CreateOutputMediator()
        output_module = TestOpenSearchOutputModule()
        output_module.SetCustomFields([("custom_field", "custom_value")])
        output_module.SetAdditionalFields(["missing_field"])

        event, event_data, event_data_stream = (
            containers_test_lib.CreateEventFromValues(self._TEST_EVENTS[0])
        )
        event_data._parser_chain = "test_parser"
        event_data.display_name = "test_display_name"
        event_data.creation_time = dfdatetime_posix_time.PosixTime(timestamp=1340821021)
        event_data.time_list = [dfdatetime_posix_time.PosixTime(timestamp=1340821021)]
        event_data.SetEventDataStreamIdentifier(
            containers_interface.AttributeContainerIdentifier(
                name="event_data_stream", sequence_number=1
            )
        )
        event_data_stream.path_spec = object()

        field_values = output_module.GetFieldValues(
            output_mediator, event, event_data, event_data_stream, None
        )
        self.assertNotIn("creation_time", field_values)
        self.assertNotIn("time_list", field_values)
        self.assertNotIn("path_spec", field_values)
        self.assertEqual(field_values["custom_field"], "custom_value")
        self.assertEqual(field_values["missing_field"], "-")
        self.assertIn("parser", field_values)

    def testSetAdditionalFields(self):
        """Tests the SetAdditionalFields function."""
        output_module = TestOpenSearchOutputModule()
        output_module.SetAdditionalFields(["additional_field"])

        self.assertIn("additional_field", output_module._field_names)

        output_module = TestOpenSearchOutputModule()

        self.assertEqual(output_module._field_names, output_module._DEFAULT_FIELD_NAMES)
        self.assertNotIn("additional_field", output_module._field_names)

    def testSetCustomFields(self):
        """Tests the SetCustomFields function."""
        output_module = TestOpenSearchOutputModule()
        output_module.SetCustomFields([("custom_field", "value")])

        self.assertEqual(output_module._custom_fields, {"custom_field": "value"})
        self.assertIn("custom_field", output_module._field_names)

        output_module = TestOpenSearchOutputModule()

        self.assertEqual(output_module._field_names, output_module._DEFAULT_FIELD_NAMES)
        self.assertNotIn("custom_field", output_module._field_names)

    def testSetFlushInterval(self):
        """Tests the SetFlushInterval function."""
        output_module = TestOpenSearchOutputModule()

        self.assertEqual(
            output_module._flush_interval, output_module._DEFAULT_FLUSH_INTERVAL
        )

        output_module.SetFlushInterval(1234)

        self.assertEqual(output_module._flush_interval, 1234)

    def testSetIndexName(self):
        """Tests the SetIndexName function."""
        output_module = TestOpenSearchOutputModule()

        self.assertIsNone(output_module._index_name)

        output_module.SetIndexName("test_index")

        self.assertEqual(output_module._index_name, "test_index")

    def testSetPassword(self):
        """Tests the SetPassword function."""
        output_module = TestOpenSearchOutputModule()

        self.assertIsNone(output_module._password)

        output_module.SetPassword("test_password")

        self.assertEqual(output_module._password, "test_password")

    def testSetServerInformation(self):
        """Tests the SetServerInformation function."""
        output_module = TestOpenSearchOutputModule()

        self.assertIsNone(output_module._host)
        self.assertIsNone(output_module._port)

        output_module.SetServerInformation("127.0.0.1", 1234)

        self.assertEqual(output_module._host, "127.0.0.1")
        self.assertEqual(output_module._port, 1234)

    def testSetUsername(self):
        """Tests the SetUsername function."""
        output_module = TestOpenSearchOutputModule()

        self.assertIsNone(output_module._username)

        output_module.SetUsername("test_username")

        self.assertEqual(output_module._username, "test_username")

    def testSetCACertificatesPath(self):
        """Tests the SetCACertificatesPath function."""
        output_module = TestOpenSearchOutputModule()

        output_module.SetCACertificatesPath(None)
        self.assertIsNone(output_module._ca_certs)

        with self.assertRaises(errors.BadConfigOption):
            output_module.SetCACertificatesPath("/nonexistent/ca.pem")

        with shared_test_lib.TempDirectory() as temp_directory:
            cert_path = os.path.join(temp_directory, "ca.pem")
            with open(cert_path, "w", encoding="utf-8") as file_object:
                file_object.write("CERT")

            output_module.SetCACertificatesPath(cert_path)
            self.assertEqual(output_module._ca_certs, cert_path)

    def testSetMappingsUseSSLAndURLPrefix(self):
        """Tests SetMappings, SetUseSSL, and SetURLPrefix."""
        output_module = TestOpenSearchOutputModule()

        output_module.SetMappings({"properties": {}})
        self.assertEqual(output_module._mappings, {"properties": {}})

        self.assertTrue(output_module._use_ssl)
        output_module.SetUseSSL(False)
        self.assertFalse(output_module._use_ssl)

        output_module.SetURLPrefix("/prefix")
        self.assertEqual(output_module._url_prefix, "/prefix")


if __name__ == "__main__":
    unittest.main()
