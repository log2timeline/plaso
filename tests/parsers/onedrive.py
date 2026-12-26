#!/usr/bin/env python3
"""Tests for Microsoft OneDrive log file parser."""

import base64
import json
import struct
import unittest

import pycaes

from dfvfs.helpers import fake_file_system_builder

from plaso.lib import errors
from plaso.parsers import onedrive

from tests.parsers import test_lib


class OneDriveTest(test_lib.ParserTestCase):
    """Tests the OneDrive log file parser."""

    # pylint: disable=protected-access

    _AES_KEY = (
        b"\xe5\x06\x02\x00\xa3\x07\xbc\xa8\x04\x77\xf7\xf1\x33\x10\x73\xb7"
        b"\xb2\xfc\x52\x05\xcb\xb1\xdf\x3b\xd0\xc7\x98\x8f\x4e\x5f\x8c\xed"
    )

    _RAW_PARAMETER_DATA_BYTES = (
        b"n\x01\x00\x00pnQNrDddt8-OpipvhdqEoA:\\tv99OFuY_KXMMwlQaXTSjQ\\agYrXq28"
        b"vbJnPpFW_BXEkA\\7Wkdl_bsbhXjgy3mxq5yEg\\-SHZdzOU0wA0iP5IsARudt0nSV1LvP"
        b"W6JoOIFzce_Ck\\8rCHT9NIvsVDQFxNxEN3tg\\ZKekHDq5ByJMCunDdo7QHw\\-Od38zW"
        b"spQ0v9xeoHHteiQ\\LBn1U6SqmvuW-I7vXWfWyRXY7PXItZbDbj7fy52ubH0\\3jxHZ1c8"
        b"WaPczE8XdVpS9A\\aOYl9sH9CRI3lU4XSyMpwg\\GrwrivqnY-LdeR-N5W9Hqw\\gWnvkJ"
        b"Ws277FUkYsqPUHiOedbvQSoMBRQj-u_CotLVk.cpp\x1e\x00\x00\x00CWnpConnManag"
        b"er::AsyncGetProxy\xad\x00\x00\x00\x0e\xda\x04\x80"
    )

    def testProcessRawParameters(self):
        """Tests the _ProcessRawParameters function."""
        parser = onedrive.OneDriveLogFileParser()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        extracted_strings = parser._ProcessRawParameters(
            parser_mediator, self._RAW_PARAMETER_DATA_BYTES, self._AES_KEY, {}
        )

        self.assertEqual(
            extracted_strings,
            [
                (
                    "K:\\dbs\\sh\\odct\\1017_210557\\cmd\\2\\client\\"
                    "onedrive\\Product\\wns\\trans\\WnpConnManager.cpp"
                ),
                "CWnpConnManager::AsyncGetProxy",
            ],
        )

    def testRemovePKCS7Padding(self):
        """Tests the _RemovePKCS7Padding function."""
        parser = onedrive.OneDriveLogFileParser()

        unpadded_data = parser._RemovePKCS7Padding(b"\x08\x08\x08\x08\x08\x08\x08\x08")
        self.assertEqual(unpadded_data, b"")

        unpadded_data = parser._RemovePKCS7Padding(b"\x01\x02\x03\xff\x04\x04\x04\x04")
        self.assertEqual(unpadded_data, b"\x01\x02\x03\xff")

        unpadded_data = parser._RemovePKCS7Padding(b"\x01\x02\x03\x04\x05\x06\xff\x01")
        self.assertEqual(unpadded_data, b"\x01\x02\x03\x04\x05\x06\xff")

        unpadded_data = parser._RemovePKCS7Padding(
            b"\x01\x02\x03\x04\x05\x06\x07\xff\x08\x08\x08\x08\x08\x08\x08\x08"
        )
        self.assertEqual(unpadded_data, b"\x01\x02\x03\x04\x05\x06\x07\xff")

        unpadded_data = parser._RemovePKCS7Padding(
            b"\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c\xff\x02\x02"
        )
        self.assertEqual(
            unpadded_data, b"\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c\xff"
        )

        with self.assertRaises(ValueError):
            parser._RemovePKCS7Padding(b"\x01\x02\x03\x04\x00\x00\x00\x00")

        with self.assertRaises(ValueError):
            parser._RemovePKCS7Padding(b"\x01\x02\x03\x04\xff\xff\xff\xff")

        with self.assertRaises(ValueError):
            parser._RemovePKCS7Padding(b"\x01\x02\x03\xff\x04\xff\x04\x04")

        with self.assertRaises(ValueError):
            parser._RemovePKCS7Padding(b"")

    def testParseGeneralKeyStore(self):
        """Tests the _ParseGeneralKeyStore function."""
        parser = onedrive.OneDriveLogFileParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        def _MakeFileEntry(content):
            file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
            file_system_builder.AddFile("/general.keystore", content)
            return file_system_builder.file_system.GetFileEntryByPath(
                "/general.keystore"
            )

        # Valid 32-byte key.
        encoded_key = base64.b64encode(self._AES_KEY).decode("ascii")
        valid_content = json.dumps([{"Key": encoded_key}]).encode("utf-8")
        key = parser._ParseGeneralKeyStore(
            _MakeFileEntry(valid_content), parser_mediator
        )
        self.assertEqual(key, self._AES_KEY)

        # Invalid JSON structure (not a list / empty).
        key = parser._ParseGeneralKeyStore(_MakeFileEntry(b"{}"), parser_mediator)
        self.assertIsNone(key)

        # Missing Key attribute.
        key = parser._ParseGeneralKeyStore(_MakeFileEntry(b"[{}]"), parser_mediator)
        self.assertIsNone(key)

        # Invalid key size (not 32 bytes).
        short_key = base64.b64encode(b"short").decode("ascii")
        short_content = json.dumps([{"Key": short_key}]).encode("utf-8")
        key = parser._ParseGeneralKeyStore(
            _MakeFileEntry(short_content), parser_mediator
        )
        self.assertIsNone(key)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 3)

    def testDeobfuscateAndDecryptStringsEdgeCases(self):
        """Tests _DeobfuscateStrings and _DecryptStrings edge cases."""
        parser = onedrive.OneDriveLogFileParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        # Empty obfuscated string map returns input unchanged.
        self.assertEqual(parser._DeobfuscateStrings(["abc"], {}), ["abc"])

        # Encrypt a block with invalid PKCS#7 padding (trailing 0x00).
        aes_context = pycaes.context()
        aes_context.set_key(pycaes.crypt_modes.ENCRYPT, self._AES_KEY)
        bad_pad_cipher = pycaes.crypt_cbc(
            aes_context, pycaes.crypt_modes.ENCRYPT, b"\x00" * 16, b"\x00" * 16
        )
        bad_pad_token = (
            base64.urlsafe_b64encode(bad_pad_cipher).decode("ascii").rstrip("=")
        )

        # Encrypt a block with valid PKCS#7 padding (15 bytes of 0x0f) leaving
        # 1 byte (0x41), which is invalid UTF-16-LE.
        bad_utf16_plain = b"A" + (b"\x0f" * 15)
        bad_utf16_cipher = pycaes.crypt_cbc(
            aes_context, pycaes.crypt_modes.ENCRYPT, b"\x00" * 16, bad_utf16_plain
        )
        bad_utf16_token = (
            base64.urlsafe_b64encode(bad_utf16_cipher).decode("ascii").rstrip("=")
        )

        non_b64_token = "!" * 22
        bad_pad_len_token = "A" * 25
        non_aes_block_token = "A" * 24

        result = parser._DecryptStrings(
            parser_mediator,
            self._AES_KEY,
            [
                non_b64_token,
                bad_pad_len_token,
                non_aes_block_token,
                bad_pad_token,
                bad_utf16_token,
            ],
        )
        self.assertEqual(result[0], non_b64_token)
        self.assertEqual(result[1], bad_pad_len_token)
        self.assertEqual(result[2], non_aes_block_token)
        self.assertEqual(result[3], bad_pad_token)
        self.assertEqual(result[4], bad_utf16_token)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 2)

    def testParseFileEntryUncompressedAndErrors(self):
        """Tests ParseFileEntry with uncompressed data and error conditions."""
        parser = onedrive.OneDriveLogFileParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        def _MakeFileEntry(data, keystore_content=None):
            file_system_builder = fake_file_system_builder.FakeFileSystemBuilder()
            file_system_builder.AddFile("/test.odl", data)
            if keystore_content is not None:
                file_system_builder.AddFile("/general.keystore", keystore_content)
            return file_system_builder.file_system.GetFileEntryByPath("/test.odl")

        # Invalid file header -> WrongParser.
        with self.assertRaises(errors.WrongParser):
            parser.ParseFileEntry(parser_mediator, _MakeFileEntry(b"BADHEADER"))

        header = b"EBFGONED" + (b"\x00" * 248)

        # Corrupted compressed stream -> extraction warning.
        bad_gzip = header + parser.COMPRESSED_BLOCK_SIGNATURE + b"\xff\xff\xff"
        parser.ParseFileEntry(parser_mediator, _MakeFileEntry(bad_gzip))
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        # Invalid data block signature -> extraction warning.
        bad_sig = header + (b"\x00" * 16)
        parser.ParseFileEntry(parser_mediator, _MakeFileEntry(bad_sig))
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 2
        )

        # Valid uncompressed block + trailing corrupt block header + keystore.
        code_filename = b"test.cpp"
        code_function_name = b"TestFunc"
        raw_params = struct.pack("<I", 4) + b"abcd"
        odl_block = struct.pack(
            "<I8sII8s",
            len(code_filename),
            code_filename,
            0,
            len(code_function_name),
            code_function_name,
        )
        block_header = struct.pack(
            "<QQII16sIIII",
            0xFFEEDDCC,
            1669333308678,
            0,
            0,
            b"\x00" * 16,
            0,
            0,
            len(odl_block) + len(raw_params),
            0,
        )
        encoded_key = base64.b64encode(self._AES_KEY).decode("ascii")
        keystore_bytes = json.dumps([{"Key": encoded_key}]).encode("utf-8")

        uncompressed_data = (
            header + block_header + odl_block + raw_params + (b"\x00" * 64)
        )
        parser.ParseFileEntry(
            parser_mediator,
            _MakeFileEntry(uncompressed_data, keystore_content=keystore_bytes),
        )

        # Truncated data block after valid header -> warning and return.
        truncated_block_header = struct.pack(
            "<QQII16sIIII",
            0xFFEEDDCC,
            1669333308678,
            0,
            0,
            b"\x00" * 16,
            0,
            0,
            100,
            0,
        )
        truncated_block_data = header + truncated_block_header + struct.pack("<I", 9999)
        parser.ParseFileEntry(parser_mediator, _MakeFileEntry(truncated_block_data))

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 4)

        # Oversized file, invalid keystore JSON/key/base64/length, and negative
        # raw_parameters_size.
        class _LargeFileEntry:
            """File entry stub exceeding _MAXIMUM_FILE_SIZE."""

            size = parser._MAXIMUM_FILE_SIZE + 1

            def GetFileObject(self):
                """Returns None."""
                return None

        parser.ParseFileEntry(parser_mediator, _LargeFileEntry())

        class _NoFileObjectEntry:
            """File entry stub returning None from GetFileObject."""

            name = "empty.keystore"
            size = 10

            def GetFileObject(self):
                """Returns None."""
                return None

        self.assertEqual(parser._ParseObfuscatedStringMap(_NoFileObjectEntry()), {})
        self.assertIsNone(
            parser._ParseGeneralKeyStore(_NoFileObjectEntry(), parser_mediator)
        )
        parser.ParseFileEntry(parser_mediator, _NoFileObjectEntry())

        for bad_keystore in (
            b"{not-json",
            b"[{}]",
            b'[{"Key": "!!!bad-base64!!!"}]',
            json.dumps([{"Key": base64.b64encode(b"short").decode("ascii")}]).encode(
                "utf-8"
            ),
        ):
            ks_entry = _MakeFileEntry(
                header + (b"\x00" * 16), keystore_content=bad_keystore
            )
            ks_file = ks_entry.GetParentFileEntry().GetSubFileEntryByName(
                "general.keystore"
            )
            self.assertIsNone(parser._ParseGeneralKeyStore(ks_file, parser_mediator))

        # Negative raw_parameters_size (header.data_size < odl_data_block size).
        neg_block_header = struct.pack(
            "<QQII16sIIII", 0xFFEEDDCC, 1669333308678, 0, 0, b"\x00" * 16, 0, 0, 1, 0
        )
        parser.ParseFileEntry(
            parser_mediator, _MakeFileEntry(header + neg_block_header + odl_block)
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 10
        )

    def testParse(self):
        """Tests the Parse function."""
        parser = onedrive.OneDriveLogFileParser()

        storage_writer = self._ParseFile(
            ["SyncEngine-2022-11-24.2341.10688.1.odlgz"], parser
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 3038)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_event_data, 0)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_event_data, 0)

        expected_event_values = {
            "data_type": "windows:onedrive:log",
            "code_filename": "SyncServiceProxy.cpp",
            "code_function_name": "SyncServiceProxy::OnDownloadedSelectiveSyncEntries",
            "decoded_parameters": [
                "test document.docx",
                "Document",
                "B201A0178F192B2B!107",
                "B201A0178F192B2B!107.10",
                "B201A0178F192B2B!101",
            ],
            "raw_parameters": (
                b"\x10\x00\x00\x00TaxRagRight.docx\x08\x00\x00\x00Document\x14\x00"
                b"\x00\x00B201A0178F192B2B!107\x17\x00\x00\x00B201A0178F192B2B!107"
                b".10\x14\x00\x00\x00B201A0178F192B2B!101\x00".hex()
            ),
            "recorded_time": "2022-11-24T23:41:48.678+00:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2700)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
