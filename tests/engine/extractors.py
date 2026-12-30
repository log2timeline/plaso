#!/usr/bin/env python3
"""Tests for the extractor classes."""

import collections
import contextlib
import os
import shutil
import unittest

from dfvfs.helpers import file_system_searcher
from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.lib import errors as dfvfs_errors
from dfvfs.path import factory as path_spec_factory
from dfvfs.resolver import context
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.engine import extractors
from plaso.lib import errors
from plaso.parsers import mediator as parsers_mediator

from tests import test_lib as shared_test_lib
from tests.engine import test_lib


@contextlib.contextmanager
def _PatchAttribute(target, attribute_name, replacement):
    """Temporarily replaces an attribute on a target object, class, or module.

    Args:
      target (object): object, class, or module to modify.
      attribute_name (str): name of the attribute to replace.
      replacement (object): temporary replacement value.

    Yields:
      None: control back to the context block.
    """
    target_dict = getattr(target, "__dict__", None)
    if target_dict is not None:
        has_own_attribute = attribute_name in target_dict
        original_value = target_dict[attribute_name] if has_own_attribute else None
    else:
        has_own_attribute = True
        original_value = getattr(target, attribute_name)

    setattr(target, attribute_name, replacement)
    try:
        yield
    finally:
        if has_own_attribute:
            setattr(target, attribute_name, original_value)
        else:
            delattr(target, attribute_name)


class _FakeFileEntry:
    """Fake dfVFS file entry for testing error and special-entry handling.

    Attributes:
      data_streams (list[object]): data streams of the file entry.
      name (str): name of the file entry.
      path_spec (dfvfs.PathSpec): path specification of the file entry.
      type_indicator (str): dfVFS type indicator.
    """

    def __init__(
        self,
        name="",
        path_spec=None,
        type_indicator=dfvfs_definitions.TYPE_INDICATOR_OS,
        is_allocated=True,
        is_directory=False,
        is_root=False,
    ):
        """Initializes a fake file entry.

        Args:
          name (Optional[str]): name of the file entry.
          path_spec (Optional[dfvfs.PathSpec]): path specification.
          type_indicator (Optional[str]): dfVFS type indicator.
          is_allocated (Optional[bool]): True if the file entry is allocated.
          is_directory (Optional[bool]): True if the file entry is a directory.
          is_root (Optional[bool]): True if the file entry is the root.
        """
        self._file_object = None
        self._is_allocated = is_allocated
        self._is_allocated_error = None
        self._is_device = False
        self._is_directory = is_directory
        self._is_file = False
        self._is_link = False
        self._is_root = is_root
        self._sub_file_entries = []
        self._sub_file_entries_error = None
        self.data_streams = []
        self.name = name
        self.path_spec = path_spec
        self.type_indicator = type_indicator

    @property
    def sub_file_entries(self):
        """list[_FakeFileEntry]: sub file entries.

        Raises:
          Exception: configured sub_file_entries error if set.
        """
        if self._sub_file_entries_error:
            raise self._sub_file_entries_error
        return self._sub_file_entries

    def GetFileObject(self, data_stream_name=""):
        """Retrieves the file-like object.

        Args:
          data_stream_name (Optional[str]): name of the data stream.

        Returns:
          object: configured file object or None.
        """
        _ = data_stream_name
        return self._file_object

    def IsAllocated(self):
        """Determines if the file entry is allocated.

        Returns:
          bool: True if the file entry is allocated.

        Raises:
          Exception: configured allocation error if set.
        """
        if self._is_allocated_error:
            raise self._is_allocated_error
        return self._is_allocated

    def IsDevice(self):
        """Determines if the file entry is a device.

        Returns:
          bool: True if the file entry is a device.
        """
        return self._is_device

    def IsDirectory(self):
        """Determines if the file entry is a directory.

        Returns:
          bool: True if the file entry is a directory.
        """
        return self._is_directory

    def IsFile(self):
        """Determines if the file entry is a file.

        Returns:
          bool: True if the file entry is a file.
        """
        return self._is_file

    def IsLink(self):
        """Determines if the file entry is a link.

        Returns:
          bool: True if the file entry is a link.
        """
        return self._is_link

    def IsRoot(self):
        """Determines if the file entry is the root.

        Returns:
          bool: True if the file entry is the root.
        """
        return self._is_root


class _FailingFileSystem:
    """Fake dfVFS file system whose GetFileEntryByPathSpec raises an error."""

    def __init__(self, error):
        """Initializes a failing file system.

        Args:
          error (Exception): exception to raise on GetFileEntryByPathSpec.
        """
        self._error = error

    def GetFileEntryByPathSpec(self, unused_path_spec):
        """Raises the configured error.

        Raises:
          Exception: configured error.
        """
        raise self._error


class _TestEventDataExtractor(extractors.EventDataExtractor):
    """Event data extractor that records the parsers it tries, for testing.

    Attributes:
      tried_parser_names (list[str]): names of the parsers that were tried.
    """

    def __init__(self, parser_filter_expression=None):
        """Initializes an event data extractor for testing.

        Args:
          parser_filter_expression (Optional[str]): parser filter expression.
        """
        super().__init__(parser_filter_expression=parser_filter_expression)
        self.tried_parser_names = []

    def _ParseFileEntryWithParsers(
        self, parser_mediator, parser_names, file_entry, file_object=None
    ):
        """Parses a file entry with a specific parsers.

        Args:
          parser_mediator (ParserMediator): parser mediator.
          parser_names (set[str]): names of parsers.
          file_entry (dfvfs.FileEntry): file entry.
          file_object (Optional[file]): file-like object to parse.

        Returns:
          int: parse result.
        """
        self.tried_parser_names.extend(sorted(parser_names))
        return super()._ParseFileEntryWithParsers(
            parser_mediator, parser_names, file_entry, file_object=file_object
        )


