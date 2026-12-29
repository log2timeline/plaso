#!/usr/bin/env python3
"""Tests for the browser search analysis plugin."""

import collections
import re
import unittest

from plaso.analysis import browser_search
from plaso.containers import reports
from plaso.lib import definitions
from plaso.parsers import sqlite

from tests.analysis import test_lib


class BrowserSearchAnalysisTest(test_lib.AnalysisPluginTestCase):
    """Tests for the browser search analysis plugin."""

    def testExamineEventAndCompileReport(self):
        """Tests the ExamineEvent and CompileReport functions."""
        parser = sqlite.SQLiteParser()
        plugin = browser_search.BrowserSearchPlugin()

        storage_writer = self._ParseAndAnalyzeFile(
            ["chrome", "History"], parser, plugin
        )
        analysis_results = list(
            storage_writer.GetAttributeContainers("browser_search_analysis_result")
        )
        self.assertEqual(len(analysis_results), 4)

        analysis_result = analysis_results[2]
        self.assertEqual(analysis_result.search_engine, "Google Search")
        self.assertEqual(analysis_result.search_term, "really really funny cats")
        self.assertEqual(analysis_result.number_of_queries, 1)

        number_of_reports = storage_writer.GetNumberOfAttributeContainers(
            "analysis_report"
        )
        self.assertEqual(number_of_reports, 1)

        analysis_report = storage_writer.GetAttributeContainerByIndex(
            reports.AnalysisReport.CONTAINER_TYPE, 0
        )
        self.assertIsNotNone(analysis_report)

        self.assertEqual(analysis_report.plugin_name, "browser_search")

        expected_analysis_counter = collections.Counter(
            {
                "Google Search:funny cats": 1,
                "Google Search:funnycats.exe": 1,
                "Google Search:java plugin": 1,
                "Google Search:really really funny cats": 1,
            }
        )
        self.assertEqual(analysis_report.analysis_counter, expected_analysis_counter)

    def testGoogleSearchFilterExtractsNormalQuery(self):
        """Tests that a regular Google search URL still extracts its term."""
        plugin = browser_search.BrowserSearchPlugin()

        event_values_list = [
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://www.google.com/search?q=really+really+funny+cats",
            }
        ]

        storage_writer = self._AnalyzeEvents(event_values_list, plugin)

        analysis_results = list(
            storage_writer.GetAttributeContainers("browser_search_analysis_result")
        )
        self.assertEqual(len(analysis_results), 1)

        analysis_result = analysis_results[0]
        self.assertEqual(analysis_result.search_engine, "Google Search")
        self.assertEqual(analysis_result.search_term, "really really funny cats")
        self.assertEqual(analysis_result.number_of_queries, 1)

    def testGoogleSearchFilterExtractsLongQuery(self):
        """Tests that a Google search URL with a long query extracts its term."""
        plugin = browser_search.BrowserSearchPlugin()

        search_term = " ".join(["cat"] * 5000)
        query_value = "+".join(["cat"] * 5000)

        event_values_list = [
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://www.google.co.uk:443/search?q=" + query_value,
            }
        ]

        storage_writer = self._AnalyzeEvents(event_values_list, plugin)

        analysis_results = list(
            storage_writer.GetAttributeContainers("browser_search_analysis_result")
        )
        self.assertEqual(len(analysis_results), 1)

        analysis_result = analysis_results[0]
        self.assertEqual(analysis_result.search_engine, "Google Search")
        self.assertEqual(analysis_result.search_term, search_term)
        self.assertEqual(analysis_result.number_of_queries, 1)

    def testExtractSearchQueries(self):
        """Tests search query extraction methods across supported search engines."""
        # pylint: disable=protected-access
        plugin = browser_search.BrowserSearchPlugin()

        # DuckDuckGo
        self.assertIsNone(
            plugin._ExtractQueryStringValue("https://duckduckgo.com/", "q")
        )
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://duckduckgo.com/?q=funny+cats&t=h_", "q"
            ),
            "funny cats",
        )
        self.assertIsNone(
            plugin._ExtractQueryStringValue("https://duckduckgo.com/?q= &t=h_", "q")
        )
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://duckduckgo.com/?q=&q=funny+cats", "q"
            ),
            "funny cats",
        )

        # GMail
        self.assertIsNone(
            plugin._ExtractGMailSearchQuery("https://mail.google.com/mail/u/0/#inbox")
        )
        self.assertEqual(
            plugin._ExtractGMailSearchQuery(
                "https://mail.google.com/mail/u/0/#search/funny+cats/123?zx=1"
            ),
            "funny cats",
        )

        # Google Docs
        self.assertIsNone(
            plugin._ExtractQueryStringValue(
                "https://docs.google.com/document/u/0/", "q"
            )
        )
        self.assertIsNone(
            plugin._ExtractQueryStringValue(
                "https://docs.google.com/document/u/0/?q=", "q"
            )
        )
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://docs.google.com/document/u/0/?q=funny+cats&usp=docs", "q"
            ),
            "funny cats",
        )

        # Google Search
        self.assertIsNone(
            plugin._ExtractSearchQueryStringValue("https://www.google.com/search", "q")
        )
        self.assertIsNone(
            plugin._ExtractSearchQueryStringValue(
                "https://www.google.com/search?q=", "q"
            )
        )
        self.assertEqual(
            plugin._ExtractSearchQueryStringValue(
                "https://www.google.com/search?oq=draft&q=actual+query", "q"
            ),
            "actual query",
        )
        self.assertEqual(
            plugin._ExtractSearchQueryStringValue(
                "https://www.google.com/search?client=firefox-b-d&oq=&q=funny+cats", "q"
            ),
            "funny cats",
        )

        # Yahoo
        self.assertIsNone(
            plugin._ExtractQueryStringValue("https://search.yahoo.com/search", "p")
        )
        self.assertIsNone(
            plugin._ExtractQueryStringValue(
                "https://search.yahoo.com/search?p=&fr=1", "p"
            )
        )
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://search.yahoo.com/search?p=funny+cats&fr=yfp", "p"
            ),
            "funny cats",
        )
        self.assertIsNone(
            plugin._ExtractQueryStringValue(
                "https://search.yahoo.com/search?p= &fr=1", "p"
            )
        )
        self.assertIsNone(
            plugin._ExtractQueryStringValue(
                "https://search.yahoo.com/search?top=1&fr=1", "p"
            )
        )
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://search.yahoo.com/search?top=1&p=actual+query", "p"
            ),
            "actual query",
        )
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://search.yahoo.com/search;?p=funny+cats", "p"
            ),
            "funny cats",
        )

        # Yandex
        self.assertIsNone(
            plugin._ExtractQueryStringValue("https://www.yandex.com/search/", "text")
        )
        self.assertIsNone(
            plugin._ExtractQueryStringValue(
                "https://www.yandex.com/search/?text=&lr=1", "text"
            )
        )
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://www.yandex.com/search/?text=funny+cats&lr=1", "text"
            ),
            "funny cats",
        )
        self.assertIsNone(
            plugin._ExtractQueryStringValue(
                "https://www.yandex.com/search/?text= &lr=1", "text"
            )
        )
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://www.yandex.com/search/?oldtext=draft&text=actual+query", "text"
            ),
            "actual query",
        )

        # YouTube
        self.assertIsNone(
            plugin._ExtractYouTubeSearchQuery("https://www.youtube.com/watch?v=cats")
        )
        self.assertIsNone(
            plugin._ExtractYouTubeSearchQuery(
                "https://www.youtube.com/results?search_query= &sp=1"
            )
        )
        self.assertEqual(
            plugin._ExtractYouTubeSearchQuery(
                "https://www.youtube.com/results?search_query=funny+cats&sp=1"
            ),
            "funny cats",
        )
        self.assertEqual(
            plugin._ExtractYouTubeSearchQuery(
                "https://www.youtube.com/search?oq=draft&q=actual+query"
            ),
            "actual query",
        )

        # Bing / generic URL
        self.assertIsNone(
            plugin._ExtractSearchQueryStringValue("https://www.bing.com/search", "q")
        )
        self.assertEqual(
            plugin._ExtractSearchQueryStringValue(
                "https://www.bing.com/search?q=funny+cats&form=QBLH", "q"
            ),
            "funny cats",
        )

    def testExamineEventEdgeCases(self):
        """Tests ExamineEvent with unsupported events, missing URLs, and warnings."""
        plugin = browser_search.BrowserSearchPlugin()

        event_values_list = [
            # Unsupported data type.
            {
                "data_type": "fs:stat",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://www.google.com/search?q=ignored",
            },
            # Supported data type without URL.
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
            },
            # Matching URL without extractable query produces warning.
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://duckduckgo.com/",
            },
            # Various supported search engines.
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://www.bing.com/search?q=bing+test",
            },
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://search.yahoo.com/search?p=yahoo+test",
            },
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://www.yandex.com/search/?text=yandex+test",
            },
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://mail.google.com/mail/u/0/#search/gmail+test",
            },
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://docs.google.com/document/u/0/?q=docs+test",
            },
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://www.youtube.com/search?q=youtube+test",
            },
        ]

        storage_writer = self._AnalyzeEvents(event_values_list, plugin)

        analysis_results = list(
            storage_writer.GetAttributeContainers("browser_search_analysis_result")
        )
        results_by_engine = {
            result.search_engine: result.search_term for result in analysis_results
        }
        self.assertEqual(
            results_by_engine,
            {
                "Bing": "bing test",
                "GMail": "gmail test",
                "Google Docs": "docs test",
                "Yahoo": "yahoo test",
                "Yandex": "yandex test",
                "Youtube": "youtube test",
            },
        )
        warnings = list(storage_writer.GetAttributeContainers("analysis_warning"))
        self.assertEqual(len(warnings), 1)
        self.assertIn("Unable to determine search query", warnings[0].message)

    def testExamineEventMissingCallbackAndDecodeError(self):
        """Tests missing callback warning and unquote TypeError handling."""

        class _BrokenCallbackBrowserSearchPlugin(browser_search.BrowserSearchPlugin):
            """Browser search plugin with a missing callback for testing."""

            _URL_FILTERS = frozenset(
                [("Broken", re.compile(r"google\.com"), "_NonExistentCallback", ())]
            )

        plugin = _BrokenCallbackBrowserSearchPlugin()

        event_values_list = [
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://www.google.com/search?q=test",
            }
        ]

        with self.assertLogs("analysis", level="WARNING") as context_manager:
            self._AnalyzeEvents(event_values_list, plugin)

        self.assertTrue(
            any(
                "Missing callback method" in record.getMessage()
                for record in context_manager.records
            )
        )

        def _RaiseTypeError(unused_value):
            raise TypeError("bad type")

        plugin = browser_search.BrowserSearchPlugin()
        original_unquote = browser_search.urlparse.unquote
        browser_search.urlparse.unquote = _RaiseTypeError
        try:
            storage_writer = self._AnalyzeEvents(event_values_list, plugin)
        finally:
            browser_search.urlparse.unquote = original_unquote

        warnings = list(storage_writer.GetAttributeContainers("analysis_warning"))
        self.assertEqual(len(warnings), 1)
        self.assertIn("Unable to decode search query", warnings[0].message)

    def testExamineEventWithSearchEngines(self):
        """Tests the ExamineEvent function with URLs of each search engine."""
        plugin = browser_search.BrowserSearchPlugin()

        test_values = [
            ("Bing", "https://www.bing.com/search?q=funny+cats&form=QBLH"),
            ("DuckDuckGo", "https://duckduckgo.com/?q=funny+cats&t=h_"),
            ("GMail", "https://mail.google.com/mail/u/0/#search/funny+cats"),
            ("Google Docs", "https://docs.google.com/document/u/0/?q=funny+cats"),
            ("Google Drive", "https://drive.google.com/drive/search?q=funny+cats"),
            ("Google Search", "https://www.google.com/search?q=funny%20cats&ie=UTF-8"),
            (
                "Google Sites",
                (
                    "https://sites.google.com/site/test/system/app/pages/"
                    "search?q=funny+cats"
                ),
            ),
            ("Yahoo", "https://search.yahoo.com/search?p=funny+cats&fr=yfp"),
            ("Yandex", "https://www.yandex.com/search/?text=funny+cats&lr=1"),
            ("Youtube", "https://www.youtube.com/results?search_query=funny+cats"),
        ]

        event_values_list = [
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": url,
            }
            for _, url in test_values
        ]

        storage_writer = self._AnalyzeEvents(event_values_list, plugin)

        analysis_results = list(
            storage_writer.GetAttributeContainers("browser_search_analysis_result")
        )
        search_queries = sorted(
            (
                analysis_result.search_engine,
                analysis_result.search_term,
                analysis_result.number_of_queries,
            )
            for analysis_result in analysis_results
        )
        expected_search_queries = sorted(
            (engine, "funny cats", 1) for engine, _ in test_values
        )
        self.assertEqual(search_queries, expected_search_queries)

    def testExamineEventWithoutSearchQuery(self):
        """Tests the ExamineEvent function with URLs without a search query."""
        plugin = browser_search.BrowserSearchPlugin()

        urls = [
            "https://www.bing.com/maps?q=funny+cats",
            "https://duckduckgo.com/about",
            "https://mail.google.com/mail/u/0/#inbox",
            "https://docs.google.com/document/u/0/",
            "https://sites.google.com/site/test/?q=funny+cats",
            "https://search.yahoo.com/search?fr=yfp",
            "https://www.yandex.com/search/?lr=1",
            "https://www.youtube.com/watch?v=funny_cats",
        ]

        event_values_list = [
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": url,
            }
            for url in urls
        ]

        storage_writer = self._AnalyzeEvents(event_values_list, plugin)

        number_of_results = storage_writer.GetNumberOfAttributeContainers(
            "browser_search_analysis_result"
        )
        self.assertEqual(number_of_results, 0)

    def testNoCrossEngineMatchAndExactParameterExtraction(self):
        """Tests query strings do not cross-match engines and exact params parse."""
        # pylint: disable=protected-access
        plugin = browser_search.BrowserSearchPlugin()

        # Yahoo/Yandex must match exact parameter names, not substrings like
        # app= or context=.
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://search.yahoo.com/search?app=123&p=funny+cats#top", "p"
            ),
            "funny cats",
        )
        self.assertEqual(
            plugin._ExtractQueryStringValue(
                "https://www.yandex.com/search/?context=123&text=funny+cats#top", "text"
            ),
            "funny cats",
        )
        self.assertEqual(
            plugin._ExtractSearchQueryStringValue(
                "https://www.google.com/search?q=funny+cats#imgrc=1", "q"
            ),
            "funny cats",
        )

        # Google search for "youtube.com" must only match Google Search once.
        event_values_list = [
            {
                "data_type": "chrome:history:page_visited",
                "timestamp": "2020-01-01 12:00:00",
                "timestamp_desc": definitions.TIME_DESCRIPTION_LAST_VISITED,
                "url": "https://www.google.com/search?q=youtube.com",
            }
        ]
        storage_writer = self._AnalyzeEvents(event_values_list, plugin)
        analysis_results = list(
            storage_writer.GetAttributeContainers("browser_search_analysis_result")
        )
        self.assertEqual(len(analysis_results), 1)
        self.assertEqual(analysis_results[0].search_engine, "Google Search")
        self.assertEqual(analysis_results[0].search_term, "youtube.com")


if __name__ == "__main__":
    unittest.main()
