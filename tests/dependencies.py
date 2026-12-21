#!/usr/bin/env python3
"""Tests for the dependencies checker."""

import io
import re
import types
import unittest
from unittest import mock

from plaso import dependencies

from tests import test_lib as shared_test_lib


class DependenciesTest(shared_test_lib.BaseTestCase):
    """Tests for the dependencies checker."""

    # pylint: disable=protected-access

    def testCheckPythonModuleMissing(self):
        """Tests the _CheckPythonModule function when a module is missing."""
        with mock.patch.object(dependencies, "_ImportPythonModule", return_value=None):
            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "1.0", is_required=True
                )
            self.assertFalse(result)
            self.assertIn("[FAILURE]\tmissing: test_module.", stdout.getvalue())

            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "1.0", is_required=False
                )
            self.assertTrue(result)
            self.assertIn("[OPTIONAL]\tmissing: test_module.", stdout.getvalue())

    def testCheckPythonModuleWithoutVersionCheck(self):
        """Tests _CheckPythonModule when no version check is configured."""
        fake_module = types.SimpleNamespace()

        with mock.patch.object(
            dependencies, "_ImportPythonModule", return_value=fake_module
        ):
            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module", "", "", verbose_output=True
                )
            self.assertTrue(result)
            self.assertIn("[OK]\t\ttest_module", stdout.getvalue())

            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "", verbose_output=False
                )
            self.assertTrue(result)
            self.assertEqual(stdout.getvalue(), "")

    def testCheckPythonModuleMissingVersion(self):
        """Tests _CheckPythonModule when module version cannot be determined."""
        fake_module = types.SimpleNamespace()

        with mock.patch.object(
            dependencies, "_ImportPythonModule", return_value=fake_module
        ):
            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "1.0", is_required=True
                )
            self.assertFalse(result)
            self.assertIn(
                "[FAILURE]\tunable to determine version information "
                "for: test_module",
                stdout.getvalue(),
            )

            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module", "get_version()", "1.0", is_required=False
                )
            self.assertTrue(result)
            self.assertIn(
                "[OPTIONAL]\tunable to determine version information "
                "for: test_module",
                stdout.getvalue(),
            )

    def testCheckPythonModuleWithVersionMethodAndSuffix(self):
        """Tests _CheckPythonModule with a version method and suffix."""
        fake_module = types.SimpleNamespace(get_version=lambda: "2.1.0-rc1")

        with mock.patch.object(
            dependencies, "_ImportPythonModule", return_value=fake_module
        ):
            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module",
                    "get_version()",
                    "2.0.0",
                    maximum_version="3.0.0",
                    verbose_output=True,
                )
            self.assertTrue(result)
            self.assertIn("[OK]\t\ttest_module version: 2.1.0-rc1", stdout.getvalue())

            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module",
                    "get_version()",
                    "2.0.0",
                    verbose_output=False,
                )
            self.assertTrue(result)
            self.assertEqual(stdout.getvalue(), "")

    def testCheckPythonModuleVersionTooOld(self):
        """Tests _CheckPythonModule when module version is below minimum."""
        fake_module = types.SimpleNamespace(__version__="1.0.0")

        with mock.patch.object(
            dependencies, "_ImportPythonModule", return_value=fake_module
        ):
            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "2.0.0", is_required=True
                )
            self.assertFalse(result)
            self.assertIn(
                "[FAILURE]\ttest_module version: 1.0.0 is too old",
                stdout.getvalue(),
            )

            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "2.0.0", is_required=False
                )
            self.assertTrue(result)
            self.assertIn(
                "[OPTIONAL]\ttest_module version: 1.0.0 is too old",
                stdout.getvalue(),
            )

    def testCheckPythonModuleVersionTooRecent(self):
        """Tests _CheckPythonModule when module version exceeds maximum."""
        fake_module = types.SimpleNamespace(__version__="3.0.0")

        with mock.patch.object(
            dependencies, "_ImportPythonModule", return_value=fake_module
        ):
            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module",
                    "__version__",
                    "1.0.0",
                    is_required=True,
                    maximum_version="2.0.0",
                )
            self.assertFalse(result)
            self.assertIn(
                "[FAILURE]\ttest_module version: 3.0.0 is too recent",
                stdout.getvalue(),
            )

            with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                result = dependencies._CheckPythonModule(
                    "test_module",
                    "__version__",
                    "1.0.0",
                    is_required=False,
                    maximum_version="2.0.0",
                )
            self.assertTrue(result)
            self.assertIn(
                "[OPTIONAL]\ttest_module version: 3.0.0 is too recent",
                stdout.getvalue(),
            )

    def testImportPythonModule(self):
        """Tests the _ImportPythonModule function."""
        module_object = dependencies._ImportPythonModule("re")
        self.assertIs(module_object, re)

        submodule_object = dependencies._ImportPythonModule("unittest.mock")
        self.assertIs(submodule_object, mock)

        missing_module = dependencies._ImportPythonModule(
            "nonexistent_plaso_test_module"
        )
        self.assertIsNone(missing_module)

    def testCheckDependencies(self):
        """Tests the CheckDependencies function."""
        test_dependencies = {
            "dep_a": ("__version__", "1.0", None, True),
            "dep_b": ("get_version()", "2.0", "3.0", False),
        }

        with mock.patch.dict(
            dependencies.PYTHON_DEPENDENCIES, test_dependencies, clear=True
        ):
            with mock.patch.object(
                dependencies, "_CheckPythonModule", return_value=True
            ) as mock_check:
                with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                    result = dependencies.CheckDependencies(verbose_output=True)
                self.assertTrue(result)
                self.assertEqual(mock_check.call_count, 2)
                self.assertNotIn("[OK]", stdout.getvalue())

                with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                    result = dependencies.CheckDependencies(verbose_output=False)
                self.assertTrue(result)
                self.assertIn("[OK]", stdout.getvalue())

            with mock.patch.object(
                dependencies, "_CheckPythonModule", side_effect=[False, True]
            ):
                with mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                    result = dependencies.CheckDependencies(verbose_output=False)
                self.assertFalse(result)
                self.assertNotIn("[OK]", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