class EventDataExtractorTest(test_lib.EngineTestCase):
    """Tests for the event data extractor."""

    # pylint: disable=protected-access

    def _CreateParserMediator(self, storage_writer, file_entry=None):
        """Creates a parser mediator.

        Args:
          storage_writer (StorageWriter): storage writer.
          file_entry (Optional[dfvfs.FileEntry]): file entry object being parsed.

        Returns:
          ParserMediator: parser mediator.
        """
        parser_mediator = parsers_mediator.ParserMediator()
        parser_mediator.SetStorageWriter(storage_writer)

        if file_entry:
            parser_mediator.SetFileEntry(file_entry)

        return parser_mediator

    def _ParseDataWithExtractor(self, data, parser_filter_expression):
        """Parses data with an event data extractor.

        Args:
          data (bytes): data to parse.
          parser_filter_expression (str): parser filter expression.

        Returns:
          tuple[int, list[str]]: number of event data extracted and names of
              the parsers that were tried.
        """
        test_extractor = _TestEventDataExtractor(
            parser_filter_expression=parser_filter_expression
        )

        with shared_test_lib.TempDirectory() as temp_directory:
            test_file_path = os.path.join(temp_directory, "bodyfile")
            with open(test_file_path, "wb") as file_object:
                file_object.write(data)

            path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
            )
            resolver_context = context.Context()
            file_entry = path_spec_resolver.Resolver.OpenFileEntry(
                path_spec, resolver_context=resolver_context
            )

            storage_writer = self._CreateStorageWriter()
            parser_mediator = self._CreateParserMediator(
                storage_writer, file_entry=file_entry
            )

            test_extractor.ParseDataStream(parser_mediator, file_entry, "")

            resolver_context.Empty()

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        return number_of_event_data, test_extractor.tried_parser_names

    def _GetTestNTFSFileEntry(self, location, data_stream=None):
        """Retrieves a file entry of the NTFS file system in a test image.

        Args:
          location (str): location of the file entry in the NTFS file system.
          data_stream (Optional[str]): name of the data stream.

        Returns:
          dfvfs.FileEntry: file entry.

        Raises:
          SkipTest: if the path inside the test data directory does not exist and
              the test should be skipped.
        """
        test_file_path = self._GetTestFilePath(["usnjrnl.qcow2"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_QCOW, parent=path_spec
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK_PARTITION,
            location="/p1",
            part_index=2,
            start_offset=0x00007E00,
            parent=path_spec,
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK,
            data_stream=data_stream,
            location=location,
            parent=path_spec,
        )

        return path_spec_resolver.Resolver.OpenFileEntry(path_spec)

    def _GetTestOSFileEntry(self, path_segments):
        """Retrieves a file entry of a test file in the test data directory.

        Args:
          path_segments (list[str]): components of a path to a test file, relative
              to the test_data directory.

        Returns:
          dfvfs.FileEntry: file entry.

        Raises:
          SkipTest: if the path inside the test data directory does not exist and
              the test should be skipped.
        """
        test_file_path = self._GetTestFilePath(path_segments)
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        return path_spec_resolver.Resolver.OpenFileEntry(path_spec)

    def testCheckParserCanProcessFileEntry(self):
        """Tests the _CheckParserCanProcessFileEntry function."""
        test_extractor = extractors.EventDataExtractor(parser_filter_expression="rplog")

        parser = test_extractor._parsers["rplog"]

        file_entry = self._GetTestOSFileEntry(["rp.log"])
        result = test_extractor._CheckParserCanProcessFileEntry(parser, file_entry)
        self.assertTrue(result)

        # Test with a file entry with a different name.
        file_entry = self._GetTestOSFileEntry(["recycler", "INFO2"])
        result = test_extractor._CheckParserCanProcessFileEntry(parser, file_entry)
        self.assertFalse(result)

    def testGetSignatureMatchParserNames(self):
        """Tests the _GetSignatureMatchParserNames function."""
        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="recycle_bin_info2,winevtx"
        )

        file_entry = self._GetTestOSFileEntry(["evtx", "System.evtx"])
        file_object = file_entry.GetFileObject()

        parser_names = test_extractor._GetSignatureMatchParserNames(file_object)
        self.assertEqual(parser_names, ["winevtx"])

        # Test with a file that does not match a signature.
        file_entry = self._GetTestOSFileEntry(["recycler", "INFO2"])
        file_object = file_entry.GetFileObject()

        parser_names = test_extractor._GetSignatureMatchParserNames(file_object)
        self.assertEqual(parser_names, [])

    def testInitializeParserObjects(self):
        """Tests the _InitializeParserObjects function."""
        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="filestat,mft,recycle_bin_info2,usnjrnl,winevtx"
        )

        # The filestat and usnjrnl parsers are kept separate from the other parsers.
        self.assertEqual(
            sorted(test_extractor._parsers.keys()),
            ["mft", "recycle_bin_info2", "winevtx"],
        )
        self.assertEqual(test_extractor._filestat_parser.NAME, "filestat")
        self.assertEqual(test_extractor._mft_parser.NAME, "mft")
        self.assertEqual(test_extractor._usnjrnl_parser.NAME, "usnjrnl")

        # Parsers with format signatures are not in the non-signature parsers.
        self.assertEqual(
            test_extractor._non_sigscan_parser_names, {"recycle_bin_info2"}
        )
        self.assertIsNotNone(test_extractor._format_scanner)

        test_extractor._InitializeParserObjects(
            parser_filter_expression="recycle_bin_info2"
        )

        self.assertEqual(list(test_extractor._parsers.keys()), ["recycle_bin_info2"])
        self.assertIsNone(test_extractor._filestat_parser)
        self.assertIsNone(test_extractor._mft_parser)
        self.assertIsNone(test_extractor._usnjrnl_parser)

    def testIsFormatOfDisabledParsers(self):
        """Tests the _IsFormatOfDisabledParsers function."""
        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="bodyfile"
        )

        file_entry = self._GetTestOSFileEntry(["evtx", "System.evtx"])
        file_object = file_entry.GetFileObject()

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        result = test_extractor._IsFormatOfDisabledParsers(
            parser_mediator, ["winevtx"], file_entry, file_object
        )
        self.assertTrue(result)
        self.assertGreater(parser_mediator.last_activity_timestamp, 0.0)

        # What the disabled parser produces is discarded.
        self.assertEqual(parser_mediator.number_of_produced_event_data, 0)
        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        # Test with a parser that does not support the file.
        result = test_extractor._IsFormatOfDisabledParsers(
            parser_mediator, ["prefetch"], file_entry, file_object
        )
        self.assertFalse(result)

        # Test with a parser that does not exist.
        result = test_extractor._IsFormatOfDisabledParsers(
            parser_mediator, ["bogus"], file_entry, file_object
        )
        self.assertFalse(result)

        # Test that an abort of the extraction stops the disabled parser.
        parser_mediator.SignalAbort()
        result = test_extractor._IsFormatOfDisabledParsers(
            parser_mediator, ["winevtx"], file_entry, file_object
        )
        self.assertFalse(result)

    def testFormatCheckParserMediator(self):
        """Tests the format check parser mediator."""
        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="winevtx"
        )

        file_entry = self._GetTestOSFileEntry(["evtx", "System.evtx"])

        parser_mediator = self._CreateParserMediator(
            self._CreateStorageWriter(), file_entry=file_entry
        )
        parser_mediator.SetTemporaryDirectory("temporary")

        test_mediator = extractors._FormatCheckParserMediator(
            parser_mediator, file_entry
        )
        self.assertEqual(test_mediator.temporary_directory, "temporary")
        self.assertFalse(test_mediator.abort)

        # The parser stops after the first event data.
        with self.assertRaises(extractors._FormatCheckCompleted):
            test_extractor._ParseDataStreamWithParser(
                test_mediator, test_extractor._parsers["winevtx"], file_entry, ""
            )
        self.assertTrue(test_mediator.abort)
        self.assertEqual(test_mediator.number_of_produced_event_data, 1)
        self.assertFalse(parser_mediator.abort)

    def testFormatCheckParserMediatorWithoutAbortCheck(self):
        """Tests the format check with a parser that does not check abort."""
        test_extractor = extractors.EventDataExtractor(parser_filter_expression="mft")

        file_entry = self._GetTestOSFileEntry(["MFT"])

        parser_mediator = self._CreateParserMediator(
            self._CreateStorageWriter(), file_entry=file_entry
        )
        test_mediator = extractors._FormatCheckParserMediator(
            parser_mediator, file_entry
        )

        with self.assertRaises(extractors._FormatCheckCompleted):
            test_extractor._ParseDataStreamWithParser(
                test_mediator, test_extractor._parsers["mft"], file_entry, ""
            )
        self.assertEqual(test_mediator.number_of_produced_event_data, 1)

        result = test_extractor._IsFormatOfDisabledParsers(
            parser_mediator, ["mft"], file_entry, file_entry.GetFileObject()
        )
        self.assertTrue(result)

    def testFormatCheckParserMediatorWithPlugins(self):
        """Tests the format check with a parser that catches every exception."""
        test_extractor = extractors.EventDataExtractor(parser_filter_expression="olecf")

        file_entry = self._GetTestOSFileEntry(["Document.doc"])

        parser_mediator = self._CreateParserMediator(
            self._CreateStorageWriter(), file_entry=file_entry
        )
        test_mediator = extractors._FormatCheckParserMediator(
            parser_mediator, file_entry
        )

        test_extractor._ParseDataStreamWithParser(
            test_mediator, test_extractor._parsers["olecf"], file_entry, ""
        )
        self.assertEqual(test_mediator.number_of_produced_event_data, 1)

        result = test_extractor._IsFormatOfDisabledParsers(
            parser_mediator, ["olecf"], file_entry, file_entry.GetFileObject()
        )
        self.assertTrue(result)

    def testParseDataStreamWithParser(self):
        """Tests the _ParseDataStreamWithParser function."""
        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="recycle_bin_info2"
        )

        file_entry = self._GetTestOSFileEntry(["recycler", "INFO2"])

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        parser = test_extractor._parsers["recycle_bin_info2"]
        test_extractor._ParseDataStreamWithParser(
            parser_mediator, parser, file_entry, ""
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        # Test with a data stream that does not exist.
        with self.assertRaises(RuntimeError):
            test_extractor._ParseDataStreamWithParser(
                parser_mediator, parser, file_entry, "bogus"
            )

    def testParseFileEntryWithParser(self):
        """Tests the _ParseFileEntryWithParser function."""
        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="filestat,recycle_bin,recycle_bin_info2"
        )

        file_entry = self._GetTestOSFileEntry(["recycler", "INFO2"])

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        # Test with a file object parser.
        parser = test_extractor._parsers["recycle_bin_info2"]
        result = test_extractor._ParseFileEntryWithParser(
            parser_mediator, parser, file_entry, file_object=file_entry.GetFileObject()
        )
        self.assertEqual(result, test_extractor._PARSE_RESULT_SUCCESS)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        # Test with a file entry parser.
        result = test_extractor._ParseFileEntryWithParser(
            parser_mediator, test_extractor._filestat_parser, file_entry
        )
        self.assertEqual(result, test_extractor._PARSE_RESULT_SUCCESS)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5)

        # Test with a parser that does not support the file.
        parser = test_extractor._parsers["recycle_bin"]
        result = test_extractor._ParseFileEntryWithParser(
            parser_mediator, parser, file_entry, file_object=file_entry.GetFileObject()
        )
        self.assertEqual(result, test_extractor._PARSE_RESULT_UNSUPPORTED)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 5)

        # Test with an object that is not a parser.
        with self.assertRaises(TypeError):
            test_extractor._ParseFileEntryWithParser(parser_mediator, None, file_entry)

        # Test parser raising OSError / BackEndError returns _PARSE_RESULT_FAILURE.
        def _RaiseOSError(*unused_args, **unused_kwargs):
            raise OSError("read error")

        def _RaiseBackEndError(*unused_args, **unused_kwargs):
            raise dfvfs_errors.BackEndError("backend error")

        parser = test_extractor._parsers["recycle_bin_info2"]
        with _PatchAttribute(parser, "Parse", _RaiseOSError):
            with self.assertLogs("engine", level="WARNING"):
                result = test_extractor._ParseFileEntryWithParser(
                    parser_mediator,
                    parser,
                    file_entry,
                    file_object=file_entry.GetFileObject(),
                )
        self.assertEqual(result, test_extractor._PARSE_RESULT_FAILURE)

        # Failure in _ParseFileEntryWithParsers short-circuits and returns FAILURE.
        with _PatchAttribute(parser, "Parse", _RaiseBackEndError):
            with self.assertLogs("engine", level="WARNING"):
                result = test_extractor._ParseFileEntryWithParsers(
                    parser_mediator,
                    ["recycle_bin_info2", "recycle_bin"],
                    file_entry,
                    file_object=file_entry.GetFileObject(),
                )
        self.assertEqual(result, test_extractor._PARSE_RESULT_FAILURE)

        # Missing file_object in ParseDataStream raises RuntimeError.
        empty_file_entry = _FakeFileEntry()
        with self.assertRaises(RuntimeError):
            test_extractor.ParseDataStream(parser_mediator, empty_file_entry, "")

    def testParseFileEntryWithParsers(self):
        """Tests the _ParseFileEntryWithParsers function."""
        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="recycle_bin,recycle_bin_info2,rplog"
        )

        file_entry = self._GetTestOSFileEntry(["recycler", "INFO2"])

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        result = test_extractor._ParseFileEntryWithParsers(
            parser_mediator,
            ["recycle_bin_info2"],
            file_entry,
            file_object=file_entry.GetFileObject(),
        )
        self.assertEqual(result, test_extractor._PARSE_RESULT_SUCCESS)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        # Test with a parser of which the filters do not match the file entry.
        result = test_extractor._ParseFileEntryWithParsers(
            parser_mediator,
            ["rplog"],
            file_entry,
            file_object=file_entry.GetFileObject(),
        )
        self.assertEqual(result, test_extractor._PARSE_RESULT_SUCCESS)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        # Test without parsers.
        result = test_extractor._ParseFileEntryWithParsers(
            parser_mediator, [], file_entry, file_object=file_entry.GetFileObject()
        )
        self.assertEqual(result, test_extractor._PARSE_RESULT_UNSUPPORTED)

        # Test with a parser that does not support the file.
        result = test_extractor._ParseFileEntryWithParsers(
            parser_mediator,
            ["recycle_bin"],
            file_entry,
            file_object=file_entry.GetFileObject(),
        )
        self.assertEqual(result, test_extractor._PARSE_RESULT_UNSUPPORTED)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        # Test with a parser that is not enabled.
        with self.assertRaises(RuntimeError):
            test_extractor._ParseFileEntryWithParsers(
                parser_mediator,
                ["winevtx"],
                file_entry,
                file_object=file_entry.GetFileObject(),
            )

    def testParseDataStream(self):
        """Tests the ParseDataStream function."""
        test_file_path = self._GetTestFilePath(["recycler", "INFO2"])
        self._SkipIfPathNotExists(test_file_path)

        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="recycle_bin_info2"
        )

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        test_extractor.ParseDataStream(parser_mediator, file_entry, "")

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 4)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseDataStreamWithDisabledSignatureParser(self):
        """Tests the ParseDataStream function with a disabled signature parser."""
        # A Windows Prefetch file is not parsed by the bodyfile parser when the
        # Windows Prefetch parser is disabled.
        test_file_path = self._GetTestFilePath(
            ["winprefetch", "TASKHOST.EXE-3AE259FC.pf"]
        )
        self._SkipIfPathNotExists(test_file_path)

        with open(test_file_path, "rb") as file_object:
            data = file_object.read()

        number_of_event_data, parser_names = self._ParseDataWithExtractor(
            data, "bodyfile"
        )
        self.assertEqual(number_of_event_data, 0)
        self.assertEqual(parser_names, [])

        number_of_event_data, parser_names = self._ParseDataWithExtractor(
            data, "!prefetch"
        )
        self.assertEqual(number_of_event_data, 0)
        self.assertEqual(parser_names, ["czip"])

    def testParseDataStreamWithPolyglot(self):
        """Tests the ParseDataStream function with a polyglot file."""
        # A PE file with an Office Open XML file appended.
        data = []
        for filename in ("test_pe.exe", "Document.docx"):
            test_file_path = self._GetTestFilePath([filename])
            self._SkipIfPathNotExists(test_file_path)

            with open(test_file_path, "rb") as file_object:
                data.append(file_object.read())

        number_of_event_data, parser_names = self._ParseDataWithExtractor(
            b"".join(data), "bodyfile,czip"
        )
        self.assertEqual(number_of_event_data, 1)
        self.assertEqual(parser_names, ["czip"])

    def testParseDataStreamWithSignatureOfDisabledParser(self):
        """Tests the ParseDataStream function with a disabled parser signature."""
        # Bodyfile line where bytes 4 to 8 contain the Windows Prefetch file
        # signature "SCCA" but that is not a Windows Prefetch file.
        data = b"0|/aSCCA|12|r/rrwxr-xr-x|0|0|1|1337961350|1337961350|1337961350|0\n"

        number_of_event_data, parser_names = self._ParseDataWithExtractor(
            data, "bodyfile"
        )
        self.assertEqual(number_of_event_data, 1)
        self.assertEqual(parser_names, ["bodyfile"])

        number_of_event_data, _ = self._ParseDataWithExtractor(data, "!prefetch")
        self.assertEqual(number_of_event_data, 1)

        # Bodyfile line that is similar but does not contain the signature.
        data = b"0|/aSCCB|12|r/rrwxr-xr-x|0|0|1|1337961350|1337961350|1337961350|0\n"

        number_of_event_data, _ = self._ParseDataWithExtractor(data, "bodyfile")
        self.assertEqual(number_of_event_data, 1)

    def testParseDataStreamWithForceParser(self):
        """Tests the ParseDataStream function with force parser."""
        test_file_path = self._GetTestFilePath(["UsnJrnl.raw"])
        self._SkipIfPathNotExists(test_file_path)

        test_extractor = extractors.EventDataExtractor(
            force_parser=True, parser_filter_expression="usnjrnl"
        )

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        test_extractor.ParseDataStream(parser_mediator, file_entry, "")

        number_of_events = storage_writer.GetNumberOfAttributeContainers("event")
        self.assertEqual(number_of_events, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

    def testParseFileEntryMetadata(self):
        """Tests the ParseFileEntryMetadata function."""
        file_entry = self._GetTestOSFileEntry(["recycler", "INFO2"])

        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="filestat,recycle_bin_info2"
        )

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        test_extractor.ParseFileEntryMetadata(parser_mediator, file_entry)

        # Only the file system metadata is parsed, not the content.
        event_data_types = [
            event_data.data_type
            for event_data in storage_writer.GetAttributeContainers("event_data")
        ]
        self.assertEqual(event_data_types, ["fs:stat"])

        # Test without the filestat parser.
        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="recycle_bin_info2"
        )

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        test_extractor.ParseFileEntryMetadata(parser_mediator, file_entry)

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

    def testParseMetadataFile(self):
        """Tests the ParseMetadataFile function."""
        test_extractor = extractors.EventDataExtractor(
            parser_filter_expression="mft,usnjrnl"
        )

        # Test a $MFT metadata file.
        file_entry = self._GetTestNTFSFileEntry("/$MFT")

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        test_extractor.ParseMetadataFile(parser_mediator, file_entry, "")

        event_data_types = collections.Counter(
            [
                event_data.data_type
                for event_data in storage_writer.GetAttributeContainers("event_data")
            ]
        )
        expected_event_data_types = {
            "fs:stat:ntfs": 46,
            "windows:distributed_link_tracking:creation": 2,
        }
        self.assertEqual(event_data_types, expected_event_data_types)

        # Test a $UsnJrnl metadata file.
        file_entry = self._GetTestNTFSFileEntry("/$Extend/$UsnJrnl", data_stream="$J")

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        test_extractor.ParseMetadataFile(parser_mediator, file_entry, "$J")

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 19)

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.assertEqual(event_data.data_type, "fs:ntfs:usn_change")

        # Test a $UsnJrnl metadata file with a data stream other than $J.
        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        test_extractor.ParseMetadataFile(parser_mediator, file_entry, "$Max")

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)

        # Test a file that is not a metadata file.
        file_entry = self._GetTestOSFileEntry(["recycler", "INFO2"])

        storage_writer = self._CreateStorageWriter()
        parser_mediator = self._CreateParserMediator(
            storage_writer, file_entry=file_entry
        )

        test_extractor.ParseMetadataFile(parser_mediator, file_entry, "")

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 0)


