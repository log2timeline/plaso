"""The image export CLI tool."""

import argparse
import codecs
import collections
import copy
import io
import json
import os
import stat
import textwrap

from dfvfs.lib import definitions as dfvfs_definitions
from dfvfs.lib import errors as dfvfs_errors
from dfvfs.resolver import context
from dfvfs.resolver import resolver as path_spec_resolver

from plaso.analyzers.hashers import manager as hashers_manager
from plaso.cli import logger
from plaso.cli import storage_media_tool
from plaso.cli.helpers import manager as helpers_manager
from plaso.engine import engine
from plaso.engine import extractors
from plaso.engine import path_helper
from plaso.filters import file_entry as file_entry_filters
from plaso.lib import errors
from plaso.lib import loggers
from plaso.lib import specification
from plaso.storage.fake import writer as fake_writer


class ImageExportTool(storage_media_tool.StorageMediaTool):
    """Class that implements the image export CLI tool.

    Attributes:
      has_filters (bool): True if filters have been specified via the options.
      list_signature_identifiers (bool): True if information about the signature
          identifiers should be shown.
    """

    NAME = "image_export"
    DESCRIPTION = (
        "This is a simple collector designed to export files inside an "
        "image, both within a regular RAW image as well as inside a VSS. "
        "The tool uses a collection filter that uses the same syntax as a "
        "targeted plaso filter."
    )

    EPILOG = "And that is how you export files, plaso style."

    _COPY_BUFFER_SIZE = 32768

    _HASHES_FILENAME = "hashes.json"

    _READ_BUFFER_SIZE = 4096

    # TODO: remove this redirect.
    _SOURCE_OPTION = "image"

    _SOURCE_TYPES_TO_PREPROCESS = frozenset(
        [
            dfvfs_definitions.SOURCE_TYPE_DIRECTORY,
            dfvfs_definitions.SOURCE_TYPE_STORAGE_MEDIA_DEVICE,
            dfvfs_definitions.SOURCE_TYPE_STORAGE_MEDIA_IMAGE,
        ]
    )

    _SPECIFICATION_FILE_ENCODING = "utf-8"

    def __init__(self, input_reader=None, output_writer=None):
        """Initializes the CLI tool object.

        Args:
          input_reader (Optional[InputReader]): input reader, where None indicates
              that the stdin input reader should be used.
          output_writer (Optional[OutputWriter]): output writer, where None
              indicates that the stdout output writer should be used.
        """
        super().__init__(input_reader=input_reader, output_writer=output_writer)
        self._abort = False
        self._artifact_definitions_path = None
        self._artifact_filters = None
        self._artifacts_paths_map = collections.defaultdict(list)
        self._artifacts_registry = None
        self._custom_artifacts_path = None
        self._destination_path = None
        self._digests = {}
        self._enable_artifacts_map = False
        self._filter_collection = file_entry_filters.FileEntryFilterCollection()
        self._filter_file = None
        self._no_hashes = False
        self._path_spec_extractor = extractors.PathSpecExtractor()
        self._process_memory_limit = None
        self._paths_by_hash = collections.defaultdict(list)
        self._resolver_context = context.Context()
        self._skip_duplicates = True

        self.has_filters = False
        self.list_signature_identifiers = False

    def _CalculateDigestHash(self, file_entry, data_stream_name):
        """Calculates a SHA-256 digest of the contents of the file entry.

        Args:
          file_entry (dfvfs.FileEntry): file entry whose content will be hashed.
          data_stream_name (str): name of the data stream whose content is to be
              hashed.

        Returns:
          str: hexadecimal representation of the SHA-256 hash or None if the digest
              cannot be determined.
        """
        file_object = file_entry.GetFileObject(data_stream_name=data_stream_name)
        if not file_object:
            return None

        file_object.seek(0, os.SEEK_SET)

        hasher_object = hashers_manager.HashersManager.GetHasher("sha256")

        data = file_object.read(self._READ_BUFFER_SIZE)
        while data:
            hasher_object.Update(data)
            data = file_object.read(self._READ_BUFFER_SIZE)

        return hasher_object.GetStringDigest()

    def _CreateSanitizedDestination(
        self,
        source_file_entry,
        file_system_path_spec,
        source_data_stream_name,
        destination_path,
    ):
        """Creates a sanitized path of both destination directory and filename.

        Path segments are split on "/\" and "\\" since either can be a path
        separator depending on the platform. Non-printable and other special
        characters are replaced with an underscore "_", empty path segments, as
        well as "." and ".." path segments are removed or replaced, since those
        cannot be used to define a safe export destination.

        Args:
          source_file_entry (dfvfs.FileEntry): file entry of the source file.
          file_system_path_spec (dfvfs.PathSpec): path specifications of the source
              file system to process.
          source_data_stream_name (str): name of the data stream of the source file
              entry.
          destination_path (str): path of the destination directory.

        Returns:
          tuple[str, Optional[str]]: sanitized paths of both destination directory
              and filename, where the filename can be None if a safe destination
              path cannot be determined.
        """
        file_system = source_file_entry.GetFileSystem()
        path = getattr(file_system_path_spec, "location", None)
        path_segments = self._SanitizeExportPathSegments(
            file_system.SplitPath(path) if path else []
        )
        target_filename = None
        if path_segments:
            target_filename = path_segments.pop()

        parent_path_spec = getattr(source_file_entry.path_spec, "parent", None)

        while parent_path_spec:
            parent_location = getattr(parent_path_spec, "location", None)
            parent_path_segments = self._SanitizeExportPathSegments(
                [(parent_location or "")[1:]]
            )
            if parent_path_spec.type_indicator in (
                dfvfs_definitions.FILE_SYSTEM_TYPE_INDICATORS
            ):
                # Note that this statement inserts the parent_path_segment list at the
                # front of path_segments.
                path_segments[0:0] = parent_path_segments
                break

            if parent_path_spec.type_indicator == (
                dfvfs_definitions.TYPE_INDICATOR_VSHADOW
            ):
                # Note that this statement inserts the parent_path_segment list at the
                # front of path_segments.
                path_segments[0:0] = parent_path_segments

            parent_path_spec = getattr(parent_path_spec, "parent", None)

        target_directory = os.path.join(destination_path, *path_segments)

        if source_data_stream_name and target_filename:
            # The data stream name is read from the source and must be sanitized
            # like any other path segment. Both "/" and "\" are replaced since
            # either can be a path separator depending on the host.
            sanitized_data_stream_name = path_helper.PathHelper.SanitizePathSegments(
                [source_data_stream_name.replace("/", "_").replace("\\", "_")]
            )[0]
            target_filename = "_".join([target_filename, sanitized_data_stream_name])

        return target_directory, target_filename

    def _CreateDirectoryPath(self, destination_path, target_directory):
        """Creates the missing directories in a path within the destination.

        The path is traversed one component at a time, starting with the
        destination directory. Existing components are verified, using lstat
        which does not follow symbolic links, to be directories, such that no
        directory is created through a symbolic link or outside of the
        destination directory.

        Args:
          destination_path (str): path of the destination directory.
          target_directory (str): path of the directory to create, within the
              destination directory.

        Raises:
          OSError: if the target directory is outside of the destination
              directory, if a path component is a symbolic link or a file, or
              the directories cannot be created.
        """
        relative_path = os.path.relpath(target_directory, destination_path)
        if os.path.isabs(relative_path) or ".." in relative_path.split(os.sep):
            raise OSError(
                f"Target directory: {target_directory:s} is outside of "
                f"destination directory: {destination_path:s}"
            )

        directory_path = destination_path
        for path_segment in relative_path.split(os.sep):
            if path_segment == ".":
                continue

            directory_path = os.path.join(directory_path, path_segment)
            try:
                stat_result = os.lstat(directory_path)
            except OSError:
                # The component does not exist, create it in its parent
                # directory, which was verified not to be a symbolic link.
                os.mkdir(directory_path)
                continue

            if stat.S_ISLNK(stat_result.st_mode) or not stat.S_ISDIR(
                stat_result.st_mode
            ):
                raise OSError(f"Path component: {directory_path:s} is not a directory")

    def _ExtractDataStream(
        self, file_entry, data_stream_name, destination_path, skip_duplicates=True
    ):
        """Extracts a data stream.

        Args:
          file_entry (dfvfs.FileEntry): file entry containing the data stream.
          data_stream_name (str): name of the data stream.
          destination_path (str): path where the extracted files should be stored.
          skip_duplicates (Optional[bool]): True if files with duplicate content
              should be skipped.
        """
        if not data_stream_name and not file_entry.IsFile():
            return

        display_name = path_helper.PathHelper.GetDisplayNameForPathSpec(
            file_entry.path_spec
        )
        digest = None
        if skip_duplicates or not self._no_hashes:
            try:
                digest = self._CalculateDigestHash(file_entry, data_stream_name)
            except (OSError, dfvfs_errors.BackEndError) as exception:
                logger.error(
                    f"[skipping] unable to read content of file entry: "
                    f"{display_name:s} with error: {exception!s}"
                )
                return

            if not digest:
                logger.error(
                    f"[skipping] unable to read content of file entry: {display_name:s}"
                )
                return

        target_directory, target_filename = self._CreateSanitizedDestination(
            file_entry, file_entry.path_spec, data_stream_name, destination_path
        )
        if not target_filename:
            logger.error(
                f"[skipping] unable to determine a safe export destination for "
                f"file entry: {display_name:s}"
            )
            return

        path = path_helper.PathHelper.GetRelativePath(
            target_directory, target_filename, destination_path
        )
        target_path = os.path.join(target_directory, target_filename)

        # Defense in depth: never write outside the destination directory.
        real_destination_path = os.path.realpath(destination_path)
        try:
            within_destination_path = (
                os.path.commonpath(
                    [real_destination_path, os.path.realpath(target_path)]
                )
                == real_destination_path
            )
        except ValueError:
            # For example a target path on another drive (Windows).
            within_destination_path = False

        if not within_destination_path:
            logger.error(
                f"[skipping] export path of file entry: {display_name:s} resolves "
                f"outside of the destination directory."
            )
            return

        if skip_duplicates:
            duplicate_display_name = self._digests.get(digest)
            if duplicate_display_name:
                if not self._no_hashes:
                    self._paths_by_hash[digest].append(path)
                logger.warning(
                    f"[skipping] file entry: {display_name:s} is a duplicate of: "
                    f"{duplicate_display_name:s} with digest: {digest:s}"
                )
                return

        try:
            if not os.path.isdir(target_directory):
                self._CreateDirectoryPath(destination_path, target_directory)
        except OSError as exception:
            logger.error(
                f"[skipping] unable to create destination directory: "
                f"{target_directory:s} with error: {exception!s}"
            )
            return

        if os.path.lexists(target_path):
            logger.warning(
                f"[skipping] unable to export contents of file entry: "
                f"{display_name:s} because exported file: {target_path:s} already "
                f"exists."
            )
            return

        try:
            was_written = self._WriteFileEntry(
                file_entry, data_stream_name, target_path
            )
        except (OSError, dfvfs_errors.BackEndError) as exception:
            logger.error(
                f"[skipping] unable to export contents of file entry: "
                f"{display_name:s} with error: {exception!s}"
            )
            try:
                os.remove(target_path)
            except OSError:
                pass
            return

        if not was_written:
            return

        # Generate a map between artifacts and extracted paths.
        if self._enable_artifacts_map:
            for artifact_name in self._GetMatchingArtifacts(path):
                path_list = self._artifacts_paths_map.setdefault(artifact_name, [])
                path_list.append(path)

        if skip_duplicates and digest is not None:
            self._digests[digest] = display_name

        if not self._no_hashes and digest is not None:
            self._paths_by_hash[digest].append(path)

    def _ExtractFileEntries(
        self,
        path_spec,
        excluded_find_specs=None,
        included_find_specs=None,
        mount_point=None,
        processed_path_specs=None,
    ):
        """Extracts file entries.

        A directory that matches the included find specifications is expanded into its
        files and subdirectories. The contents of an excluded directory are skipped.

        Args:
          path_spec (dfvfs.PathSpec): path specification of the source file system or
              directory.
          excluded_find_specs (Optional[list[dfvfs.FindSpec]]): find specifications
              of file entries to exclude.
          included_find_specs (Optional[list[dfvfs.FindSpec]]): find specifications
              of file entries to include, where None represents all file entries.
          mount_point (Optional[dfvfs.PathSpec]): path specification of the mount
              point that the exclusion filters are relative to, where None represents
              path_spec, which is also the mount point of the inclusion filters.
          processed_path_specs (Optional[set[str]]): comparables of the path
              specifications that were already processed, where None indicates
              the path specifications should not be tracked.

        Yields:
          dfvfs.FileEntry: file entry.
        """
        if mount_point is None:
            mount_point = path_spec

        def _CheckExcluded(file_entry):
            return any(
                find_spec.CompareLocation(file_entry, mount_point=mount_point)
                for find_spec in excluded_find_specs or []
            )

        excluded_directories = {}

        def _CheckParentExcluded(path_spec, file_system):
            location = file_system.DirnamePath(path_spec.location)
            if not location or location == mount_point.location:
                return False

            # Cache the result, given that a directory can contain many matches.
            is_excluded = excluded_directories.get(location)
            if is_excluded is None:
                parent_path_spec = copy.copy(path_spec)
                parent_path_spec.location = location

                is_excluded = any(
                    find_spec.ComparePathSpecLocation(
                        parent_path_spec, file_system, mount_point=mount_point
                    )
                    for find_spec in excluded_find_specs
                ) or _CheckParentExcluded(parent_path_spec, file_system)
                excluded_directories[location] = is_excluded

            return is_excluded

        if included_find_specs and processed_path_specs is None:
            processed_path_specs = set()

        path_spec_generator = self._path_spec_extractor.ExtractPathSpecs(
            path_spec,
            find_specs=included_find_specs,
            resolver_context=self._resolver_context,
            skip_directory_callback=_CheckExcluded,
        )
        for sub_path_spec in path_spec_generator:
            # A file entry is extracted with all its data streams, hence a path
            # specification of an individual data stream can be ignored.
            if getattr(sub_path_spec, "data_stream", None):
                continue

            if processed_path_specs is not None:
                if sub_path_spec.comparable in processed_path_specs:
                    continue

                processed_path_specs.add(sub_path_spec.comparable)

            file_entry = path_spec_resolver.Resolver.OpenFileEntry(
                sub_path_spec, resolver_context=self._resolver_context
            )
            if not file_entry:
                path_spec_string = self._GetPathSpecificationString(sub_path_spec)
                logger.warning(
                    f"Unable to open file entry for path specification: "
                    f"{path_spec_string:s}"
                )
                continue

            # The inclusion filters can match a path inside an excluded directory.
            if _CheckExcluded(file_entry) or (
                included_find_specs
                and excluded_find_specs
                and _CheckParentExcluded(sub_path_spec, file_entry.GetFileSystem())
            ):
                logger.info(
                    f"Skipped: {file_entry.path_spec.location:s} because of "
                    f"exclusion filter."
                )
                continue

            yield file_entry

            if included_find_specs and file_entry.IsDirectory():
                yield from self._ExtractFileEntries(
                    sub_path_spec,
                    excluded_find_specs=excluded_find_specs,
                    mount_point=mount_point,
                    processed_path_specs=processed_path_specs,
                )

    def _ExtractFileEntry(self, file_entry, destination_path, skip_duplicates=True):
        """Extracts a file entry.

        Args:
          file_entry (dfvfs.FileEntry): file entry whose content is to be written.
          destination_path (str): path where the extracted files should be stored.
          skip_duplicates (Optional[bool]): True if files with duplicate content
              should be skipped.
        """
        if not self._filter_collection.Matches(file_entry):
            return

        file_entry_processed = False
        for data_stream in file_entry.data_streams:
            if self._abort:
                break

            self._ExtractDataStream(
                file_entry,
                data_stream.name,
                destination_path,
                skip_duplicates=skip_duplicates,
            )
            file_entry_processed = True

        if not file_entry_processed:
            self._ExtractDataStream(
                file_entry, "", destination_path, skip_duplicates=skip_duplicates
            )

    def _GetMatchingArtifacts(self, path):
        """Retrieves the artifacts that match an extracted path.

        The contents of a directory that matches an artifact are extracted as well,
        hence the parent directories of the path are also matched.

        Args:
          path (str): path relative to the destination path.

        Returns:
          list[str]: sorted names of the artifacts that match the path or one of its
              parent directories.
        """
        artifact_names = set()

        parent_path = None
        while path and path != parent_path:
            artifact_names.update(
                self._filter_collection.GetMatchingArtifacts(path, os.sep)
            )
            parent_path, path = path, os.path.dirname(path)

        return sorted(artifact_names)

    # TODO: merge with collector and/or engine.
    def _Extract(
        self,
        file_system_path_specs,
        destination_path,
        output_writer,
        artifact_filters,
        filter_file,
        artifact_definitions_path,
        custom_artifacts_path,
        skip_duplicates=True,
    ):
        """Extracts files.

        This method runs the file extraction process on the image and
        potentially on every VSS if that is wanted.

        Args:
          file_system_path_specs (list[dfvfs.PathSpec]): path specifications of
              the source file systems to process.
          destination_path (str): path where the extracted files should be stored.
          output_writer (CLIOutputWriter): output writer.
          artifact_definitions_path (str): path to artifact definitions file.
          custom_artifacts_path (str): path to custom artifact definitions file.
          artifact_filters (list[str]): names of artifact definitions that are
              used for filtering file system and Windows Registry key paths.
          filter_file (str): path of the file that contains the filter file path
              filters.
          skip_duplicates (Optional[bool]): True if files with duplicate content
              should be skipped.

        Raises:
          BadConfigOption: if an invalid collection filter was specified.
        """
        extraction_engine = engine.BaseEngine()

        if self._artifacts_registry:
            extraction_engine.SetArtifactsRegistry(self._artifacts_registry)
        else:
            extraction_engine.BuildArtifactsRegistry(
                artifact_definitions_path, custom_artifacts_path
            )
        storage_writer = fake_writer.FakeStorageWriter()
        storage_writer.Open()

        # If the source is a directory or a storage media image run pre-processing.

        system_configurations = []
        if self._source_type in self._SOURCE_TYPES_TO_PREPROCESS:
            try:
                logger.debug("Starting preprocessing.")

                # Setting storage writer to None here since we do not want to store
                # preprocessing information.
                system_configurations = extraction_engine.PreprocessSource(
                    self._file_system_path_specs,
                    storage_writer,
                    resolver_context=self._resolver_context,
                )

                logger.debug("Preprocessing done.")

            except OSError as exception:
                logger.error(f"Unable to preprocess with error: {exception!s}")

        # TODO: use system_configurations instead of knowledge base
        _ = system_configurations

        environment_variables = (
            extraction_engine.knowledge_base.GetEnvironmentVariables()
        )
        user_accounts = list(storage_writer.GetAttributeContainers("user_account"))

        try:
            extraction_engine.BuildCollectionFilters(
                environment_variables,
                user_accounts,
                artifact_filter_names=artifact_filters,
                filter_file_path=filter_file,
                enable_artifacts_map=self._enable_artifacts_map,
            )
        except errors.InvalidFilter as exception:
            raise errors.BadConfigOption(
                f"Unable to build collection filters with error: {exception!s}"
            )

        if self._enable_artifacts_map:
            artifacts_trie = extraction_engine.GetArtifactsTrie()
            self._filter_collection.SetArtifactsTrie(artifacts_trie)

        excluded_find_specs = extraction_engine.GetCollectionExcludedFindSpecs()
        included_find_specs = extraction_engine.GetCollectionIncludedFindSpecs()

        output_writer.Write("Extracting file entries.\n")

        for file_system_path_spec in file_system_path_specs:
            for file_entry in self._ExtractFileEntries(
                file_system_path_spec,
                excluded_find_specs=excluded_find_specs,
                included_find_specs=included_find_specs,
            ):
                self._ExtractFileEntry(
                    file_entry, destination_path, skip_duplicates=skip_duplicates
                )

    def _ParseExtensionsString(self, extensions_string):
        """Parses the extensions string.

        Args:
          extensions_string (str): comma separated extensions to filter.
        """
        if not extensions_string:
            return

        extensions_string = extensions_string.lower()
        extensions = [extension.strip() for extension in extensions_string.split(",")]
        file_entry_filter = file_entry_filters.ExtensionsFileEntryFilter(extensions)
        self._filter_collection.AddFilter(file_entry_filter)

    def _ParseNamesString(self, names_string):
        """Parses the name string.

        Args:
          names_string (str): comma separated filenames to filter.
        """
        if not names_string:
            return

        names_string = names_string.lower()
        names = [name.strip() for name in names_string.split(",")]
        file_entry_filter = file_entry_filters.NamesFileEntryFilter(names)
        self._filter_collection.AddFilter(file_entry_filter)

    def _ParseFilterOptions(self, options):
        """Parses the filter options.

        Args:
          options (argparse.Namespace): command line arguments.

        Raises:
          BadConfigOption: if the options are invalid.
        """
        names = ["artifact_filters", "date_filters", "filter_file"]
        helpers_manager.ArgumentHelperManager.ParseOptions(options, self, names=names)

        extensions_string = self.ParseStringOption(options, "extensions_string")
        self._ParseExtensionsString(extensions_string)

        names_string = getattr(options, "names_string", None)
        self._ParseNamesString(names_string)

        signature_identifiers = getattr(options, "signature_identifiers", None)
        try:
            self._ParseSignatureIdentifiers(self._data_location, signature_identifiers)
        except (OSError, ValueError) as exception:
            raise errors.BadConfigOption(exception)

        if self._artifact_filters or self._filter_file:
            self.has_filters = True
        else:
            self.has_filters = self._filter_collection.HasFilters()

    def _ParseSignatureIdentifiers(self, data_location, signature_identifiers):
        """Parses the signature identifiers.

        Args:
          data_location (str): location of the format specification file, for
              example, "signatures.conf".
          signature_identifiers (str): comma separated signature identifiers.

        Raises:
          OSError: if the format specification file could not be read from
              the specified data location.
          ValueError: if no data location was specified.
        """
        if not signature_identifiers:
            return

        if not data_location:
            raise ValueError("Missing data location.")

        path = os.path.join(data_location, "signatures.conf")
        if not os.path.exists(path):
            raise OSError(f"No such format specification file: {path:s}")

        try:
            specification_store = self._ReadSpecificationFile(path)
        except OSError as exception:
            raise OSError(
                f"Unable to read format specification file: {path:s} with error: "
                f"{exception!s}"
            )

        signature_identifiers = signature_identifiers.lower()
        signature_identifiers = [
            identifier.strip() for identifier in signature_identifiers.split(",")
        ]
        file_entry_filter = file_entry_filters.SignaturesFileEntryFilter(
            specification_store, signature_identifiers
        )
        self._filter_collection.AddFilter(file_entry_filter)

    def _ReadSpecificationFile(self, path):
        """Reads the format specification file.

        Args:
          path (str): path of the format specification file.

        Returns:
          FormatSpecificationStore: format specification store.
        """
        specification_store = specification.FormatSpecificationStore()

        with io.open(
            path, "rt", encoding=self._SPECIFICATION_FILE_ENCODING
        ) as file_object:
            for line in file_object.readlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue

                try:
                    identifier, offset, pattern = line.split()
                except ValueError:
                    logger.error(f"[skipping] invalid line: {line:s}")
                    continue

                try:
                    offset = int(offset, 10)
                except ValueError:
                    logger.error(f"[skipping] invalid offset in line: {line:s}")
                    continue

                try:
                    # TODO: find another way to do this that doesn't use an undocumented
                    # API.
                    pattern = codecs.escape_decode(pattern)[0]

                # ValueError is raised when the patterns contains invalid escaped
                # characters, such as "\xg1".
                except ValueError:
                    logger.error(f"[skipping] invalid pattern in line: {line:s}")
                    continue

                format_specification = specification.FormatSpecification(identifier)
                format_specification.AddNewSignature(pattern, offset=offset)
                specification_store.AddSpecification(format_specification)

        return specification_store

    def _SanitizeExportPathSegments(self, path_segments):
        """Sanitizes path segments for use in an export destination path.

        Both "/" and "\\" are treated as path separators, since either can be
        a path separator depending on the platform. Non-printable and other
        special characters are replaced with an underscore "_", empty path
        segments are removed, and "." and ".." path segments are replaced
        with an underscore "_", since those cannot be used to define a safe
        export destination path.

        Args:
          path_segments (list[str]): path segments.

        Returns:
          list[str]: sanitized path segments.
        """
        export_path_segments = []
        for path_segment in path_segments:
            # Treat both "/" and backslash as path separators, regardless of which one
            # the platform uses as path separator.
            for path_fragment in f"{path_segment:s}".replace("\\", "/").split("/"):
                sanitized_path_fragment = path_helper.PathHelper.SanitizePathSegments(
                    [path_fragment]
                )[0]
                if not sanitized_path_fragment:
                    continue

                if sanitized_path_fragment in (".", ".."):
                    sanitized_path_fragment = "_"

                export_path_segments.append(sanitized_path_fragment)

        return export_path_segments

    def _WriteFileEntry(self, file_entry, data_stream_name, destination_file):
        """Writes the contents of the source file entry to a destination file.

        The destination file is created exclusively and must not already exist,
        so the contents are never written to an existing file, or through a
        symbolic link at the destination path.

        Args:
          file_entry (dfvfs.FileEntry): file entry whose content is to be written.
          data_stream_name (str): name of the data stream whose content is to be
              written.
          destination_file (str): path of the destination file.

        Returns:
          bool: True if the file was written, False otherwise.
        """
        source_file_object = file_entry.GetFileObject(data_stream_name=data_stream_name)
        if not source_file_object:
            return False

        try:
            destination_file_descriptor = os.open(
                destination_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644
            )
        except OSError as exception:
            # The destination file cannot be created, for example because it
            # already exists or it is a symbolic link. Do not raise, to prevent
            # the caller from removing a file which this function has not
            # created.
            logger.error(
                f"[skipping] unable to create destination file: "
                f"{destination_file:s} with error: {exception!s}"
            )
            return False

        with os.fdopen(destination_file_descriptor, "wb") as destination_file_object:
            source_file_object.seek(0, os.SEEK_SET)

            data = source_file_object.read(self._COPY_BUFFER_SIZE)
            while data:
                destination_file_object.write(data)
                data = source_file_object.read(self._COPY_BUFFER_SIZE)

        return True

    def AddFilterOptions(self, argument_group):
        """Adds the filter options to the argument group.

        Args:
          argument_group (argparse._ArgumentGroup): argparse argument group.
        """
        names = ["artifact_filters", "date_filters", "filter_file"]
        helpers_manager.ArgumentHelperManager.AddCommandLineArguments(
            argument_group, names=names
        )
        argument_group.add_argument(
            "-x",
            "--extensions",
            dest="extensions_string",
            action="store",
            type=str,
            metavar="EXTENSIONS",
            help=(
                "Filter on file name extensions. This option accepts multiple "
                'comma separated values e.g. "csv,docx,pst".'
            ),
        )
        argument_group.add_argument(
            "--names",
            dest="names_string",
            action="store",
            type=str,
            metavar="NAMES",
            help=(
                "Filter on file names.  This option accepts a comma separated "
                "string denoting all file names, e.g. --names "
                '"NTUSER.DAT,UsrClass.dat".'
            ),
        )
        argument_group.add_argument(
            "--signatures",
            dest="signature_identifiers",
            action="store",
            type=str,
            metavar="IDENTIFIERS",
            help=(
                "Filter on file format signature identifiers. This option "
                'accepts multiple comma separated values e.g. "esedb,lnk". '
                'Use "list" to show an overview of the supported file format '
                "signatures."
            ),
        )

    def ListSignatureIdentifiers(self):
        """Lists the signature identifier.

        Raises:
          BadConfigOption: if the data location is invalid.
        """
        if not self._data_location:
            raise errors.BadConfigOption("Missing data location.")

        path = os.path.join(self._data_location, "signatures.conf")
        if not os.path.exists(path):
            raise errors.BadConfigOption(f"No such format specification file: {path:s}")

        try:
            specification_store = self._ReadSpecificationFile(path)
        except OSError as exception:
            raise errors.BadConfigOption(
                f"Unable to read format specification file: {path:s} with error: "
                f"{exception!s}"
            )

        identifiers = []
        for format_specification in specification_store.specifications:
            identifiers.append(format_specification.identifier)

        self._output_writer.Write("Available signature identifiers:\n")
        self._output_writer.Write(
            "\n".join(textwrap.wrap(", ".join(sorted(identifiers)), 79))
        )
        self._output_writer.Write("\n\n")

    def ParseArguments(self, arguments):
        """Parses the command line arguments.

        Args:
          arguments (list[str]): command line arguments.

        Returns:
          bool: True if the arguments were successfully parsed.
        """
        loggers.ConfigureLogging()

        argument_parser = argparse.ArgumentParser(
            description=self.DESCRIPTION,
            epilog=self.EPILOG,
            add_help=False,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        self.AddBasicOptions(argument_parser)
        self.AddInformationalOptions(argument_parser)

        argument_helper_names = ["artifact_definitions", "data_location", "vfs_backend"]
        if self._CanEnforceProcessMemoryLimit():
            argument_helper_names.append("process_resources")
        helpers_manager.ArgumentHelperManager.AddCommandLineArguments(
            argument_parser, names=argument_helper_names
        )
        self.AddLogFileOptions(argument_parser)

        self.AddStorageMediaImageOptions(argument_parser)
        self.AddVSSProcessingOptions(argument_parser)
        self.AddCredentialOptions(argument_parser)

        self.AddFilterOptions(argument_parser)

        argument_parser.add_argument(
            "--enable_artifacts_map",
            dest="enable_artifacts_map",
            action="store_true",
            default=False,
            help=(
                "Output a JSON file mapping extracted files/directories to "
                "artifact definitions."
            ),
        )
        argument_parser.add_argument(
            "-w",
            "--write",
            action="store",
            dest="path",
            type=str,
            metavar="PATH",
            default="export",
            help=(
                "The directory in which extracted files should be stored. The "
                "destination directory must not be a symbolic link."
            ),
        )
        argument_parser.add_argument(
            "--include_duplicates",
            "--include-duplicates",
            dest="include_duplicates",
            action="store_true",
            default=False,
            help=(
                "By default a digest hash (SHA-256) is calculated for each file "
                "(data stream). These hashes are compared to the previously "
                "exported files and duplicates are skipped. Use this option to "
                "include duplicate files in the export."
            ),
        )
        argument_parser.add_argument(
            "--no_hashes",
            "--no-hashes",
            dest="no_hashes",
            action="store_true",
            default=False,
            help=(f"Do not generate the {self._HASHES_FILENAME:s} file"),
        )
        argument_parser.add_argument(
            self._SOURCE_OPTION,
            nargs="?",
            action="store",
            metavar="IMAGE",
            default=None,
            type=str,
            help=(
                "The full path to the image file that we are about to extract "
                "files from, it should be a raw image or another image that "
                "Plaso supports."
            ),
        )
        try:
            options = argument_parser.parse_args(arguments)
        except UnicodeEncodeError:
            # If we get here we are attempting to print help in a non-Unicode
            # terminal.
            self._output_writer.Write("")
            self._output_writer.Write(argument_parser.format_help())
            return False

        try:
            self.ParseOptions(options)
        except errors.BadConfigOption as exception:
            self._output_writer.Write(f"ERROR: {exception!s}\n")
            self._output_writer.Write("\n")
            self._output_writer.Write(argument_parser.format_usage())
            return False

        self._WaitUserWarning()

        loggers.ConfigureLogging(
            debug_output=self._debug_mode,
            filename=self._log_file,
            quiet_mode=self._quiet_mode,
        )
        return True

    def ParseOptions(self, options):
        """Parses the options and initializes the front-end.

        Args:
          options (argparse.Namespace): command line arguments.

        Raises:
          BadConfigOption: if the options are invalid.
        """
        # The data location is required to list signatures.
        helpers_manager.ArgumentHelperManager.ParseOptions(
            options, self, names=["data_location"]
        )
        self.show_troubleshooting = getattr(options, "show_troubleshooting", False)

        # Check the list options first otherwise required options will raise.
        signature_identifiers = self.ParseStringOption(options, "signature_identifiers")
        if signature_identifiers == "list":
            self.list_signature_identifiers = True

        if self.list_signature_identifiers or self.show_troubleshooting:
            return

        self._ParseInformationalOptions(options)
        self._ParseLogFileOptions(options)

        self._ParseStorageMediaOptions(options)

        self._destination_path = self.ParseStringOption(
            options, "path", default_value="export"
        )
        if not self._data_location:
            logger.warning("Unable to automatically determine data location.")

        argument_helper_names = [
            "artifact_definitions",
            "process_resources",
            "vfs_backend",
        ]
        helpers_manager.ArgumentHelperManager.ParseOptions(
            options, self, names=argument_helper_names
        )
        engine.BaseEngine.SetPreferredVFSBackEnd(self._vfs_back_end)

        self._ParseFilterOptions(options)

        include_duplicates = getattr(options, "include_duplicates", False)
        self._skip_duplicates = not include_duplicates

        self._no_hashes = getattr(options, "no_hashes", False)

        self._EnforceProcessMemoryLimit(self._process_memory_limit)

        self._enable_artifacts_map = getattr(options, "enable_artifacts_map", False)

    def PrintFilterCollection(self):
        """Prints the filter collection."""
        self._filter_collection.Print(self._output_writer)

    def ProcessSource(self):
        """Processes the source.

        Raises:
          BadConfigOption: if the destination directory is a symbolic link or
              cannot be created.
          SourceScannerError: if the source scanner could not find a supported
              file system.
          UserAbort: if the user initiated an abort.
        """
        normalized_destination = os.path.normpath(self._destination_path)
        if os.path.islink(self._destination_path) or os.path.islink(
            normalized_destination
        ):
            raise errors.BadConfigOption(
                f"Destination directory: {self._destination_path:s} is a "
                "symbolic link, choose a destination directory that is not a "
                "symbolic link."
            )

        try:
            self.ScanSource(self._source_path)
            if self._source_type not in self._SOURCE_TYPES_TO_PREPROCESS:
                source_types = ", ".join(self._SOURCE_TYPES_TO_PREPROCESS)
                self._output_writer.Write(
                    f'Input must be one of "{source_types:s}", type: "file" is not '
                    f"supported.\n"
                )
                return
        except dfvfs_errors.UserAbort as exception:
            raise errors.UserAbort(exception)

        self._output_writer.Write("Export started.\n")
        destination_path = os.path.realpath(self._destination_path)
        self._output_writer.Write(f"Destination directory: {destination_path:s}\n")

        try:
            if not os.path.isdir(self._destination_path):
                os.makedirs(self._destination_path)
        except OSError as exception:
            raise errors.BadConfigOption(
                f"Unable to create export directory: {self._destination_path:s} "
                f"with error: {exception!s}"
            )

        self._Extract(
            self._file_system_path_specs,
            self._destination_path,
            self._output_writer,
            self._artifact_filters,
            self._filter_file,
            self._artifact_definitions_path,
            self._custom_artifacts_path,
            skip_duplicates=self._skip_duplicates,
        )
        json_data = []

        if not self._no_hashes:
            hashes_file_path = os.path.join(
                self._destination_path, self._HASHES_FILENAME
            )
            if os.path.islink(hashes_file_path):
                logger.warning(
                    f"[skipping] unable to write the {self._HASHES_FILENAME:s} "
                    "file because it is a symbolic link."
                )
            elif os.path.isdir(hashes_file_path):
                logger.warning(
                    f"[skipping] unable to write the {self._HASHES_FILENAME:s} "
                    "file because a directory with that name exists."
                )
            else:
                try:
                    with open(hashes_file_path, "w", encoding="utf-8") as file_object:
                        for sha256, paths in self._paths_by_hash.items():
                            json_data.append({"sha256": sha256, "paths": paths})
                        json.dump(json_data, file_object)
                except OSError as exception:
                    logger.warning(
                        f"[skipping] unable to write the {self._HASHES_FILENAME:s} "
                        f"file with error: {exception!s}"
                    )

        if self._enable_artifacts_map:
            artifacts_map_file = os.path.join(
                self._destination_path, "artifacts_map.json"
            )
            if os.path.islink(artifacts_map_file):
                logger.warning(
                    "[skipping] unable to write the artifacts_map.json file "
                    "because it is a symbolic link."
                )
            elif os.path.isdir(artifacts_map_file):
                logger.warning(
                    "[skipping] unable to write the artifacts_map.json file "
                    "because a directory with that name exists."
                )
            else:
                try:
                    with open(artifacts_map_file, "w", encoding="utf-8") as file_object:
                        json.dump(self._artifacts_paths_map, file_object)
                except OSError as exception:
                    logger.warning(
                        f"[skipping] unable to write the artifacts_map.json file "
                        f"with error: {exception!s}"
                    )

        self._output_writer.Write("Export completed.\n")
        self._output_writer.Write("\n")
