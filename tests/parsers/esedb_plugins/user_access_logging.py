#!/usr/bin/env python3
"""Tests for the User Access Logging (UAL) ESE database file."""

import contextlib
import types
import unittest

from dfvfs.resolver import resolver as path_spec_resolver

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers.esedb_plugins import user_access_logging

from tests.parsers.esedb_plugins import test_lib


class TestESEDBRecord:
    """ESE database record for testing.

    Attributes:
      number_of_values (int): number of values.
    """

    # Note: that the following functions do not follow the style guide
    # because they are part of the pyesedb record interface.
    # pylint: disable=invalid-name

    def __init__(self, values):
        """Initializes an ESE database record for testing.

        Args:
          values (list[tuple[str, bytes]]): column name and value data pairs.
        """
        super().__init__()
        self._values = values
        self.number_of_values = len(values)

    def get_column_name(self, value_entry):
        """Retrieves the column name of a specific value.

        Args:
          value_entry (int): value entry.

        Returns:
          str: column name.
        """
        return self._values[value_entry][0]

    def get_value_data(self, value_entry):
        """Retrieves the data of a specific value.

        Args:
          value_entry (int): value entry.

        Returns:
          bytes: value data.
        """
        return self._values[value_entry][1]


class TestESEDBTable:
    """ESE database table for testing.

    Attributes:
      name (str): name of the table.
      records (list[TestESEDBRecord]): records.
    """

    def __init__(self, name, records):
        """Initializes an ESE database table for testing.

        Args:
          name (str): name of the table.
          records (list[TestESEDBRecord]): records.
        """
        super().__init__()
        self.name = name
        self.records = records


@contextlib.contextmanager
def _OverrideAttribute(target, attribute_name, value):
    """Temporarily overrides an attribute on an object, class, or module."""
    target_dict = getattr(target, "__dict__", None)
    if target_dict is not None:
        has_own_attribute = attribute_name in target_dict
        original_value = target_dict[attribute_name] if has_own_attribute else None
    else:
        has_own_attribute = True
        original_value = getattr(target, attribute_name)

    setattr(target, attribute_name, value)
    try:
        yield
    finally:
        if has_own_attribute:
            setattr(target, attribute_name, original_value)
        else:
            delattr(target, attribute_name)


class _FakeFileSystem:
    """Fake file system for testing _GetSystemIdentityDatabase."""

    def SplitPath(self, unused_path):
        """Splits a path into path segments."""
        return ["dir", "Current.mdb"]

    def JoinPath(self, unused_path_segments):
        """Joins path segments into a path."""
        return "/dir/SystemIdentity.mdb"


class _FakeFileEntry:
    """Fake file entry for testing _GetSystemIdentityDatabase."""

    def __init__(self, path_spec, file_system):
        """Initializes a fake file entry."""
        self.path_spec = path_spec
        self._file_system = file_system

    def GetFileSystem(self):
        """Retrieves the fake file system."""
        return self._file_system


class _TestUserAccessLoggingESEDBPlugin(
    user_access_logging.UserAccessLoggingESEDBPlugin
):
    """User Access Logging ESEDB plugin with injectable behavior for testing."""

    def __init__(self):
        """Initializes a test User Access Logging ESEDB plugin."""
        super().__init__()
        self.processed_system_information = []
        self.record_values_error = None
        self.system_identity_file_entry = None

    def _GetRecordValues(
        self, parser_mediator, table_name, record_index, record, value_mappings=None
    ):
        """Raises a configured error or delegates to super."""
        if self.record_values_error is not None:
            raise self.record_values_error
        return super()._GetRecordValues(
            parser_mediator,
            table_name,
            record_index,
            record,
            value_mappings=value_mappings,
        )

    def _GetSystemIdentityDatabase(self, parser_mediator):
        """Returns a configured system identity file entry or delegates."""
        if self.system_identity_file_entry is not None:
            return self.system_identity_file_entry
        return super()._GetSystemIdentityDatabase(parser_mediator)

    def _ProcessSystemInformationDatabase(
        self, parser_mediator, file_entry, role_mappings=None
    ):
        """Records calls to _ProcessSystemInformationDatabase."""
        _ = role_mappings
        self.processed_system_information.append((parser_mediator, file_entry))


