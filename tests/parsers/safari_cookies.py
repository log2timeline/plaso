#!/usr/bin/env python3
"""Tests for the Safari cookie parser."""

import io
import struct
import unittest

from plaso.lib import errors
from plaso.parsers import safari_cookies

from tests.parsers import test_lib


class SafariCookieParserTest(test_lib.ParserTestCase):
    """Tests for the Safari cookie parser."""

    def testParseFile(self):
        """Tests the Parse function on a Safari binary cookies file."""
        parser = safari_cookies.BinaryCookieParser()
        storage_writer = self._ParseFile(["Cookies.binarycookies"], parser)

        # There should be:
        # * 207 events in total
        # * 182 events from the safari cookie parser
        # * 25 event from the cookie plugins

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 106)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "cookie_name": "fpc",
            "cookie_value": (
                "d=0dTg3Ou32s3MrAJ2iHjFph100Tw3E1HTfDOTly0GfJ2g4W.mXpy54F9fjBFfXMw"
                "4YyWAG2cT2FVSqOvGGi_Y1OPrngmNvpKPPyz5gIUP6x_EQeM7bR3jsrg_F1UXVOgu"
                "6JgkFwqO5uHrv4HiL05qb.85Bl.V__HZI5wpAGOGPz1XHhY5mOMH.g.pkVDLli36W"
                "2iuYwA-&v=2"
            ),
            "data_type": "safari:cookie:entry",
            "expiration_time": "2014-07-08T05:24:29.000000+00:00",
            "creation_time": "2013-07-08T17:24:30.000000+00:00",
            "path": "/",
            "url": ".www.yahoo.com",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 26)
        self.CheckEventData(event_data, expected_event_values)

        # Check that the cookie plugin event data has the URL of the cookie.
        expected_event_values = {
            "cookie_name": "__utma",
            "data_type": "cookie:google:analytics:utma",
            "url": ".visir.is",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 28)
        self.CheckEventData(event_data, expected_event_values)

    def testParseFileObjectErrors(self):
        """Tests ParseFileObject on invalid page counts, page sizes, and bad page."""
        parser = safari_cookies.BinaryCookieParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        class _SizedBytesIO(io.BytesIO):
            """BytesIO stub exposing dfVFS get_size()."""

            # pylint: disable=invalid-name
            def get_size(self):
                """Returns buffer length."""
                return len(self.getvalue())

        # Declared number_of_pages larger than remaining file raises WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileObject(
                parser_mediator, _SizedBytesIO(b"cook" + struct.pack(">I", 100))
            )

        # Page size exceeding remaining file size emits extraction warning.
        oversized_page = b"cook" + struct.pack(">II", 1, 9999) + b"\x00\x00"
        parser.ParseFileObject(parser_mediator, _SizedBytesIO(oversized_page))

        # Corrupt page body raises ParseError internally -> emits warning.
        bad_page = b"cook" + struct.pack(">II", 1, 8) + b"\xff" * 8
        parser.ParseFileObject(parser_mediator, _SizedBytesIO(bad_page))

        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )


if __name__ == "__main__":
    unittest.main()
