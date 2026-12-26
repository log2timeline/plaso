#!/usr/bin/env python3
"""Tests for the Windows PE/COFF resource file helper."""

import unittest

from plaso.helpers.windows import resource_files

from tests import test_lib as shared_test_lib


class WindowsResourceFileHelperTest(shared_test_lib.BaseTestCase):
    """Tests for the Windows PE/COFF resource file helper."""

    def testFormatMessageStringInPEP3101(self):
        """Tests the FormatMessageStringInPEP3101 function."""
        test_helper = resource_files.WindowsResourceFileHelper

        original_message_string = (
            "Sync info for %1%nServer copy exists, client copy replaced then "
            "deleted.%n%10\\%nSee details for more information."
        )
        message_string = test_helper.FormatMessageStringInPEP3101(
            original_message_string
        )
        expected_message_string = (
            "Sync info for {0:s}\\nServer copy exists, client copy replaced then "
            "deleted.\\n{9:s}\\\\nSee details for more information."
        )
        self.assertEqual(message_string, expected_message_string)

        original_message_string = "User %1 logged in from host %2%0 at %3."
        message_string = test_helper.FormatMessageStringInPEP3101(
            original_message_string
        )
        expected_message_string = "User {0:s} logged in from host {1:s}"
        self.assertEqual(message_string, expected_message_string)

        # Verify trailing '!', 's', and escaped parameter placeholders '%%1053'.
        self.assertEqual(
            test_helper.FormatMessageStringInPEP3101("Alert %1!"),
            "Alert {0:s}!",
        )
        self.assertEqual(
            test_helper.FormatMessageStringInPEP3101("%1s remaining"),
            "{0:s}s remaining",
        )
        self.assertEqual(
            test_helper.FormatMessageStringInPEP3101("Reason: %%1053 for %1"),
            r"Reason: \%1053 for {0:s}",
        )
        # Escaped percent before whitespace, text, and end-of-string specifiers.
        self.assertEqual(
            test_helper.FormatMessageStringInPEP3101("100%% of %1"),
            r"100\% of {0:s}",
        )
        self.assertEqual(
            test_helper.FormatMessageStringInPEP3101("100%%. Done"),
            r"100\%. Done",
        )
        self.assertEqual(
            test_helper.FormatMessageStringInPEP3101("100%%n"),
            r"100\%n",
        )
        self.assertEqual(
            test_helper.FormatMessageStringInPEP3101("100%%b"),
            r"100\%b",
        )
        self.assertEqual(
            test_helper.FormatMessageStringInPEP3101("100%%0 remaining"),
            r"100\%0 remaining",
        )


if __name__ == "__main__":
    unittest.main()