class UserAccessLoggingESEDBPluginTest(test_lib.ESEDBPluginTestCase):
    """Tests for the User Access Logging (UAL) ESE Database plugin."""

    # pylint: disable=protected-access

    _GUID_BYTES = bytes(
        bytearray(
            [
                0xC9,
                0x8B,
                0x91,
                0x35,
                0x6D,
                0x19,
                0xEA,
                0x40,
                0x97,
                0x79,
                0x88,
                0x9D,
                0x79,
                0xB7,
                0x53,
                0xF0,
            ]
        )
    )

    def testProcessDatabase(self):
        """Tests processing the database."""
        plugin = user_access_logging.UserAccessLoggingESEDBPlugin()
        storage_writer = self._ParseESEDBFileWithPlugin(
            ["{C519A76A-D9B5-4F85-B667-5FAC08E0E1B4}.mdb"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 25)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "data_type": "windows:user_access_logging:system_identity",
            "creation_time": "2022-07-16T14:46:12.5700000+00:00",
            "operating_system_build": 17763,
            "system_dns_hostname": "DC-1",
            "system_domain_name": "WORKGROUP",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "access_time": "2022-07-16T15:02:52.7424758+00:00",
            "authenticated_username": "ual\\dc-1$",
            "client_name": None,
            "data_type": "windows:user_access_logging:clients",
            "insert_time": "2022-07-16T14:50:27.0773450+00:00",
            "role_identifier": "{ad495fc3-0eaa-413d-ba7d-8b13fa7ec598}",
            "role_name": "Active Directory Domain Services",
            "source_ip_address": "::1",
            "tenant_identifier": "{3facd7dc-85cc-495b-823f-6c96a9e1c40c}",
            "total_accesses": 62,
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "windows:user_access_logging:role_access",
            "first_seen_time": "2022-07-16T14:52:50.2088607+00:00",
            "last_seen_time": "2022-07-16T15:00:59.3156655+00:00",
            "role_identifier": "{10a9226f-50ee-49d8-a393-9a501d47ce04}",
            "role_name": "File Server",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 24)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "windows:user_access_logging:dns",
            "hostname": "dc-1",
            "ip_address": "10.0.10.10",
            "last_seen_time": "2022-07-16T15:02:53.0830000+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 18)
        self.CheckEventData(event_data, expected_event_values)

    def testConvertGUIDToString(self):
        """Tests GUID to string conversion."""
        plugin = user_access_logging.UserAccessLoggingESEDBPlugin()

        guid_string = plugin._ConvertGUIDToString(self._GUID_BYTES)
        self.assertEqual(guid_string, "{35918bc9-196d-40ea-9779-889d79b753f0}")

    def testProcessSystemInformationDatabase(self):
        """Tests the _ProcessSystemInformationDatabase function."""
        plugin = user_access_logging.UserAccessLoggingESEDBPlugin()

        # Test with an ESE database that does not contain the expected tables.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = parsers_mediator.ParserMediator()
        parser_mediator.SetStorageWriter(storage_writer)

        file_entry = self._GetTestFileEntry(["SRUDB.dat"])
        plugin._ProcessSystemInformationDatabase(parser_mediator, file_entry)

        warnings = list(storage_writer.GetAttributeContainers("extraction_warning"))
        warning_messages = [warning.message for warning in warnings]
        self.assertEqual(
            warning_messages,
            [
                "unable to get ROLE_IDS table in SystemIdentity.mdb",
                "unable to get SYSTEM_IDENTITY table in SystemIdentity.mdb",
            ],
        )

        # Test with a file that is not an ESE database.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = parsers_mediator.ParserMediator()
        parser_mediator.SetStorageWriter(storage_writer)

        file_entry = self._GetTestFileEntry(["AccessProtectionLog.txt"])
        plugin._ProcessSystemInformationDatabase(parser_mediator, file_entry)

        warnings = list(storage_writer.GetAttributeContainers("extraction_warning"))
        self.assertEqual(len(warnings), 1)
        self.assertTrue(
            warnings[0].message.startswith(
                "unable to open SystemIdentity.mdb with error: "
            )
        )

    def testParseVirtualMachinesTable(self):
        """Tests the ParseVirtualMachinesTable function."""
        plugin = user_access_logging.UserAccessLoggingESEDBPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = parsers_mediator.ParserMediator()
        parser_mediator.SetStorageWriter(storage_writer)

        # Column names as defined in the VIRTUALMACHINES table of UAL databases.
        esedb_record = TestESEDBRecord(
            [("VmGuid", self._GUID_BYTES), ("BIOSGuid", bytes(range(16)))]
        )
        table = TestESEDBTable("VIRTUALMACHINES", [esedb_record])

        plugin.ParseVirtualMachinesTable(
            parser_mediator, database=object(), table=table
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        expected_event_values = {
            "bios_identifier": "{03020100-0504-0706-0809-0a0b0c0d0e0f}",
            "data_type": "windows:user_access_logging:virtual_machines",
            "vm_identifier": "{35918bc9-196d-40ea-9779-889d79b753f0}",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testTableParsersErrorAndAbortPaths(self):
        """Tests missing args, abort, and record errors across table parsers."""
        plugin = _TestUserAccessLoggingESEDBPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        fake_db = object()
        single_record_table = TestESEDBTable("TABLE", [TestESEDBRecord([])])

        methods = (
            plugin.ParseClientsTable,
            plugin.ParseRoleAccessTable,
            plugin.ParseDNSTable,
            plugin.ParseVirtualMachinesTable,
            plugin._ParseRoleIDsTable,
            plugin._ParseSystemIdentityTable,
        )

        # Missing database or table raises ValueError.
        for method in methods:
            with self.assertRaises(ValueError):
                method(parser_mediator, database=None, table=single_record_table)
            with self.assertRaises(ValueError):
                method(parser_mediator, database=fake_db, table=None)

        # ParseRoleAccessTable loads SystemIdentity when cache has no role mappings.
        fake_sys_entry = object()
        plugin.system_identity_file_entry = fake_sys_entry
        cache = user_access_logging.esedb.ESEDBCache()
        plugin.ParseRoleAccessTable(
            parser_mediator,
            cache=cache,
            database=fake_db,
            table=TestESEDBTable("ROLE_ACCESS", []),
        )
        self.assertEqual(
            plugin.processed_system_information, [(parser_mediator, fake_sys_entry)]
        )

        # Populate role mappings in cache to skip SystemIdentity lookup.
        cache.SetResults(
            "role_mappings",
            {"{00000000-0000-0000-0000-000000000000}": "Role"},
        )

        # Record value errors produce warnings in every table parser.
        plugin.record_values_error = ValueError("bad record")
        for method in methods:
            method(
                parser_mediator,
                cache=cache,
                database=fake_db,
                table=single_record_table,
            )

        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"),
            len(methods),
        )

        # Abort breaks out of record loops without producing extra warnings.
        parser_mediator.SignalAbort()
        plugin.record_values_error = AssertionError("should not run")
        for method in methods:
            method(
                parser_mediator,
                cache=cache,
                database=fake_db,
                table=single_record_table,
            )

    def testGetSystemIdentityDatabaseEdgeCases(self):
        """Tests _GetSystemIdentityDatabase with parent path spec and errors."""
        plugin = user_access_logging.UserAccessLoggingESEDBPlugin()
        storage_writer = self._CreateStorageWriter()

        fake_file_system = _FakeFileSystem()
        fake_path_spec = types.SimpleNamespace(
            TYPE_INDICATOR="OS",
            location="/dir/Current.mdb",
            parent=object(),
        )
        fake_file_entry = _FakeFileEntry(fake_path_spec, fake_file_system)
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=fake_file_entry
        )

        new_path_spec_calls = []

        def _FakeNewPathSpec(type_indicator, **kwargs):
            new_path_spec_calls.append((type_indicator, kwargs))
            return "fake_spec"

        def _FakeOpenFileEntry(unused_path_spec, resolver_context=None):
            _ = resolver_context
            raise RuntimeError("cannot open")

        with (
            _OverrideAttribute(
                user_access_logging.path_spec_factory.Factory,
                "NewPathSpec",
                staticmethod(_FakeNewPathSpec),
            ),
            _OverrideAttribute(
                path_spec_resolver.Resolver,
                "OpenFileEntry",
                staticmethod(_FakeOpenFileEntry),
            ),
        ):
            result = plugin._GetSystemIdentityDatabase(parser_mediator)

        self.assertIsNone(result)
        self.assertEqual(
            new_path_spec_calls,
            [
                (
                    "OS",
                    {
                        "parent": fake_path_spec.parent,
                        "location": "/dir/SystemIdentity.mdb",
                    },
                )
            ],
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )


if __name__ == "__main__":
    unittest.main()