class PathSpecExtractorTest(test_lib.EngineTestCase):
    """Tests for the path specification extractor."""

    # pylint: disable=protected-access

    def _GetFilePaths(self, path_specs):
        """Retrieves file paths from path specifications.

        Args:
          path_specs (list[dfvfs.PathSpec]): path specifications.

        Returns:
          list[str]: file paths.
        """
        file_paths = []
        for path_spec in path_specs:
            data_stream = getattr(path_spec, "data_stream", None)
            location = getattr(path_spec, "location", None)
            if location is not None:
                if data_stream:
                    location = f"{location:s}:{data_stream:s}"
                file_paths.append(location)

        return file_paths

    def _GetFindSpecs(self, location_expressions):
        """Retrieves find specifications from location expressions.

        Args:
          location_expressions (list[str]): location regular expressions.

        Returns:
          list[dfvfs.FindSpec]: find specifications for the file system searcher.
        """
        find_specs = []
        for location_expression in location_expressions:
            find_spec = file_system_searcher.FindSpec(
                case_sensitive=False,
                location_regex=location_expression,
                location_separator="/",
            )
            find_specs.append(find_spec)

        return find_specs

    def _GetTestNTFSPathSpec(self, location):
        """Retrieves a path specification of the NTFS file system in a test image.

        Args:
          location (str): location of the file entry in the NTFS file system.

        Returns:
          dfvfs.PathSpec: path specification.

        Raises:
          SkipTest: if the path inside the test data directory does not exist and
              the test should be skipped.
        """
        # Note that the source file is a RAW (VMDK flat) image.
        test_file_path = self._GetTestFilePath(["multi_partition_image.vmdk"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK_PARTITION,
            location="/p1",
            part_index=2,
            start_offset=0x00010000,
            parent=path_spec,
        )
        return path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location=location, parent=path_spec
        )

    def testExtractPathSpecsFromDirectory(self):
        """Tests the _ExtractPathSpecsFromDirectory function."""
        test_file_path = self._GetTestFilePath(["testdir"])
        self._SkipIfPathNotExists(test_file_path)

        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)

        test_extractor = extractors.PathSpecExtractor()

        path_specs = list(test_extractor._ExtractPathSpecsFromDirectory(file_entry))
        paths = self._GetFilePaths(path_specs)

        expected_paths = [
            os.path.join(test_file_path, "filter2.txt"),
            os.path.join(test_file_path, "filter_1.txt"),
            os.path.join(test_file_path, "filter_3.txt"),
        ]
        self.assertEqual(sorted(paths), expected_paths)

        # Test a directory with sub directories.
        path_spec = self._GetTestNTFSPathSpec("/$Extend")
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)

        path_specs = list(test_extractor._ExtractPathSpecsFromDirectory(file_entry))
        paths = self._GetFilePaths(path_specs)

        expected_paths = [
            "/$Extend/$ObjId",
            "/$Extend/$Quota",
            "/$Extend/$Reparse",
            "/$Extend/$RmMetadata",
            "/$Extend/$RmMetadata/$Repair",
            "/$Extend/$RmMetadata/$Repair:$Config",
            "/$Extend/$RmMetadata/$TxfLog",
        ]
        self.assertEqual(sorted(paths), expected_paths)

        # Test with the maximum recursion depth.
        with self.assertRaises(errors.MaximumRecursionDepth):
            list(
                test_extractor._ExtractPathSpecsFromDirectory(
                    file_entry, depth=test_extractor._MAXIMUM_DEPTH
                )
            )

    def testExtractPathSpecsFromFile(self):
        """Tests the _ExtractPathSpecsFromFile function."""
        test_extractor = extractors.PathSpecExtractor()

        # Test a file with a default data stream.
        path_spec = self._GetTestNTFSPathSpec("/file1.txt")
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)

        path_specs = list(test_extractor._ExtractPathSpecsFromFile(file_entry))
        paths = self._GetFilePaths(path_specs)
        self.assertEqual(paths, ["/file1.txt"])

        # Test a file with a default and an alternate data stream.
        path_spec = self._GetTestNTFSPathSpec("/$BadClus")
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)

        path_specs = list(test_extractor._ExtractPathSpecsFromFile(file_entry))
        paths = self._GetFilePaths(path_specs)
        self.assertEqual(sorted(paths), ["/$BadClus", "/$BadClus:$Bad"])

        # The path specification of the file entry should not be changed.
        self.assertIsNone(getattr(file_entry.path_spec, "data_stream", None))

        # Test a directory without a data stream.
        path_spec = self._GetTestNTFSPathSpec("/$Extend")
        file_entry = path_spec_resolver.Resolver.OpenFileEntry(path_spec)

        path_specs = list(test_extractor._ExtractPathSpecsFromFile(file_entry))
        paths = self._GetFilePaths(path_specs)
        self.assertEqual(paths, ["/$Extend"])

    def testExtractPathSpecsFromFileSystem(self):
        """Tests the _ExtractPathSpecsFromFileSystem function."""
        path_spec = self._GetTestNTFSPathSpec("/")
        resolver_context = context.Context()
        test_extractor = extractors.PathSpecExtractor()

        # Test with recursion into the file system.
        path_specs = list(
            test_extractor._ExtractPathSpecsFromFileSystem(
                path_spec, resolver_context=resolver_context
            )
        )
        paths = self._GetFilePaths(path_specs)
        self.assertEqual(len(paths), 22)
        self.assertIn("/file1.txt", paths)
        self.assertIn("/$Extend/$RmMetadata/$Repair:$Config", paths)

        # Test without recursion into the file system.
        path_specs = list(
            test_extractor._ExtractPathSpecsFromFileSystem(
                path_spec, recurse_file_system=False, resolver_context=resolver_context
            )
        )
        self.assertEqual(path_specs, [path_spec])

        # Test with find specifications.
        find_specs = self._GetFindSpecs(["/file[0-9][.]txt"])
        path_specs = list(
            test_extractor._ExtractPathSpecsFromFileSystem(
                path_spec, find_specs=find_specs, resolver_context=resolver_context
            )
        )
        paths = self._GetFilePaths(path_specs)
        self.assertEqual(sorted(paths), ["/file1.txt", "/file2.txt"])

        # Test with a path specification that does not contain a file system.
        test_file_path = self._GetTestFilePath(["recycler", "INFO2"])
        os_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=os_path_spec
        )
        path_specs = list(
            test_extractor._ExtractPathSpecsFromFileSystem(
                path_spec, resolver_context=resolver_context
            )
        )
        self.assertEqual(path_specs, [])

    def testExtractPathSpecsFileSystem(self):
        """Tests the ExtractPathSpecs function on the file system."""
        test_file_paths = []

        test_file_path = self._GetTestFilePath(["syslog.bz2"])
        self._SkipIfPathNotExists(test_file_path)
        test_file_paths.append(test_file_path)

        test_file_path = self._GetTestFilePath(["syslog.tgz"])
        self._SkipIfPathNotExists(test_file_path)
        test_file_paths.append(test_file_path)

        test_file_path = self._GetTestFilePath(["syslog.zip"])
        self._SkipIfPathNotExists(test_file_path)
        test_file_paths.append(test_file_path)

        test_file_path = self._GetTestFilePath(["utmp", "wtmp.1"])
        self._SkipIfPathNotExists(test_file_path)
        test_file_paths.append(test_file_path)

        with shared_test_lib.TempDirectory() as temp_directory:
            for a_file in test_file_paths:
                shutil.copy(a_file, temp_directory)

            source_path_spec = path_spec_factory.Factory.NewPathSpec(
                dfvfs_definitions.TYPE_INDICATOR_OS, location=temp_directory
            )
            resolver_context = context.Context()
            test_extractor = extractors.PathSpecExtractor()
            path_specs = list(
                test_extractor.ExtractPathSpecs(
                    source_path_spec, resolver_context=resolver_context
                )
            )
            self.assertEqual(len(path_specs), 4)

    def testExtractPathSpecsFileSystemWithFindSpecs(self):
        """Tests the ExtractPathSpecs function with find specifications."""
        test_file_path = self._GetTestFilePath(["evtx", "System.evtx"])
        self._SkipIfPathNotExists(test_file_path)

        test_file_path = self._GetTestFilePath(["testdir", "filter_1.txt"])
        self._SkipIfPathNotExists(test_file_path)

        test_file_path = self._GetTestFilePath(["testdir", "filter_3.txt"])
        self._SkipIfPathNotExists(test_file_path)

        location_expressions = [
            "/test_data/testdir/filter_.+[.]txt",
            "/test_data/.+[.]evtx",
            "/test_data/evtx/.+[.]evtx",
            "/AUTHORS",
            "/does_not_exist/some_file_[0-9]+txt",
        ]
        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="."
        )
        resolver_context = context.Context()
        test_extractor = extractors.PathSpecExtractor()

        find_specs = self._GetFindSpecs(location_expressions)
        path_specs = list(
            test_extractor.ExtractPathSpecs(
                source_path_spec,
                find_specs=find_specs,
                resolver_context=resolver_context,
            )
        )
        # Two files with test_data/testdir/filter_*.txt, AUTHORS,
        # test_data/evtx/System.evtx and test_data/evtx/System2.evtx and a symbolic link
        # test_data/link_to_System.evtx.
        self.assertEqual(len(path_specs), 6)

        paths = self._GetFilePaths(path_specs)

        current_directory = os.getcwd()

        expected_path = os.path.join(
            current_directory, "test_data", "testdir", "filter_1.txt"
        )
        self.assertTrue(expected_path in paths)

        expected_path = os.path.join(
            current_directory, "test_data", "testdir", "filter_2.txt"
        )
        self.assertFalse(expected_path in paths)

        expected_path = os.path.join(
            current_directory, "test_data", "testdir", "filter_3.txt"
        )
        self.assertTrue(expected_path in paths)

        expected_path = os.path.join(current_directory, "AUTHORS")
        self.assertTrue(expected_path in paths)

    def testExtractPathSpecsStorageMediaImage(self):
        """Tests the ExtractPathSpecs function an image file.

        The image file contains the following files:
        * logs/hidden.zip
        * logs/sys.tgz

        The hidden.zip file contains one file, syslog, which is the
        same for sys.tgz.

        The end results should therefore be:
        * logs/hidden.zip (unchanged)
        * logs/hidden.zip:syslog (the text file extracted out)
        * logs/sys.tgz (unchanged)
        * logs/sys.tgz (read as a GZIP file, so not compressed)
        * logs/sys.tgz:syslog.gz (A GZIP file from the TAR container)
        * logs/sys.tgz:syslog.gz:syslog (the extracted syslog file)

        This means that the collection script should collect 6 files in total.
        """
        test_file_path = self._GetTestFilePath(["syslog_image.dd"])
        self._SkipIfPathNotExists(test_file_path)

        volume_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=volume_path_spec
        )
        resolver_context = context.Context()
        test_extractor = extractors.PathSpecExtractor()
        path_specs = list(
            test_extractor.ExtractPathSpecs(
                source_path_spec, resolver_context=resolver_context
            )
        )
        self.assertEqual(len(path_specs), 3)

    def testExtractPathSpecsStorageMediaImageWithFilter(self):
        """Tests the ExtractPathSpecs function on an image file with a filter."""
        location_expressions = [
            "/a_directory/.+zip",
            "/a_directory/another.+",
            "/passwords.txt",
        ]
        test_file_path = self._GetTestFilePath(["ímynd.dd"])
        self._SkipIfPathNotExists(test_file_path)

        volume_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=volume_path_spec
        )
        resolver_context = context.Context()
        test_extractor = extractors.PathSpecExtractor()

        find_specs = self._GetFindSpecs(location_expressions)
        path_specs = list(
            test_extractor.ExtractPathSpecs(
                source_path_spec,
                find_specs=find_specs,
                resolver_context=resolver_context,
            )
        )
        self.assertEqual(len(path_specs), 2)

        paths = self._GetFilePaths(path_specs)

        # path_specs[0]
        # path_spec_type: TSK
        # file_path: '/a_directory/another_file'
        # container_path: 'test_data/ímynd.dd'
        # image_offset: 0
        self.assertEqual(paths[0], "/a_directory/another_file")

        # path_specs[1]
        # path_spec_type: TSK
        # file_path: '/passwords.txt'
        # container_path: 'test_data/ímynd.dd'
        # image_offset: 0
        self.assertEqual(paths[1], "/passwords.txt")

    def testExtractPathSpecsStorageMediaImageWithPartitions(self):
        """Tests the ExtractPathSpecs function an image file with partitions.

        The image file contains 2 partitions, p1 and p2, both with a NFTS file systems.
        """
        # Note that the source file is a RAW (VMDK flat) image.
        test_file_path = self._GetTestFilePath(["multi_partition_image.vmdk"])
        self._SkipIfPathNotExists(test_file_path)

        image_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location=test_file_path
        )
        p1_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK_PARTITION,
            location="/p1",
            part_index=2,
            start_offset=0x00010000,
            parent=image_path_spec,
        )
        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=p1_path_spec
        )
        test_extractor = extractors.PathSpecExtractor()

        resolver_context = context.Context()
        path_specs = list(
            test_extractor.ExtractPathSpecs(
                source_path_spec, resolver_context=resolver_context
            )
        )
        expected_paths = [
            "/$AttrDef",
            "/$BadClus",
            "/$BadClus:$Bad",
            "/$Bitmap",
            "/$Boot",
            "/$Extend",
            "/$Extend/$ObjId",
            "/$Extend/$Quota",
            "/$Extend/$Reparse",
            "/$Extend/$RmMetadata",
            "/$Extend/$RmMetadata/$Repair",
            "/$Extend/$RmMetadata/$Repair:$Config",
            "/$Extend/$RmMetadata/$TxfLog",
            "/$LogFile",
            "/$MFT",
            "/$MFTMirr",
            "/$Secure",
            "/$Secure:$SDS",
            "/$UpCase",
            "/$Volume",
            "/file1.txt",
            "/file2.txt",
        ]
        paths = self._GetFilePaths(path_specs)

        self.assertEqual(len(path_specs), len(expected_paths))
        self.assertEqual(sorted(paths), sorted(expected_paths))

        p2_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK_PARTITION,
            location="/p2",
            part_index=3,
            start_offset=0x00510000,
            parent=image_path_spec,
        )
        source_path_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_TSK, location="/", parent=p2_path_spec
        )
        path_specs = list(
            test_extractor.ExtractPathSpecs(
                source_path_spec, resolver_context=resolver_context
            )
        )
        expected_paths = [
            "/$AttrDef",
            "/$BadClus",
            "/$BadClus:$Bad",
            "/$Bitmap",
            "/$Boot",
            "/$Extend",
            "/$Extend/$ObjId",
            "/$Extend/$Quota",
            "/$Extend/$Reparse",
            "/$Extend/$RmMetadata",
            "/$Extend/$RmMetadata/$Repair",
            "/$Extend/$RmMetadata/$Repair:$Config",
            "/$Extend/$RmMetadata/$TxfLog",
            "/$LogFile",
            "/$MFT",
            "/$MFTMirr",
            "/$Secure",
            "/$Secure:$SDS",
            "/$UpCase",
            "/$Volume",
            "/file1_on_part_2.txt",
            "/file2_on_part_2.txt",
        ]
        paths = self._GetFilePaths(path_specs)

        self.assertEqual(len(path_specs), len(expected_paths))
        self.assertEqual(sorted(paths), sorted(expected_paths))

    def testExtractPathSpecsErrorAndSpecialEntryHandling(self):
        """Tests error handling and special entries in PathSpecExtractor."""
        test_extractor = extractors.PathSpecExtractor()
        dummy_spec = path_spec_factory.Factory.NewPathSpec(
            dfvfs_definitions.TYPE_INDICATOR_OS, location="/dummy"
        )

        # Sub-entry raising BackEndError on IsAllocated, TSK $OrphanFiles, and
        # sub-directory raising BackEndError during recursion.
        bad_entry = _FakeFileEntry(path_spec=dummy_spec)
        bad_entry._is_allocated_error = dfvfs_errors.BackEndError("alloc err")

        orphan_entry = _FakeFileEntry(
            name="$OrphanFiles",
            type_indicator=dfvfs_definitions.TYPE_INDICATOR_TSK,
        )

        failing_subdir = _FakeFileEntry(is_directory=True, path_spec=dummy_spec)
        failing_subdir._sub_file_entries_error = dfvfs_errors.BackEndError("subdir err")

        root_entry = _FakeFileEntry(is_root=True)
        root_entry._sub_file_entries = [bad_entry, orphan_entry, failing_subdir]

        with self.assertLogs("engine", level="WARNING"):
            specs = list(test_extractor._ExtractPathSpecsFromDirectory(root_entry))
        self.assertEqual(specs, [dummy_spec])

        # BackEndError raised inside _ExtractPathSpecsFromFileSystem is logged.
        fake_fs = _FailingFileSystem(dfvfs_errors.BackEndError("fs err"))
        with _PatchAttribute(
            path_spec_resolver.Resolver,
            "OpenFileSystem",
            staticmethod(lambda *unused_args, **unused_kwargs: fake_fs),
        ):
            with self.assertLogs("engine", level="WARNING"):
                specs = list(test_extractor._ExtractPathSpecsFromFileSystem(dummy_spec))
        self.assertEqual(specs, [])

        # ExtractPathSpecs with non-file/non-dir/non-device entry logs warning.
        special_entry = _FakeFileEntry()
        with _PatchAttribute(
            path_spec_resolver.Resolver,
            "OpenFileEntry",
            staticmethod(lambda *unused_args, **unused_kwargs: special_entry),
        ):
            with self.assertLogs("engine", level="WARNING"):
                specs = list(test_extractor.ExtractPathSpecs(dummy_spec))
        self.assertEqual(specs, [])


if __name__ == "__main__":
    unittest.main()
