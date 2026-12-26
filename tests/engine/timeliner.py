#!/usr/bin/env python3
"""Tests for the event data timeliner."""

import decimal
import unittest

from dfdatetime import semantic_time as dfdatetime_semantic_time
from dfdatetime import time_elements as dfdatetime_time_elements

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

from plaso.containers import artifacts
from plaso.containers import events
from plaso.engine import timeliner
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib
from tests.engine import test_lib


class _FakeDateTime:
    """Fake date and time object for testing error and bounds handling.

    Attributes:
      is_delta (bool): True if the date and time value is a delta.
      is_local_time (bool): True if the date and time value is in local time.
    """

    is_delta = False
    is_local_time = False

    def __init__(self, timestamp=None, error=None):
        """Initializes a fake date and time object.

        Args:
          timestamp (Optional[int]): Plaso timestamp to return.
          error (Optional[Exception]): exception to raise on GetPlasoTimestamp.
        """
        self._error = error
        self._timestamp = timestamp

    def GetPlasoTimestamp(self):
        """Retrieves the Plaso timestamp.

        Returns:
          int: Plaso timestamp or None.

        Raises:
          Exception: configured error if set.
        """
        if self._error:
            raise self._error
        return self._timestamp


class _OverflowEventDataTimeliner(timeliner.EventDataTimeliner):
    """Event data timeliner whose _AddEvent raises OverflowError."""

    # pylint: disable=unused-argument
    def _AddEvent(
        self,
        storage_writer,
        parser_name,
        event_data,
        event,
        labels,
    ):
        """Raises OverflowError when adding an event.

        Raises:
          OverflowError: always raised.
        """
        raise OverflowError("overflow")


class TestEventData1(events.EventData):
    """Test event data.

    Attributes:
      access_time (dfdatetime.DateTimeValues): access date and time.
      value (str): value.
    """

    DATA_TYPE = "test:fs:stat"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.access_time = None
        self.value = None


class TestEventData2(events.EventData):
    """Test event data.

    Attributes:
      added_time (dfdatetime.DateTimeValues): added date and time.
      value (str): value.
    """

    DATA_TYPE = "test:log:entry"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.access_time = None
        self.value = None


