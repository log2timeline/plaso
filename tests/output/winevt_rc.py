#!/usr/bin/env python3
"""Tests for the Windows Event Log resources database reader."""

import gzip
import os
import sqlite3
import unittest

from acstore.containers import interface as containers_interface

from plaso.containers import artifacts
from plaso.engine import configurations
from plaso.engine import profilers
from plaso.output import winevt_rc
from plaso.storage.fake import writer as fake_writer

from tests import test_lib as shared_test_lib


class TestWinevtResourcesHelper(winevt_rc.WinevtResourcesHelper):
    """Windows EventLog resources helper with a small cache for testing."""

    _MAXIMUM_CACHED_MESSAGE_STRINGS = 2


class _FakeStorageReader:
    """Minimal storage reader double for testing Windows EventLog lookups."""

    def __init__(self, containers_by_type):
        """Initializes a fake storage reader.

        Args:
          containers_by_type (dict[str, list[object]]): containers per type.
        """
        self._containers_by_type = containers_by_type

    def HasAttributeContainers(self, container_type):
        """Checks if the reader has containers of the given type.

        Args:
          container_type (str): attribute container type.

        Returns:
          bool: True if at least one container of the type exists.
        """
        return bool(self._containers_by_type.get(container_type))

    def GetAttributeContainers(self, container_type, filter_expression=None):
        """Yields containers of the given type.

        Args:
          container_type (str): attribute container type.
          filter_expression (Optional[str]): optional filter expression.

        Yields:
          object: matching containers.
        """
        containers = self._containers_by_type.get(container_type, [])
        if not filter_expression:
            yield from containers
            return

        for container in containers:
            if container is None:
                yield None
                continue
            namespace = {
                name: getattr(container, name, None)
                for name in dir(container)
                if not name.startswith("__")
            }
            for key, value in list(namespace.items()):
                if isinstance(value, containers_interface.AttributeContainerIdentifier):
                    namespace[key] = value.CopyToString()
            # pylint: disable=eval-used
            if eval(filter_expression, {"__builtins__": {}}, namespace):
                yield container


class WinevtResourcesContainersTest(shared_test_lib.BaseTestCase):
    """Tests for Windows EventLog resource attribute container classes."""

    def testMessageStringIdentifiers(self):
        """Tests WinevtResourcesMessageString identifier getters and setters."""
        message_string = winevt_rc.WinevtResourcesMessageString(
            message_identifier=100, text="hello"
        )
        self.assertIsNone(message_string.GetMessageTableIdentifier())

        identifier = containers_interface.AttributeContainerIdentifier(
            name="winevtrc_message_table", sequence_number=1
        )
        message_string.SetMessageTableIdentifier(identifier)
        self.assertEqual(message_string.GetMessageTableIdentifier(), identifier)

    def testMessageStringMapping(self):
        """Tests WinevtResourcesMessageStringMapping."""
        mapping = winevt_rc.WinevtResourcesMessageStringMapping(
            event_identifier=10,
            event_version=1,
            message_identifier=100,
            provider_identifier="{guid}",
        )
        self.assertEqual(mapping.event_identifier, 10)
        self.assertEqual(mapping.event_version, 1)
        self.assertEqual(mapping.message_identifier, 100)
        self.assertEqual(mapping.provider_identifier, "{guid}")
        self.assertIsNone(mapping.GetMessageFileIdentifier())

        identifier = containers_interface.AttributeContainerIdentifier(
            name="winevtrc_message_file", sequence_number=2
        )
        mapping.SetMessageFileIdentifier(identifier)
        self.assertEqual(mapping.GetMessageFileIdentifier(), identifier)

    def testMessageTableIdentifiers(self):
        """Tests WinevtResourcesMessageTable identifier getters and setters."""
        message_table = winevt_rc.WinevtResourcesMessageTable(
            language_identifier=0x0409
        )
        self.assertIsNone(message_table.GetMessageFileIdentifier())

        identifier = containers_interface.AttributeContainerIdentifier(
            name="winevtrc_message_file", sequence_number=3
        )
        message_table.SetMessageFileIdentifier(identifier)
        self.assertEqual(message_table.GetMessageFileIdentifier(), identifier)

    def testAttributeContainerStoreUnsupportedStringFormat(self):
        """Tests _ReadAndCheckStorageMetadata with unsupported string_format."""
        with shared_test_lib.TempDirectory() as temp_directory:
            db_path = os.path.join(temp_directory, "bad_format.db")
            connection = sqlite3.connect(db_path)
            connection.execute("CREATE TABLE metadata (key TEXT, value TEXT)")
            connection.execute(
                "INSERT INTO metadata VALUES ('format_version', '20240929')"
            )
            connection.execute(
                "INSERT INTO metadata VALUES ('serialization_format', 'json')"
            )
            connection.execute("INSERT INTO metadata VALUES ('string_format', 'bogus')")
            connection.commit()
            connection.close()

            store = winevt_rc.WinevtResourcesAttributeContainerStore()
            with self.assertRaises(OSError):
                store.Open(path=db_path, read_only=True)


