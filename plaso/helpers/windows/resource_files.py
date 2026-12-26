"""Windows PE/COFF resource file helper."""

import re


class WindowsResourceFileHelper:
    """Windows PE/COFF resource file helper."""

    # Specifiers that mark end-of-string ("%0"), skipping escaped "%%".
    _END_OF_STRING_SPECIFIER_RE = re.compile(r"%%|%0(?!\d)")

    # Curly brackets.
    _CURLY_BRACKETS = re.compile(r"([\{\}])")

    # Single-pass replacement for escaped percent ("%%"), white space ("%b",
    # "\r", "\n"), text ("% ", "%.", "%!", "%n", "%r", "%t"), and variable
    # place holders (for example %1, %1!s!, or %12).
    _SPECIFIER_RE = re.compile(r"(%%)|(?:%b|[\r\n])|%([ .!nrt])|%([1-9][0-9]?)(?:!s!)?")

    @classmethod
    def _MessageStringSpecifierReplacer(cls, match_object):
        """Replaces message string specifiers into Python format() style.

        Args:
          match_object (re.Match): regular expression match object.

        Returns:
          str: message string fragment with Python format() style specifiers.
        """
        if match_object.group(1):
            return r"\%"

        text_specifier = match_object.group(2)
        if text_specifier:
            return f"\\{text_specifier:s}"

        place_holder = match_object.group(3)
        if place_holder:
            place_holder_number = int(place_holder, 10) - 1
            return f"{{{place_holder_number:d}:s}}"

        return ""

    @classmethod
    def FormatMessageStringInPEP3101(cls, message_string):
        """Formats a message string in Python format() (PEP 3101) style.

        Args:
          message_string (str): message string.

        Returns:
          str: message string in Python format() (PEP 3101) style.
        """
        if not message_string:
            return None

        for match_object in cls._END_OF_STRING_SPECIFIER_RE.finditer(message_string):
            if match_object.group(0) == "%0":
                message_string = message_string[: match_object.start()]
                break

        message_string = message_string.rstrip("\0")
        message_string = cls._CURLY_BRACKETS.sub(r"\1\1", message_string)
        return cls._SPECIFIER_RE.sub(
            cls._MessageStringSpecifierReplacer, message_string
        )
