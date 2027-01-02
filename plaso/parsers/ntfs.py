"""Parser for NTFS metadata files."""

import os
import uuid

from dfdatetime import filetime as dfdatetime_filetime

import pyfsntfs

from plaso.containers import events
from plaso.containers import windows_events
from plaso.lib import dtfabric_helper
from plaso.lib import errors
from plaso.lib import specification
from plaso.parsers import interface
from plaso.parsers import manager


class NTFSFileStatEventData(events.EventData):
    """NTFS file system stat event data.

    Attributes:
      access_time (dfdatetime.DateTimeValues): file entry last access date and time.
      attribute_type (int): attribute type for example "0x00000030", which represents
          "$FILE_NAME".
      creation_time (dfdatetime.DateTimeValues): file entry creation date and time.
      display_name (str): display name.
      entry_modification_time (dfdatetime.DateTimeValues): file entry modification date
          and time.
      file_attribute_flags (int): NTFS file attribute flags.
      file_reference (int): NTFS file reference.
      file_system_type (str): file system type.
      filename (str): name of the file.
      is_allocated (bool): True if the MFT entry is allocated (marked as in use).
      modification_time (dfdatetime.DateTimeValues): file entry last modification date
          and time.
      name (str): name associated with the stat event, for example that of a $FILE_NAME
          attribute or None if not available.
      parent_file_reference (int): NTFS file reference of the parent.
      path_hints (list[str]): hints about the full path of the file.
      symbolic_link_target (str): path of the symbolic link target.
    """

    DATA_TYPE = "fs:stat:ntfs"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.access_time = None
        self.attribute_type = None
        self.creation_time = None
        self.display_name = None
        self.entry_modification_time = None
        self.file_attribute_flags = None
        self.file_reference = None
        self.file_system_type = "NTFS"
        self.filename = None
        self.is_allocated = None
        self.modification_time = None
        self.name = None
        self.parent_file_reference = None
        self.path_hints = None
        self.symbolic_link_target = None


class NTFSUSNChangeEventData(events.EventData):
    """NTFS USN change event data.

    Attributes:
      file_attribute_flags (int): NTFS file attribute flags.
      file_reference (int): NTFS file reference. Note that the 128-bit file
          identifier of an USN record version 3 is stored as an integer, which
          for NTFS is the same value as the 64-bit file reference. The MFT entry
          and sequence number are only meaningful for a 64-bit file reference.
      filename (str): name of the file associated with the event.
      offset (int): offset of the USN record relative to the start of the $J data
          stream, from which the event data was extracted.
      parent_file_reference (int): NTFS file reference of the parent, which is
          stored in the same way as the file reference.
      update_reason_flags (int): update reason flags.
      update_sequence_number (int): update sequence number.
      update_source_flags (int): update source flags.
      update_time (dfdatetime.DateTimeValues): update date and time.
    """

    DATA_TYPE = "fs:ntfs:usn_change"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.file_attribute_flags = None
        self.filename = None
        self.file_reference = None
        self.parent_file_reference = None
        self.offset = None
        self.update_reason_flags = None
        self.update_sequence_number = None
        self.update_source_flags = None
        self.update_time = None


