#!/usr/bin/env python3
"""Tests for the OXML plugin."""

import io
import unittest
import zipfile

from plaso.parsers.czip_plugins import oxml

from tests.parsers.czip_plugins import test_lib


class _FakeXMLElement:
    """Fake XML element for testing bytes text handling."""

    # pylint: disable=invalid-name

    def __init__(self, tag, text):
        """Initializes a fake XML element."""
        self.tag = tag
        self.text = text

    def iter(self):
        """Yields this element."""
        yield self


class _FakeZipFile:
    """Fake ZipFile for testing error handling in _ParseZIPFile."""

    # pylint: disable=invalid-name

    def __init__(self, files):
        """Initializes a fake ZipFile."""
        self._files = files

    def open(self, path):
        """Opens a member from the fake ZipFile."""
        return io.BytesIO(self.read(path))

    def read(self, path):
        """Reads a member from the fake ZipFile."""
        value = self._files[path]
        if isinstance(value, Exception):
            raise value
        return value


class OXMLTest(test_lib.CompoundZIPPluginTestCase):
    """Tests for the OXML plugin."""

    # pylint: disable=protected-access

    _PROPERTIES_XML_DATA = "".join(
        [
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            (
                '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/'
                'package/2006/metadata/core-properties" xmlns:dc="http://purl.org/'
                'dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
                'xmlns:dcmitype="http://purl.org/dc/dcmitype/" '
                'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            ),
            "<dc:creator>Nides</dc:creator>",
            "<cp:lastModifiedBy>Nides</cp:lastModifiedBy>",
            "<cp:revision>3</cp:revision>",
            (
                '<dcterms:created xsi:type="dcterms:W3CDTF">'
                "2012-11-07T23:29:00.1234567Z</dcterms:created>"
            ),
            (
                '<dcterms:modified xsi:type="dcterms:W3CDTF">'
                "2013-08-25T22:18:00Z</dcterms:modified>"
            ),
            "</cp:coreProperties>",
        ]
    )

    _RELATIONSHIPS_XML_DATA = "".join(
        [
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
                '2006/relationships">'
            ),
            (
                '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/'
                'package/2006/relationships/metadata/core-properties" '
                'Target="docProps/core.xml"/>'
            ),
            (
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/'
                'package/2006/relationships/metadata/thumbnail" Target="docProps/'
                'thumbnail.emf"/>'
            ),
            (
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                'officeDocument/2006/relationships/officeDocument" Target="word/'
                'document.xml"/>'
            ),
            (
                '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/'
                'officeDocument/2006/relationships/extended-properties" '
                'Target="docProps/app.xml"/>'
            ),
            "</Relationships>",
        ]
    )

    def testFormatPropertyName(self):
        """Tests the _FormatPropertyName function."""
        plugin = oxml.OpenXMLPlugin()

        property_name = plugin._FormatPropertyName("revision")
        self.assertEqual(property_name, "revision")

        property_name = plugin._FormatPropertyName("lastModifiedBy")
        self.assertEqual(property_name, "last_modified_by")

        property_name = plugin._FormatPropertyName("TotalTime")
        self.assertEqual(property_name, "total_time")

        property_name = plugin._FormatPropertyName("HTTPServer")
        self.assertEqual(property_name, "http_server")

        property_name = plugin._FormatPropertyName("dcterms2Created")
        self.assertEqual(property_name, "dcterms2_created")

        property_name = plugin._FormatPropertyName("already_snake_case")
        self.assertEqual(property_name, "already_snake_case")

    def testParsePropertiesXMLFile(self):
        """Tests the _ParsePropertiesXMLFile function."""
        plugin = oxml.OpenXMLPlugin()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        properties, corrupted = plugin._ParsePropertiesXMLFile(
            parser_mediator, self._PROPERTIES_XML_DATA
        )
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        self.assertEqual(properties["author"], "Nides")
        self.assertEqual(
            properties["created"].CopyToDateTimeStringISO8601(),
            "2012-11-07T23:29:00.123456+00:00",
        )
        self.assertEqual(properties["last_saved_by"], "Nides")
        self.assertEqual(
            properties["modified"].CopyToDateTimeStringISO8601(),
            "2013-08-25T22:18:00.000000+00:00",
        )
        self.assertEqual(properties["last_saved_by"], "Nides")
        self.assertEqual(properties["revision_number"], 3)
        self.assertFalse(corrupted)

    def testParseRelationshipsXMLFile(self):
        """Tests the _ParseRelationshipsXMLFile function."""
        plugin = oxml.OpenXMLPlugin()

        expected_property_files = ["docProps/core.xml", "docProps/app.xml"]

        property_files = plugin._ParseRelationshipsXMLFile(self._RELATIONSHIPS_XML_DATA)
        self.assertEqual(property_files, expected_property_files)

    def testParseFileObject(self):
        """Tests the ParseFileObject function."""
        plugin = oxml.OpenXMLPlugin()
        storage_writer = self._ParseZIPFileWithPlugin(["Document.docx"], plugin)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "application": "Microsoft Office Word",
            "application_version": "14.0000",
            "author": "Nides",
            "creation_time": "2012-11-07T23:29:00.000000+00:00",
            "data_type": "openxml:metadata",
            "edit_duration": 1385,
            "hyperlinks_changed": False,
            "last_printed_time": None,
            "last_saved_by": "Nides",
            "links_up_to_date": False,
            "modification_time": "2013-08-25T22:18:00.000000+00:00",
            "number_of_characters": 13,
            "number_of_characters_with_spaces": 14,
            "number_of_clips": None,
            "number_of_hidden_slides": None,
            "number_of_lines": 1,
            "number_of_pages": 1,
            "number_of_paragraphs": 1,
            "number_of_slides": None,
            "number_of_words": 2,
            "revision_number": 3,
            "scale": False,
            "security_flags": 0,
            "template": "Normal.dotm",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testParsePropertiesXMLFileEdgeCases(self):
        """Tests _ParsePropertiesXMLFile with invalid values and bytes text."""
        plugin = oxml.OpenXMLPlugin()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        xml_data = "".join(
            [
                '<?xml version="1.0" encoding="UTF-8"?>',
                (
                    '<Properties xmlns="http://schemas.openxmlformats.org/'
                    'officeDocument/2006/extended-properties" '
                    'xmlns:dcterms="http://purl.org/dc/terms/">'
                ),
                "<HyperlinksChanged>true</HyperlinksChanged>",
                "<LinksUpToDate>not_a_bool</LinksUpToDate>",
                "<Pages>not_an_int</Pages>",
                "<dcterms:created>not_a_date</dcterms:created>",
                "</Properties>",
            ]
        )
        properties, corrupted = plugin._ParsePropertiesXMLFile(
            parser_mediator, xml_data
        )
        self.assertTrue(corrupted)
        self.assertTrue(properties["hyperlinks_changed"])
        self.assertIsNone(properties["links_up_to_date"])
        self.assertIsNone(properties["number_of_pages"])
        self.assertIsNone(properties["created"])
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 3
        )

        # Test bytes property values (valid UTF-8 and invalid UTF-8).
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        def _ReturnValidBytesElement(unused_xml_data):
            return _FakeXMLElement("{ns}Application", b"Word")

        def _ReturnInvalidBytesElement(unused_xml_data):
            return _FakeXMLElement("{ns}Application", b"Word\xff")

        original_fromstring = oxml.ElementTree.fromstring
        try:
            oxml.ElementTree.fromstring = _ReturnValidBytesElement
            properties, corrupted = plugin._ParsePropertiesXMLFile(parser_mediator, b"")
            self.assertFalse(corrupted)
            self.assertEqual(properties["application"], "Word")

            oxml.ElementTree.fromstring = _ReturnInvalidBytesElement
            properties, corrupted = plugin._ParsePropertiesXMLFile(parser_mediator, b"")
        finally:
            oxml.ElementTree.fromstring = original_fromstring

        self.assertTrue(corrupted)
        self.assertEqual(properties["application"], "Word\\xff")
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testParseZIPFileErrors(self):
        """Tests _ParseZIPFile error handling for relationships and properties."""
        plugin = oxml.OpenXMLPlugin()

        # Error reading/parsing _rels/.rels.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        fake_zip = _FakeZipFile({"_rels/.rels": zipfile.BadZipfile("corrupt")})
        plugin._ParseZIPFile(parser_mediator, fake_zip)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Error reading/parsing a referenced properties XML file.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)
        fake_zip = _FakeZipFile(
            {
                "_rels/.rels": self._RELATIONSHIPS_XML_DATA.encode("utf-8"),
                "docProps/core.xml": KeyError("missing"),
                "docProps/app.xml": b"<invalid xml",
            }
        )
        plugin._ParseZIPFile(parser_mediator, fake_zip)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )

    def testParseRelationshipsNormalizesLeadingSlashAndDeduplicates(self):
        """Tests _ParseRelationshipsXMLFile normalizes leading / and dedupes."""
        plugin = oxml.OpenXMLPlugin()
        relationships_xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<Relationships xmlns="http://schemas.openxmlformats.org/package/'
            b'2006/relationships">'
            b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
            b'package/2006/relationships/metadata/core-properties" '
            b'Target="/docProps/core.xml"/>'
            b'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/'
            b'package/2006/relationships/metadata/core-properties" '
            b'Target="docProps/core.xml"/>'
            b"</Relationships>"
        )
        property_files = plugin._ParseRelationshipsXMLFile(relationships_xml)
        self.assertEqual(property_files, ["docProps/core.xml"])


if __name__ == "__main__":
    unittest.main()
