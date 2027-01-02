#!/usr/bin/env python3
"""Tests for the serializer object implementation using JSON."""

import collections
import json
import unittest
import uuid

from acstore.containers import interface as containers_interface
from dfdatetime import posix_time as dfdatetime_posix_time
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory
from dfvfs.path import fake_path_spec

import plaso
from plaso.containers import event_sources
from plaso.containers import events
from plaso.containers import reports
from plaso.containers import sessions
from plaso.containers import tasks
from plaso.containers import warnings
from plaso.lib import definitions
from plaso.serializer import json_serializer

from tests import test_lib as shared_test_lib


class JSONSerializerTestCase(shared_test_lib.BaseTestCase):
    """Tests for a JSON serializer object."""

    # pylint: disable=protected-access

    def _TestReadSerialized(self, serializer_object, json_dict):
        """Tests the ReadSerialized function.

        Args:
          serializer_object (JSONSerializer): the JSON serializer object.
          json_dict (dict[str, object]): one or more JSON serialized values

        Returns:
          object: unserialized object.
        """
        # We use json.dumps to make sure the dict does not serialize into
        # an invalid JSON string such as one that contains Python string prefixes
        # like b'' or u''.
        json_string = json.dumps(json_dict)
        unserialized_object = serializer_object.ReadSerialized(json_string)

        self.assertIsNotNone(unserialized_object)
        return unserialized_object

    def _TestWriteSerialized(
        self, serializer_object, unserialized_object, expected_json_dict
    ):
        """Tests the WriteSerialized function.

        Args:
          serializer_object (JSONSerializer): the JSON serializer object.
          unserialized_object (object): the unserialized object.
          expected_json_dict (dict[str, object]): one or more expected JSON
              serialized values.

        Returns:
          str: serialized JSON string.
        """
        json_string = serializer_object.WriteSerialized(unserialized_object)

        # We use json.loads here to compare dicts since we cannot pre-determine
        # the actual order of values in the JSON string.
        json_dict = json.loads(json_string)

        self.assertEqual(sorted(json_dict.items()), sorted(expected_json_dict.items()))

        return json_string