class NTFSMFTParser(interface.FileObjectParser):
    """Parses a NTFS $MFT metadata file."""

    NAME = "mft"
    DATA_FORMAT = "NTFS $MFT metadata file"

    _INITIAL_FILE_OFFSET = None

    _MFT_ATTRIBUTE_STANDARD_INFORMATION = 0x00000010
    _MFT_ATTRIBUTE_FILE_NAME = 0x00000030
    _MFT_ATTRIBUTE_OBJECT_ID = 0x00000040
    _MFT_ATTRIBUTE_DATA = 0x00000080

    _NAMESPACE_DOS = 2

    @classmethod
    def GetFormatSpecification(cls):
        """Retrieves the format specification.

        Returns:
          FormatSpecification: format specification.
        """
        format_specification = specification.FormatSpecification(cls.NAME)
        format_specification.AddNewSignature(b"FILE", offset=0)
        return format_specification

    def _GetDateTime(self, filetime):
        """Retrieves the date and time from a FILETIME timestamp.

        Args:
          filetime (int): FILETIME timestamp.

        Returns:
          dfdatetime.DateTimeValues: date and time or None if not set.
        """
        if not filetime:
            return None

        return dfdatetime_filetime.Filetime(timestamp=filetime)

    def _ParseDistributedTrackingIdentifier(self, parser_mediator, uuid_string, origin):
        """Extracts data from a Distributed Tracking identifier.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          uuid_string (str): UUID string of the Distributed Tracking identifier.
          origin (str): origin of the event (event source).
        """
        uuid_object = uuid.UUID(uuid_string)

        if uuid_object.version == 1:
            event_data = (
                windows_events.WindowsDistributedLinkTrackingEventData.CreateFromUUID(
                    uuid_object, origin
                )
            )
            parser_mediator.ProduceEventData(event_data)

    def _ParseFileStatAttribute(
        self, parser_mediator, mft_entry, mft_attribute, path_hints
    ):
        """Extract data from a NFTS $STANDARD_INFORMATION or $FILE_NAME attribute.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          mft_entry (pyfsntfs.file_entry): MFT entry.
          mft_attribute (pyfsntfs.attribute): MFT attribute.
          path_hints (list[str]): hints about the full path of the file.
        """
        corrupted = False

        event_data = NTFSFileStatEventData()
        event_data.attribute_type = mft_attribute.attribute_type
        event_data.display_name = parser_mediator.GetDisplayName()
        event_data.file_reference = mft_entry.file_reference
        event_data.filename = parser_mediator.GetRelativePath()
        event_data.is_allocated = mft_entry.is_allocated()
        event_data.path_hints = path_hints or None
        event_data.symbolic_link_target = mft_entry.get_symbolic_link_target()

        if mft_attribute.attribute_type == self._MFT_ATTRIBUTE_FILE_NAME:
            event_data.file_attribute_flags = mft_attribute.file_attribute_flags
            event_data.name = mft_attribute.name
            event_data.parent_file_reference = mft_attribute.parent_file_reference

        try:
            filetime = mft_attribute.get_access_time_as_integer()
            event_data.access_time = self._GetDateTime(filetime)
        except OverflowError as exception:
            parser_mediator.ProduceWarning(
                f"unable to read the access timestamp from MFT attribute: "
                f"0x{mft_attribute.attribute_type:08x} with error: {exception!s}"
            )
            corrupted = True

        try:
            filetime = mft_attribute.get_creation_time_as_integer()
            event_data.creation_time = self._GetDateTime(filetime)
        except OverflowError as exception:
            parser_mediator.ProduceWarning(
                f"unable to read the creation timestamp from MFT attribute: "
                f"0x{mft_attribute.attribute_type:08x} with error: {exception!s}"
            )
            corrupted = True

        try:
            filetime = mft_attribute.get_entry_modification_time_as_integer()
            event_data.entry_modification_time = self._GetDateTime(filetime)
        except OverflowError as exception:
            parser_mediator.ProduceWarning(
                f"unable to read the entry modification timestamp from MFT "
                f"attribute: 0x{mft_attribute.attribute_type:08x} with error: "
                f"{exception!s}"
            )
            corrupted = True

        try:
            filetime = mft_attribute.get_modification_time_as_integer()
            event_data.modification_time = self._GetDateTime(filetime)
        except OverflowError as exception:
            parser_mediator.ProduceWarning(
                f"unable to read the modification timestamp from MFT attribute: "
                f"0x{mft_attribute.attribute_type:08x} "
                f"with error: {exception!s}"
            )
            corrupted = True

        parser_mediator.ProduceEventData(event_data, corrupted=corrupted)

    def _ParseObjectIDAttribute(self, parser_mediator, mft_entry, mft_attribute):
        """Extract data from a NFTS $OBJECT_ID attribute.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          mft_entry (pyfsntfs.file_entry): MFT entry.
          mft_attribute (pyfsntfs.attribute): MFT attribute.
        """
        display_name = (
            f"$MFT: {mft_entry.file_reference & 0xffffffffffff:d}-"
            f"{mft_entry.file_reference >> 48:d}"
        )
        if mft_attribute.droid_file_identifier:
            try:
                self._ParseDistributedTrackingIdentifier(
                    parser_mediator, mft_attribute.droid_file_identifier, display_name
                )
            except (TypeError, ValueError) as exception:
                parser_mediator.ProduceWarning(
                    f"unable to read droid file identifier from attribute: "
                    f"0x{mft_attribute.attribute_type:08x} "
                    f"with error: {exception!s}"
                )

        if mft_attribute.birth_droid_file_identifier:
            try:
                self._ParseDistributedTrackingIdentifier(
                    parser_mediator,
                    mft_attribute.birth_droid_file_identifier,
                    display_name,
                )
            except (TypeError, ValueError) as exception:
                parser_mediator.ProduceWarning(
                    f"unable to read birth droid file identifier from attribute: "
                    f"0x{mft_attribute.attribute_type:08x} "
                    f"with error: {exception!s}"
                )

    def _ParseMFTEntry(self, parser_mediator, mft_entry):
        """Extracts data from a NFTS $MFT entry.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          mft_entry (pyfsntfs.file_entry): MFT entry.
        """
        data_stream_names = []
        path_hints = []
        standard_information_attribute = None
        standard_information_attribute_index = None

        for attribute_index in range(0, mft_entry.number_of_attributes):
            try:
                mft_attribute = mft_entry.get_attribute(attribute_index)
                if mft_attribute.attribute_type == (
                    self._MFT_ATTRIBUTE_STANDARD_INFORMATION
                ):
                    standard_information_attribute = mft_attribute
                    standard_information_attribute_index = attribute_index

                elif mft_attribute.attribute_type == self._MFT_ATTRIBUTE_FILE_NAME:
                    path_hint = mft_entry.get_path_hint(attribute_index)
                    self._ParseFileStatAttribute(
                        parser_mediator, mft_entry, mft_attribute, [path_hint]
                    )
                    if mft_attribute.name_space != self._NAMESPACE_DOS:
                        path_hints.append(path_hint)

                elif mft_attribute.attribute_type == self._MFT_ATTRIBUTE_OBJECT_ID:
                    self._ParseObjectIDAttribute(
                        parser_mediator, mft_entry, mft_attribute
                    )
                elif mft_attribute.attribute_type == self._MFT_ATTRIBUTE_DATA:
                    data_stream_names.append(mft_attribute.attribute_name)

            except OSError as exception:
                parser_mediator.ProduceWarning(
                    f"unable to parse MFT attribute: {attribute_index:d} "
                    f"with error: {exception!s}"
                )

        if standard_information_attribute:
            path_hints_with_data_streams = []
            for path_hint in path_hints:
                if not path_hint:
                    path_hint = "\\"

                if not data_stream_names:
                    path_hints_with_data_streams.append(path_hint)
                else:
                    for data_stream_name in data_stream_names:
                        if not data_stream_name:
                            path_hint_with_data_stream = path_hint
                        else:
                            path_hint_with_data_stream = (
                                f"{path_hint:s}:{data_stream_name:s}"
                            )

                        path_hints_with_data_streams.append(path_hint_with_data_stream)

            try:
                self._ParseFileStatAttribute(
                    parser_mediator,
                    mft_entry,
                    standard_information_attribute,
                    path_hints_with_data_streams,
                )
            except OSError as exception:
                parser_mediator.ProduceWarning(
                    f"unable to parse MFT attribute: "
                    f"{standard_information_attribute_index:d} with error: "
                    f"{exception!s}"
                )

    def ParseFileObject(self, parser_mediator, file_object):
        """Parses a NTFS $MFT metadata file-like object.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          file_object (dfvfs.FileIO): file-like object.
        """
        mft_metadata_file = pyfsntfs.mft_metadata_file()

        try:
            mft_metadata_file.open_file_object(file_object)
        except OSError as exception:
            parser_mediator.ProduceWarning(
                f"unable to open $MFT file with error: {exception!s}"
            )
            return

        try:
            for entry_index in range(0, mft_metadata_file.number_of_file_entries):
                try:
                    mft_entry = mft_metadata_file.get_file_entry(entry_index)
                    if (
                        not mft_entry.is_empty()
                        and mft_entry.base_record_file_reference == 0
                    ):
                        self._ParseMFTEntry(parser_mediator, mft_entry)

                except OSError as exception:
                    parser_mediator.ProduceWarning(
                        f"unable to parse MFT entry: {entry_index:d} with error: "
                        f"{exception!s}"
                    )
        finally:
            mft_metadata_file.close()


