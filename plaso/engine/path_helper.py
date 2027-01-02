"""The path helper."""

import copy
import os
import re

from dfvfs.lib import definitions as dfvfs_definitions

from plaso.engine import logger
from plaso.lib import definitions


class PathHelper:
    """Class that implements the path helper."""

    # Locations of NTFS metadata files.
    _METADATA_FILE_LOCATIONS_NTFS = frozenset(
        [
            "\\$AttrDef",
            "\\$BadClus",
            "\\$Bitmap",
            "\\$Boot",
            "\\$Extend\\$ObjId",
            "\\$Extend\\$Quota",
            "\\$Extend\\$Reparse",
            "\\$Extend\\$RmMetadata\\$Repair",
            "\\$Extend\\$RmMetadata\\$TxfLog\\$Tops",
            "\\$Extend\\$UsnJrnl",
            "\\$LogFile",
            "\\$MFT",
            "\\$MFTMirr",
            "\\$Secure",
            "\\$UpCase",
            "\\$Volume",
        ]
    )

    # Locations of metadata files supported by TSK.
    _METADATA_FILE_LOCATIONS_TSK = frozenset(
        [
            # NTFS
            "/$AttrDef",
            "/$BadClus",
            "/$Bitmap",
            "/$Boot",
            "/$Extend/$ObjId",
            "/$Extend/$Quota",
            "/$Extend/$Reparse",
            "/$Extend/$RmMetadata/$Repair",
            "/$Extend/$RmMetadata/$TxfLog/$Tops",
            "/$Extend/$UsnJrnl",
            "/$LogFile",
            "/$MFT",
            "/$MFTMirr",
            "/$Secure",
            "/$UpCase",
            "/$Volume",
            # HFS+/HFSX
            "/$ExtentsFile",
            "/$CatalogFile",
            "/$BadBlockFile",
            "/$AllocationFile",
            "/$AttributesFile",
        ]
    )

    _RECURSIVE_GLOB_LIMIT = 10

    _PATH_EXPANSIONS_PER_USERS_VARIABLE = {
        "%%users.appdata%%": [
            ["%%users.userprofile%%", "AppData", "Roaming"],
            ["%%users.userprofile%%", "Application Data"],
        ],
        "%%users.localappdata%%": [
            ["%%users.userprofile%%", "AppData", "Local"],
            ["%%users.userprofile%%", "Local Settings", "Application Data"],
        ],
        "%%users.localappdata_low%%": [
            ["%%users.userprofile%%", "AppData", "LocalLow"]
        ],
        "%%users.temp%%": [["%%users.localappdata%%", "Temp"]],
    }

    _USERS_USERNAME_VARIABLE_RE = re.compile("%%users\\.username%%", re.IGNORECASE)

    # Characters that have a special meaning in a regular expression, outside
    # and inside a character class.
    _REGULAR_EXPRESSION_SPECIAL_CHARACTERS = frozenset("$()*+-.?[\\]^{|}")

    _DIRTY_CHARACTERS = frozenset(
        [
            "\x00",
            "\x01",
            "\x02",
            "\x03",
            "\x04",
            "\x05",
            "\x06",
            "\x07",
            "\x08",
            "\x09",
            "\x0a",
            "\x0b",
            "\x0c",
            "\x0d",
            "\x0e",
            "\x0f",
            "\x10",
            "\x11",
            "\x12",
            "\x13",
            "\x14",
            "\x15",
            "\x16",
            "\x17",
            "\x18",
            "\x19",
            "\x1a",
            "\x1b",
            "\x1c",
            "\x1d",
            "\x1e",
            "\x1f",
            os.path.sep,
            "!",
            "$",
            "%",
            "&",
            "*",
            "+",
            ":",
            ";",
            "<",
            ">",
            "?",
            "@",
            "|",
            "~",
            "\x7f",
        ]
    )

    @classmethod
    def _ExpandUsersHomeDirectoryPathSegments(
        cls, path_segments, path_separator, user_accounts
    ):
        """Expands a path to contain all users home or profile directories.

        Expands the artifacts path variable "%%users.homedir%%" or
        "%%users.userprofile%%".

        Args:
          path_segments (list[str]): path segments.
          path_separator (str): path segment separator.
          user_accounts (list[UserAccountArtifact]): user accounts.

        Returns:
          list[str]: paths returned for user accounts without a drive indicator.
        """
        if not path_segments:
            return []

        user_paths = []

        first_path_segment = path_segments[0].lower()
        if first_path_segment not in ("%%users.homedir%%", "%%users.userprofile%%"):
            if cls._IsWindowsDrivePathSegment(path_segments[0]):
                path_segments[0] = ""

            user_path = path_separator.join(path_segments)
            user_paths.append(user_path)

        elif user_accounts:
            for user_account in user_accounts:
                user_path_segments = user_account.GetUserDirectoryPathSegments()

                if not user_path_segments:
                    continue

                if cls._IsWindowsDrivePathSegment(user_path_segments[0]):
                    user_path_segments[0] = ""

                # Prevent concatenating two consecutive path segment separators.
                if not user_path_segments[-1]:
                    user_path_segments.pop()

                user_path_segments.extend(path_segments[1:])

                user_path_segments = cls._ExpandUsersUsernamePathSegments(
                    user_path_segments, user_account
                )
                if user_path_segments is None:
                    continue

                user_path = path_separator.join(user_path_segments)
                user_paths.append(user_path)

        return user_paths

    @classmethod
    def _ExpandUsersUsernamePathSegments(cls, path_segments, user_account):
        """Expands path segments with the username of a user account.

        Expands the artifacts path variable "%%users.username%%", which can be
        part of a path segment, such as "L.%%users.username%%".

        Args:
          path_segments (list[str]): path segments.
          user_account (UserAccountArtifact): user account.

        Returns:
          list[str]: path segments for which the username variable has been
              expanded or None if the path segments contain the username
              variable and the user account has no username.
        """
        expanded_path_segments = []
        for path_segment in path_segments:
            if cls._USERS_USERNAME_VARIABLE_RE.search(path_segment):
                if not user_account.username:
                    return None

                path_segment = cls._USERS_USERNAME_VARIABLE_RE.sub(
                    lambda match: user_account.username, path_segment
                )

            expanded_path_segments.append(path_segment)

        return expanded_path_segments

    @classmethod
    def _ExpandUsersVariablePathSegments(
        cls, path_segments, path_separator, user_accounts
    ):
        """Expands path segments with a users variable, such as %%users.homedir%%.

        Args:
          path_segments (list[str]): path segments.
          path_separator (str): path segment separator.
          user_accounts (list[UserAccountArtifact]): user accounts.

        Returns:
          list[str]: paths for which the users variables have been expanded.
        """
        if not path_segments:
            return []

        path_segments_lower = [path_segment.lower() for path_segment in path_segments]

        if path_segments_lower[0] in ("%%users.homedir%%", "%%users.userprofile%%"):
            return cls._ExpandUsersHomeDirectoryPathSegments(
                path_segments, path_separator, user_accounts
            )

        path_expansions = cls._PATH_EXPANSIONS_PER_USERS_VARIABLE.get(
            path_segments_lower[0], None
        )

        if path_expansions:
            expanded_paths = []

            for path_expansion in path_expansions:
                expanded_path_segments = list(path_expansion)
                expanded_path_segments.extend(path_segments[1:])

                paths = cls._ExpandUsersVariablePathSegments(
                    expanded_path_segments, path_separator, user_accounts
                )
                expanded_paths.extend(paths)

            return expanded_paths

        if cls._IsWindowsDrivePathSegment(path_segments[0]):
            path_segments[0] = ""

        path = path_separator.join(path_segments)
        if not cls._USERS_USERNAME_VARIABLE_RE.search(path):
            return [path]

        expanded_paths = []
        for user_account in user_accounts or []:
            expanded_path_segments = cls._ExpandUsersUsernamePathSegments(
                path_segments, user_account
            )
            if expanded_path_segments is not None:
                expanded_path = path_separator.join(expanded_path_segments)
                expanded_paths.append(expanded_path)

        return expanded_paths

    @classmethod
    def _EscapeRegularExpression(cls, string):
        """Escapes the regular expression special characters in a string.

        Unlike re.escape, which characters are escaped does not depend on the
        Python version: only the characters in
        _REGULAR_EXPRESSION_SPECIAL_CHARACTERS are escaped.

        Args:
          string (str): string to escape.

        Returns:
          str: string that matches the original string literally when used as a
              regular expression.
        """
        escaped_characters = []
        for character in string:
            if character in cls._REGULAR_EXPRESSION_SPECIAL_CHARACTERS:
                escaped_characters.append("\\")
            escaped_characters.append(character)

        return "".join(escaped_characters)

    @classmethod
    def _IsWindowsDrivePathSegment(cls, path_segment):
        """Determines if the path segment contains a Windows Drive indicator.

        A drive indicator can be a drive letter or %SystemDrive%.

        Args:
          path_segment (str): path segment.

        Returns:
          bool: True if the path segment contains a Windows Drive indicator.
        """
        if (
            len(path_segment) == 2
            and path_segment[1] == ":"
            and path_segment[0].isalpha()
        ):
            return True

        path_segment = path_segment.upper()
        return path_segment in ("%%ENVIRON_SYSTEMDRIVE%%", "%SYSTEMDRIVE%")

    @classmethod
    def _GetContainingMountPoints(cls, path_spec, mount_points):
        """Retrieves the mount points that contain a path specification.

        Args:
          path_spec (dfvfs.PathSpec): path specification.
          mount_points (list[dfvfs.PathSpec]): path specifications of operating system
              directories.

        Returns:
          list[dfvfs.PathSpec]: path specifications of the mount points that contain
              the path specification.
        """
        if path_spec.type_indicator != dfvfs_definitions.TYPE_INDICATOR_OS:
            return []

        # Compare with a trailing path separator, so that "/tmp/source2" is not
        # considered to be inside of "/tmp/source". Note that os.path.join() does not
        # add a path separator to a root directory, such as "/".
        location = os.path.join(path_spec.location, "")
        return [
            mount_point
            for mount_point in mount_points
            if location.startswith(os.path.join(mount_point.location, ""))
        ]

    @classmethod
    def CheckFindSpecsMatch(
        cls, path_spec, file_system, find_specs, mount_points, directory_cache=None
    ):
        """Checks if a path specification matches one of the find specifications.

        The location of a path specification inside a mount point is compared relative
        to that mount point, otherwise the full location is compared.

        Args:
          path_spec (dfvfs.PathSpec): path specification.
          file_system (dfvfs.FileSystem): file system which the path specification
              is part of.
          find_specs (list[dfvfs.FindSpec]): find specifications.
          mount_points (list[dfvfs.PathSpec]): path specifications of operating system
              directories that the find specifications are relative to.
          directory_cache (Optional[dict[str, bool]]): cached results per location of
              a directory of the file system, where None indicates the parent
              directories should not be checked.

        Returns:
          bool: True if the path specification, or one of its parent directories if
              directory_cache is set, matches one of the find specifications.
        """
        if not find_specs:
            return False

        containing_mount_points = cls._GetContainingMountPoints(path_spec, mount_points)

        if any(
            find_spec.ComparePathSpecLocation(
                path_spec, file_system, mount_point=mount_point
            )
            for find_spec in find_specs
            for mount_point in containing_mount_points or [None]
        ):
            return True

        if directory_cache is None:
            return False

        location = getattr(path_spec, "location", None)
        if location:
            location = file_system.DirnamePath(location)
        if not location:
            return False

        result = directory_cache.get(location)
        if result is None:
            parent_path_spec = copy.copy(path_spec)
            parent_path_spec.location = location

            # The directories above a mount point are not checked.
            if containing_mount_points and not cls._GetContainingMountPoints(
                parent_path_spec, mount_points
            ):
                result = False
            else:
                result = cls.CheckFindSpecsMatch(
                    parent_path_spec,
                    file_system,
                    find_specs,
                    mount_points,
                    directory_cache=directory_cache,
                )
            directory_cache[location] = result

        return result

    @classmethod
    def ExpandGlobStars(cls, path, path_separator):
        """Expands globstars "**" in a path.

        A globstar "**" will recursively match all files and zero or more
        directories and subdirectories.

        By default the maximum recursion depth is 10 subdirectories, a numeric
        values after the globstar, such as ``**5``, can be used to define the maximum
        recursion depth.

        Args:
          path (str): path to be expanded.
          path_separator (str): path segment separator.

        Returns:
          list[str]: String path expanded for each glob.
        """
        expanded_paths = []

        path_segments = path.split(path_separator)
        last_segment_index = len(path_segments) - 1
        for segment_index, path_segment in enumerate(path_segments):
            recursion_depth = None
            if path_segment.startswith("**"):
                if len(path_segment) == 2:
                    recursion_depth = 10
                else:
                    try:
                        recursion_depth = int(path_segment[2:], 10)
                    except (TypeError, ValueError):
                        logger.warning(
                            f'Globstar with suffix "{path_segment:s}" in path '
                            f'"{path:s}" not supported.'
                        )

            elif "**" in path_segment:
                logger.warning(
                    f'Globstar with prefix "{path_segment:s}" in path "{path:s}" '
                    f"not supported."
                )

            if recursion_depth is not None:
                if recursion_depth < 1 or recursion_depth > cls._RECURSIVE_GLOB_LIMIT:
                    logger.warning(
                        f'Globstar "{path_segment:s}" in path "{path:s}" exceed '
                        f"recursion maximum recursion depth, limiting to: "
                        f"{cls._RECURSIVE_GLOB_LIMIT:d}."
                    )
                    recursion_depth = cls._RECURSIVE_GLOB_LIMIT

                next_segment_index = segment_index + 1
                remaining_paths = [""]
                if next_segment_index <= last_segment_index:
                    remaining_path = path_separator.join(
                        path_segments[next_segment_index:]
                    )
                    remaining_paths = cls.ExpandGlobStars(
                        remaining_path, path_separator
                    )

                for depth in range(1, recursion_depth + 1):
                    expanded_path_segments = list(path_segments[:segment_index])
                    expanded_path_segments.extend(["*"] * depth)
                    prefix = path_separator.join(expanded_path_segments)
                    if next_segment_index <= last_segment_index:
                        for remaining_path in remaining_paths:
                            expanded_paths.append(
                                f"{prefix:s}{path_separator:s}{remaining_path:s}"
                            )
                    else:
                        expanded_paths.append(prefix)

                break

        return expanded_paths or [path]

    @classmethod
    def ExpandUsersVariablePath(cls, path, path_separator, user_accounts):
        """Expands a path with a users variable, such as %%users.homedir%%.

        Args:
          path (str): path with users variable.
          path_separator (str): path segment separator.
          user_accounts (list[UserAccountArtifact]): user accounts.

        Returns:
          list[str]: paths for which the users variables have been expanded.
        """
        path_segments = path.split(path_separator)
        return cls._ExpandUsersVariablePathSegments(
            path_segments, path_separator, user_accounts
        )

    @classmethod
    def ExpandWindowsPath(cls, path, environment_variables):
        """Expands a Windows path containing environment variables.

        Args:
          path (str): Windows path with environment variables.
          environment_variables (list[EnvironmentVariableArtifact]): environment
              variables.

        Returns:
          str: expanded Windows path.
        """
        path_segments = path.split("\\")
        path_segments = cls.ExpandWindowsPathSegments(
            path_segments, environment_variables
        )
        return "\\".join(path_segments)

    @classmethod
    def ExpandWindowsPathSegments(
        cls, path_segments, environment_variables, escape_values=False
    ):
        """Expands a Windows path segments containing environment variables.

        Args:
          path_segments (list[str]): Windows path segments with environment
              variables.
          environment_variables (list[EnvironmentVariableArtifact]): environment
              variables.
          escape_values (Optional[bool]): True if regular expression metacharacters
              in environment variable values should be escaped. This is used when
              the expanded path segments are used as regular expressions so that an
              environment variable value is matched literally. Defaults to False.

        Returns:
          list[str]: expanded Windows path segments.
        """
        if environment_variables is None:
            environment_variables = []

        lookup_table = {}
        if environment_variables:
            for environment_variable in environment_variables:
                attribute_name = environment_variable.name.upper()
                attribute_value = environment_variable.value
                if not isinstance(attribute_value, str):
                    continue

                lookup_table[attribute_name] = attribute_value

        expanded_path_segments = []
        for path_segment in path_segments:
            if (
                len(path_segment) <= 2
                or not path_segment.startswith("%")
                or not path_segment.endswith("%")
            ):
                expanded_path_segments.append(path_segment)
                continue

            path_segment_upper_case = path_segment.upper()
            if path_segment_upper_case.startswith("%%ENVIRON_"):
                lookup_key = path_segment_upper_case[10:-2]
            else:
                lookup_key = path_segment_upper_case[1:-1]

            value_found = lookup_key in lookup_table
            expanded_value = lookup_table.get(lookup_key, path_segment)
            segments = expanded_value.split("\\")

            # An environment variable value is defined by the evidence and is
            # matched literally, so escape regular expression metacharacters it
            # contains when the result is used as a regular expression.
            if escape_values and value_found:
                segments = [
                    cls._EscapeRegularExpression(segment) for segment in segments
                ]

            expanded_path_segments.extend(segments)

        if expanded_path_segments and cls._IsWindowsDrivePathSegment(
            expanded_path_segments[0]
        ):
            expanded_path_segments[0] = ""

        return expanded_path_segments

    @classmethod
    def GetDisplayNameForPathSpec(cls, path_spec):
        """Retrieves the display name of a path specification.

        Args:
          path_spec (dfvfs.PathSpec): path specification.

        Returns:
          str: human readable version of the path specification or None if no path
              specification was provided.
        """
        if not path_spec:
            return None

        relative_path = cls.GetRelativePathForPathSpec(path_spec)
        if not relative_path:
            return path_spec.type_indicator

        path_type_indicator = path_spec.type_indicator

        parent_path_spec = path_spec.parent
        if parent_path_spec:
            if path_spec.type_indicator == (
                dfvfs_definitions.TYPE_INDICATOR_COMPRESSED_STREAM
            ):
                path_type_indicator = path_spec.compression_method.upper()
                parent_path_spec = parent_path_spec.parent

            elif path_spec.type_indicator == dfvfs_definitions.TYPE_INDICATOR_GZIP:
                parent_path_spec = parent_path_spec.parent

        display_name = ":".join([path_type_indicator, relative_path])
        display_name = display_name.translate(
            definitions.NON_PRINTABLE_CHARACTER_TRANSLATION_TABLE
        )

        if parent_path_spec and parent_path_spec.type_indicator == (
            dfvfs_definitions.TYPE_INDICATOR_VSHADOW
        ):
            store_index = getattr(parent_path_spec, "store_index", None)
            if store_index is not None:
                store_index += 1
                return f"VSS{store_index:d}:{display_name:s}"

        return display_name

    @classmethod
    def GetRelativePathForPathSpec(cls, path_spec):
        """Retrieves the relative path of a path specification.

        If a mount path is defined the path will be relative to the mount point,
        otherwise the path is relative to the root of the file system that is used
        by the path specification.

        Args:
          path_spec (dfvfs.PathSpec): path specification.

        Returns:
          str: relative path or None.
        """
        if not path_spec:
            return None

        # TODO: Solve this differently, quite possibly inside dfVFS using mount
        # path spec.
        location = getattr(path_spec, "location", None)
        if not location and path_spec.HasParent():
            location = getattr(path_spec.parent, "location", None)

        if not location:
            return None

        data_stream = getattr(path_spec, "data_stream", None)
        if data_stream:
            location = ":".join([location, data_stream])

        location = location.translate(
            definitions.NON_PRINTABLE_CHARACTER_TRANSLATION_TABLE
        )

        return location

    @classmethod
    def GetPathSegmentSeparator(cls, path_spec):
        """Retrieves the path segment separator of path specification.

        Args:
          path_spec (dfvfs.PathSpec): path specification.

        Returns:
          str: path segment separator.
        """
        if path_spec:
            if path_spec.type_indicator == dfvfs_definitions.TYPE_INDICATOR_NTFS:
                return "\\"

            if path_spec.type_indicator == dfvfs_definitions.TYPE_INDICATOR_OS:
                return os.path.sep

        return "/"

    @classmethod
    def GetWindowsSystemPath(cls, path, environment_variables):
        """Retrieves a Windows system path.

        Args:
          path (str): Windows path with environment variables.
          environment_variables (list[EnvironmentVariableArtifact]): environment
              variables.

        Returns:
          tuple[str, str]: Windows system path and filename.
        """
        path, _, filename = path.rpartition("\\")

        # If the path is just a filename assume the file is stored in:
        # "%SystemRoot%\System32".
        if not path:
            path = "%SystemRoot%\\System32"

        path = cls.ExpandWindowsPath(path, environment_variables)

        return path, filename

    @classmethod
    def IsMetadataFile(cls, path_spec):
        """Determines if a path specification refers to a file system metadata file.

        File system metadata files are files that are part of the file system
        format, such as the NTFS $MFT and $UsnJrnl files.

        Args:
          path_spec (dfvfs.PathSpec): path specification.

        Returns:
          bool: True if the path specification refers to a file system metadata
              file.
        """
        if not path_spec:
            return False

        location = getattr(path_spec, "location", None)
        if path_spec.type_indicator == dfvfs_definitions.TYPE_INDICATOR_NTFS:
            return location in cls._METADATA_FILE_LOCATIONS_NTFS

        if path_spec.type_indicator == dfvfs_definitions.TYPE_INDICATOR_TSK:
            return location in cls._METADATA_FILE_LOCATIONS_TSK

        return False

    @classmethod
    def SanitizePathSegments(cls, path_segments):
        """Sanitizes path segments.

        Replaces non-printable and other characters defined in _DIRTY_CHARACTERS
        with an underscore "_".

        Args:
          path_segments (list[str]): path segments.

        Returns:
          list[str]: sanitized path segments.
        """
        sanitized_path_segments = []
        for path_segment in path_segments:
            sanitized_path_segment = "".join(
                [
                    character if character not in cls._DIRTY_CHARACTERS else "_"
                    for character in path_segment
                ]
            )
            sanitized_path_segments.append(sanitized_path_segment)
        return sanitized_path_segments

    @classmethod
    def GetRelativePath(cls, target_directory, target_filename, destination_path):
        """Retrieves the relative path from the destination path.

        Args:
          target_directory (str): path of the target directory.
          target_filename (str): name of the target file.
          destination_path (str): destination path for the collected files.

        Returns:
          str: normalized path or None.
        """
        if not destination_path.endswith(os.path.sep):
            destination_path = destination_path + os.path.sep
        target_path = os.path.join(target_directory, target_filename)
        if target_path.startswith(destination_path):
            return target_path[len(destination_path) :]
        return None
