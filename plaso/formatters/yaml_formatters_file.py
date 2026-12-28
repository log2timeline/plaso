"""YAML-based formatters file."""

import yaml

from plaso.formatters import interface
from plaso.lib import errors


class YAMLFormattersFile:
    """YAML-based formatters file.

    A YAML-based formatters file contains one or more event formatter
    definitions. An event formatter definition consists of::

      type: 'conditional'
      data_type: 'fs:stat'
      message:
      - '{display_name}'
      - 'Type: {file_entry_type}'
      - '({unallocated})'
      short_message:
      - '{filename}'
      short_source: 'FILE'
      source: 'File stat'

    Where:

    * type, defines the formatter data type, which can be "basic" or
      "conditional";
    * data_type, defines the corresponding event data type;
    * message, defines the message string of a "basic" formatter or a list of
      message string pieces of a "conditional" formatter;
    * range_helpers, defines optional mappings from inclusive integer ranges to
      output values. Each range has a value and at least one of minimum or
      maximum. Omitted endpoints are unbounded; ranges must not overlap;
    * separator, defines the message and short message string pieces separator;
    * short_message, defines the short message string of a "basic" formatter or
      a list of short message string pieces of a "conditional" formatter;
    * short_source, defines the short source description;
    * source, defines the source description.
    """

    _SUPPORTED_KEYS = frozenset(
        [
            "data_type",
            "boolean_helpers",
            "custom_helpers",
            "enumeration_helpers",
            "flags_helpers",
            "message",
            "range_helpers",
            "separator",
            "short_message",
            "short_source",
            "source",
            "type",
        ]
    )

    def _ReadBooleanHelpers(self, formatter, boolean_helpers_definition_values):
        """Reads boolean helper definitions from a list.

        Args:
          formatter (EventFormatter): an event formatter.
          boolean_helpers_definition_values (list[dict[str, object]]):
              boolean helpers definition values.

        Raises:
          ParseError: if the format of the boolean helper definitions are incorrect.
        """
        if not isinstance(boolean_helpers_definition_values, list):
            raise errors.ParseError("Invalid boolean helpers definition.")

        for boolean_helper in boolean_helpers_definition_values:
            if not isinstance(boolean_helper, dict):
                raise errors.ParseError("Invalid boolean helper definition.")
            input_attribute = boolean_helper.get("input_attribute")
            if not input_attribute:
                raise errors.ParseError(
                    "Invalid boolean helper missing input attribute."
                )

            output_attribute = boolean_helper.get("output_attribute")
            if not output_attribute:
                raise errors.ParseError(
                    "Invalid boolean helper missing output attribute."
                )

            value_if_false = boolean_helper.get("value_if_false")
            value_if_true = boolean_helper.get("value_if_true")

            helper = interface.BooleanEventFormatterHelper(
                input_attribute=input_attribute,
                output_attribute=output_attribute,
                value_if_false=value_if_false,
                value_if_true=value_if_true,
            )
            formatter.AddHelper(helper)

    def _ReadCustomHelpers(self, formatter, custom_helpers_definition_values):
        """Reads custom helper definitions from a list.

        Args:
          formatter (EventFormatter): an event formatter.
          custom_helpers_definition_values (list[dict[str, object]]):
              custom helpers definition values.

        Raises:
          ParseError: if the format of the custom helper definitions are incorrect.
        """
        if not isinstance(custom_helpers_definition_values, list):
            raise errors.ParseError("Invalid custom helpers definition.")

        for custom_helper in custom_helpers_definition_values:
            if not isinstance(custom_helper, dict):
                raise errors.ParseError("Invalid custom helper definition.")
            identifier = custom_helper.get("identifier")
            if not identifier:
                raise errors.ParseError("Invalid custom helper missing identifier.")

            input_attribute = custom_helper.get("input_attribute")
            output_attribute = custom_helper.get("output_attribute")

            formatter.AddCustomHelper(
                identifier,
                input_attribute=input_attribute,
                output_attribute=output_attribute,
            )

    def _ReadEnumerationHelpers(self, formatter, enumeration_helpers_definition_values):
        """Reads enumeration helper definitions from a list.

        Args:
          formatter (EventFormatter): an event formatter.
          enumeration_helpers_definition_values (list[dict[str, object]]):
              enumeration helpers definition values.

        Raises:
          ParseError: if the format of the enumeration helper definitions are
              incorrect.
        """
        if not isinstance(enumeration_helpers_definition_values, list):
            raise errors.ParseError("Invalid enumeration helpers definition.")

        for enumeration_helper in enumeration_helpers_definition_values:
            if not isinstance(enumeration_helper, dict):
                raise errors.ParseError("Invalid enumeration helper definition.")
            input_attribute = enumeration_helper.get("input_attribute")
            if not input_attribute:
                raise errors.ParseError(
                    "Invalid enumeration helper missing input attribute."
                )

            output_attribute = enumeration_helper.get("output_attribute")
            if not output_attribute:
                raise errors.ParseError(
                    "Invalid enumeration helper missing output attribute."
                )

            values = enumeration_helper.get("values")
            if not values:
                raise errors.ParseError("Invalid enumeration helper missing values.")

            default_value = enumeration_helper.get("default_value")

            helper = interface.EnumerationEventFormatterHelper(
                default=default_value,
                input_attribute=input_attribute,
                output_attribute=output_attribute,
                values=values,
            )
            formatter.AddHelper(helper)

    def _ReadFlagsHelpers(self, formatter, flags_helpers_definition_values):
        """Reads flags helper definitions from a list.

        Args:
          formatter (EventFormatter): an event formatter.
          flags_helpers_definition_values (list[dict[str, object]]): flags helpers
              definition values.

        Raises:
          ParseError: if the format of the flags helper definitions are incorrect.
        """
        if not isinstance(flags_helpers_definition_values, list):
            raise errors.ParseError("Invalid flags helpers definition.")

        for flags_helper in flags_helpers_definition_values:
            if not isinstance(flags_helper, dict):
                raise errors.ParseError("Invalid flags helper definition.")
            input_attribute = flags_helper.get("input_attribute")
            if not input_attribute:
                raise errors.ParseError("Invalid flags helper missing input attribute.")

            output_attribute = flags_helper.get("output_attribute")
            if not output_attribute:
                raise errors.ParseError(
                    "Invalid flags helper missing output attribute."
                )

            values = flags_helper.get("values")
            if not values:
                raise errors.ParseError("Invalid flags helper missing values.")

            helper = interface.FlagsEventFormatterHelper(
                input_attribute=input_attribute,
                output_attribute=output_attribute,
                values=values,
            )
            formatter.AddHelper(helper)

    def _ReadRangeDefinitions(self, range_definitions):
        """Reads and validates inclusive integer ranges.

        Args:
          range_definitions (list[dict[str, object]]): range definitions.

        Returns:
          list[tuple]: sorted minimum, maximum and output value tuples.

        Raises:
          ParseError: if the range definitions are incorrect.
        """
        if not isinstance(range_definitions, list) or not range_definitions:
            raise errors.ParseError("Invalid range helper missing ranges.")

        ranges = []
        for range_definition in range_definitions:
            if not isinstance(range_definition, dict):
                raise errors.ParseError("Invalid range definition.")

            minimum = range_definition.get("minimum")
            maximum = range_definition.get("maximum")
            value = range_definition.get("value")
            if minimum is None and maximum is None:
                raise errors.ParseError("Invalid range missing endpoints.")

            for endpoint in (minimum, maximum):
                if endpoint is not None and (
                    not isinstance(endpoint, int) or isinstance(endpoint, bool)
                ):
                    raise errors.ParseError("Invalid range endpoint: expected integer.")

            if minimum is not None and maximum is not None and minimum > maximum:
                raise errors.ParseError("Invalid range: minimum exceeds maximum.")

            if not isinstance(value, str):
                raise errors.ParseError("Invalid range missing string value.")

            ranges.append((minimum, maximum, value))

        ranges.sort(key=lambda item: (item[0] is not None, item[0] or 0))
        for previous, current in zip(ranges, ranges[1:]):
            if previous[1] is None or current[0] is None or previous[1] >= current[0]:
                raise errors.ParseError("Invalid range helper: overlapping ranges.")

        return ranges

    def _ReadRangeHelpers(self, formatter, range_helpers_definition_values):
        """Reads range helper definitions from a list.

        Args:
          formatter (EventFormatter): an event formatter.
          range_helpers_definition_values (list[dict[str, object]]): range
              helper definition values.

        Raises:
          ParseError: if the range helper definitions are incorrect.
        """
        if not isinstance(range_helpers_definition_values, list):
            raise errors.ParseError("Invalid range helpers definition.")

        for range_helper in range_helpers_definition_values:
            if not isinstance(range_helper, dict):
                raise errors.ParseError("Invalid range helper definition.")

            input_attribute = range_helper.get("input_attribute")
            if not isinstance(input_attribute, str) or not input_attribute:
                raise errors.ParseError("Invalid range helper missing input attribute.")

            output_attribute = range_helper.get("output_attribute")
            if not isinstance(output_attribute, str) or not output_attribute:
                raise errors.ParseError(
                    "Invalid range helper missing output attribute."
                )

            ranges = self._ReadRangeDefinitions(range_helper.get("ranges"))

            default_value = range_helper.get("default_value")
            if default_value is not None and not isinstance(default_value, str):
                raise errors.ParseError("Invalid range helper default value.")

            helper = interface.RangeEventFormatterHelper(
                default=default_value,
                input_attribute=input_attribute,
                output_attribute=output_attribute,
                ranges=ranges,
            )
            formatter.AddHelper(helper)

    def _ReadFormatterDefinition(self, formatter_definition_values):
        """Reads an event formatter definition from a dictionary.

        Args:
          formatter_definition_values (dict[str, object]): formatter definition
              values.

        Returns:
          EventFormatter: an event formatter.

        Raises:
          ParseError: if the format of the formatter definition is not set
              or incorrect.
        """
        if not formatter_definition_values:
            raise errors.ParseError("Missing formatter definition values.")

        if not isinstance(formatter_definition_values, dict):
            raise errors.ParseError("Formatter definition values must be a mapping.")

        different_keys = set(formatter_definition_values) - self._SUPPORTED_KEYS
        if different_keys:
            different_keys = ", ".join(str(key) for key in different_keys)
            raise errors.ParseError(f"Undefined keys: {different_keys:s}")

        formatter_type = formatter_definition_values.get("type")
        if not formatter_type:
            raise errors.ParseError("Invalid event formatter definition missing type.")

        if formatter_type not in ("basic", "conditional"):
            raise errors.ParseError(
                f"Invalid event formatter definition unsupported type: "
                f"{formatter_type!s}."
            )

        data_type = formatter_definition_values.get("data_type")
        if not isinstance(data_type, str) or not data_type:
            raise errors.ParseError(
                "Invalid event formatter definition missing data type."
            )

        message = formatter_definition_values.get("message")
        if not message:
            raise errors.ParseError(
                f"Invalid event formatter definition: {data_type:s} missing message."
            )

        short_message = formatter_definition_values.get("short_message")
        if not short_message:
            raise errors.ParseError(
                f"Invalid event formatter definition: {data_type:s} missing short "
                f"message."
            )

        short_source = formatter_definition_values.get("short_source")
        if not isinstance(short_source, str) or not short_source:
            raise errors.ParseError(
                f"Invalid event formatter definition: {data_type:s} missing short "
                f"source."
            )

        source = formatter_definition_values.get("source")
        if not isinstance(source, str) or not source:
            raise errors.ParseError(
                f"Invalid event formatter definition: {data_type:s} missing source."
            )

        formatter = None

        if formatter_type == "basic":
            if not isinstance(message, str) or not isinstance(short_message, str):
                raise errors.ParseError(
                    f"Invalid basic event formatter definition: {data_type:s} "
                    f"message and short_message must be strings."
                )
            formatter = interface.BasicEventFormatter(
                data_type=data_type,
                format_string=message,
                format_string_short=short_message,
            )

        elif formatter_type == "conditional":
            if (
                not isinstance(message, list)
                or not all(isinstance(piece, str) for piece in message)
                or not isinstance(short_message, list)
                or not all(isinstance(piece, str) for piece in short_message)
            ):
                raise errors.ParseError(
                    f"Invalid conditional event formatter definition: {data_type:s} "
                    f"message and short_message must be lists of strings."
                )
            separator = formatter_definition_values.get("separator")
            formatter = interface.ConditionalEventFormatter(
                data_type=data_type,
                format_string_pieces=message,
                format_string_separator=separator,
                format_string_short_pieces=short_message,
            )

        boolean_helpers = formatter_definition_values.get("boolean_helpers") or []
        self._ReadBooleanHelpers(formatter, boolean_helpers)

        custom_helpers = formatter_definition_values.get("custom_helpers") or []
        self._ReadCustomHelpers(formatter, custom_helpers)

        enumeration_helpers = (
            formatter_definition_values.get("enumeration_helpers") or []
        )
        self._ReadEnumerationHelpers(formatter, enumeration_helpers)

        flags_helpers = formatter_definition_values.get("flags_helpers") or []
        self._ReadFlagsHelpers(formatter, flags_helpers)

        range_helpers = formatter_definition_values.get("range_helpers", [])
        self._ReadRangeHelpers(formatter, range_helpers)

        if short_source and source:
            formatter.source_mapping = (short_source, source)

        return formatter

    def _ReadFromFileObject(self, file_object):
        """Reads the event formatters from a file-like object.

        Args:
          file_object (file): formatters file-like object.

        Yields:
          EventFormatter: an event formatter.
        """
        yaml_generator = yaml.safe_load_all(file_object)

        for yaml_definition in yaml_generator:
            yield self._ReadFormatterDefinition(yaml_definition)

    def ReadFromFile(self, path):
        """Reads the event formatters from a YAML file.

        Args:
          path (str): path to a formatters file.

        Yields:
          EventFormatter: an event formatter.
        """
        with open(path, encoding="utf-8") as file_object:
            yield from self._ReadFromFileObject(file_object)
