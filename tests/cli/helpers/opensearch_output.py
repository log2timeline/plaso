#!/usr/bin/env python3
"""Tests for the OpenSearch output module CLI arguments helper."""

import os
import sys
import unittest

from plaso.cli.helpers import opensearch_output
from plaso.lib import errors
from plaso.output import opensearch

from tests import test_lib as shared_test_lib
from tests.cli import test_lib as cli_test_lib
from tests.cli.helpers import test_lib


class OpenSearchOutputArgumentsHelperTest(test_lib.OutputModuleArgumentsHelperTest):
    """Tests the OpenSearch output module CLI arguments helper."""

    # pylint: disable=no-member,protected-access

    _PYTHON3_13_OR_LATER = sys.version_info[0:2] >= (3, 13)

    if _PYTHON3_13_OR_LATER:
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--index_name NAME] [--flush_interval INTERVAL]
                     [--opensearch-server HOSTNAME] [--opensearch-port PORT]
                     [--opensearch-user USERNAME]
                     [--opensearch-password PASSWORD]
                     [--opensearch-mappings PATH]
                     [--opensearch-url-prefix URL_PREFIX] [--use_ssl]
                     [--no_ssl] [--ca_certificates_file_path PATH]

Test argument parser.

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --ca_certificates_file_path, --ca-certificates-file-path PATH
                        Path to a file containing a list of root certificates
                        to trust.
  --flush_interval, --flush-interval INTERVAL
                        Events to queue up before bulk insert to OpenSearch.
  --index_name, --index-name NAME
                        Name of the index in OpenSearch.
  --no_ssl, --no-ssl    Disables use of SSL/TLS.
  --opensearch-mappings, --opensearch_mappings PATH
                        Path to a file containing mappings for OpenSearch
                        indexing.
  --opensearch-password, --opensearch_password PASSWORD
                        Password to use for OpenSearch authentication.
                        WARNING: use with caution since this can expose the
                        password to other users on the system. The password
                        can also be set with the environment variable
                        PLASO_OPENSEARCH_PASSWORD.
  --opensearch-port, --opensearch_port, --port PORT
                        Port number of the OpenSearch server.
  --opensearch-server, --opensearch_server, --server HOSTNAME
                        Hostname or IP address of the OpenSearch server.
  --opensearch-url-prefix, --opensearch_url_prefix URL_PREFIX
                        URL prefix for OpenSearch.
  --opensearch-user, --opensearch_user USERNAME
                        Username to use for OpenSearch authentication.
  --use_ssl, --use-ssl  Enforces use of SSL/TLS, which is the default.
"""

    else:
        _EXPECTED_OUTPUT = f"""\
usage: cli_helper.py [--index_name NAME] [--flush_interval INTERVAL]
                     [--opensearch-server HOSTNAME] [--opensearch-port PORT]
                     [--opensearch-user USERNAME]
                     [--opensearch-password PASSWORD]
                     [--opensearch-mappings PATH]
                     [--opensearch-url-prefix URL_PREFIX] [--use_ssl]
                     [--no_ssl] [--ca_certificates_file_path PATH]

Test argument parser.

{cli_test_lib.ARGPARSE_OPTIONS:s}:
  --ca_certificates_file_path PATH, --ca-certificates-file-path PATH
                        Path to a file containing a list of root certificates
                        to trust.
  --flush_interval INTERVAL, --flush-interval INTERVAL
                        Events to queue up before bulk insert to OpenSearch.
  --index_name NAME, --index-name NAME
                        Name of the index in OpenSearch.
  --no_ssl, --no-ssl    Disables use of SSL/TLS.
  --opensearch-mappings PATH, --opensearch_mappings PATH
                        Path to a file containing mappings for OpenSearch
                        indexing.
  --opensearch-password PASSWORD, --opensearch_password PASSWORD
                        Password to use for OpenSearch authentication.
                        WARNING: use with caution since this can expose the
                        password to other users on the system. The password
                        can also be set with the environment variable
                        PLASO_OPENSEARCH_PASSWORD.
  --opensearch-port PORT, --opensearch_port PORT, --port PORT
                        Port number of the OpenSearch server.
  --opensearch-server HOSTNAME, --opensearch_server HOSTNAME, --server HOSTNAME
                        Hostname or IP address of the OpenSearch server.
  --opensearch-url-prefix URL_PREFIX, --opensearch_url_prefix URL_PREFIX
                        URL prefix for OpenSearch.
  --opensearch-user USERNAME, --opensearch_user USERNAME
                        Username to use for OpenSearch authentication.
  --use_ssl, --use-ssl  Enforces use of SSL/TLS, which is the default.
"""

    def testAddArguments(self):
        """Tests the AddArguments function."""
        argument_parser = self._GetTestArgumentParser("cli_helper.py")

        opensearch_output.OpenSearchOutputArgumentsHelper.AddArguments(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_OUTPUT)

        options = argument_parser.parse_args([])
        self.assertTrue(options.use_ssl)

        options = argument_parser.parse_args(["--use_ssl"])
        self.assertTrue(options.use_ssl)

        options = argument_parser.parse_args(["--no_ssl"])
        self.assertFalse(options.use_ssl)

    def testParseOptions(self):
        """Tests the ParseOptions function."""
        options = cli_test_lib.TestOptions()
        options.data_location = shared_test_lib.DATA_PATH

        output_module = opensearch.OpenSearchOutputModule()
        opensearch_output.OpenSearchOutputArgumentsHelper.ParseOptions(
            options, output_module
        )

        self.assertTrue(output_module._use_ssl)

        options.use_ssl = False

        output_module = opensearch.OpenSearchOutputModule()
        opensearch_output.OpenSearchOutputArgumentsHelper.ParseOptions(
            options, output_module
        )

        self.assertFalse(output_module._use_ssl)

        options.data_location = shared_test_lib.TEST_DATA_PATH

        with self.assertRaises(errors.BadConfigOption):
            opensearch_output.OpenSearchOutputArgumentsHelper.ParseOptions(
                options, output_module
            )

        options.data_location = shared_test_lib.DATA_PATH

        with self.assertRaises(errors.BadConfigObject):
            opensearch_output.OpenSearchOutputArgumentsHelper.ParseOptions(
                options, None
            )

        # Unattended mode with username and no password must raise BadConfigOption.
        unattended_options = cli_test_lib.TestOptions()
        unattended_options.opensearch_user = "admin"
        unattended_options.unattended = True
        with self.assertRaises(errors.BadConfigOption):
            opensearch_output.OpenSearchOutputArgumentsHelper.ParseOptions(
                unattended_options, output_module
            )

        # Invalid JSON mappings file raises BadConfigOption.
        with shared_test_lib.TempDirectory() as temp_directory:
            bad_mappings = os.path.join(temp_directory, "bad_mappings.json")
            with open(bad_mappings, "w", encoding="utf-8") as file_object:
                file_object.write("{not valid json")

            bad_options = cli_test_lib.TestOptions()
            bad_options.opensearch_mappings = bad_mappings
            with self.assertRaises(errors.BadConfigOption):
                opensearch_output.OpenSearchOutputArgumentsHelper.ParseOptions(
                    bad_options, output_module
                )


if __name__ == "__main__":
    unittest.main()