class EventDataTimelinerTest(test_lib.EngineTestCase):
    """Tests for the event data timeliner."""

    # pylint: disable=protected-access

    def _AddDateLessLogHelper(
        self,
        storage_writer,
        event_data,
        earliest_date,
        last_relative_date,
        latest_date,
        granularity=None,
    ):
        """Adds a date-less log helper for the event data stream of event data.

        Args:
          storage_writer (FakeStorageWriter): storage writer.
          event_data (EventData): event data.
          earliest_date (tuple[int, int, int]): earliest date, as tuple of year,
              month and day of month.
          last_relative_date (tuple[int, int, int]): last relative date, as tuple
              of year, month and day of month.
          latest_date (tuple[int, int, int]): latest date, as tuple of year,
              month and day of month.
          granularity (Optional[str]): granularity of the date-less log format.
        """
        date_less_log_helper = events.DateLessLogHelper()
        date_less_log_helper.earliest_date = earliest_date
        date_less_log_helper.last_relative_date = last_relative_date
        date_less_log_helper.latest_date = latest_date

        if granularity:
            date_less_log_helper.granularity = granularity

        date_less_log_helper.SetEventDataStreamIdentifier(
            event_data.GetEventDataStreamIdentifier()
        )
        storage_writer.AddAttributeContainer(date_less_log_helper)

    # pylint: disable=arguments-differ
    def _CreateStorageWriter(self, event_data, base_date=None):
        """Creates a storage writer object.

        Args:
          event_data (EventData): event data.
          base_date (Optional[tuple[int, int, int]]): base date, as tuple of year,
              month and day of month.

        Returns:
          FakeStorageWriter: storage writer.
        """
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        event_data_stream = events.EventDataStream()
        storage_writer.AddAttributeContainer(event_data_stream)

        event_data_stream_identifier = event_data_stream.GetIdentifier()

        if base_date:
            date_less_log_helper = events.DateLessLogHelper()
            date_less_log_helper.earliest_date = base_date
            date_less_log_helper.last_relative_date = (0, 0, 0)

            date_less_log_helper.SetEventDataStreamIdentifier(
                event_data_stream_identifier
            )
            storage_writer.AddAttributeContainer(date_less_log_helper)

        event_data.SetEventDataStreamIdentifier(event_data_stream_identifier)
        storage_writer.AddAttributeContainer(event_data)

        return storage_writer

    def testGetBaseDate(self):
        """Tests the _GetBaseDate function."""
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )

        current_date = event_data_timeliner._GetCurrentDate()

        event_data = TestEventData1()
        event_data.value = "MyValue"

        # Test with date-less log helper.
        storage_writer = self._CreateStorageWriter(event_data, base_date=(2012, 3, 30))

        # Ensure to reset the timeliner base dates cache.
        event_data_timeliner._base_dates = {}

        base_date = event_data_timeliner._GetBaseDate(storage_writer, event_data)
        self.assertEqual(base_date, (2012, 0, 0))

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "timelining_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test missing date-less log helper.
        storage_writer = self._CreateStorageWriter(event_data)

        # Ensure to reset the timeliner base dates cache.
        event_data_timeliner._base_dates = {}

        base_date = event_data_timeliner._GetBaseDate(storage_writer, event_data)
        self.assertEqual(base_date, (current_date[0], 0, 0))

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "timelining_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        # Test that the base date is cached per event data stream.
        storage_writer = self._CreateStorageWriter(event_data, base_date=(2012, 3, 30))

        event_data_timeliner._base_dates = {}

        base_date = event_data_timeliner._GetBaseDate(storage_writer, event_data)
        self.assertEqual(base_date, (2012, 0, 0))

        other_storage_writer = self._CreateStorageWriter(event_data)
        base_date = event_data_timeliner._GetBaseDate(other_storage_writer, event_data)
        self.assertEqual(base_date, (2012, 0, 0))

        number_of_warnings = other_storage_writer.GetNumberOfAttributeContainers(
            "timelining_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test event data without an event data stream.
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        event_data_without_stream = TestEventData1()
        storage_writer.AddAttributeContainer(event_data_without_stream)

        event_data_timeliner._base_dates = {}

        base_date = event_data_timeliner._GetBaseDate(
            storage_writer, event_data_without_stream
        )
        self.assertEqual(base_date, (current_date[0], 0, 0))

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "timelining_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        # Test a date-less log helper without earliest and latest date.
        storage_writer = self._CreateStorageWriter(event_data)
        self._AddDateLessLogHelper(storage_writer, event_data, None, None, None)

        event_data_timeliner._base_dates = {}

        base_date = event_data_timeliner._GetBaseDate(storage_writer, event_data)
        self.assertEqual(base_date, (current_date[0], 0, 0))

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "timelining_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        # Test a date-less log helper where the earliest date plus the last
        # relative date exceeds the current date, but the latest date does not.
        current_year = current_date[0]

        storage_writer = self._CreateStorageWriter(event_data)
        self._AddDateLessLogHelper(
            storage_writer,
            event_data,
            (current_year - 1, 1, 1),
            (2, 0, 0),
            (current_year - 1, 6, 1),
            granularity=events.DateLessLogHelper.GRANULARITY_NO_DATE,
        )

        event_data_timeliner._base_dates = {}

        base_date = event_data_timeliner._GetBaseDate(storage_writer, event_data)
        self.assertEqual(base_date, (current_year - 3, 6, 1))

        warnings = list(storage_writer.GetAttributeContainers("timelining_warning"))
        self.assertEqual(len(warnings), 1)
        self.assertIn("using latest date", warnings[0].message)

        # Test a date-less log helper where both the earliest and latest date
        # plus the last relative date exceed the current date.
        storage_writer = self._CreateStorageWriter(event_data)
        self._AddDateLessLogHelper(
            storage_writer,
            event_data,
            (current_year - 1, 1, 1),
            (2, 0, 0),
            (current_year + 1, 1, 1),
            granularity=events.DateLessLogHelper.GRANULARITY_NO_DATE,
        )

        event_data_timeliner._base_dates = {}

        base_date = event_data_timeliner._GetBaseDate(storage_writer, event_data)
        expected_base_date = (current_year - 2, current_date[1], current_date[2])
        self.assertEqual(base_date, expected_base_date)

        warnings = list(storage_writer.GetAttributeContainers("timelining_warning"))
        self.assertEqual(len(warnings), 1)
        self.assertIn("as base date would exceed date", warnings[0].message)

        # Test with a preferred year.
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH, preferred_year=2009
        )

        storage_writer = self._CreateStorageWriter(event_data, base_date=(2012, 3, 30))

        base_date = event_data_timeliner._GetBaseDate(storage_writer, event_data)
        self.assertEqual(base_date, (2009, 0, 0))

    def testGetCurrentDate(self):
        """Tests the _GetCurrentDate function."""
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )

        current_date = event_data_timeliner._GetCurrentDate()
        self.assertIsNotNone(current_date)

    def testGetEvent(self):
        """Tests the _GetEvent function."""
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )

        event_data = TestEventData1()
        event_data.value = "MyValue"

        # Test a regular date and time value.
        storage_writer = self._CreateStorageWriter(event_data)

        date_time = dfdatetime_time_elements.TimeElementsInMicroseconds(
            time_elements_tuple=(2010, 8, 12, 20, 6, 31, 429876)
        )

        # Ensure to reset the timeliner base dates cache.
        event_data_timeliner._base_dates = {}

        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, None, date_time, "Test Time"
        )
        self.assertIsNotNone(event)
        self.assertIsNotNone(event.date_time)
        self.assertEqual(event.date_time.year, 2010)
        self.assertEqual(event.timestamp, 1281643591429876)

        date_time = dfdatetime_time_elements.TimeElementsInMicroseconds(
            time_elements_tuple=(2010, 8, 12, 20, 6, 31, 429876)
        )

        # Test date time delta of February 29 with leap year.
        storage_writer = self._CreateStorageWriter(event_data, base_date=(2012, 1, 1))

        date_time = dfdatetime_time_elements.TimeElementsInMicroseconds(
            is_delta=True, time_elements_tuple=(0, 2, 29, 20, 6, 31, 429876)
        )

        # Ensure to reset the timeliner base dates cache.
        event_data_timeliner._base_dates = {}

        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, None, date_time, "Test Time"
        )
        self.assertIsNotNone(event)
        self.assertIsNotNone(event.date_time)
        self.assertEqual(event.date_time.year, 2012)
        self.assertEqual(event.timestamp, 1330545991429876)

        date_time = dfdatetime_time_elements.TimeElementsInMicroseconds(
            is_delta=True, time_elements_tuple=(1, 8, 12, 20, 6, 31, 429876)
        )

        # Test date time delta of February 29 with non-leap year.
        storage_writer = self._CreateStorageWriter(event_data, base_date=(2013, 1, 1))

        date_time = dfdatetime_time_elements.TimeElementsInMicroseconds(
            is_delta=True, time_elements_tuple=(0, 2, 29, 20, 6, 31, 429876)
        )

        # Ensure to reset the timeliner base dates cache.
        event_data_timeliner._base_dates = {}

        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, None, date_time, "Test Time"
        )
        self.assertIsNotNone(event)
        self.assertIsNotNone(event.date_time)
        self.assertIsInstance(event.date_time, dfdatetime_semantic_time.InvalidTime)

        # Test date time delta without a base date.
        storage_writer = self._CreateStorageWriter(event_data)

        date_time = dfdatetime_time_elements.TimeElementsInMicroseconds(
            time_elements_tuple=(4, 2, 29, 20, 6, 31, 429876)
        )

        # Ensure to reset the timeliner base dates cache.
        event_data_timeliner._base_dates = {}

        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, None, date_time, "Test Time"
        )
        self.assertIsNotNone(event)
        self.assertIsNotNone(event.date_time)
        self.assertEqual(event.date_time.year, 4)
        self.assertEqual(event.timestamp, -62035818808570124)

    def testProduceTimeliningWarning(self):
        """Tests the _ProduceTimeliningWarning function."""
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/var/log/test.log"
        )

        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        event_data_stream = events.EventDataStream()
        event_data_stream.path_spec = path_spec
        storage_writer.AddAttributeContainer(event_data_stream)

        event_data = TestEventData1()
        event_data._parser_chain = "test_parser"
        event_data.SetEventDataStreamIdentifier(event_data_stream.GetIdentifier())
        storage_writer.AddAttributeContainer(event_data)

        event_data_timeliner._ProduceTimeliningWarning(
            storage_writer, event_data, "test message"
        )

        warnings = list(storage_writer.GetAttributeContainers("timelining_warning"))
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].message, "test message")
        self.assertEqual(warnings[0].parser_chain, "test_parser")
        self.assertEqual(warnings[0].path_spec, path_spec)

        # Test event data without an event data stream.
        event_data = TestEventData1()
        storage_writer.AddAttributeContainer(event_data)

        event_data_timeliner._ProduceTimeliningWarning(
            storage_writer, event_data, "other message"
        )

        warnings = list(storage_writer.GetAttributeContainers("timelining_warning"))
        self.assertEqual(len(warnings), 2)
        self.assertEqual(warnings[1].message, "other message")
        self.assertIsNone(warnings[1].parser_chain)
        self.assertIsNone(warnings[1].path_spec)

    def testReadConfigurationFile(self):
        """Tests the _ReadConfigurationFile function."""
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )

        self.assertEqual(
            sorted(event_data_timeliner._attribute_mappings.keys()),
            ["test:fs:stat", "test:log:entry", "test:no_time:entry"],
        )
        self.assertEqual(
            event_data_timeliner._place_holder_event,
            {"test:fs:stat", "test:no_time:entry"},
        )

        # Test reading the same configuration file again.
        with self.assertRaises(KeyError):
            event_data_timeliner._ReadConfigurationFile()

    def testProcessEventData(self):
        """Tests the ProcessEventData function."""
        # Test creating an event.
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )

        event_data = TestEventData1()
        event_data.access_time = dfdatetime_time_elements.TimeElementsInMicroseconds(
            time_elements_tuple=(2010, 8, 12, 20, 6, 31, 429876)
        )
        event_data.value = "MyValue"

        self.assertEqual(event_data_timeliner.number_of_produced_events, 0)

        storage_writer = self._CreateStorageWriter(event_data)

        event_data_timeliner.ProcessEventData(storage_writer, event_data, None)

        self.assertEqual(event_data_timeliner.number_of_produced_events, 1)

        # Test creating a placeholder event.
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )

        event_data = TestEventData1()
        event_data.value = "MyValue"

        self.assertEqual(event_data_timeliner.number_of_produced_events, 0)

        storage_writer = self._CreateStorageWriter(event_data)

        event_data_timeliner.ProcessEventData(storage_writer, event_data, None)

        self.assertEqual(event_data_timeliner.number_of_produced_events, 1)

        # Test creating no placeholder event.
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )

        event_data = TestEventData2()
        event_data.value = "MyValue"

        self.assertEqual(event_data_timeliner.number_of_produced_events, 0)

        storage_writer = self._CreateStorageWriter(event_data)

        event_data_timeliner.ProcessEventData(storage_writer, event_data, None)

        self.assertEqual(event_data_timeliner.number_of_produced_events, 0)

    def testSetPreferredTimeZone(self):
        """Tests the SetPreferredTimeZone function."""
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.DATA_PATH
        )

        event_data_timeliner.SetPreferredTimeZone("Europe/Amsterdam")

        self.assertEqual(
            event_data_timeliner._preferred_time_zone.zone, "Europe/Amsterdam"
        )

        event_data_timeliner.SetPreferredTimeZone(None)

        self.assertIsNone(event_data_timeliner._preferred_time_zone)

        with self.assertRaises(ValueError):
            event_data_timeliner.SetPreferredTimeZone("Bogus/TimeZone")

    def testGetEventErrorAndTimeZoneHandling(self):
        """Tests _GetEvent error handling, bounds checks, and local time zones."""
        parent_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/disk.raw"
        )
        child_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/file", parent=parent_spec
        )
        bad_parent_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/bad.raw"
        )
        bad_child_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            location="/bad",
            parent=bad_parent_spec,
        )

        sys_config_ok = artifacts.SystemConfigurationArtifact(
            time_zone="Europe/Amsterdam"
        )
        sys_config_ok.path_specs = [child_spec]

        sys_config_bad = artifacts.SystemConfigurationArtifact(
            time_zone="Bogus/SystemZone"
        )
        sys_config_bad.path_specs = [bad_child_spec]

        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH,
            system_configurations=[sys_config_ok, sys_config_bad],
        )

        event_data = TestEventData1()
        storage_writer = self._CreateStorageWriter(event_data)

        # decimal.InvalidOperation from GetPlasoTimestamp -> InvalidTime.
        bad_decimal_dt = _FakeDateTime(error=decimal.InvalidOperation("bad"))
        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, None, bad_decimal_dt, "Test Time"
        )
        self.assertIsInstance(event.date_time, dfdatetime_semantic_time.InvalidTime)
        self.assertEqual(event.timestamp, 0)

        # GetPlasoTimestamp returning None -> InvalidTime.
        none_dt = _FakeDateTime(timestamp=None)
        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, None, none_dt, "Test Time"
        )
        self.assertIsInstance(event.date_time, dfdatetime_semantic_time.InvalidTime)

        # Timestamp out of 64-bit bounds -> InvalidTime.
        oob_dt = _FakeDateTime(timestamp=1 << 65)
        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, None, oob_dt, "Test Time"
        )
        self.assertIsInstance(event.date_time, dfdatetime_semantic_time.InvalidTime)

        # Local time with valid time_zone_hint.
        local_dt = dfdatetime_time_elements.TimeElementsInMicroseconds(
            time_elements_tuple=(2020, 1, 15, 12, 0, 0, 0)
        )
        local_dt.is_local_time = True
        local_dt.time_zone_hint = "America/New_York"
        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, None, local_dt, "Test Time"
        )
        self.assertFalse(event.date_time.is_local_time)
        self.assertEqual(event.date_time.time_zone_offset, -300)

        # Local time with invalid time_zone_hint and valid system config time zone.
        event_data_stream = events.EventDataStream()
        event_data_stream.path_spec = child_spec
        local_dt_bad_hint = dfdatetime_time_elements.TimeElementsInMicroseconds(
            time_elements_tuple=(2020, 1, 15, 12, 0, 0, 0)
        )
        local_dt_bad_hint.is_local_time = True
        local_dt_bad_hint.time_zone_hint = "Bogus/Hint"
        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, event_data_stream, local_dt_bad_hint, "Test"
        )
        self.assertEqual(event.date_time.time_zone_offset, 60)

        # Local time with invalid system config time zone falls back to UTC.
        bad_stream = events.EventDataStream()
        bad_stream.path_spec = bad_child_spec
        local_dt_bad_sys = dfdatetime_time_elements.TimeElementsInMicroseconds(
            time_elements_tuple=(2020, 1, 15, 12, 0, 0, 0)
        )
        local_dt_bad_sys.is_local_time = True
        local_dt_bad_sys.time_zone_hint = "Bogus/Hint"
        event = event_data_timeliner._GetEvent(
            storage_writer, event_data, bad_stream, local_dt_bad_sys, "Test"
        )
        self.assertFalse(event.date_time.is_local_time)

        # _GetTimeZoneByPathSpec with no parent / unknown parent returns None.
        self.assertIsNone(event_data_timeliner._GetTimeZoneByPathSpec(None))
        self.assertIsNone(event_data_timeliner._GetTimeZoneByPathSpec(parent_spec))
        other_child = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            location="/other",
            parent=path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location="/unknown.raw"
            ),
        )
        self.assertIsNone(event_data_timeliner._GetTimeZoneByPathSpec(other_child))

    def testProcessEventDataEdgeCases(self):
        """Tests ProcessEventData with unknown type, tags, bad attrs, and overflow."""
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )

        # Unknown data_type returns early without producing events.
        unknown_data = events.EventData(data_type="unknown:data:type")
        storage_writer = self._CreateStorageWriter(unknown_data)
        event_data_timeliner.ProcessEventData(storage_writer, unknown_data, None)
        self.assertEqual(event_data_timeliner.number_of_produced_events, 0)

        # Event with _parser_chain, _corrupted, _recovered tags, and bad datetime attr.
        event_data = TestEventData1()
        event_data._parser_chain = "parent/child_parser"
        event_data._corrupted = True
        event_data._recovered = True
        event_data.access_time = [
            "not_a_datetime",
            dfdatetime_time_elements.TimeElementsInMicroseconds(
                time_elements_tuple=(2020, 1, 15, 12, 0, 0, 0)
            ),
        ]
        storage_writer = self._CreateStorageWriter(event_data)
        event_data_timeliner.ProcessEventData(storage_writer, event_data, None)
        self.assertEqual(event_data_timeliner.number_of_produced_events, 1)
        self.assertEqual(event_data_timeliner.number_of_produced_event_tags, 1)
        self.assertEqual(event_data_timeliner.event_labels_counter["corrupted"], 1)
        self.assertEqual(event_data_timeliner.event_labels_counter["recovered"], 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("timelining_warning"), 1
        )

        # OverflowError when adding a regular event produces a warning.
        overflow_timeliner = _OverflowEventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )
        overflow_data = TestEventData1()
        overflow_data.access_time = dfdatetime_time_elements.TimeElementsInMicroseconds(
            time_elements_tuple=(2020, 1, 15, 12, 0, 0, 0)
        )
        storage_writer = self._CreateStorageWriter(overflow_data)
        overflow_timeliner.ProcessEventData(storage_writer, overflow_data, None)
        # Both the regular event and the fallback placeholder event raise OverflowError.
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("timelining_warning"), 2
        )

    def testGetBaseDateCurrentYearNoSpuriousWarning(self):
        """Tests _GetBaseDate accepts current-year logs without warning."""
        event_data_timeliner = timeliner.EventDataTimeliner(
            data_location=shared_test_lib.TEST_DATA_PATH
        )
        event_data = TestEventData1()
        storage_writer = self._CreateStorageWriter(event_data)

        event_data_stream = events.EventDataStream()
        storage_writer.AddAttributeContainer(event_data_stream)
        stream_identifier = event_data_stream.GetIdentifier()
        event_data.SetEventDataStreamIdentifier(stream_identifier)

        current_year = event_data_timeliner._current_date[0]
        date_less_log_helper = events.DateLessLogHelper()
        date_less_log_helper.SetEventDataStreamIdentifier(stream_identifier)
        date_less_log_helper.earliest_date = [current_year, 0, 0]
        date_less_log_helper.last_relative_date = [0, 0, 0]
        date_less_log_helper.latest_date = [current_year, 0, 0]
        date_less_log_helper.granularity = events.DateLessLogHelper.GRANULARITY_NO_YEAR
        storage_writer.AddAttributeContainer(date_less_log_helper)

        base_date = event_data_timeliner._GetBaseDate(storage_writer, event_data)
        self.assertEqual(base_date, (current_year, 0, 0))
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("timelining_warning"), 0
        )


if __name__ == "__main__":
    unittest.main()
