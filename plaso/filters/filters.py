"""The event filter expression parser filter classes."""

import abc
import codecs
import re

from dfdatetime import interface as dfdatetime_interface

from plaso.containers import artifacts
from plaso.filters import logger
from plaso.filters import value_types
from plaso.lib import errors


class Filter:
    """Filter interface.

    Attributes:
      args (list[object]): arguments provided to the filter.
    """

    def __init__(self, arguments=None):
        """Initializes a filter.

        Implementations expanders are provided by subclassing ValueExpander.

        Args:
          arguments (Optional[object]): arguments.
        """
        logger.debug(f"Adding {arguments!s}")

        super().__init__()
        self.args = arguments or []

    def _CopyValueToString(self, value):
        """Copies an event filter value to a string.

        Args:
          value (list|int|bytes|str): value to convert.

        Returns:
          str: string representation of the argument.
        """
        if isinstance(value, list):
            value = [self._CopyValueToString(item) for item in value]
            return "".join(value)

        if isinstance(value, int):
            value = f"{value:d}"

        if not isinstance(value, str):
            return codecs.decode(value, "utf8", "ignore")
        return value

    def GetTimestampBounds(self):
        """Retrieves the bounds of the timestamps of the events that can match.

        Returns:
          tuple[int, int]: inclusive lower and upper bound of the timestamps of
              the events that can match the filter, where None represents no bound.
        """
        return None, None

    @abc.abstractmethod
    def Matches(self, event, event_data, event_data_stream, event_tag):
        """Determines if the event, data and tag match the filter.

        Args:
          event (EventObject): event to compare against the filter.
          event_data (EventData): event data to compare against the filter.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag to compare against the filter.

        Returns:
          bool: True if the event, data and tag match the filter, False otherwise.
        """


class AndFilter(Filter):
    """A filter that performs a boolean AND on the arguments.

    Note that if no conditions are passed, all objects will pass.
    """

    def GetTimestampBounds(self):
        """Retrieves the bounds of the timestamps of the events that can match.

        Returns:
          tuple[int, int]: inclusive lower and upper bound of the timestamps of
              the events that can match the filter, where None represents no bound.
        """
        lower_bound = None
        upper_bound = None
        for sub_filter in self.args:
            sub_lower_bound, sub_upper_bound = sub_filter.GetTimestampBounds()
            if sub_lower_bound is not None:
                if lower_bound is None or sub_lower_bound > lower_bound:
                    lower_bound = sub_lower_bound

            if sub_upper_bound is not None:
                if upper_bound is None or sub_upper_bound < upper_bound:
                    upper_bound = sub_upper_bound

        return lower_bound, upper_bound

    def Matches(self, event, event_data, event_data_stream, event_tag):
        """Determines if the event, data and tag match the filter.

        Args:
          event (EventObject): event to compare against the filter.
          event_data (EventData): event data to compare against the filter.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag to compare against the filter.

        Returns:
          bool: True if the event, data and tag match the filter, False otherwise.
        """
        for sub_filter in self.args:
            match = sub_filter.Matches(event, event_data, event_data_stream, event_tag)
            if not match:
                return False
        return True


class OrFilter(Filter):
    """A filter that performs a boolean OR on the arguments.

    Note that if no conditions are passed, all objects will pass.
    """

    def Matches(self, event, event_data, event_data_stream, event_tag):
        """Determines if the event, data and tag match the filter.

        Args:
          event (EventObject): event to compare against the filter.
          event_data (EventData): event data to compare against the filter.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag to compare against the filter.

        Returns:
          bool: True if the event, data and tag match the filter, False otherwise.
        """
        if not self.args:
            return True

        for sub_filter in self.args:
            match = sub_filter.Matches(event, event_data, event_data_stream, event_tag)
            if match:
                return True
        return False


class Operator(Filter):
    """Interface for filters that represent operators."""

    @abc.abstractmethod
    def Matches(self, event, event_data, event_data_stream, event_tag):
        """Determines if the event, data and tag match the filter.

        Args:
          event (EventObject): event to compare against the filter.
          event_data (EventData): event data to compare against the filter.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag to compare against the filter.

        Returns:
          bool: True if the event, data and tag match the filter, False otherwise.
        """


