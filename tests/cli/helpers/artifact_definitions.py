#!/usr/bin/env python3
"""Tests for the artifact definitions CLI arguments helper."""

import os
import sys
import unittest

from plaso.cli import tools
from plaso.cli.helpers import artifact_definitions
from plaso.lib import errors

from tests import test_lib as shared_test_lib
from tests.cli import test_lib as cli_test_lib


class ArtifactDefinitionsArgumentsHelperTest(cli_test_lib.CLIToolTestCase):
    """Tests for the artifact definitions CLI arguments helper."""

    # pylint: disable=no-member,protected-access

    if sys.version_info[0:2] < (3, 13):
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--artifact_definitions PATH]
                     [--custom_artifact_definitions PATH]

Test argument parser.

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --artifact_definitions PATH, --artifact-definitions PATH
                        Path to a directory or file containing artifact
                        definitions, which are .yaml files. Artifact
                        definitions can be used to describe and quickly
                        collect data of interest, such as specific files or
                        Windows Registry keys.
  --custom_artifact_definitions PATH, --custom-artifact-definitions PATH
                        Path to a directory or file containing custom artifact
                        definitions, which are .yaml files. Artifact
                        definitions can be used to describe and quickly
                        collect data of interest, such as specific files or
                        Windows Registry keys.