class WinevtResourcesHelperTest(shared_test_lib.BaseTestCase):
    """Tests for the Windows EventLog resources helper."""

    # pylint: disable=protected-access

    _PROVIDER_IDENTIFIER = "{15a7a4f8-0072-4eab-abad-f98a4d666aed}"

    _LOG_SOURCE = "Microsoft-Windows-Dhcp-Client"

    def testCacheMessageString(self):
        """Tests the _CacheMessageString function."""
        test_helper = TestWinevtResourcesHelper(
            None, shared_test_lib.TEST_DATA_PATH, 0x00000409
        )

        test_helper._CacheMessageString(
            "message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 1, None, "test"
        )
        self.assertEqual(
            list(test_helper._message_string_cache.keys()),
            [
                ("message", self._LOG_SOURCE, 1, None),
                ("message", self._PROVIDER_IDENTIFIER, 1, None),
            ],
        )

        # Test that an empty message string is not cached.
        test_helper._CacheMessageString(
            "message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 2, None, ""
        )
        self.assertEqual(len(test_helper._message_string_cache), 2)

        # Test that the least recently used lookup is removed.
        test_helper._CacheMessageString(
            "message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 3, None, None
        )
        self.assertEqual(
            list(test_helper._message_string_cache.keys()),
            [
                ("message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 3, None),
                ("message", self._LOG_SOURCE, 1, None),
            ],
        )

    def testGetCachedMessageString(self):
        """Tests the _GetCachedMessageString function."""
        test_helper = winevt_rc.WinevtResourcesHelper(
            None, shared_test_lib.TEST_DATA_PATH, 0x00000409
        )

        lookup_result = test_helper._GetCachedMessageString(
            "message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 1, None
        )
        self.assertEqual(lookup_result, (False, None))

        test_helper._CacheMessageString(
            "message", self._PROVIDER_IDENTIFIER, None, 1, None, "test"
        )
        test_helper._CacheMessageString(
            "message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 2, None, None
        )

        lookup_result = test_helper._GetCachedMessageString(
            "message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 1, None
        )
        self.assertEqual(lookup_result, (True, "test"))

        lookup_result = test_helper._GetCachedMessageString(
            "message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 2, None
        )
        self.assertEqual(lookup_result, (True, None))

        # Test that a message string is specific to the lookup type.
        lookup_result = test_helper._GetCachedMessageString(
            "parameter", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 1, None
        )
        self.assertEqual(lookup_result, (False, None))

        test_helper._CacheMessageString(
            "parameter", self._PROVIDER_IDENTIFIER, None, 1, None, "parameter"
        )

        lookup_result = test_helper._GetCachedMessageString(
            "parameter", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 1, None
        )
        self.assertEqual(lookup_result, (True, "parameter"))

        lookup_result = test_helper._GetCachedMessageString(
            "message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 1, None
        )
        self.assertEqual(lookup_result, (True, "test"))

        # Test that a lookup without a message string is specific to the lookup
        # type and the combination of provider identifier and log source.
        lookup_result = test_helper._GetCachedMessageString(
            "parameter", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 2, None
        )
        self.assertEqual(lookup_result, (False, None))

        lookup_result = test_helper._GetCachedMessageString(
            "message", self._PROVIDER_IDENTIFIER, None, 2, None
        )
        self.assertEqual(lookup_result, (False, None))

        # Test that a lookup without a message string does not shadow a message
        # string cached for the provider identifier or log source.
        test_helper._CacheMessageString(
            "message", self._PROVIDER_IDENTIFIER, None, 2, None, "test"
        )

        lookup_result = test_helper._GetCachedMessageString(
            "message", self._PROVIDER_IDENTIFIER, self._LOG_SOURCE, 2, None
        )
        self.assertEqual(lookup_result, (True, "test"))

    def testGetWinevtRcDatabaseMessageString(self):
        """Tests the _GetWinevtRcDatabaseMessageString function."""
        database_path = self._GetTestFilePath(["winevt-rc.db"])
        self._SkipIfPathNotExists(database_path)

        test_helper = winevt_rc.WinevtResourcesHelper(
            None, shared_test_lib.TEST_DATA_PATH, 0x00000409
        )
        message_string = test_helper._GetWinevtRcDatabaseMessageString(
            "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
            "Microsoft-Windows-Dhcp-Client",
            0xB00003ED,
            None,
        )
        expected_message_string = (
            "Your computer has detected that the IP address {0:s} for the Network "
            "Card with network address {2:s} is already in use on the network. "
            "Your computer will automatically attempt to obtain a different "
            "address."
        )
        self.assertEqual(message_string, expected_message_string)

    def testGetWinevtRcDatabaseParameterMessageString(self):
        """Tests the _GetWinevtRcDatabaseParameterMessageString function."""
        database_path = self._GetTestFilePath(["winevt-rc.db"])
        self._SkipIfPathNotExists(database_path)

        test_helper = winevt_rc.WinevtResourcesHelper(
            None, shared_test_lib.TEST_DATA_PATH, 0x00000409
        )
        message_string = test_helper._GetWinevtRcDatabaseParameterMessageString(
            "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
            "Microsoft-Windows-Dhcp-Client",
            0x00001712,
        )
        self.assertEqual(message_string, "No network adapters are available.")

    def testGetMessageString(self):
        """Tests the GetMessageString function."""
        database_path = self._GetTestFilePath(["winevt-rc.db"])
        self._SkipIfPathNotExists(database_path)

        test_helper = winevt_rc.WinevtResourcesHelper(
            None, shared_test_lib.TEST_DATA_PATH, 0x00000409
        )
        message_string = test_helper.GetMessageString(
            "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
            "Microsoft-Windows-Dhcp-Client",
            0xB00003ED,
            None,
        )
        self.assertIsNotNone(message_string)
        self.assertEqual(len(test_helper._message_string_cache), 2)

        # Test that a lookup without a message string is cached.
        for _ in range(2):
            message_string = test_helper.GetMessageString(
                "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
                "Microsoft-Windows-Dhcp-Client",
                0xFFFFFFFF,
                None,
            )
            self.assertIsNone(message_string)

        self.assertEqual(len(test_helper._message_string_cache), 3)
        self.assertIn(
            (
                "message",
                "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
                "Microsoft-Windows-Dhcp-Client",
                0xFFFFFFFF,
                None,
            ),
            test_helper._message_string_cache,
        )

    def testGetMessageStringWithCachesProfiler(self):
        """Tests the GetMessageString function with a caches profiler."""
        database_path = self._GetTestFilePath(["winevt-rc.db"])
        self._SkipIfPathNotExists(database_path)

        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            caches_profiler = profilers.CachesProfiler("test", profiling_configuration)
            caches_profiler.Start()

            test_helper = winevt_rc.WinevtResourcesHelper(
                None,
                shared_test_lib.TEST_DATA_PATH,
                0x00000409,
                caches_profiler=caches_profiler,
            )
            for message_identifier in (0xB00003ED, 0xB00003ED, 0xFFFFFFFF, 0xFFFFFFFF):
                test_helper.GetMessageString(
                    "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
                    "Microsoft-Windows-Dhcp-Client",
                    message_identifier,
                    None,
                )

            caches_profiler.Stop()

            sample_file_path = os.path.join(temp_directory, "caches-test.csv.gz")
            with gzip.open(sample_file_path, "rt", encoding="utf-8") as file_object:
                lines = file_object.read().splitlines()

        samples = [line.split("\t")[1:] for line in lines[1:]]
        self.assertEqual(
            samples,
            [["winevt_message_strings", "2", "2"]],
        )

    def testGetParameterString(self):
        """Tests the GetParameterString function."""
        database_path = self._GetTestFilePath(["winevt-rc.db"])
        self._SkipIfPathNotExists(database_path)

        test_helper = winevt_rc.WinevtResourcesHelper(
            None, shared_test_lib.TEST_DATA_PATH, 0x00000409
        )
        message_string = test_helper.GetParameterString(
            "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
            "Microsoft-Windows-Dhcp-Client",
            0x00001712,
        )
        self.assertEqual(message_string, "No network adapters are available.")
        self.assertEqual(len(test_helper._message_string_cache), 2)

        # Test that a lookup without a parameter string is cached.
        for _ in range(2):
            message_string = test_helper.GetParameterString(
                "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
                "Microsoft-Windows-Dhcp-Client",
                0xFFFFFFFF,
            )
            self.assertIsNone(message_string)

        self.assertEqual(len(test_helper._message_string_cache), 3)

        # Test that a missing parameter string does not affect a message string
        # lookup with the same identifier.
        test_helper.GetMessageString(
            "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
            "Microsoft-Windows-Dhcp-Client",
            0xFFFFFFFF,
            None,
        )
        self.assertEqual(len(test_helper._message_string_cache), 4)

        # Test cached message and parameter string retrieval.
        cached_message = test_helper.GetMessageString(
            "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
            "Microsoft-Windows-Dhcp-Client",
            0xB00003ED,
            None,
        )
        self.assertIsNotNone(cached_message)
        cached_message_again = test_helper.GetMessageString(
            "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
            "Microsoft-Windows-Dhcp-Client",
            0xB00003ED,
            None,
        )
        self.assertEqual(cached_message_again, cached_message)

        cached_param = test_helper.GetParameterString(
            "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
            "Microsoft-Windows-Dhcp-Client",
            0x00001712,
        )
        self.assertEqual(cached_param, "No network adapters are available.")

        # Lookup via winevtrc_message_string_mapping in winevt-rc.db.
        mapped_message = test_helper.GetMessageString(
            "{b98f0db6-26e2-4a66-89fc-32a9a6a9af61}",
            "Microsoft-Windows-API-Tracing",
            1,
            0,
        )
        self.assertIsNotNone(mapped_message)

    def testGetParameterStringWithCachesProfiler(self):
        """Tests the GetParameterString function with a caches profiler."""
        database_path = self._GetTestFilePath(["winevt-rc.db"])
        self._SkipIfPathNotExists(database_path)

        profiling_configuration = configurations.ProfilingConfiguration()

        with shared_test_lib.TempDirectory() as temp_directory:
            profiling_configuration.directory = temp_directory

            caches_profiler = profilers.CachesProfiler("test", profiling_configuration)
            caches_profiler.Start()

            test_helper = winevt_rc.WinevtResourcesHelper(
                None,
                shared_test_lib.TEST_DATA_PATH,
                0x00000409,
                caches_profiler=caches_profiler,
            )
            for message_identifier in (0x00001712, 0xFFFFFFFF) * 3:
                test_helper.GetParameterString(
                    "{15a7a4f8-0072-4eab-abad-f98a4d666aed}",
                    "Microsoft-Windows-Dhcp-Client",
                    message_identifier,
                )

            caches_profiler.Stop()

            sample_file_path = os.path.join(temp_directory, "caches-test.csv.gz")
            with gzip.open(sample_file_path, "rt", encoding="utf-8") as file_object:
                lines = file_object.read().splitlines()

        samples = [line.split("\t")[1:] for line in lines[1:]]
        self.assertEqual(
            samples,
            [["winevt_message_strings", "4", "2"]],
        )

    def testCacheEvictionAndVersionLookup(self):
        """Tests cache eviction, event_version keys, and log_source lookup."""
        test_helper = TestWinevtResourcesHelper(None, None, 0x0409)
        test_helper._CacheMessageString("message", "{guid1}", "Source1", 1, 2, "msg1")
        test_helper._CacheMessageString("message", "{guid2}", "Source2", 3, 4, "msg2")

        self.assertEqual(len(test_helper._message_string_cache), 2)
        self.assertEqual(
            test_helper._GetCachedMessageString("message", "{guid1}", None, 1, 2),
            (False, None),
        )

        # Lookup via provider_identifier with event_version.
        self.assertEqual(
            test_helper._GetCachedMessageString("message", "{guid2}", None, 3, 4),
            (True, "msg2"),
        )
        # Lookup via log_source with event_version.
        self.assertEqual(
            test_helper._GetCachedMessageString("message", None, "Source2", 3, 4),
            (True, "msg2"),
        )
        # Lookup with another event_version.
        self.assertEqual(
            test_helper._GetCachedMessageString("message", "{guid2}", "Source2", 3, 5),
            (False, None),
        )

        # Lookups without a message string count towards the same limit.
        test_helper._CacheMessageString("message", "{g1}", "s1", 1, None, None)
        test_helper._CacheMessageString("message", "{g2}", "s2", 2, None, None)
        self.assertEqual(
            list(test_helper._message_string_cache.keys()),
            [("message", "{g2}", "s2", 2, None), ("message", "{g1}", "s1", 1, None)],
        )

    def testWinevtRcDatabaseErrorPaths(self):
        """Tests database reader error paths and missing provider/files."""
        with shared_test_lib.TempDirectory() as temp_directory:
            # Missing database file returns None.
            test_helper = winevt_rc.WinevtResourcesHelper(None, temp_directory, 0x0409)
            self.assertIsNone(test_helper._GetWinevtRcDatabaseReader())
            self.assertIsNone(
                test_helper._GetWinevtRcDatabaseMessageString("{g}", "Src", 1, None)
            )
            self.assertIsNone(
                test_helper._GetWinevtRcDatabaseParameterMessageString("{g}", "Src", 1)
            )

            # Empty SQLite database without metadata raises OSError in Open().
            corrupt_path = os.path.join(temp_directory, "winevt-rc.db")
            connection = sqlite3.connect(corrupt_path)
            connection.execute("CREATE TABLE other (value TEXT)")
            connection.commit()
            connection.close()

            test_helper = winevt_rc.WinevtResourcesHelper(None, temp_directory, 0x0409)
            self.assertIsNone(test_helper._GetWinevtRcDatabaseReader())

        # Test unknown provider and provider with no matching message files.
        database_path = self._GetTestFilePath(["winevt-rc.db"])
        self._SkipIfPathNotExists(database_path)

        test_helper = winevt_rc.WinevtResourcesHelper(
            None, shared_test_lib.TEST_DATA_PATH, 0x0409
        )
        self.assertIsNone(
            test_helper._GetWinevtRcDatabaseMessageString(
                "{00000000-0000-0000-0000-000000000000}", "NoSuchSource", 1, None
            )
        )
        self.assertIsNone(
            test_helper._GetWinevtRcDatabaseParameterMessageString(
                "{00000000-0000-0000-0000-000000000000}", "NoSuchSource", 1
            )
        )

        # Inject a provider whose message files do not exist in the DB.
        empty_provider = winevt_rc.WinevtResourcesEventLogProvider()
        empty_provider.identifier = "{empty-provider}"
        empty_provider.event_message_files = {"C:\\Windows\\System32\\missing.dll"}
        empty_provider.parameter_message_files = set()
        test_helper._windows_eventlog_providers["{empty-provider}"] = empty_provider

        with self.assertLogs("output", level="WARNING"):
            self.assertIsNone(
                test_helper._GetWinevtRcDatabaseMessageString(
                    "{empty-provider}", "EmptySource", 1, None
                )
            )

        # Clear default parameter message files so parameter lookup also finds none.
        setattr(test_helper, "_DEFAULT_PARAMETER_MESSAGE_FILES", ())
        try:
            with self.assertLogs("output", level="WARNING"):
                self.assertIsNone(
                    test_helper._GetWinevtRcDatabaseParameterMessageString(
                        "{empty-provider}", "EmptySource", 1
                    )
                )
        finally:
            delattr(test_helper, "_DEFAULT_PARAMETER_MESSAGE_FILES")

    def testGetMessageStringsWithMessageTableNoneEntry(self):
        """Tests _GetMessageStringsWithMessageTable skipping None entries."""
        test_helper = winevt_rc.WinevtResourcesHelper(None, None, 0x0409)
        fake_reader = _FakeStorageReader({"winevtrc_message_table": [None]})
        result = test_helper._GetMessageStringsWithMessageTable(
            fake_reader, ["winevtrc_message_file.1"], 100
        )
        self.assertEqual(result, [])

    def testStorageReaderLookups(self):
        """Tests event and parameter message lookups backed by a storage reader."""
        env_var = artifacts.EnvironmentVariableArtifact(
            case_sensitive=False, name="SystemRoot", value="C:\\Windows"
        )
        provider = artifacts.WindowsEventLogProviderArtifact(
            event_message_files=["%SystemRoot%\\System32\\test.dll"],
            identifier="{11111111-1111-1111-1111-111111111111}",
            log_source="TestSource",
            parameter_message_files=["%SystemRoot%\\System32\\param.dll"],
        )
        fallback_provider = artifacts.WindowsEventLogProviderArtifact(
            event_message_files=["%SystemRoot%\\System32\\test.dll"],
            identifier="{22222222-2222-2222-2222-222222222222}",
            log_source="FallbackSource",
        )
        no_files_provider = artifacts.WindowsEventLogProviderArtifact(
            event_message_files=["%SystemRoot%\\System32\\missing.dll"],
            identifier="{33333333-3333-3333-3333-333333333333}",
            log_source="NoFilesSource",
            parameter_message_files=["%SystemRoot%\\System32\\missing.dll"],
        )

        msg_file = artifacts.WindowsEventLogMessageFileArtifact(
            path="C:\\Windows\\System32\\test.dll"
        )
        msg_file.SetIdentifier(
            containers_interface.AttributeContainerIdentifier(
                name="windows_eventlog_message_file", sequence_number=1
            )
        )
        mui_file = artifacts.WindowsEventLogMessageFileArtifact(
            path="C:\\Windows\\System32\\en-us\\test.dll.mui"
        )
        mui_file.SetIdentifier(
            containers_interface.AttributeContainerIdentifier(
                name="windows_eventlog_message_file", sequence_number=2
            )
        )
        param_file = artifacts.WindowsEventLogMessageFileArtifact(
            path="C:\\Windows\\System32\\param.dll"
        )
        param_file.SetIdentifier(
            containers_interface.AttributeContainerIdentifier(
                name="windows_eventlog_message_file", sequence_number=3
            )
        )

        msg_table = artifacts.WindowsEventLogMessageTableArtifact(
            language_identifier=0x0409
        )
        msg_table.SetMessageFileIdentifier(msg_file.GetIdentifier())
        setattr(msg_table, "GetIdentifier", lambda: "windows_eventlog_message_table.1")

        param_table = artifacts.WindowsEventLogMessageTableArtifact(
            language_identifier=0x0409
        )
        param_table.SetMessageFileIdentifier(param_file.GetIdentifier())
        setattr(
            param_table, "GetIdentifier", lambda: "windows_eventlog_message_table.2"
        )

        msg_string = artifacts.WindowsEventLogMessageStringArtifact(
            message_identifier=200, string="Mapped event message"
        )
        msg_string.SetMessageTableIdentifier(
            containers_interface.AttributeContainerIdentifier(
                name="windows_eventlog_message_table", sequence_number=1
            )
        )
        param_string = artifacts.WindowsEventLogMessageStringArtifact(
            message_identifier=300, string="Param message"
        )
        param_string.SetMessageTableIdentifier(
            containers_interface.AttributeContainerIdentifier(
                name="windows_eventlog_message_table", sequence_number=2
            )
        )

        wevt_event = artifacts.WindowsWevtTemplateEvent(
            identifier=100,
            message_identifier=200,
            provider_identifier="{11111111-1111-1111-1111-111111111111}",
            version=1,
        )

        storage_reader = _FakeStorageReader(
            {
                "environment_variable": [env_var],
                "windows_eventlog_provider": [
                    provider,
                    fallback_provider,
                    no_files_provider,
                ],
                "windows_eventlog_message_file": [msg_file, mui_file, param_file],
                "windows_eventlog_message_table": [msg_table, param_table],
                "windows_eventlog_message_string": [msg_string, param_string],
                "windows_wevt_template_event": [wevt_event],
            }
        )

        test_helper = winevt_rc.WinevtResourcesHelper(storage_reader, None, 0x0409)
        self.assertIs(test_helper._storage_reader, storage_reader)

        # Event message lookup with WEVT template mapping + .mui file discovery.
        message = test_helper.GetMessageString(
            "{11111111-1111-1111-1111-111111111111}", "TestSource", 100, 1
        )
        self.assertEqual(message, "Mapped event message")

        # Lookup via log_source fallback (provider_identifier is None).
        message = test_helper.GetMessageString(None, "TestSource", 200, None)
        self.assertEqual(message, "Mapped event message")

        # Parameter message lookup with explicit parameter_message_files.
        param = test_helper.GetParameterString(
            "{11111111-1111-1111-1111-111111111111}", "TestSource", 300
        )
        self.assertEqual(param, "Param message")

        # Parameter message lookup falling back to event_message_files + defaults.
        param_fallback = test_helper.GetParameterString(
            "{22222222-2222-2222-2222-222222222222}", "FallbackSource", 200
        )
        self.assertEqual(param_fallback, "Mapped event message")

        # Unknown provider returns None for both event and parameter lookups.
        self.assertIsNone(test_helper.GetMessageString("{unknown}", "Unknown", 1, None))
        self.assertIsNone(test_helper.GetParameterString("{unknown}", "Unknown", 1))

        # Provider with no matching message files logs warning and returns None.
        with self.assertLogs("output", level="WARNING"):
            self.assertIsNone(
                test_helper.GetMessageString(
                    "{33333333-3333-3333-3333-333333333333}",
                    "NoFilesSource",
                    1,
                    None,
                )
            )
        with self.assertLogs("output", level="WARNING"):
            self.assertIsNone(
                test_helper.GetParameterString(
                    "{33333333-3333-3333-3333-333333333333}",
                    "NoFilesSource",
                    1,
                )
            )

        # Provider with matching message file but missing message/param string.
        with self.assertLogs("output", level="WARNING"):
            self.assertIsNone(
                test_helper.GetMessageString(
                    "{11111111-1111-1111-1111-111111111111}", "TestSource", 999, None
                )
            )
        with self.assertLogs("output", level="WARNING"):
            self.assertIsNone(
                test_helper.GetParameterString(
                    "{11111111-1111-1111-1111-111111111111}", "TestSource", 999
                )
            )

        # Parameter lookup on a fresh helper initializes caches via
        # _ReadParameterMessageString.
        fresh_helper = winevt_rc.WinevtResourcesHelper(storage_reader, None, 0x0409)
        self.assertEqual(
            fresh_helper.GetParameterString(
                "{11111111-1111-1111-1111-111111111111}", "TestSource", 300
            ),
            "Param message",
        )

        # Storage reader without windows_eventlog_message_string leaves
        # _storage_reader unset so winevt-rc.db fallback can still be used.
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()
        try:
            storage_writer.AddAttributeContainer(provider)
            helper_no_strings = winevt_rc.WinevtResourcesHelper(
                storage_writer, None, 0x0409
            )
            self.assertIsNone(helper_no_strings._storage_reader)
            self.assertIsNone(
                helper_no_strings.GetMessageString(
                    "{11111111-1111-1111-1111-111111111111}", "TestSource", 100, None
                )
            )
            self.assertIsNone(
                helper_no_strings.GetParameterString(
                    "{11111111-1111-1111-1111-111111111111}", "TestSource", 100
                )
            )
        finally:
            storage_writer.Close()


if __name__ == "__main__":
    unittest.main()