class IdentityFilter(Operator):
    """A filter which always evaluates to True."""

    def Matches(self, event, event_data, event_data_stream, event_tag):
        """Determines if the event, data and tag match the filter.

        Args:
          event (EventObject): event to compare against the filter.
          event_data (EventData): event data to compare against the filter.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag to compare against the filter.

        Returns:
          bool: True if the event, data and tag match the filter, False otherwise.
        """
        return True


class BinaryOperator(Operator):
    """Interface for binary operators.

    Attributes:
      left_operand (object): left hand operand.
      right_operand (object): right hand operand.
    """

    def __init__(self, arguments=None, **kwargs):
        """Initializes a binary operator.

        Args:
          arguments (Optional[list[str, object]]): operands of the filter.

        Raises:
          InvalidNumberOfOperands: if the number of operands provided is not
              supported.
        """
        number_of_arguments = len(arguments)
        if number_of_arguments != 2:
            class_name = self.__class__.__name__
            raise errors.InvalidNumberOfOperands(
                f"{class_name:s} only supports 2 operands, provided were "
                f"{number_of_arguments:d} operands."
            )

        super().__init__(arguments=arguments, **kwargs)
        self.left_operand = arguments[0]
        self.right_operand = arguments[1]

    @abc.abstractmethod
    def Matches(self, event, event_data, event_data_stream, event_tag):
        """Determines if the event, data and tag match the filter.

        Args:
          event (EventObject): event to compare against the filter.
          event_data (EventData): event data to compare against the filter.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag to compare against the filter.

        Returns:
          bool: True if the event, data and tag match the filter, False otherwise.
        """


class GenericBinaryOperator(BinaryOperator):
    """Shared functionality for common binary operators."""

    # Attributes that are stored in the event attribute container.
    _EVENT_ATTRIBUTE_NAMES = frozenset(["timestamp", "timestamp_desc"])

    # Whether the operator bounds the timestamp of matching events from below
    # or above, when used to compare the timestamp attribute.
    _BOUNDS_TIMESTAMP_FROM_BELOW = False
    _BOUNDS_TIMESTAMP_FROM_ABOVE = False

    _UNSUPPORTED_ATTRIBUTE_NAMES = frozenset(
        ["message", "parser", "source", "source_long", "source_short", "sourcetype"]
    )

    def __init__(self, arguments=None, **kwargs):
        """Initializes a generic binary operator.

        Args:
          arguments (Optional[list[str, object]]): operands of the filter.
        """
        super().__init__(arguments=arguments, **kwargs)
        self._bool_value = True
        self._event_data_stream = None
        self._event_data_stream_attribute_names = frozenset()

        if self.left_operand in self._UNSUPPORTED_ATTRIBUTE_NAMES:
            logger.warning(
                f"Expansion of {self.left_operand:s} in event filter no longer "
                f"supported"
            )

    @abc.abstractmethod
    def _CompareValue(self, event_value, filter_value):
        """Compares two values with the operator.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the values match according to the operator, False otherwise.
        """

    def _GetEventDataStreamAttributeNames(self, event_data_stream):
        """Retrieves the attribute names of an event data stream.

        The names of the most recently seen event data stream are cached, since
        consecutive events typically share the same event data stream.

        Args:
          event_data_stream (EventDataStream): event data stream.

        Returns:
          frozenset[str]: attribute names of the event data stream.
        """
        if event_data_stream is not self._event_data_stream:
            self._event_data_stream = event_data_stream
            self._event_data_stream_attribute_names = frozenset(
                event_data_stream.GetAttributeNames()
            )

        return self._event_data_stream_attribute_names

    def _GetValue(
        self, attribute_name, event, event_data, event_data_stream, event_tag
    ):
        """Retrieves the value of a specific event, data or tag attribute.

        Args:
          attribute_name (str): name of the attribute to retrieve the value from.
          event (EventObject): event to retrieve the value from.
          event_data (EventData): event data to retrieve the value from.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag to retrieve the value from.

        Returns:
          object: attribute value or None if not available.
        """
        if attribute_name in self._EVENT_ATTRIBUTE_NAMES:
            attribute_value = getattr(event, attribute_name, None)
            if attribute_value is not None:
                # Make sure timestamp attribute values are (dfDateTime) date time
                # objects.
                # TODO: remove when timestamp values are (de)serialized as dfDateTime
                # objects.
                if attribute_name == "timestamp" and not isinstance(
                    attribute_value,
                    (
                        dfdatetime_interface.DateTimeValues,
                        value_types.DateTimeValueType,
                    ),
                ):
                    attribute_value = value_types.DateTimeValueType(attribute_value)

        elif (
            event_data_stream
            and attribute_name
            in self._GetEventDataStreamAttributeNames(event_data_stream)
        ):
            attribute_value = getattr(event_data_stream, attribute_name, None)

        elif attribute_name == "tag":
            attribute_value = getattr(event_tag, "labels", None)

        else:
            attribute_value = getattr(event_data, attribute_name, None)

        return attribute_value

    def GetTimestampBounds(self):
        """Retrieves the bounds of the timestamps of the events that can match.

        Returns:
          tuple[int, int]: inclusive lower and upper bound of the timestamps of
              the events that can match the filter, where None represents no bound.
        """
        if (
            self.left_operand != "timestamp"
            or not self._bool_value
            or not isinstance(self.right_operand, dfdatetime_interface.DateTimeValues)
        ):
            return None, None

        try:
            timestamp = self.right_operand.GetPlasoTimestamp()
        except ValueError:
            timestamp = None

        if timestamp is None:
            return None, None

        # The comparison of date and time values is not limited to microsecond
        # precision, hence the bounds are widened by 1 microsecond.
        lower_bound = None
        if self._BOUNDS_TIMESTAMP_FROM_BELOW:
            lower_bound = timestamp - 1

        upper_bound = None
        if self._BOUNDS_TIMESTAMP_FROM_ABOVE:
            upper_bound = timestamp + 1

        return lower_bound, upper_bound

    def FlipBool(self):
        """Negates the internal boolean value attribute."""
        logger.debug("Negative matching.")
        self._bool_value = not self._bool_value

    def Matches(self, event, event_data, event_data_stream, event_tag):
        """Determines if the event, data and tag match the filter.

        Args:
          event (EventObject): event to compare against the filter.
          event_data (EventData): event data to compare against the filter.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag to compare against the filter.

        Returns:
          bool: True if the event, data and tag match the filter, False otherwise.
        """
        value = self._GetValue(
            self.left_operand, event, event_data, event_data_stream, event_tag
        )

        if value is not None and self._CompareValue(value, self.right_operand):
            return self._bool_value
        return not self._bool_value


