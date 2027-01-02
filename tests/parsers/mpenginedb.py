#!/usr/bin/env python3
"""Tests for the Microsoft Defender MpEngineDb (mpenginedb.db) parser."""

import io
import os
import sqlite3
import struct
import tempfile
import unittest

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.path import factory as path_spec_factory

from plaso.lib import errors
from plaso.parsers import mpenginedb

from tests.parsers import test_lib


class _TestFileObject(io.BytesIO):
    """Test file-like object."""

    def __init__(self, data, error_message=None, size=None):
        """Initializes a test file-like object.

        Args:
          data (bytes): data.
          error_message (Optional[str]): message of the error to raise on read,
              where None represents no error.
          size (Optional[int]): reported size, where None represents the size of
              the data.
        """
        super().__init__(data)
        self._error_message = error_message
        self._size = len(data) if size is None else size

    # pylint: disable=invalid-name

    def get_size(self):
        """Retrieves the size."""
        return self._size

    def read(self, size=-1):
        """Reads data."""
        if self._error_message:
            raise OSError(self._error_message)

        return super().read(size)


class _TestFileSystem:
    """Test file system."""

    type_indicator = dfvfs_definitions.TYPE_INDICATOR_FAKE

    def __init__(self, file_entry):
        """Initializes a test file system.

        Args:
          file_entry (_TestFileEntry): file entry.
        """
        super().__init__()
        self._file_entry = file_entry

    def GetFileEntryByPathSpec(self, unused_path_spec):
        """Retrieves the file entry."""
        return self._file_entry


class _TestFileEntry:
    """Test file entry."""

    name = "mpenginedb.db"

    def __init__(self, file_object, file_system=None):
        """Initializes a test file entry.

        Args:
          file_object (_TestFileObject): file-like object.
          file_system (Optional[_TestFileSystem]): file system.
        """
        super().__init__()
        self._file_object = file_object
        self._file_system = file_system
        self.path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_FAKE, location="/mpenginedb.db"
        )

    def GetFileObject(self):
        """Retrieves the file-like object."""
        return self._file_object

    def GetFileSystem(self):
        """Retrieves the file system."""
        return self._file_system


