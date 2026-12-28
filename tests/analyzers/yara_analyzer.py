#!/usr/bin/env python3
"""Tests for the Yara analyzer."""

import unittest

try:
    import yara
    from plaso.analyzers import yara_analyzer
except ModuleNotFoundError:
    yara = None

from plaso.containers import analyzer_result

from tests import test_lib as shared_test_lib


@unittest.skipIf(yara is None, "missing yara support")
class YaraAnalyzerTest(shared_test_lib.BaseTestCase):
    """Test the Yara analyzer."""

    # pylint: disable=protected-access

    def _ReadTestRuleFile(self):
        """Reads the test Yara rules file.

        Returns:
          str: contents of the test Yara rules file.

        Raises:
          SkipTest: if the path inside the test data directory does not exist and
              the test should be skipped.
        """
        yara_rules_path = self._GetTestFilePath(["rules.yara"])
        self._SkipIfPathNotExists(yara_rules_path)

        with open(yara_rules_path, "r", encoding="utf-8") as file_object:
            return file_object.read()

    def testFileRuleParse(self):
        """Tests that the Yara analyzer can read rules."""
        test_yara_rules = self._ReadTestRuleFile()

        analyzer = yara_analyzer.YaraAnalyzer()
        analyzer.SetRules(test_yara_rules)

        self.assertIsNotNone(analyzer._rules)

    def testMatchFile(self):
        """Tests that the Yara analyzer correctly matches a file."""
        test_yara_rules = self._ReadTestRuleFile()

        test_file_path = self._GetTestFilePath(["test_pe.exe"])
        self._SkipIfPathNotExists(test_file_path)

        analyzer = yara_analyzer.YaraAnalyzer()
        analyzer.SetRules(test_yara_rules)

        with open(test_file_path, "rb") as file_object:
            test_data = file_object.read()

        analyzer.Analyze(test_data)

        results = analyzer.GetResults()
        self.assertIsInstance(results, list)

        first_result = results[0]
        self.assertIsInstance(first_result, analyzer_result.AnalyzerResult)
        self.assertEqual(first_result.attribute_name, "yara_match")
        self.assertEqual(first_result.analyzer_name, "yara")
        self.assertEqual(first_result.attribute_value, ["PEfileBasic", "PEfile"])

        # Reset clears matches; Analyze without rules is a no-op.
        analyzer.Reset()
        self.assertEqual(analyzer.GetResults()[0].attribute_value, [])

        empty_analyzer = yara_analyzer.YaraAnalyzer()
        empty_analyzer.Analyze(b"data")
        self.assertEqual(empty_analyzer.GetResults()[0].attribute_value, [])

        # Timeout and Yara errors are logged without crashing.
        class _RaisingRules:
            """Rules double raising a configured Yara exception."""

            def __init__(self, exception):
                self._exception = exception

            # pylint: disable=invalid-name
            def match(self, **unused_kwargs):
                """Raises configured exception."""
                raise self._exception

        analyzer._rules = _RaisingRules(yara_analyzer._YaraTimeoutError("timeout"))
        with self.assertLogs("analyzers", level="ERROR"):
            analyzer.Analyze(b"data")

        analyzer._rules = _RaisingRules(yara_analyzer._YaraError("error"))
        with self.assertLogs("analyzers", level="ERROR"):
            analyzer.Analyze(b"data")


if __name__ == "__main__":
    unittest.main()
