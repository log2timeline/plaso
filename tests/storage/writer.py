#!/usr/bin/env python3
"""Tests for the storage writer."""

import collections
import unittest

from plaso.containers import events
from plaso.lib import definitions
from plaso.storage import writer
from plaso.storage.fake import fake_store

from tests.storage import test_lib


class _TestFakeStoreWithCloseError(fake_store.FakeStore):
    """Test store whose Close method raises OSError."""

    def Close(self):
        """Closes the store.

        Raises:
          OSError: always, for testing.
        """
        super().Close()
        raise OSError("Test error.")


class StorageWriterTest(test_lib.StorageTestCase):
    """Tests for the storage writer."""

    # pylint: disable=protected-access

    def testRaiseIfNotWritable(self):
        """Tests the _RaiseIfNotWritable function."""
        storage_writer = writer.StorageWriter()

        with self.assertRaises(OSError):
            storage_writer._RaiseIfNotWritable()

    def testAddAttributeContainer(self):
        """Tests the AddAttributeContainer function."""
        event_data_stream = events.EventDataStream()

        storage_writer = writer.StorageWriter()

        with self.assertRaises(OSError):
            storage_writer.AddAttributeContainer(event_data_stream)

        storage_writer._store = fake_store.FakeStore()
        storage_writer._store.Open()

        try:
            storage_writer.AddAttributeContainer(event_data_stream)

            number_of_containers = storage_writer.GetNumberOfAttributeContainers(
                event_data_stream.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 1)

            self.assertEqual(
                storage_writer._attribute_containers_counter[
                    event_data_stream.CONTAINER_TYPE
                ],
                1,
            )

        finally:
            storage_writer.Close()

    def testAddOrUpdateEventTag(self):
        """Tests the AddOrUpdateEventTag function."""
        event_tag = events.EventTag()

        storage_writer = writer.StorageWriter()

        with self.assertRaises(OSError):
            storage_writer.AddOrUpdateEventTag(event_tag)

        storage_writer = writer.StorageWriter(
            storage_type=definitions.STORAGE_TYPE_TASK
        )
        storage_writer._store = fake_store.FakeStore()
        storage_writer._store.Open()

        try:
            event = events.EventObject()
            storage_writer.AddAttributeContainer(event)

            event_tag.SetEventIdentifier(event.GetIdentifier())
            event_tag.AddLabel("Label1")

            storage_writer.AddOrUpdateEventTag(event_tag)

            number_of_containers = storage_writer.GetNumberOfAttributeContainers(
                event_tag.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 1)

            event_tag = events.EventTag()
            event_tag.SetEventIdentifier(event.GetIdentifier())
            event_tag.AddLabel("Label2")

            storage_writer.AddOrUpdateEventTag(event_tag)

            number_of_containers = storage_writer.GetNumberOfAttributeContainers(
                event_tag.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 1)

            # A task storage writer also counts updated event tags.
            self.assertEqual(
                storage_writer._attribute_containers_counter[event_tag.CONTAINER_TYPE],
                2,
            )

            stored_event_tag = storage_writer.GetEventTagByEventIdentifier(
                event.GetIdentifier()
            )
            self.assertEqual(stored_event_tag.labels, ["Label1", "Label2"])

            # Superset tag must add the new label rather than being skipped.
            superset_event_tag = events.EventTag()
            superset_event_tag.SetEventIdentifier(event.GetIdentifier())
            superset_event_tag.AddLabels(["Label1", "Label2", "Label3"])
            storage_writer.AddOrUpdateEventTag(superset_event_tag)

            stored_event_tag = storage_writer.GetEventTagByEventIdentifier(
                event.GetIdentifier()
            )
            self.assertEqual(stored_event_tag.labels, ["Label1", "Label2", "Label3"])

        finally:
            storage_writer.Close()

    def testUpdateCounters(self):
        """Tests UpdateDataTypesCounter, UpdateEventLabelsCounter,
        UpdateParsersCounter."""
        storage_writer = writer.StorageWriter()
        storage_writer._store = fake_store.FakeStore()
        storage_writer._store.Open()

        try:
            stored_data_types = {}
            new_data_types = collections.Counter({"fs:stat": 2})
            storage_writer.UpdateDataTypesCounter(stored_data_types, new_data_types)
            self.assertEqual(new_data_types["fs:stat"], 2)
            self.assertIn("fs:stat", stored_data_types)
            storage_writer.UpdateDataTypesCounter(stored_data_types, new_data_types)
            self.assertEqual(stored_data_types["fs:stat"].number_of_events, 4)

            stored_labels = {}
            new_labels = collections.Counter({"malware": 1})
            storage_writer.UpdateEventLabelsCounter(stored_labels, new_labels)
            self.assertEqual(new_labels["malware"], 1)
            self.assertIn("malware", stored_labels)

            stored_parsers = {}
            new_parsers = collections.Counter({"filestat": 3})
            storage_writer.UpdateParsersCounter(stored_parsers, new_parsers)
            self.assertEqual(new_parsers["filestat"], 3)
            self.assertIn("filestat", stored_parsers)
        finally:
            storage_writer.Close()

        with self.assertRaises(OSError):
            storage_writer.UpdateDataTypesCounter(
                stored_data_types, collections.Counter({"unsaved": 1})
            )
        self.assertNotIn("unsaved", stored_data_types)

        with self.assertRaises(OSError):
            storage_writer.UpdateEventLabelsCounter(
                stored_labels, collections.Counter({"unsaved": 1})
            )
        self.assertNotIn("unsaved", stored_labels)

        with self.assertRaises(OSError):
            storage_writer.UpdateParsersCounter(
                stored_parsers, collections.Counter({"unsaved": 1})
            )
        self.assertNotIn("unsaved", stored_parsers)

    def testClose(self):
        """Tests the Close function."""
        storage_writer = writer.StorageWriter()
        test_store = fake_store.FakeStore()
        storage_writer._store = test_store
        storage_writer._store.Open()

        storage_writer.Close()
        self.assertIsNone(storage_writer._store)

        # The underlying store is closed as well.
        with self.assertRaises(OSError):
            test_store.Close()

        with self.assertRaises(OSError):
            storage_writer.Close()

    def testCloseWithError(self):
        """Tests the Close function with a store that fails to close."""
        storage_writer = writer.StorageWriter()
        storage_writer._store = _TestFakeStoreWithCloseError()
        storage_writer._store.Open()

        event_identifier = events.EventObject().GetIdentifier()
        storage_writer._CacheEventTagByEventIdentifier(
            events.EventTag(), event_identifier
        )
        storage_writer._event_tag_cache_complete = True

        with self.assertRaisesRegex(OSError, "Test error."):
            storage_writer.Close()

        self.assertIsNone(storage_writer._store)
        self.assertIsNone(storage_writer._event_tag_cache_complete)
        self.assertEqual(len(storage_writer._event_tag_per_event_identifier), 0)

    def testUpdateAttributeContainer(self):
        """Tests the UpdateAttributeContainer function."""
        event_data_stream = events.EventDataStream()

        storage_writer = writer.StorageWriter()

        with self.assertRaises(OSError):
            storage_writer.UpdateAttributeContainer(event_data_stream)

        storage_writer._store = fake_store.FakeStore()
        storage_writer._store.Open()

        try:
            storage_writer.AddAttributeContainer(event_data_stream)

            event_data_stream.md5_hash = "8f0bf95a7959baad9666b21a7feed79d"
            storage_writer.UpdateAttributeContainer(event_data_stream)

            number_of_containers = storage_writer.GetNumberOfAttributeContainers(
                event_data_stream.CONTAINER_TYPE
            )
            self.assertEqual(number_of_containers, 1)

            stored_event_data_stream = storage_writer.GetAttributeContainerByIndex(
                event_data_stream.CONTAINER_TYPE, 0
            )
            self.assertEqual(
                stored_event_data_stream.md5_hash, "8f0bf95a7959baad9666b21a7feed79d"
            )

        finally:
            storage_writer.Close()

    def testAddOrUpdateEventTagWithDuplicateExistingTags(self):
        """Tests AddOrUpdateEventTag merges when multiple tags already exist."""
        storage_writer = writer.StorageWriter()
        storage_writer._store = fake_store.FakeStore()
        storage_writer._store.Open()
        try:
            event_id = events.EventObject()
            storage_writer.AddAttributeContainer(event_id)
            identifier = event_id.GetIdentifier()

            tag1 = events.EventTag()
            tag1.SetEventIdentifier(identifier)
            tag1.AddLabel("first")
            storage_writer.AddAttributeContainer(tag1)

            tag2 = events.EventTag()
            tag2.SetEventIdentifier(identifier)
            tag2.AddLabel("second")
            storage_writer.AddAttributeContainer(tag2)

            tag3 = events.EventTag()
            tag3.SetEventIdentifier(identifier)
            tag3.AddLabel("third")
            with self.assertLogs("storage", level="WARNING"):
                storage_writer.AddOrUpdateEventTag(tag3)

            # Should update existing tag rather than inserting a 3rd duplicate.
            self.assertEqual(
                storage_writer.GetNumberOfAttributeContainers("event_tag"), 2
            )
        finally:
            storage_writer.Close()


if __name__ == "__main__":
    unittest.main()