class EqualsOperator(GenericBinaryOperator):
    """Equals (==) operator."""

    _BOUNDS_TIMESTAMP_FROM_BELOW = True
    _BOUNDS_TIMESTAMP_FROM_ABOVE = True

    def _CompareValue(self, event_value, filter_value):
        """Compares if two values are equal.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the values are equal, False otherwise.
        """
        return event_value == filter_value


class NotEqualsOperator(GenericBinaryOperator):
    """Not equals (!=) operator."""

    def _CompareValue(self, event_value, filter_value):
        """Compares if two values are not equal.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the values are not equal, False otherwise.
        """
        return event_value != filter_value

    def Matches(self, event, event_data, event_data_stream, event_tag):
        """Determines if the event, data and tag match the filter.

        Args:
          event (EventObject): event to compare against the filter.
          event_data (EventData): event data to compare against the filter.
          event_data_stream (EventDataStream): event data stream.
          event_tag (EventTag): event tag to compare against the filter.

        Returns:
          bool: True if the event, data and tag match the filter, False otherwise.
        """
        value = self._GetValue(
            self.left_operand, event, event_data, event_data_stream, event_tag
        )

        if value is None or self._CompareValue(value, self.right_operand):
            return self._bool_value
        return not self._bool_value


class LessThanOperator(GenericBinaryOperator):
    """Less than (<) operator."""

    _BOUNDS_TIMESTAMP_FROM_ABOVE = True

    def _CompareValue(self, event_value, filter_value):
        """Compares if the event value is less than the second.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the event value is less than the second, False otherwise.
        """
        try:
            return event_value < filter_value
        except TypeError:
            return False


class LessEqualOperator(GenericBinaryOperator):
    """Less than or equals (<=) operator."""

    _BOUNDS_TIMESTAMP_FROM_ABOVE = True

    def _CompareValue(self, event_value, filter_value):
        """Compares if the event value is less than or equals the second.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the event value is than or equals the second, False
              otherwise.
        """
        try:
            return event_value <= filter_value
        except TypeError:
            return False


