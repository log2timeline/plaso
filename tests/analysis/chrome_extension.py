#!/usr/bin/env python3
"""Tests for the Chrome extension analysis plugin."""

import collections
import os
import types
import unittest

import requests

from plaso.analysis import chrome_extension
from plaso.containers import artifacts
from plaso.containers import reports
from plaso.lib import definitions

from tests import test_lib as shared_test_lib
from tests.analysis import test_lib


class MockChromeExtensionPlugin(chrome_extension.ChromeExtensionPlugin):
    """Chrome extension analysis plugin used for testing."""

    NAME = "chrome_extension_test"

    def _GetChromeWebStorePage(self, extension_identifier):
        """Retrieves the page for the extension from the Chrome store website.

        Args:
          extension_identifier (str): Chrome extension identifier.

        Returns:
          str: page content or None if not available.
        """
        chrome_web_store_file = shared_test_lib.GetTestFilePath(
            ["chrome_extensions", extension_identifier]
        )
        if not os.path.exists(chrome_web_store_file):
            return None

        with open(chrome_web_store_file, "rb") as file_object:
            page_content = file_object.read()

        return page_content.decode("utf-8")


class _StubChromeExtensionPlugin(chrome_extension.ChromeExtensionPlugin):
    """Chrome extension plugin with configurable page content for testing.

    Attributes:
      number_of_page_fetches (int): number of _GetChromeWebStorePage calls.
      page_content (str): page content returned by _GetChromeWebStorePage.
    """

    def __init__(self):
        """Initializes a stub Chrome extension plugin."""
        super().__init__()
        self.number_of_page_fetches = 0
        self.page_content = None

    # pylint: disable=unused-argument
    def _GetChromeWebStorePage(self, extension_identifier):
        """Retrieves the configured page content for testing.

        Args:
          extension_identifier (str): Chrome extension identifier.

        Returns:
          str: configured page content or None.
        """
        self.number_of_page_fetches += 1
        return self.page_content


class _NullTitleChromeExtensionPlugin(chrome_extension.ChromeExtensionPlugin):
    """Chrome extension plugin whose web store title lookup returns None."""

    # pylint: disable=unused-argument
    def _GetTitleFromChromeWebStore(self, extension_identifier):
        """Returns None for every extension title lookup.

        Args:
          extension_identifier (str): Chrome extension identifier.

        Returns:
          None: always returns None.
        """
        return None


