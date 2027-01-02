#!/usr/bin/env python3
"""Tests for parser and parser plugin presets."""

import unittest

from plaso.filters import parser_filter
from plaso.parsers import manager as parsers_manager
from plaso.parsers import presets

from tests import test_lib as shared_test_lib


class PresetsDataTest(shared_test_lib.BaseTestCase):
    """Tests the presets.yaml file."""

    def testLinuxPreset(self):
        """Tests that the linux preset contains the Samba log text parser plugin."""
        presets_file_path = self._GetDataFilePath(["presets.yaml"])

        preset_manager = presets.ParserPresetsManager()
        preset_manager.ReadFromFile(presets_file_path)

        parser_names = preset_manager.GetParsersByPreset("linux")
        self.assertIn("text/samba", parser_names)

    def testParsersAndPresets(self):
        """Tests that all parsers/plugins in presets.yaml are valid."""
        presets_file_path = self._GetDataFilePath(["presets.yaml"])

        preset_manager = presets.ParserPresetsManager()
        preset_manager.ReadFromFile(presets_file_path)
        filter_helper = parser_filter.ParserFilterExpressionHelper()

        for name in preset_manager.GetNames():
            expanded_preset = filter_helper.ExpandPresets(preset_manager, name)
            _, invalid_parser_elements = (
                parsers_manager.ParsersManager.CheckFilterExpression(expanded_preset)
            )

            self.assertFalse(
                invalid_parser_elements,
                msg=(f"Invalid parser/plugin name(s) in preset: {name:s}"),
            )


if __name__ == "__main__":
    unittest.main()