class JSONAttributeContainerSerializerTest(JSONSerializerTestCase):
    """Tests for the JSON attribute container serializer object."""

    # pylint: disable=protected-access

    def CreateTestEventData(self, event_data_stream):
        """Creates a test event data.

        Args:
          event_data_stream (EventDataStream): event data stream.

        Returns:
          EventData: event data.
        """
        event_data = events.EventData()
        event_data._ignored = "Not serialized"
        event_data._parser_chain = "test_parser"
        event_data.data_type = "test:event2"

        event_data.a_tuple = ("some item", [234, 52, 15])
        event_data.empty_string = ""
        event_data.float = -122.082203542683
        event_data.integer = 34
        event_data.my_list = ["asf", 4234, 2, 54, "asf"]
        event_data.null_value = None
        event_data.string = "Normal string"
        event_data.unicode_string = "And I am a unicorn."
        event_data.zero_integer = 0

        event_data_stream_identifier = event_data_stream.GetIdentifier()
        event_data.SetEventDataStreamIdentifier(event_data_stream_identifier)

        return event_data

    def CreateTestEventDataStream(self):
        """Creates a test event data stream.

        Returns:
          EventDataSteam: event data stream.
        """
        test_file_path = self._GetTestFilePath(["ímynd.dd"])

        volume_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        test_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=volume_path_spec
        )
        event_data_stream = events.EventDataStream()
        event_data_stream.md5_hash = "e3df0d2abd2c27fbdadfb41a47442520"
        event_data_stream.path_spec = test_path_spec

        return event_data_stream

    def CreateTestEventObject(self, event_data):
        """Creates a test event object.

        Args:
          event_data (EventData): event data.

        Returns:
          EventObject: an event object.
        """
        test_date_time = dfdatetime_posix_time.PosixTime(timestamp=1621839644)

        event = events.EventObject()
        event.date_time = test_date_time
        event.timestamp = 1621839644
        event.timestamp_desc = definitions.TIME_DESCRIPTION_MODIFICATION

        event_data_identifier = event_data.GetIdentifier()
        event.SetEventDataIdentifier(event_data_identifier)

        return event

    def testReadAndWriteSerializedAnalysisReport(self):
        """Test ReadSerialized and WriteSerialized of AnalysisReport."""
        expected_report_text = (
            " == USER: dude ==\n"
            "  Google Keep - notes and lists [hmjkmjkepdijhoojdojkdfohbdgmmhki]\n"
            "\n"
            " == USER: frank ==\n"
            "  Google Play Music [icppfcnhkcmnfdhfhphakoifcfokfdhg]\n"
            "  YouTube [blpcfgokakmgnkcojhhkbfbldkacnbeo]\n"
            "\n"
        )
        expected_analysis_report = reports.AnalysisReport(
            plugin_name="chrome_extension_test", text=expected_report_text
        )
        expected_analysis_report.time_compiled = 1431978243000000

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_analysis_report
        )
        self.assertIsNotNone(json_string)

        analysis_report = (
            json_serializer.JSONAttributeContainerSerializer.ReadSerialized(json_string)
        )
        self.assertIsNotNone(analysis_report)
        self.assertIsInstance(analysis_report, reports.AnalysisReport)

    def testReadAndWriteSerializedExtractionWarning(self):
        """Test ReadSerialized and WriteSerialized of ExtractionWarning."""
        test_path_spec = fake_path_spec.FakePathSpec(location="/opt/plaso.txt")

        expected_extraction_warning = warnings.ExtractionWarning(
            message="unable to parse file",
            parser_chain="text/syslog",
            path_spec=test_path_spec,
        )

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_extraction_warning
        )
        self.assertIsNotNone(json_string)

        extraction_warning = (
            json_serializer.JSONAttributeContainerSerializer.ReadSerialized(json_string)
        )
        self.assertIsNotNone(extraction_warning)
        self.assertIsInstance(extraction_warning, warnings.ExtractionWarning)

        expected_extraction_warning_dict = {
            "message": "unable to parse file",
            "parser_chain": "text/syslog",
            "path_spec": test_path_spec,
        }

        extraction_warning_dict = extraction_warning.CopyToDict()

        self.assertEqual(extraction_warning_dict, expected_extraction_warning_dict)

    def testReadAndWriteSerializedEventData(self):
        """Test ReadSerialized and WriteSerialized of EventData."""
        expected_event_data_stream = self.CreateTestEventDataStream()
        expected_event_data = self.CreateTestEventData(expected_event_data_stream)

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_event_data
        )
        self.assertIsNotNone(json_string)

        event_data = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsNotNone(event_data)
        self.assertIsInstance(event_data, events.EventData)

        expected_event_data_dict = {
            "_corrupted": False,
            "_event_data_stream_identifier": (
                expected_event_data.GetEventDataStreamIdentifier().CopyToString()
            ),
            "_parser_chain": "test_parser",
            "_recovered": False,
            "a_tuple": ("some item", [234, 52, 15]),
            "data_type": "test:event2",
            "empty_string": "",
            "integer": 34,
            "float": -122.082203542683,
            "my_list": ["asf", 4234, 2, 54, "asf"],
            "string": "Normal string",
            "unicode_string": "And I am a unicorn.",
            "zero_integer": 0,
        }
        event_data_dict = event_data.CopyToDict()
        self.assertEqual(event_data_dict, expected_event_data_dict)

    def testReadAndWriteSerializedEventDataCorruptedAndRecovered(self):
        """Test ReadSerialized and WriteSerialized of corrupted and recovered."""
        expected_event_data = events.EventData(data_type="test:event")
        expected_event_data._corrupted = True
        expected_event_data._recovered = True

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_event_data
        )
        self.assertIsNotNone(json_string)

        event_data = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsNotNone(event_data)
        self.assertIsInstance(event_data, events.EventData)
        self.assertTrue(event_data._corrupted)
        self.assertTrue(event_data._recovered)

    def testReadAndWriteSerializedEventDataWithDict(self):
        """Test ReadSerialized and WriteSerialized of dictionaries in a list."""
        expected_list = [
            {"name": "value"},
            {"__type__": "unknown", "name": "value"},
            {"__type__": "tuple", "values": [1, 2]},
            {"__type__": "dict", "values": {"name": "value"}},
            {"__type__": None},
            [{"__type__": "bytes"}],
            {"nested": {"__type__": "unknown"}},
        ]
        expected_event_data = events.EventData(data_type="test:event")
        expected_event_data.my_list = expected_list
        expected_event_data.a_tuple = ({"__type__": "unknown"}, 1)

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_event_data
        )
        self.assertIsNotNone(json_string)

        event_data = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsInstance(event_data, events.EventData)
        self.assertEqual(event_data.my_list, expected_list)
        self.assertEqual(event_data.a_tuple, ({"__type__": "unknown"}, 1))

    def testReadAndWriteSerializedEventDataStream(self):
        """Test ReadSerialized and WriteSerialized of EventDataStream."""
        expected_event_data_stream = self.CreateTestEventDataStream()

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_event_data_stream
        )
        self.assertIsNotNone(json_string)

        event_data_stream = (
            json_serializer.JSONAttributeContainerSerializer.ReadSerialized(json_string)
        )
        self.assertIsNotNone(event_data_stream)
        self.assertIsInstance(event_data_stream, events.EventDataStream)

        expected_event_data_stream_dict = {
            "md5_hash": "e3df0d2abd2c27fbdadfb41a47442520",
            "path_spec": expected_event_data_stream.path_spec,
        }
        event_data_stream_dict = event_data_stream.CopyToDict()

        self.assertEqual(event_data_stream_dict, expected_event_data_stream_dict)

    def testReadAndWriteSerializedEventObject(self):
        """Test ReadSerialized and WriteSerialized of EventObject."""
        expected_event_data_stream = self.CreateTestEventDataStream()
        expected_event_data = self.CreateTestEventData(expected_event_data_stream)
        expected_event = self.CreateTestEventObject(expected_event_data)

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_event
        )
        self.assertIsNotNone(json_string)

        event = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsNotNone(event)
        self.assertIsInstance(event, events.EventObject)

        expected_event_dict = {
            "_event_data_identifier": (
                expected_event.GetEventDataIdentifier().CopyToString()
            ),
            "date_time": expected_event.date_time.CopyToDateTimeStringISO8601(),
            "timestamp": 1621839644,
            "timestamp_desc": definitions.TIME_DESCRIPTION_MODIFICATION,
        }
        event_dict = event.CopyToDict()

        self.assertIsInstance(
            event_dict["_event_data_identifier"],
            containers_interface.AttributeContainerIdentifier,
        )
        event_dict["_event_data_identifier"] = event_dict[
            "_event_data_identifier"
        ].CopyToString()

        self.assertIsInstance(event_dict["date_time"], dfdatetime_posix_time.PosixTime)
        event_dict["date_time"] = event_dict["date_time"].CopyToDateTimeStringISO8601()

        self.assertEqual(event_dict, expected_event_dict)

    def testReadAndWriteSerializedEventSource(self):
        """Test ReadSerialized and WriteSerialized of EventSource."""
        test_path_spec = fake_path_spec.FakePathSpec(location="/opt/plaso.txt")

        expected_event_source = event_sources.EventSource(path_spec=test_path_spec)

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_event_source
        )
        self.assertIsNotNone(json_string)

        event_source = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsNotNone(event_source)
        self.assertIsInstance(event_source, event_sources.EventSource)

        expected_event_source_dict = {"path_spec": test_path_spec}

        event_source_dict = event_source.CopyToDict()

        self.assertEqual(
            sorted(event_source_dict.items()),
            sorted(expected_event_source_dict.items()),
        )

    def testReadAndWriteSerializedEventTag(self):
        """Test ReadSerialized and WriteSerialized of EventTag."""
        expected_event_tag = events.EventTag()
        expected_event_tag._event_identifier = "event.1"
        expected_event_tag.AddLabels(["Malware", "Common"])

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_event_tag
        )
        self.assertIsNotNone(json_string)

        event_tag = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsNotNone(event_tag)
        self.assertIsInstance(event_tag, events.EventTag)

        expected_event_tag_dict = {
            "_event_identifier": "event.1",
            "labels": ["Malware", "Common"],
        }
        event_tag_dict = event_tag.CopyToDict()

        self.assertIsInstance(
            event_tag_dict["_event_identifier"],
            containers_interface.AttributeContainerIdentifier,
        )
        event_tag_dict["_event_identifier"] = event_tag_dict[
            "_event_identifier"
        ].CopyToString()

        self.assertEqual(
            sorted(event_tag_dict.items()), sorted(expected_event_tag_dict.items())
        )

    def testReadAndWriteSerializedEventTriple(self):
        """Test ReadSerialized and WriteSerialized of EventTriple."""
        expected_event_data_stream = self.CreateTestEventDataStream()
        expected_event_data = self.CreateTestEventData(expected_event_data_stream)
        expected_event_triple = events.EventTriple()
        expected_event_triple.event = self.CreateTestEventObject(expected_event_data)
        expected_event_triple.event_data = expected_event_data
        expected_event_triple.event_data_stream = expected_event_data_stream

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_event_triple
        )
        self.assertIsNotNone(json_string)

        event_triple = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsNotNone(event_triple)
        self.assertIsInstance(event_triple, events.EventTriple)

    def testReadAndWriteSerializedSession(self):
        """Test ReadSerialized and WriteSerialized of Session."""
        expected_session = sessions.Session()
        expected_session.product_name = "plaso"
        expected_session.product_version = plaso.__version__

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_session
        )
        self.assertIsNotNone(json_string)

        session = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsNotNone(session)
        self.assertIsInstance(session, sessions.Session)

        expected_session_dict = {
            "aborted": False,
            "debug_mode": False,
            "identifier": session.identifier,
            "preferred_encoding": "utf-8",
            "preferred_time_zone": "UTC",
            "product_name": "plaso",
            "product_version": plaso.__version__,
            "start_time": session.start_time,
        }
        session_dict = session.CopyToDict()
        self.assertEqual(
            sorted(session_dict.items()), sorted(expected_session_dict.items())
        )

    def testReadAndWriteSerializedTask(self):
        """Test ReadSerialized and WriteSerialized of Task."""
        session_identifier = f"{uuid.uuid4().hex:s}"

        expected_task = tasks.Task(session_identifier=session_identifier)

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_task
        )
        self.assertIsNotNone(json_string)

        task = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsNotNone(task)
        self.assertIsInstance(task, tasks.Task)

        expected_task_dict = {
            "aborted": False,
            "has_retry": False,
            "identifier": task.identifier,
            "local_directory_path_specs": [],
            "number_of_retries": 0,
            "path_specs": [],
            "session_identifier": session_identifier,
            "start_time": task.start_time,
        }
        task_dict = task.CopyToDict()
        self.assertEqual(sorted(task_dict.items()), sorted(expected_task_dict.items()))

    def testReadAndWriteSerializedTaskWithPathSpecs(self):
        """Test ReadSerialized and WriteSerialized of Task with path specifications."""
        session_identifier = f"{uuid.uuid4().hex:s}"

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/tmp/test.qcow2"
        )
        qcow_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=os_path_spec
        )
        path_specs = [
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_TSK,
                inode=15,
                location="/file1.txt",
                parent=qcow_path_spec,
            ),
            path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_TSK,
                inode=16,
                location="/file2.txt",
                parent=qcow_path_spec,
            ),
        ]

        expected_task = tasks.Task(session_identifier=session_identifier)
        expected_task.path_specs = path_specs

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_task
        )
        self.assertIsNotNone(json_string)

        task = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsNotNone(task)
        self.assertIsInstance(task, tasks.Task)

        self.assertEqual(
            [path_spec.comparable for path_spec in task.path_specs],
            [path_spec.comparable for path_spec in path_specs],
        )

    def testWriteSerializedDateTimeValues(self):
        """Tests WriteSerialized and WriteSerializedDict of DateTimeValues."""
        expected_date_time = dfdatetime_posix_time.PosixTime(timestamp=1621839644)

        json_dict = (
            json_serializer.JSONAttributeContainerSerializer.WriteSerializedDict(
                expected_date_time
            )
        )
        self.assertIsInstance(json_dict, dict)
        self.assertEqual(json_dict.get("__type__"), "DateTimeValues")
        self.assertEqual(json_dict.get("__class_name__"), "PosixTime")

        json_string = json_serializer.JSONAttributeContainerSerializer.WriteSerialized(
            expected_date_time
        )
        self.assertEqual(json.loads(json_string), json_dict)

        date_time = json_serializer.JSONAttributeContainerSerializer.ReadSerialized(
            json_string
        )
        self.assertIsInstance(date_time, dfdatetime_posix_time.PosixTime)
        self.assertEqual(
            date_time.CopyToDateTimeStringISO8601(),
            expected_date_time.CopyToDateTimeStringISO8601(),
        )

    def testConvertBytesAndJSON(self):
        """Tests _ConvertBytesToJSON and _ConvertJSONToBytes."""
        serializer = json_serializer.JSONAttributeContainerSerializer

        json_dict = serializer._ConvertBytesToJSON(b"hello\x00world")
        self.assertEqual(json_dict["__type__"], "bytes")
        self.assertEqual(json_dict["__encoding__"], "base16")

        result = serializer._ConvertJSONToBytes(json_dict)
        self.assertEqual(result, b"hello\x00world")

        # Default encoding when __encoding__ is omitted.
        result = serializer._ConvertJSONToBytes(
            {"__type__": "bytes", "stream": json_dict["stream"]}
        )
        self.assertEqual(result, b"hello\x00world")

        with self.assertRaises(ValueError):
            serializer._ConvertJSONToBytes(
                {"__encoding__": "unsupported", "__type__": "bytes", "stream": "abc"}
            )

    def testConvertCollectionsCounterAndJSON(self):
        """Tests _ConvertCollectionsCounterToJSON and reverse conversion."""
        serializer = json_serializer.JSONAttributeContainerSerializer

        counter = collections.Counter({"alpha": 2, "zero": 0, "raw": b"xyz"})
        json_dict = serializer._ConvertCollectionsCounterToJSON(counter)
        self.assertEqual(json_dict["__type__"], "collections.Counter")
        self.assertEqual(json_dict["alpha"], 2)
        self.assertNotIn("zero", json_dict)
        self.assertEqual(json_dict["raw"]["__type__"], "bytes")

        deserialized = serializer._ConvertJSONToCollectionsCounter(
            {"__type__": "collections.Counter", "alpha": 2, "beta": 5}
        )
        self.assertEqual(deserialized, collections.Counter({"alpha": 2, "beta": 5}))

    def testConvertJSONToAttributeContainerErrors(self):
        """Tests _ConvertJSONToAttributeContainer with unsupported attribute types."""
        serializer = json_serializer.JSONAttributeContainerSerializer

        bytes_json = {
            "__type__": "AttributeContainer",
            "__container_type__": "event_data",
            "data_type": "test:event",
            "raw_bytes": serializer._ConvertBytesToJSON(b"data"),
        }
        with self.assertRaises(ValueError):
            serializer._ConvertJSONToAttributeContainer(bytes_json)

        dict_json = {
            "__type__": "AttributeContainer",
            "__container_type__": "event_data",
            "data_type": "test:event",
            "nested_dict": {"key": "value"},
        }
        with self.assertRaises(ValueError):
            serializer._ConvertJSONToAttributeContainer(dict_json)

    def testConvertJSONToValueAndList(self):
        """Tests _ConvertJSONToValue and _ConvertListToValue edge cases."""
        serializer = json_serializer.JSONAttributeContainerSerializer

        plain_dict = {"key": "value"}
        self.assertEqual(serializer._ConvertJSONToValue(plain_dict), plain_dict)

        with self.assertRaises(ValueError):
            serializer._ConvertJSONToValue({"__type__": "UnsupportedType"})

        with self.assertRaises(ValueError):
            serializer._ConvertJSONToValue({"__type__": "dict"})

        with self.assertRaises(ValueError):
            serializer._ConvertJSONToValue({"__type__": "dict", "values": 123})

        nested_list = serializer._ConvertListToValue(
            [{"__type__": "tuple", "values": [1]}, [1, 2], "text"]
        )
        self.assertEqual(nested_list, [(1,), [1, 2], "text"])

    def testConvertPathSpecAndJSON(self):
        """Tests _ConvertPathSpecToJSON and _ConvertJSONToPathSpec."""
        serializer = json_serializer.JSONAttributeContainerSerializer

        with self.assertRaises(TypeError):
            serializer._ConvertPathSpecToJSON("not_a_path_spec")

        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/tmp/image.dd"
        )
        tsk_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            inode=10,
            location="/test.txt",
            parent=os_path_spec,
        )

        json_dict = serializer._ConvertValueToJSON(tsk_path_spec)
        self.assertEqual(json_dict["__type__"], "PathSpec")

        deserialized = serializer._ConvertJSONToPathSpec(dict(json_dict))
        self.assertEqual(deserialized.comparable, tsk_path_spec.comparable)

    def testConvertValueToJSONTypes(self):
        """Tests _ConvertValueToJSON with bytes and Counter."""
        serializer = json_serializer.JSONAttributeContainerSerializer

        bytes_dict = serializer._ConvertValueToJSON(b"abc")
        self.assertEqual(bytes_dict["__type__"], "bytes")

        counter_dict = serializer._ConvertValueToJSON(collections.Counter({"a": 1}))
        self.assertEqual(counter_dict["__type__"], "collections.Counter")

        date_time_dict = serializer._ConvertValueToJSON(
            dfdatetime_posix_time.PosixTime(timestamp=1621839644)
        )
        self.assertEqual(date_time_dict["__type__"], "DateTimeValues")

    def testReadAndWriteSerializedEdgeCases(self):
        """Tests ReadSerialized, ReadSerializedDict, and WriteSerializedDict."""
        serializer = json_serializer.JSONAttributeContainerSerializer

        self.assertIsNone(serializer.ReadSerialized(""))
        self.assertIsNone(serializer.ReadSerialized(None))
        self.assertIsNone(serializer.ReadSerializedDict({}))
        self.assertIsNone(serializer.ReadSerializedDict(None))

        self.assertEqual(serializer.ReadSerializedDict([1, 2]), [1, 2])
        self.assertEqual(serializer.WriteSerializedDict([1, 2]), [1, 2])

        with self.assertRaises(TypeError):
            serializer.ReadSerializedDict({"__type__": "tuple", "values": [1, 2]})

        date_time = dfdatetime_posix_time.PosixTime(timestamp=1621839644)
        date_time_dict = serializer.WriteSerializedDict(date_time)
        deserialized_dt = serializer.ReadSerializedDict(date_time_dict)
        self.assertIsInstance(deserialized_dt, dfdatetime_posix_time.PosixTime)

        path_spec = fake_path_spec.FakePathSpec(location="/test.txt")
        path_spec_dict = serializer.WriteSerializedDict(path_spec)
        deserialized_ps = serializer.ReadSerializedDict(path_spec_dict)
        self.assertEqual(deserialized_ps.comparable, path_spec.comparable)


if __name__ == "__main__":
    unittest.main()