class ChromeExtensionTest(test_lib.AnalysisPluginTestCase):
    """Tests for the Chrome extension analysis plugin."""

    # pylint: disable=protected-access

    _MACOS_PATHS = [
        "/Users/dude/Library/Application Data/Google/Chrome/Default/Extensions",
        (
            "/Users/dude/Library/Application Data/Google/Chrome/Default/Extensions/"
            "apdfllckaahabafndbhieahigkjlhalf"
        ),
        "/private/var/log/system.log",
        "/Users/frank/Library/Application Data/Google/Chrome/Default",
        "/Users/hans/Library/Application Data/Google/Chrome/Default",
        (
            "/Users/frank/Library/Application Data/Google/Chrome/Default/"
            "Extensions/pjkljhegncpnkpknbcohdijeoejaedia"
        ),
        "/Users/frank/Library/Application Data/Google/Chrome/Default/Extensions",
    ]

    _MACOS_TEST_EVENTS = [
        {
            "_parser_chain": "filestat",
            "data_type": "fs:stat",
            "filename": path,
            "timestamp": "2015-01-01 17:00:00",
            "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
        }
        for path in _MACOS_PATHS
    ]

    _WINDOWS_PATHS = [
        "C:\\Users\\Dude\\SomeFolder\\Chrome\\Default\\Extensions",
        (
            "C:\\Users\\Dude\\SomeNoneStandardFolder\\Chrome\\Default\\Extensions\\"
            "hmjkmjkepdijhoojdojkdfohbdgmmhki"
        ),
        (
            "C:\\Users\\frank\\AppData\\Local\\Google\\Chrome\\Extensions\\"
            "blpcfgokakmgnkcojhhkbfbldkacnbeo"
        ),
        "C:\\Users\\frank\\AppData\\Local\\Google\\Chrome\\Extensions",
        (
            "C:\\Users\\frank\\AppData\\Local\\Google\\Chrome\\Extensions\\"
            "icppfcnhkcmnfdhfhphakoifcfokfdhg"
        ),
        "C:\\Windows\\System32",
        "C:\\Stuff/with path separator\\Folder",
    ]

    _WINDOWS_TEST_EVENTS = [
        {
            "_parser_chain": "filestat",
            "data_type": "fs:stat",
            "filename": path,
            "timestamp": "2015-01-01 17:00:00",
            "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
        }
        for path in _WINDOWS_PATHS
    ]

    def testGetPathSegmentSeparator(self):
        """Tests the _GetPathSegmentSeparator function."""
        test_file_path = self._GetTestFilePath(["chrome_extensions"])
        self._SkipIfPathNotExists(test_file_path)

        plugin = MockChromeExtensionPlugin()

        for path in self._MACOS_PATHS:
            path_segment_separator = plugin._GetPathSegmentSeparator(path)
            self.assertEqual(path_segment_separator, "/")

        for path in self._WINDOWS_PATHS:
            path_segment_separator = plugin._GetPathSegmentSeparator(path)
            self.assertEqual(path_segment_separator, "\\")

        # Relative paths without leading slash or drive prefix.
        self.assertEqual(plugin._GetPathSegmentSeparator("a\\b\\c/d"), "\\")
        self.assertEqual(plugin._GetPathSegmentSeparator("a/b/c\\d"), "/")
        self.assertEqual(plugin._GetPathSegmentSeparator("plain"), "/")

    def testGetChromeWebStorePage(self):
        """Tests the _GetChromeWebStorePage function."""
        plugin = chrome_extension.ChromeExtensionPlugin()

        fake_response = types.SimpleNamespace(
            raise_for_status=lambda: None,
            text="<title>Chrome Web Store - Test Extension</title>",
        )
        get_calls = []

        def _FakeGet(url, **kwargs):
            get_calls.append((url, kwargs))
            return fake_response

        def _RaiseConnectionError(unused_url, **unused_kwargs):
            raise requests.ConnectionError("offline")

        def _RaiseHTTPError(unused_url, **unused_kwargs):
            raise requests.HTTPError("404")

        original_get = requests.get
        try:
            requests.get = _FakeGet
            page = plugin._GetChromeWebStorePage("abcdefghijklmnop")
            self.assertEqual(page, "<title>Chrome Web Store - Test Extension</title>")
            self.assertEqual(len(get_calls), 1)

            requests.get = _RaiseConnectionError
            with self.assertLogs("analysis", level="WARNING"):
                page = plugin._GetChromeWebStorePage("abcdefghijklmnop")
            self.assertIsNone(page)

            requests.get = _RaiseHTTPError
            with self.assertLogs("analysis", level="WARNING"):
                page = plugin._GetChromeWebStorePage("abcdefghijklmnop")
            self.assertIsNone(page)
        finally:
            requests.get = original_get

    def testGetTitleFromChromeWebStore(self):
        """Tests the _GetTitleFromChromeWebStore function."""
        plugin = _StubChromeExtensionPlugin()

        # Prefix format: "Chrome Web Store - <name>".
        plugin.page_content = (
            "<html><title>Chrome Web Store - My Ext</title></html>\nbody"
        )
        title = plugin._GetTitleFromChromeWebStore("ext_prefix")
        self.assertEqual(title, "My Ext")
        # Second call uses cached value without fetching again.
        cached_title = plugin._GetTitleFromChromeWebStore("ext_prefix")
        self.assertEqual(cached_title, "My Ext")
        self.assertEqual(plugin.number_of_page_fetches, 1)

        # Suffix format: "<name> - Chrome Web Store".
        plugin.page_content = (
            "<html><title>Another Ext - Chrome Web Store</title></html>"
        )
        self.assertEqual(
            plugin._GetTitleFromChromeWebStore("ext_suffix"), "Another Ext"
        )

        # No page content returned (and failure is cached so it is not fetched
        # again on subsequent events for the same extension).
        plugin.page_content = None
        fetches_before = plugin.number_of_page_fetches
        with self.assertLogs("analysis", level="WARNING"):
            self.assertIsNone(plugin._GetTitleFromChromeWebStore("ext_missing"))
        self.assertIsNone(plugin._GetTitleFromChromeWebStore("ext_missing"))
        self.assertEqual(plugin.number_of_page_fetches, fetches_before + 1)
        self.assertIn("ext_missing", plugin._extensions)
        self.assertIsNone(plugin._extensions["ext_missing"])

        # Page content without a matching title format.
        plugin.page_content = "<html><title>Unrecognized</title></html>"
        self.assertIsNone(plugin._GetTitleFromChromeWebStore("ext_unknown"))
        self.assertIn("ext_unknown", plugin._extensions)
        self.assertIsNone(plugin._extensions["ext_unknown"])

    def testExamineEventEdgeCases(self):
        """Tests ExamineEvent with unsupported types, missing fields, and unknowns."""
        plugin = _NullTitleChromeExtensionPlugin()

        valid_id_1 = "a" * 32
        valid_id_2 = "b" * 32
        event_values_list = [
            # Unsupported data type.
            {
                "data_type": "test:event",
                "filename": f"/Users/dude/Chrome/Extensions/{valid_id_1:s}",
                "timestamp": "2015-01-01 17:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
            # Missing filename.
            {
                "data_type": "fs:stat",
                "timestamp": "2015-01-01 17:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
            # Non-extension filename must be ignored (no outbound web lookup).
            {
                "data_type": "fs:stat",
                "filename": "/chrome/extensions/not_an_extension_id",
                "timestamp": "2015-01-01 17:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
            # Short path without matching user account (<= 25 chars prefix)
            # and unknown title.
            {
                "data_type": "fs:stat",
                "filename": f"/chrome/extensions/{valid_id_1:s}",
                "timestamp": "2015-01-01 17:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
            # NTFS stat entry with long path without matching user account.
            {
                "data_type": "fs:stat:ntfs",
                "filename": (
                    f"/Users/unknown_user/Library/Chrome/Extensions/{valid_id_2:s}"
                ),
                "timestamp": "2015-01-01 17:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_UNKNOWN,
            },
        ]

        storage_writer = self._AnalyzeEvents(event_values_list, plugin)

        analysis_results = list(
            storage_writer.GetAttributeContainers("chrome_extension_analysis_result")
        )
        self.assertEqual(len(analysis_results), 2)
        results_by_id = {
            result.extension_identifier: (result.extension, result.username)
            for result in analysis_results
        }
        self.assertEqual(
            results_by_id[valid_id_1],
            (valid_id_1, "Not found (/chrome/extensions/aaaaaa...)"),
        )
        self.assertEqual(
            results_by_id[valid_id_2],
            (valid_id_2, "Not found (/Users/unknown_user/Libra...)"),
        )

    def testExamineEventAndCompileReportMacOSPaths(self):
        """Tests the ExamineEvent and CompileReport functions on MacOS paths."""
        test_file_path = self._GetTestFilePath(["chrome_extensions"])
        self._SkipIfPathNotExists(test_file_path)

        user_accounts = [
            artifacts.UserAccountArtifact(
                identifier="0", user_directory="/var/root", username="root"
            ),
            artifacts.UserAccountArtifact(
                identifier="1123", user_directory="/Users/dude", username="dude"
            ),
            artifacts.UserAccountArtifact(
                identifier="4052", user_directory="/Users/frank", username="frank"
            ),
            artifacts.UserAccountArtifact(
                identifier="4352", user_directory="/Users/hans", username="hans"
            ),
        ]

        plugin = MockChromeExtensionPlugin()
        storage_writer = self._AnalyzeEvents(
            self._MACOS_TEST_EVENTS, plugin, user_accounts=user_accounts
        )

        analysis_results = list(
            storage_writer.GetAttributeContainers("chrome_extension_analysis_result")
        )
        self.assertEqual(len(analysis_results), 2)

        analysis_result = analysis_results[0]
        self.assertEqual(analysis_result.extension, "Google Drive")
        self.assertEqual(
            analysis_result.extension_identifier, "apdfllckaahabafndbhieahigkjlhalf"
        )
        self.assertEqual(analysis_result.username, "dude")

        number_of_reports = storage_writer.GetNumberOfAttributeContainers(
            "analysis_report"
        )
        self.assertEqual(number_of_reports, 1)

        analysis_report = storage_writer.GetAttributeContainerByIndex(
            reports.AnalysisReport.CONTAINER_TYPE, 0
        )
        self.assertIsNotNone(analysis_report)

        self.assertEqual(analysis_report.plugin_name, "chrome_extension_test")

        expected_analysis_counter = collections.Counter({"dude": 1, "frank": 1})
        self.assertEqual(analysis_report.analysis_counter, expected_analysis_counter)

    def testExamineEventAndCompileReportWindowsPaths(self):
        """Tests the ExamineEvent and CompileReport functions on Windows paths."""
        test_file_path = self._GetTestFilePath(["chrome_extensions"])
        self._SkipIfPathNotExists(test_file_path)

        user_accounts = [
            artifacts.UserAccountArtifact(
                identifier="S-1",
                path_separator="\\",
                user_directory="C:\\Users\\dude",
                username="dude",
            ),
            artifacts.UserAccountArtifact(
                identifier="S-2",
                path_separator="\\",
                user_directory="C:\\Users\\frank",
                username="frank",
            ),
        ]

        plugin = MockChromeExtensionPlugin()
        storage_writer = self._AnalyzeEvents(
            self._WINDOWS_TEST_EVENTS, plugin, user_accounts=user_accounts
        )

        analysis_results = list(
            storage_writer.GetAttributeContainers("chrome_extension_analysis_result")
        )
        self.assertEqual(len(analysis_results), 3)

        analysis_result = analysis_results[0]
        self.assertEqual(analysis_result.extension, "Google Keep - notes and lists")
        self.assertEqual(
            analysis_result.extension_identifier, "hmjkmjkepdijhoojdojkdfohbdgmmhki"
        )
        self.assertEqual(analysis_result.username, "dude")

        number_of_reports = storage_writer.GetNumberOfAttributeContainers(
            "analysis_report"
        )
        self.assertEqual(number_of_reports, 1)

        analysis_report = storage_writer.GetAttributeContainerByIndex(
            reports.AnalysisReport.CONTAINER_TYPE, 0
        )
        self.assertIsNotNone(analysis_report)

        self.assertEqual(analysis_report.plugin_name, "chrome_extension_test")

        expected_analysis_counter = collections.Counter({"dude": 1, "frank": 2})
        self.assertEqual(analysis_report.analysis_counter, expected_analysis_counter)


if __name__ == "__main__":
    unittest.main()