class NTFSUsnJrnlParser(interface.FileObjectParser, dtfabric_helper.DtFabricHelper):
    """Parses a NTFS USN change journal."""

    NAME = "usnjrnl"
    DATA_FORMAT = "NTFS USN change journal ($UsnJrnl:$J) file system metadata file"

    _DEFINITION_FILE = os.path.join(os.path.dirname(__file__), "ntfs.yaml")

    _INITIAL_FILE_OFFSET = None

    # Block size used to resynchronize after an unsupported USN record in
    # an exported $UsnJrnl:$J data stream. Since an USN record does not cross
    # a journal block this is also the maximum size of an USN record.
    _JOURNAL_BLOCK_SIZE = 4096

    # Size of the data read at once when skipping sparse ranges in an exported
    # $UsnJrnl:$J data stream.
    _SPARSE_RANGE_READ_SIZE = 65536

    _USN_RECORD_V2_HEADER_SIZE = 60
    _USN_RECORD_V3_HEADER_SIZE = 76
    _USN_RECORD_V4_HEADER_SIZE = 64

    _USN_RECORD_HEADER_SIZES = {
        2: _USN_RECORD_V2_HEADER_SIZE,
        3: _USN_RECORD_V3_HEADER_SIZE,
        4: _USN_RECORD_V4_HEADER_SIZE,
    }

    # Note that USN records of a NTFS volume are read using pyfsntfs, for which
    # only USN_RECORD_V2 is supported.

    def _GetDateTime(self, filetime):
        """Retrieves the date and time from a FILETIME timestamp.

        Args:
          filetime (int): FILETIME timestamp.

        Returns:
          dfdatetime.DateTimeValues: date and time or None if not set.
        """
        if not filetime:
            return None

        return dfdatetime_filetime.Filetime(timestamp=filetime)

    def _GetNextNonZeroOffset(self, file_object, file_offset, file_size):
        """Retrieves the offset of the next 8-byte aligned non-zero data.

        This is used to skip sparse ranges in an exported $UsnJrnl:$J data stream,
        which are stored as zero-byte filled ranges.

        Args:
          file_object (dfvfs.FileIO): file-like object.
          file_offset (int): 8-byte aligned offset to start the search.
          file_size (int): size of the file-like object.

        Returns:
          int: 8-byte aligned offset of the next non-zero data or the size of
              the file-like object if no non-zero data was found.

        Raises:
          ParseError: if the data cannot be read.
        """
        while file_offset < file_size:
            read_size = min(self._SPARSE_RANGE_READ_SIZE, file_size - file_offset)
            data = self._ReadData(file_object, file_offset, read_size)

            non_zero_data_size = len(data.lstrip(b"\x00"))
            if non_zero_data_size:
                zero_data_size = read_size - non_zero_data_size
                return file_offset + (zero_data_size & ~7)

            file_offset += read_size

        return file_size

    def _ParseExportedUSNChangeJournal(self, parser_mediator, file_object):
        """Parses an exported USN change journal ($UsnJrnl:$J) data stream.

        The exported data stream is expected to be a 1-to-1 copy of the data
        stream, where sparse ranges are stored as zero-byte filled ranges.

        The format version is read from every USN record. USN_RECORD_V2 and
        USN_RECORD_V3 are extracted. USN_RECORD_V4 contains range tracking
        information, without a name or a timestamp, and is skipped.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          file_object (dfvfs.FileIO): file-like object.

        Raises:
          ParseError: if an USN change journal record cannot be read.
          WrongParser: when the file cannot be parsed.
        """
        file_size = file_object.get_size()
        file_offset = 0
        has_usn_records = False

        while file_offset + 8 <= file_size:
            if parser_mediator.abort:
                break

            usn_record_header_data = self._ReadData(file_object, file_offset, 8)
            if usn_record_header_data == bytes(8):
                file_offset = self._GetNextNonZeroOffset(
                    file_object, file_offset, file_size
                )
                continue

            usn_record_size = int.from_bytes(usn_record_header_data[0:4], "little")
            major_version = int.from_bytes(usn_record_header_data[4:6], "little")
            minor_version = int.from_bytes(usn_record_header_data[6:8], "little")

            header_size = self._USN_RECORD_HEADER_SIZES.get(major_version, None)

            is_supported = (
                header_size is not None
                and minor_version == 0
                and header_size <= usn_record_size <= self._JOURNAL_BLOCK_SIZE
                and usn_record_size % 8 == 0
                and file_offset + usn_record_size <= file_size
            )
            if is_supported:
                usn_record_map = self._GetDataTypeMap(f"usn_record_v{major_version:d}")
                usn_record_data = self._ReadData(
                    file_object, file_offset, usn_record_size
                )
                usn_record = self._ReadStructureFromByteStream(
                    usn_record_data, file_offset, usn_record_map
                )
                if major_version == 4:
                    extents_size = usn_record.number_of_extents * usn_record.extent_size
                    is_supported = header_size + extents_size <= usn_record_size
                else:
                    is_supported = (
                        usn_record.name_offset >= header_size
                        and usn_record.name_offset + usn_record.name_size
                        <= usn_record_size
                    )

            if not is_supported:
                if not has_usn_records:
                    raise errors.WrongParser(
                        f"Unsupported USN record at offset: 0x{file_offset:08x}"
                    )

                parser_mediator.ProduceWarning(
                    f"unsupported USN record at offset: 0x{file_offset:08x}"
                )
                file_offset += self._JOURNAL_BLOCK_SIZE - (
                    file_offset % self._JOURNAL_BLOCK_SIZE
                )
                continue

            if major_version == 3:
                # A FILE_ID_128 is stored as a 128-bit little-endian integer, of
                # which NTFS only uses the lower 64-bit for the file reference.
                usn_record.file_reference = int.from_bytes(
                    usn_record.file_reference, "little"
                )
                usn_record.parent_file_reference = int.from_bytes(
                    usn_record.parent_file_reference, "little"
                )

            if major_version != 4:
                self._ProduceUSNChangeEventData(
                    parser_mediator, usn_record, file_offset, header_size
                )

            has_usn_records = True
            file_offset += usn_record_size

    def _ParseUSNChangeJournal(self, parser_mediator, usn_change_journal):
        """Parses an USN change journal.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          usn_change_journal (pyfsntsfs.usn_change_journal): USN change journal.

        Raises:
          ParseError: if an USN change journal record cannot be parsed.
        """
        if not usn_change_journal:
            return

        usn_record_map = self._GetDataTypeMap("usn_record_v2")

        usn_record_data = usn_change_journal.read_usn_record()
        while usn_record_data:
            if parser_mediator.abort:
                break

            current_offset = max(
                0, usn_change_journal.get_offset() - len(usn_record_data)
            )

            try:
                usn_record = self._ReadStructureFromByteStream(
                    usn_record_data, current_offset, usn_record_map
                )
            except (ValueError, errors.ParseError) as exception:
                parser_mediator.ProduceWarning(
                    f"unable to parse USN record at offset: 0x{current_offset:08x} "
                    f"with error: {exception!s}"
                )
                usn_record_data = usn_change_journal.read_usn_record()
                continue

            if usn_record.major_version != 2:
                parser_mediator.ProduceWarning(
                    f"unsupported USN record version: {usn_record.major_version:d}."
                    f"{usn_record.minor_version:d} at offset: 0x{current_offset:08x}"
                )
                usn_record_data = usn_change_journal.read_usn_record()
                continue

            if usn_record.name_offset < self._USN_RECORD_V2_HEADER_SIZE:
                parser_mediator.ProduceWarning(
                    f"invalid USN record name offset: {usn_record.name_offset:d} at "
                    f"offset: 0x{current_offset:08x}"
                )
                usn_record_data = usn_change_journal.read_usn_record()
                continue

            self._ProduceUSNChangeEventData(
                parser_mediator,
                usn_record,
                current_offset,
                self._USN_RECORD_V2_HEADER_SIZE,
            )

            usn_record_data = usn_change_journal.read_usn_record()

    def _ProduceUSNChangeEventData(
        self, parser_mediator, usn_record, offset, header_size
    ):
        """Produces event data from an USN record.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          usn_record (usn_record_v2|usn_record_v3): USN record.
          offset (int): offset of the USN record.
          header_size (int): size of the USN record header, which is the offset
              of the name data within the USN record.
        """
        # Per MSDN we need to use name offset for forward compatibility.
        name_offset = usn_record.name_offset - header_size
        ucs2_stream = usn_record.name[name_offset : name_offset + usn_record.name_size]

        corrupted = False

        try:
            name_string = ucs2_stream.decode("utf-16-le")
        except (UnicodeDecodeError, UnicodeEncodeError) as exception:
            name_string = ucs2_stream.decode("utf-16-le", errors="backslashreplace")
            parser_mediator.ProduceWarning(
                f"unable to decode USN record name string with error: "
                f"{exception!s}. Unsupported code points are escaped."
            )
            # Note that valid UCS-2 strings can be tagged as corrupted.
            corrupted = True

        event_data = NTFSUSNChangeEventData()
        event_data.file_attribute_flags = usn_record.file_attribute_flags
        event_data.file_reference = usn_record.file_reference
        event_data.filename = name_string
        event_data.offset = offset
        event_data.parent_file_reference = usn_record.parent_file_reference
        event_data.update_time = self._GetDateTime(usn_record.update_date_time)
        event_data.update_reason_flags = usn_record.update_reason_flags
        event_data.update_sequence_number = usn_record.update_sequence_number
        event_data.update_source_flags = usn_record.update_source_flags

        parser_mediator.ProduceEventData(event_data, corrupted=corrupted)

    def ParseFileObject(self, parser_mediator, file_object):
        """Parses a NTFS $UsnJrnl metadata file-like object.

        The file-like object is either that of a NTFS volume or that of
        an exported $UsnJrnl:$J data stream. The USN records of a NTFS volume
        are read using pyfsntfs, for which only USN_RECORD_V2 is supported. An
        exported data stream can contain different versions of USN records.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          file_object (dfvfs.FileIO): file-like object.

        Raises:
          WrongParser: when the file cannot be parsed.
        """
        try:
            is_ntfs_volume = pyfsntfs.check_volume_signature_file_object(file_object)
        except OSError:
            is_ntfs_volume = False

        if not is_ntfs_volume:
            try:
                self._ParseExportedUSNChangeJournal(parser_mediator, file_object)
            except errors.ParseError as exception:
                parser_mediator.ProduceWarning(
                    f"unable to parse USN change journal with error: {exception!s}"
                )
            return

        fsntfs_volume = pyfsntfs.volume()
        try:
            fsntfs_volume.open_file_object(file_object)
        except OSError as exception:
            parser_mediator.ProduceWarning(
                f"unable to open NTFS volume with error: {exception!s}"
            )
            return

        try:
            usn_change_journal = fsntfs_volume.get_usn_change_journal()
            self._ParseUSNChangeJournal(parser_mediator, usn_change_journal)
        except (OSError, errors.ParseError) as exception:
            parser_mediator.ProduceWarning(
                f"unable to parse USN change journal with error: {exception!s}"
            )
        finally:
            fsntfs_volume.close()


manager.ParsersManager.RegisterParsers([NTFSMFTParser, NTFSUsnJrnlParser])