"""

    else:
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--artifact_definitions PATH]
                     [--custom_artifact_definitions PATH]

Test argument parser.

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --artifact_definitions, --artifact-definitions PATH
                        Path to a directory or file containing artifact
                        definitions, which are .yaml files. Artifact
                        definitions can be used to describe and quickly
                        collect data of interest, such as specific files or
                        Windows Registry keys.
  --custom_artifact_definitions, --custom-artifact-definitions PATH
                        Path to a directory or file containing custom artifact
                        definitions, which are .yaml files. Artifact
                        definitions can be used to describe and quickly
                        collect data of interest, such as specific files or
                        Windows Registry keys.
"""

    def testAddArguments(self):
        """Tests the AddArguments function."""
        argument_parser = self._GetTestArgumentParser("cli_helper.py")

        artifact_definitions.ArtifactDefinitionsArgumentsHelper.AddArguments(
            argument_parser
        )

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_OUTPUT)

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        test_file_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_file_path)

        test_tool = tools.CLITool()

        options = cli_test_lib.TestOptions()
        options.artifact_definitions_path = test_file_path

        artifact_definitions.ArtifactDefinitionsArgumentsHelper.ParseOptions(
            options, test_tool
        )
        self.assertIsNotNone(test_tool._artifact_definitions_path)
        self.assertIsNotNone(test_tool._artifacts_registry)

        with self.assertRaises(errors.BadConfigObject):
            artifact_definitions.ArtifactDefinitionsArgumentsHelper.ParseOptions(
                options, None
            )

    def testParseOptionsFallbackAndErrors(self):
        """Tests ParseOptions fallback paths, single files, custom paths, and errors."""
        test_file_path = self._GetTestFilePath(["artifacts"])
        self._SkipIfPathNotExists(test_file_path)

        # Fallback path resolution when no artifact definitions path exists.
        test_tool = tools.CLITool()
        test_tool._data_location = "/nonexistent/data"
        options = cli_test_lib.TestOptions()

        def _FalseExists(unused_path):
            return False

        original_path_exists = os.path.exists
        original_prefix = sys.prefix
        original_virtual_env = os.environ.get("VIRTUAL_ENV")
        os.path.exists = _FalseExists
        os.environ["VIRTUAL_ENV"] = "/nonexistent/venv"
        sys.prefix = "/custom/prefix"
        try:
            with self.assertRaises(errors.BadConfigOption):
                artifact_definitions.ArtifactDefinitionsArgumentsHelper.ParseOptions(
                    options, test_tool
                )
        finally:
            os.path.exists = original_path_exists
            sys.prefix = original_prefix
            if original_virtual_env is None:
                os.environ.pop("VIRTUAL_ENV", None)
            else:
                os.environ["VIRTUAL_ENV"] = original_virtual_env

        # Non-existent custom artifact definitions path.
        test_tool = tools.CLITool()
        options = cli_test_lib.TestOptions()
        options.artifact_definitions_path = test_file_path
        options.custom_artifact_definitions_path = "/nonexistent/custom_artifacts.yaml"
        with self.assertRaises(errors.BadConfigOption):
            artifact_definitions.ArtifactDefinitionsArgumentsHelper.ParseOptions(
                options, test_tool
            )

        valid_custom_yaml = (
            "name: CustomTestArtifact\n"
            "doc: Custom test artifact.\n"
            "sources:\n"
            "- type: FILE\n"
            "  attributes:\n"
            "    paths: ['/tmp/custom']\n"
            "supported_os: [Linux]\n"
        )
        invalid_yaml = "name: BrokenArtifact\n"

        with shared_test_lib.TempDirectory() as temp_directory:
            custom_file = os.path.join(temp_directory, "custom.yaml")
            with open(custom_file, "w", encoding="utf-8") as file_object:
                file_object.write(valid_custom_yaml)

            # Single file as artifact_definitions_path -> missing required artifacts.
            test_tool = tools.CLITool()
            options = cli_test_lib.TestOptions()
            options.artifact_definitions_path = custom_file
            with self.assertRaisesRegex(
                errors.BadConfigOption, "Missing required artifact definition:"
            ):
                artifact_definitions.ArtifactDefinitionsArgumentsHelper.ParseOptions(
                    options, test_tool
                )

            # Valid custom artifact file.
            test_tool = tools.CLITool()
            options = cli_test_lib.TestOptions()
            options.artifact_definitions_path = test_file_path
            options.custom_artifact_definitions_path = custom_file
            artifact_definitions.ArtifactDefinitionsArgumentsHelper.ParseOptions(
                options, test_tool
            )
            self.assertEqual(test_tool._custom_artifacts_path, custom_file)
            self.assertIsNotNone(
                test_tool._artifacts_registry.GetDefinitionByName("CustomTestArtifact")
            )

            # Valid custom artifact directory.
            custom_dir = os.path.join(temp_directory, "custom_dir")
            os.mkdir(custom_dir)
            with open(
                os.path.join(custom_dir, "custom2.yaml"), "w", encoding="utf-8"
            ) as file_object:
                file_object.write(
                    valid_custom_yaml.replace("CustomTestArtifact", "CustomDirArtifact")
                )

            test_tool = tools.CLITool()
            options = cli_test_lib.TestOptions()
            options.artifact_definitions_path = test_file_path
            options.custom_artifact_definitions_path = custom_dir
            artifact_definitions.ArtifactDefinitionsArgumentsHelper.ParseOptions(
                options, test_tool
            )
            self.assertIsNotNone(
                test_tool._artifacts_registry.GetDefinitionByName("CustomDirArtifact")
            )

            # Malformed artifact_definitions_path.
            bad_file = os.path.join(temp_directory, "bad.yaml")
            with open(bad_file, "w", encoding="utf-8") as file_object:
                file_object.write(invalid_yaml)

            test_tool = tools.CLITool()
            options = cli_test_lib.TestOptions()
            options.artifact_definitions_path = bad_file
            with self.assertRaisesRegex(
                errors.BadConfigOption, "Unable to read artifact definitions from:"
            ):
                artifact_definitions.ArtifactDefinitionsArgumentsHelper.ParseOptions(
                    options, test_tool
                )

            # Malformed custom_artifact_definitions_path.
            test_tool = tools.CLITool()
            options = cli_test_lib.TestOptions()
            options.artifact_definitions_path = test_file_path
            options.custom_artifact_definitions_path = bad_file
            with self.assertRaisesRegex(
                errors.BadConfigOption,
                "Unable to read custom artifact definitions from:",
            ):
                artifact_definitions.ArtifactDefinitionsArgumentsHelper.ParseOptions(
                    options, test_tool
                )


if __name__ == "__main__":
    unittest.main()
