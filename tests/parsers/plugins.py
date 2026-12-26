#!/usr/bin/env python3
"""Tests for the base parser plugin and plugin cache classes."""

import unittest

from plaso.parsers import mediator
from plaso.parsers import plugins

from tests import test_lib as shared_test_lib


class _RaisingPlugin(plugins.BasePlugin):
    """Plugin that raises an exception during Process for testing."""

    NAME = "raising_plugin"

    def Process(self, parser_mediator, **kwargs):
        """Raises RuntimeError after checking kwargs.

        Args:
          parser_mediator (ParserMediator): parser mediator.
          **kwargs (dict[str, object]): unused keyword arguments.

        Raises:
          RuntimeError: always raised for testing chain cleanup.
        """
        super().Process(parser_mediator, **kwargs)
        raise RuntimeError("plugin failure")


class BasePluginTest(shared_test_lib.BaseTestCase):
    """Tests for the BasePlugin class."""

    def testProcess(self):
        """Tests the Process function."""
        plugin = plugins.BasePlugin()
        parser_mediator = mediator.ParserMediator()

        plugin.Process(parser_mediator)

        with self.assertRaises(ValueError):
            plugin.Process(parser_mediator, unexpected_arg=True)

    def testUpdateChainAndProcess(self):
        """Tests UpdateChainAndProcess updates and restores the parser chain."""
        plugin = plugins.BasePlugin()
        parser_mediator = mediator.ParserMediator()

        plugin.UpdateChainAndProcess(parser_mediator)
        self.assertEqual(parser_mediator.GetParserChain(), "")

        # Chain must also be popped if Process raises an exception.
        raising_plugin = _RaisingPlugin()
        with self.assertRaises(RuntimeError):
            raising_plugin.UpdateChainAndProcess(parser_mediator)
        self.assertEqual(parser_mediator.GetParserChain(), "")


class BasePluginCacheTest(shared_test_lib.BaseTestCase):
    """Tests for the BasePluginCache class."""

    def testGetAndSetResults(self):
        """Tests the GetResults and SetResults functions."""
        cache = plugins.BasePluginCache()

        self.assertIsNone(cache.GetResults("missing"))
        self.assertEqual(cache.GetResults("missing", default_value=42), 42)

        cache.SetResults("cached_value", "hello")
        self.assertEqual(cache.GetResults("cached_value"), "hello")


if __name__ == "__main__":
    unittest.main()