class MpEngineDbParserTest(test_lib.ParserTestCase):
    """Tests for the Microsoft Defender MpEngineDb parser."""

    # pylint: disable=protected-access

    def _CreateWriteAheadLog(self, parser, page_size, frames):
        """Creates a synthetic WAL with empty pages.

        Args:
          parser (MpEngineDbParser): parser.
          page_size (int): database page size.
          frames (list[tuple[int, int]]): page number and commit size per frame.

        Returns:
          bytes: WAL data.
        """
        wal_data = struct.pack(">6I", 0x377F0682, 3007000, page_size, 0, 1, 2)
        sum1, sum2 = parser._CalculateWalChecksum(wal_data, 0, 0, False)
        wal_data += struct.pack(">2I", sum1, sum2)

        page_data = bytes(page_size)
        for page_number, commit_size in frames:
            frame_header = struct.pack(">2I", page_number, commit_size)
            sum1, sum2 = parser._CalculateWalChecksum(
                frame_header + page_data, sum1, sum2, False
            )
            wal_data += frame_header + struct.pack(">4I", 1, 2, sum1, sum2) + page_data

        return wal_data

    def _ReadTestFile(self, filename):
        """Reads a test file.

        Args:
          filename (str): name of the file in the test data directory.

        Returns:
          bytes: content of the test file.
        """
        test_file_path = self._GetTestFilePath([filename])
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            return file_object.read()

    def _ParseEncryptedDatabase(
        self, statements, page_size=4096, wal_data=None, encrypt=True
    ):
        """Parses a synthetic encrypted database.

        Args:
          statements (list[str]): SQL statements to create the database.
          page_size (Optional[int]): database page size.
          wal_data (Optional[bytes]): WAL data.
          encrypt (Optional[bool]): True if the database should be encrypted.

        Returns:
          FakeStorageWriter: storage writer.
        """
        parser = mpenginedb.MpEngineDbParser()

        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = os.path.join(temporary_directory, "mpenginedb.db")

            connection = sqlite3.connect(database_path)
            connection.execute(f"PRAGMA page_size = {page_size:d}")
            for statement in statements:
                connection.execute(statement)
            connection.commit()
            connection.close()

            with open(database_path, "rb") as file_object:
                database_data = file_object.read()

            if encrypt:
                key_stream = parser._GetKeyStream(page_size)
                database_data = b"".join(
                    parser._DecryptPage(
                        database_data[offset : offset + page_size],
                        offset // page_size + 1,
                        key_stream,
                    )
                    for offset in range(0, len(database_data), page_size)
                )

            with open(database_path, "wb") as file_object:
                file_object.write(database_data)

            if wal_data is not None:
                with open(f"{database_path:s}-wal", "wb") as file_object:
                    file_object.write(wal_data)

            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=database_path
            )
            return self._ParseFileByPathSpec(path_spec, parser)

    def testDecryptDatabase(self):
        """Tests the _DecryptDatabase function."""
        parser = mpenginedb.MpEngineDbParser()

        database_data = self._ReadTestFile("mpenginedb.db")
        wal_data = self._ReadTestFile("mpenginedb.db-wal")

        decrypted_data = parser._DecryptDatabase(database_data, None)
        self.assertEqual(decrypted_data[:15], b"SQLite format 3")
        self.assertEqual(len(decrypted_data), len(database_data))

        decrypted_wal_data = parser._DecryptDatabase(database_data, wal_data)
        self.assertEqual(decrypted_wal_data[:15], b"SQLite format 3")
        # The WAL of the test file shrinks the database from 184 to 171 pages.
        self.assertNotEqual(len(decrypted_wal_data), len(decrypted_data))
        self.assertNotEqual(decrypted_wal_data, decrypted_data)

        # A WAL with a corrupt header is ignored.
        corrupt_wal_data = bytearray(wal_data)
        corrupt_wal_data[8] ^= 0xFF
        decrypted_corrupt_data = parser._DecryptDatabase(
            database_data, bytes(corrupt_wal_data)
        )
        self.assertEqual(decrypted_corrupt_data, decrypted_data)

        # A WAL that is smaller than the WAL header is ignored.
        decrypted_small_data = parser._DecryptDatabase(database_data, wal_data[:16])
        self.assertEqual(decrypted_small_data, decrypted_data)

        # A WAL with a corrupt header checksum is ignored.
        corrupt_wal_data = bytearray(wal_data)
        corrupt_wal_data[24] ^= 0xFF
        decrypted_corrupt_data = parser._DecryptDatabase(
            database_data, bytes(corrupt_wal_data)
        )
        self.assertEqual(decrypted_corrupt_data, decrypted_data)

        # A WAL with a frame with a different salt is ignored.
        corrupt_wal_data = bytearray(wal_data)
        corrupt_wal_data[32 + 8] ^= 0xFF
        decrypted_corrupt_data = parser._DecryptDatabase(
            database_data, bytes(corrupt_wal_data)
        )
        self.assertEqual(decrypted_corrupt_data, decrypted_data)

        # A WAL with a corrupt frame checksum is ignored.
        corrupt_wal_data = bytearray(wal_data)
        corrupt_wal_data[32 + 24 + 100] ^= 0xFF
        decrypted_corrupt_data = parser._DecryptDatabase(
            database_data, bytes(corrupt_wal_data)
        )
        self.assertEqual(decrypted_corrupt_data, decrypted_data)

    def testDecryptDatabaseWithUnknownKey(self):
        """Tests the _DecryptDatabase function with unsupported data."""
        parser = mpenginedb.MpEngineDbParser()

        with self.assertRaises(errors.WrongParser):
            parser._DecryptDatabase(b"SQLite format 3\x00" + bytes(4096), None)

        with self.assertRaises(errors.WrongParser):
            parser._DecryptDatabase(os.urandom(8192), None)

        with self.assertRaises(errors.WrongParser):
            parser._DecryptDatabase(b"too small", None)

        # A supported page size with data that is not encrypted with the known key.
        with self.assertRaises(errors.WrongParser):
            parser._DecryptDatabase(
                bytes(16) + struct.pack(">H", 4096) + bytes(4080), None
            )

    def testDecryptDatabaseWithUnsupportedPageSize(self):
        """Tests the _DecryptDatabase function with an unsupported page size."""
        parser = mpenginedb.MpEngineDbParser()

        for page_size in (0, 1000):
            database_data = (
                parser._ENCRYPTED_SIGNATURE + struct.pack(">H", page_size) + bytes(4078)
            )
            with self.assertRaisesRegex(
                errors.WrongParser, f"Unsupported page size: {page_size:d}"
            ):
                parser._DecryptDatabase(database_data, None)

    def testDecryptDatabaseWithTruncatedFile(self):
        """Tests the _DecryptDatabase function with less data than a page."""
        parser = mpenginedb.MpEngineDbParser()

        database_data = self._ReadTestFile("mpenginedb.db")

        with self.assertRaises(errors.WrongParser):
            parser._DecryptDatabase(database_data[:100], None)

        with self.assertRaises(errors.WrongParser):
            parser._DecryptDatabase(database_data[:4095], None)

    def testApplyWriteAheadLogWithTruncatedFrame(self):
        """Tests the _ApplyWriteAheadLog function with a truncated frame."""
        parser = mpenginedb.MpEngineDbParser()

        # Create a WAL with a committed, an uncommitted and a truncated frame.
        page_size = 4096
        wal_data = self._CreateWriteAheadLog(
            parser, page_size, [(1, 3), (2, 0), (3, 3)]
        )

        pages = {}
        database_size = parser._ApplyWriteAheadLog(
            wal_data[:-100], page_size, parser._GetKeyStream(page_size), pages
        )
        self.assertEqual(database_size, 3)
        self.assertEqual(list(pages), [1])

    def testApplyWriteAheadLogWithUnsupportedCommitSize(self):
        """Tests the _ApplyWriteAheadLog function with a commit that is too large."""
        parser = mpenginedb.MpEngineDbParser()

        page_size = 4096
        maximum_commit_size = parser._MAXIMUM_FILE_SIZE // page_size

        # Create a WAL with 2 frames, where the commit of the second frame exceeds
        # the maximum file size.
        wal_data = self._CreateWriteAheadLog(
            parser, page_size, [(1, maximum_commit_size), (2, maximum_commit_size + 1)]
        )

        pages = {}
        database_size = parser._ApplyWriteAheadLog(
            wal_data, page_size, parser._GetKeyStream(page_size), pages
        )
        self.assertEqual(database_size, maximum_commit_size)
        self.assertEqual(list(pages), [1])

    def testGetFormatSpecification(self):
        """Tests the GetFormatSpecification function."""
        parser = mpenginedb.MpEngineDbParser()

        format_specification = parser.GetFormatSpecification()
        self.assertIsNotNone(format_specification)
        self.assertEqual(len(format_specification.signatures), 1)

        signature = format_specification.signatures[0]
        self.assertEqual(signature.offset, 0)
        self.assertEqual(
            parser._XorData(signature.pattern, parser._GetKeyStream(16)),
            b"SQLite format 3\x00",
        )

    def testParseFileEntryWithUnsupportedFileSize(self):
        """Tests the ParseFileEntry function with a file that is too large."""
        parser = mpenginedb.MpEngineDbParser()
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(storage_writer)

        file_object = _TestFileObject(b"", size=parser._MAXIMUM_FILE_SIZE + 1)
        file_entry = _TestFileEntry(file_object)

        with self.assertRaisesRegex(errors.WrongParser, "too large"):
            parser.ParseFileEntry(parser_mediator, file_entry)

        self.assertTrue(file_object.closed)

    def testParseFileEntryWithUnsupportedWriteAheadLog(self):
        """Tests the ParseFileEntry function with a WAL that cannot be used."""
        parser = mpenginedb.MpEngineDbParser()
        database_data = self._ReadTestFile("mpenginedb.db")

        for wal_file_object in (
            _TestFileObject(b"", error_message="read error"),
            _TestFileObject(b"", size=parser._MAXIMUM_FILE_SIZE + 1),
        ):
            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(storage_writer)

            file_object = _TestFileObject(database_data)
            file_system = _TestFileSystem(_TestFileEntry(wal_file_object))
            file_entry = _TestFileEntry(file_object, file_system=file_system)
            parser_mediator.SetFileEntry(file_entry)

            parser.ParseFileEntry(parser_mediator, file_entry)

            # The events of the database without the WAL are still extracted.
            number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
                "event_data"
            )
            self.assertEqual(number_of_event_data, 2915)

            number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
                "extraction_warning"
            )
            self.assertEqual(number_of_warnings, 1)

            self.assertTrue(file_object.closed)
            self.assertTrue(wal_file_object.closed)

    def testParseEmptyFile(self):
        """Tests the Parse function on an empty file."""
        parser = mpenginedb.MpEngineDbParser()
        storage_writer = self._ParseFile(["empty_file"], parser)

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)

    def testParseWithoutWriteAheadLog(self):
        """Tests the Parse function without a WAL file."""
        storage_writer = self._ParseEncryptedDatabase(
            [
                "CREATE TABLE AttributePersistContext (FilePath TEXT, Context TEXT, "
                "InsertTime INTEGER, ExpireTime INTEGER)",
                "INSERT INTO AttributePersistContext VALUES ('a', 'b', 1, NULL)",
            ]
        )

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)

        # The timestamps are not plausible and are ignored.
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(
            event_data,
            {"context": "b", "expiration_time": None, "insertion_time": None},
        )

    def testParseWithMaximumPageSize(self):
        """Tests the Parse function with a page size of 65536."""
        storage_writer = self._ParseEncryptedDatabase(
            [
                "CREATE TABLE AttributePersistContext (FilePath TEXT, Context TEXT, "
                "InsertTime INTEGER, ExpireTime INTEGER)",
                "INSERT INTO AttributePersistContext VALUES ('a', 'b', 1, NULL)",
            ],
            page_size=65536,
        )

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 1)
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, {"context": "b", "path": "a"})

    def testParseWithMissingAndMalformedValues(self):
        """Tests the Parse function with missing tables and unexpected values."""
        storage_writer = self._ParseEncryptedDatabase(
            [
                "CREATE TABLE FileHashes (VSN, FileID, USN, InstanceTimeStamp, SHA1, "
                "MD5, SHA256, CTPH)",
                "INSERT INTO FileHashes VALUES (NULL, NULL, 1, NULL, x'', NULL, "
                "NULL, NULL)",
                "CREATE TABLE BackupProcessInfo (FilePath TEXT)",
                "CREATE TABLE RollingQueuesValues (EntryTable, EntryKey, EntryValue, "
                "InsertTime, ExpireTime)",
                "INSERT INTO RollingQueuesValues VALUES (NULL, 'pid:7,ProcessStart:1',"
                " NULL, NULL, NULL)",
                "INSERT INTO RollingQueuesValues VALUES ('pid:8,ProcessStart:2', 'k',"
                " NULL, NULL, NULL)",
                "INSERT INTO RollingQueuesValues VALUES ('q', 'k', '{\"a\": 1', NULL,"
                " NULL)",
                "INSERT INTO RollingQueuesValues VALUES ('q', 'k', '{\"ProcessId\": "
                '"pid:9,ProcessStart:3", "Process_Img": 5}\', NULL, NULL)',
                "INSERT INTO RollingQueuesValues VALUES ('q', 'k', '{\"ProcessId\": "
                "5}', NULL, NULL)",
                "INSERT INTO RollingQueuesValues VALUES ('q', 'k', '[1]', NULL, NULL)",
            ]
        )

        # The FileHashes row and 6 RollingQueuesValues rows.
        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 7)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(
            event_data,
            {
                "md5_hash": None,
                "mft_entry": None,
                "ssdeep_hash": None,
                "volume_serial_number": None,
            },
        )

        expected_pids = [7, 8, None, 9, None, None]
        for index, pid in enumerate(expected_pids, start=1):
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            self.CheckEventData(event_data, {"process_identifier": pid})

    def testParseWithBinaryValues(self):
        """Tests the Parse function with binary values in other columns."""
        storage_writer = self._ParseEncryptedDatabase(
            [
                "CREATE TABLE AttributePersistContext (FilePath TEXT, Context TEXT, "
                "InsertTime INTEGER, ExpireTime INTEGER)",
                "INSERT INTO AttributePersistContext VALUES (x'ff', 'b', 1, NULL)",
                "INSERT INTO AttributePersistContext VALUES ('c', 'd', 1, NULL)",
                "CREATE TABLE BackupProcessInfo (FilePath, NextUSN, "
                "ImpactedCBPNameSpaces, InstanceTimeStamp)",
                "INSERT INTO BackupProcessInfo VALUES ('e', x'01', x'02', NULL)",
                "CREATE TABLE FileHashes (VSN, FileID, USN, InstanceTimeStamp, SHA1, "
                "MD5, SHA256, CTPH)",
                "INSERT INTO FileHashes VALUES (1, 2, x'03', NULL, x'04', NULL, "
                "NULL, NULL)",
                "CREATE TABLE FileLowFiAsync (FileName, SigSeq, SigSha, SigIsSync, "
                "InstanceTimeStamp)",
                "INSERT INTO FileLowFiAsync VALUES (x'05', x'06', x'07', 1, NULL)",
                "CREATE TABLE RollingQueuesValues (EntryTable, EntryKey, EntryValue, "
                "InsertTime, ExpireTime)",
                "INSERT INTO RollingQueuesValues VALUES (x'08', x'09', x'0a', NULL, "
                "NULL)",
            ]
        )

        expected_event_values = [
            {"_corrupted": True, "context": "b", "path": None},
            {"_corrupted": False, "context": "d", "path": "c"},
            {
                "_corrupted": True,
                "impacted_namespaces": None,
                "next_usn": None,
                "path": "e",
            },
            {"_corrupted": True, "md5_hash": "04", "usn": None},
            {
                "_corrupted": True,
                "path": None,
                "signature_sequence": None,
                "signature_sha1": "07",
            },
            {
                "_corrupted": True,
                "entry_key": None,
                "entry_value": None,
                "queue_name": None,
            },
        ]
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("event_data"),
            len(expected_event_values),
        )
        for index, expected_values in enumerate(expected_event_values):
            event_data = storage_writer.GetAttributeContainerByIndex(
                "event_data", index
            )
            for name, value in expected_values.items():
                self.assertEqual(getattr(event_data, name), value)

    def testParseWithDeeplyNestedJson(self):
        """Tests the Parse function with deeply nested JSON."""
        entry_value = '{"a":' + "[" * 100000
        storage_writer = self._ParseEncryptedDatabase(
            [
                "CREATE TABLE RollingQueuesValues (EntryTable, EntryKey, EntryValue, "
                "InsertTime, ExpireTime)",
                f"INSERT INTO RollingQueuesValues VALUES ('q', 'k', '{entry_value:s}',"
                " NULL, NULL)",
                "INSERT INTO RollingQueuesValues VALUES ('q', 'l', 'v', NULL, NULL)",
            ]
        )

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 2)

    def testParseWithQueryError(self):
        """Tests the Parse function with a table that cannot be queried."""
        storage_writer = self._ParseEncryptedDatabase(
            ["CREATE TABLE AttributePersistContext (FilePath TEXT)"]
        )

        self.assertEqual(storage_writer.GetNumberOfAttributeContainers("event_data"), 0)
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testParseWithUnsupportedRow(self):
        """Tests the Parse function with a row that cannot be read."""
        storage_writer = self._ParseEncryptedDatabase(
            [
                "CREATE TABLE AttributePersistContext (FilePath TEXT, Context TEXT, "
                "InsertTime INTEGER, ExpireTime INTEGER)",
                "INSERT INTO AttributePersistContext VALUES ('a', 'b', 1, NULL)",
                "INSERT INTO AttributePersistContext VALUES ('c', 'd', 1, NULL)",
                "INSERT INTO AttributePersistContext VALUES (CAST(x'ff' AS TEXT), 'b', "
                "1, NULL)",
            ]
        )

        # The rows before the row that cannot be read are extracted, except for the
        # last one with Python 3.10, of which sqlite3 reads one row ahead.
        self.assertIn(
            storage_writer.GetNumberOfAttributeContainers("event_data"), (1, 2)
        )
        self.assertEqual(
            storage_writer.GetNumberOfAttributeContainers("extraction_warning"), 1
        )

    def testParseWithInvalidDatabase(self):
        """Tests the Parse function with an unreadable decrypted database."""
        parser = mpenginedb.MpEngineDbParser()
        key_stream = parser._GetKeyStream(4096)
        page = b"SQLite format 3\x00" + struct.pack(">H", 4096) + bytes(4078)

        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = os.path.join(temporary_directory, "mpenginedb.db")
            with open(database_path, "wb") as file_object:
                file_object.write(parser._DecryptPage(page, 1, key_stream))

            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=database_path
            )
            with self.assertRaises(errors.WrongParser):
                self._ParseFileByPathSpec(path_spec, parser)

    def testParse(self):
        """Tests the Parse function."""
        parser = mpenginedb.MpEngineDbParser()
        storage_writer = self._ParseFile(["mpenginedb.db"], parser)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        # AttributePersistContext: 999, BackupProcessInfo: 1837, FileHashes: 3,
        # FileLowFiAsync: 12 and RollingQueuesValues: 65.
        self.assertEqual(number_of_event_data, 2916)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "context": "processed",
            "data_type": "windows:defender:mpenginedb:attribute_persist_context",
            "expiration_time": "2027-01-11T07:16:59.9078663+00:00",
            "insertion_time": "2026-11-12T07:16:59.9078790+00:00",
            "path": (
                "ENG:OFNPROCESSED:c:\\program files\\windowsapps\\"
                "microsoft.windowsfeedbackhub_1.2401.20253.0_x64__8wekyb3d8bbwe\\"
                "assets\\feedbackhubsplashscreen.scale-200_altform-colorful.png"
            ),
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "windows:defender:mpenginedb:backup_process_info",
            "impacted_namespaces": None,
            "instance_time": "2026-11-06T05:41:48.0594788+00:00",
            "next_usn": 46677456,
            "path": "C:\\Windows\\System32\\svchost.exe",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 999)
        self.CheckEventData(event_data, expected_event_values)

        # Note that the MD5 hash is stored in the column named SHA1 and the SHA-1
        # hash in the column named MD5.
        expected_event_values = {
            "data_type": "windows:defender:mpenginedb:file_hash",
            "instance_time": "2026-11-06T21:48:08.8014236+00:00",
            "md5_hash": "2ffd9717cf6df99d2402cd62662d6541",
            "mft_entry": 35754,
            "mft_sequence_number": 5,
            "sha1_hash": "c34da1b677a4924a3c780b6f3cb47fef0e80b667",
            "sha256_hash": (
                "d5e2f177b61d8757e5f8ec29538d6b344f394dc5eda4e30675f22c352929c4a1"
            ),
            "ssdeep_hash": (
                "3072:ExELHU4wV49XZiR5CC+fXcRKt1bHQ5iDZApilLCAreXLUsXYgcu3/oMfI:"
                "9TtwV4FCz+kILHQKAIAugcuPbf"
            ),
            "usn": 56214888,
            "volume_serial_number": 539055321,
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2836)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "windows:defender:mpenginedb:low_fidelity",
            "instance_time": "2026-11-09T05:44:25.3727834+00:00",
            "is_synchronous": True,
            "path": "C:\\Users\\ADMINI~1\\AppData\\Local\\Temp\\PCWC576.xml",
            "signature_sequence": 141730041757388,
            "signature_sha1": "be1de0776b0d5028a57e0ebda0fbb8dc49d8d2dd",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2839)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "data_type": "windows:defender:mpenginedb:rolling_queue",
            "entry_key": "c:\\windows\\sysmondrv.sys",
            "expiration_time": "2027-11-01T06:46:59.9386278+00:00",
            "insertion_time": "2026-11-06T06:46:59.9386278+00:00",
            "process_identifier": 5704,
            "process_image": "\\Device\\HarddiskVolume3\\lab\\Sysmon64.exe",
            "process_start_time": "2026-11-06T06:46:55.6769521+00:00",
            "queue_name": "RQ_RecentExecDropped",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2851)
        self.CheckEventData(event_data, expected_event_values)


if __name__ == "__main__":
    unittest.main()