class GreaterThanOperator(GenericBinaryOperator):
    """Greater than (>) operator."""

    _BOUNDS_TIMESTAMP_FROM_BELOW = True

    def _CompareValue(self, event_value, filter_value):
        """Compares if the event value is greater than the second.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the event value is greater than the second, False otherwise.
        """
        try:
            return event_value > filter_value
        except TypeError:
            return False


class GreaterEqualOperator(GenericBinaryOperator):
    """Greater than or equals (>=) operator."""

    _BOUNDS_TIMESTAMP_FROM_BELOW = True

    def _CompareValue(self, event_value, filter_value):
        """Compares if the event value is greater than or equals the second.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the event value is greater than or equals the second, False
              otherwise.
        """
        try:
            return event_value >= filter_value
        except TypeError:
            return False


class Contains(GenericBinaryOperator):
    """Operator to determine if a value contains another value."""

    def _CompareValue(self, event_value, filter_value):
        """Compares if the second value is part of the first.

        Note that this method will do a case insensitive comparison if the first
        value is a string.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the second value is part of the first, False otherwise.
        """
        try:
            if isinstance(filter_value, artifacts.PathArtifact):
                return filter_value.ContainedIn(event_value)

            if isinstance(event_value, str):
                return filter_value.lower() in event_value.lower()

            if isinstance(event_value, (list, tuple)) and isinstance(filter_value, str):
                filter_value_lower = filter_value.lower()
                return any(
                    isinstance(value, str) and filter_value_lower in value.lower()
                    for value in event_value
                )

            return filter_value in event_value
        except (AttributeError, TypeError):
            return False


# TODO: Change to an N-ary Operator?
class InSet(GenericBinaryOperator):
    """Operator to determine if a value is part of another value."""

    def _CompareValue(self, event_value, filter_value):
        """Compares if the event value is part of the second.

        Note that this method will do a case insensitive string comparison if
        the event value is a string.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the event value is part of the second, False otherwise.
        """
        try:
            if event_value in filter_value:
                return True
        except TypeError:
            pass

        # event_value might be an iterable
        # first we need to skip strings or we'll do silly things
        if isinstance(event_value, (bytes, str)):
            return False

        try:
            has_values = False
            for value in event_value:
                has_values = True
                if value not in filter_value:
                    return False
            return has_values
        except TypeError:
            return False


# TODO: is GenericBinaryOperator the most suitable super class here?
# Would BinaryOperator be a better fit?
class Regexp(GenericBinaryOperator):
    """Operator to determine if a value matches a regular expression.

    Attributes:
      compiled_re (???): compiled regular expression.
    """

    def __init__(self, arguments=None, **kwargs):
        """Initializes a regular expression operator.

        This operator uses case sensitive comparison.

        Args:
          arguments (Optional[object]): operands of the filter.

        Raises:
          ValueError: if the regular expression is malformed.
        """
        super().__init__(arguments=arguments, **kwargs)

        # Note that right_operand is not necessarily a string.
        logger.debug(f"Compiled: {self.right_operand!s}")

        try:
            expression = self._CopyValueToString(self.right_operand)
            compiled_re = re.compile(expression, re.DOTALL)
        except (re.error, TypeError):
            raise ValueError(
                f'Regular expression "{self.right_operand!s}" is malformed.'
            )

        self.compiled_re = compiled_re

    def _CompareValue(self, event_value, filter_value):
        """Compares if the event value matches a regular expression.

        Args:
          event_value (object): value retrieved from the event.
          filter_value (object): value defined by the filter.

        Returns:
          bool: True if the event value matches the regular expression, False
              otherwise.
        """
        try:
            string_value = self._CopyValueToString(event_value)
            if self.compiled_re.search(string_value):
                return True
        except TypeError:
            pass

        return False


class RegexpInsensitive(Regexp):
    """Operator to determine if a value matches a regular expression."""

    def __init__(self, arguments=None, **kwargs):
        """Initializes a regular expression operator.

        This operator uses case insensitive comparison.

        Args:
          arguments (Optional[object]): operands of the filter.

        Raises:
          ValueError: if the regular expression is malformed.
        """
        super().__init__(arguments=arguments, **kwargs)

        # Note that right_operand is not necessarily a string.
        logger.debug(f"Compiled: {self.right_operand!s}")

        try:
            expression = self._CopyValueToString(self.right_operand)
            compiled_re = re.compile(expression, re.I | re.DOTALL)
        except re.error:
            raise ValueError(
                f'Regular expression "{self.right_operand!s}" is malformed.'
            )

        self.compiled_re = compiled_re
