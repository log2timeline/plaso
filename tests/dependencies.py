#!/usr/bin/env python3
"""Tests for the dependencies checker."""

import contextlib
import io
import re
import types
import unittest
import urllib.parse

from plaso import dependencies

from tests import test_lib as shared_test_lib


@contextlib.contextmanager
def _PatchAttribute(target, attribute_name, replacement):
    """Temporarily replaces an attribute on a target object or module.

    Args:
      target (object): object or module to modify.
      attribute_name (str): name of the attribute to replace.
      replacement (object): temporary replacement value.

    Yields:
      None: control back to the context block.
    """
    original_value = getattr(target, attribute_name)
    setattr(target, attribute_name, replacement)
    try:
        yield
    finally:
        setattr(target, attribute_name, original_value)


class DependenciesTest(shared_test_lib.BaseTestCase):
    """Tests for the dependencies checker."""

    # pylint: disable=protected-access

    def testCheckPythonModuleMissing(self):
        """Tests the _CheckPythonModule function when a module is missing."""
        with _PatchAttribute(
            dependencies, "_ImportPythonModule", lambda unused_name: None
        ):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "1.0", is_required=True
                )
            self.assertFalse(result)
            self.assertIn("[FAILURE]\tmissing: test_module.", stdout.getvalue())

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "1.0", is_required=False
                )
            self.assertTrue(result)
            self.assertIn("[OPTIONAL]\tmissing: test_module.", stdout.getvalue())

    def testCheckPythonModuleWithoutVersionCheck(self):
        """Tests _CheckPythonModule when no version check is configured."""
        fake_module = types.SimpleNamespace()

        with _PatchAttribute(
            dependencies, "_ImportPythonModule", lambda unused_name: fake_module
        ):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = dependencies._CheckPythonModule(
                    "test_module", "", "", verbose_output=True
                )
            self.assertTrue(result)
            self.assertIn("[OK]\t\ttest_module", stdout.getvalue())

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "", verbose_output=False
                )
            self.assertTrue(result)
            self.assertEqual(stdout.getvalue(), "")

    def testCheckPythonModuleMissingVersion(self):
        """Tests _CheckPythonModule when module version cannot be determined."""
        fake_module = types.SimpleNamespace()

        with _PatchAttribute(
            dependencies, "_ImportPythonModule", lambda unused_name: fake_module
        ):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "1.0", is_required=True
                )
            self.assertFalse(result)
            self.assertIn(
                "[FAILURE]\tunable to determine version information "
                "for: test_module",
                stdout.getvalue(),
            )

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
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

        with _PatchAttribute(
            dependencies, "_ImportPythonModule", lambda unused_name: fake_module
        ):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = dependencies._CheckPythonModule(
                    "test_module",
                    "get_version()",
                    "2.0.0",
                    maximum_version="3.0.0",
                    verbose_output=True,
                )
            self.assertTrue(result)
            self.assertIn("[OK]\t\ttest_module version: 2.1.0-rc1", stdout.getvalue())

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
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

        with _PatchAttribute(
            dependencies, "_ImportPythonModule", lambda unused_name: fake_module
        ):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = dependencies._CheckPythonModule(
                    "test_module", "__version__", "2.0.0", is_required=True
                )
            self.assertFalse(result)
            self.assertIn(
                "[FAILURE]\ttest_module version: 1.0.0 is too old",
                stdout.getvalue(),
            )

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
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

        with _PatchAttribute(
            dependencies, "_ImportPythonModule", lambda unused_name: fake_module
        ):
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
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

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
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

        submodule_object = dependencies._ImportPythonModule("urllib.parse")
        self.assertIs(submodule_object, urllib.parse)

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

        check_calls = []

        def _CheckAllTrue(*args, **kwargs):
            check_calls.append((args, kwargs))
            return True

        mixed_results = iter([False, True])

        def _CheckMixed(*unused_args, **unused_kwargs):
            return next(mixed_results)

        original_dependencies = dict(dependencies.PYTHON_DEPENDENCIES)
        dependencies.PYTHON_DEPENDENCIES.clear()
        dependencies.PYTHON_DEPENDENCIES.update(test_dependencies)
        try:
            with _PatchAttribute(dependencies, "_CheckPythonModule", _CheckAllTrue):
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    result = dependencies.CheckDependencies(verbose_output=True)
                self.assertTrue(result)
                self.assertEqual(len(check_calls), 2)
                self.assertNotIn("[OK]", stdout.getvalue())

                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    result = dependencies.CheckDependencies(verbose_output=False)
                self.assertTrue(result)
                self.assertIn("[OK]", stdout.getvalue())

            with _PatchAttribute(dependencies, "_CheckPythonModule", _CheckMixed):
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    result = dependencies.CheckDependencies(verbose_output=False)
                self.assertFalse(result)
                self.assertNotIn("[OK]", stdout.getvalue())
        finally:
            dependencies.PYTHON_DEPENDENCIES.clear()
            dependencies.PYTHON_DEPENDENCIES.update(original_dependencies)


if __name__ == "__main__":
    unittest.main()
