"""JSON-L parser plugin for MongoDB log files.

MongoDB 4.4 and later write structured log messages in JSON format.

Also see:
  https://www.mongodb.com/docs/manual/reference/log-messages/
"""

import json

from dfdatetime import time_elements as dfdatetime_time_elements

from plaso.containers import events
from plaso.parsers import jsonl_parser
from plaso.parsers.jsonl_plugins import interface


class MongoDBLogEventData(events.EventData):
    """MongoDB log event data.

    Attributes:
      attributes (str): additional attributes of the log message, formatted as
          comma separated "name: value" pairs.
      component (str): functional component of the log message, such as
          "NETWORK".
      context (str): name of the thread that caused the log message.
      message_body (str): message body.
      message_identifier (int): identifier of the log message.
      recorded_time (dfdatetime.DateTimeValues): date and time the log entry
          was recorded.
      severity (str): severity of the log message, such as "I" for
          informational.
    """

    DATA_TYPE = "mongodb:log:entry"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.attributes = None
        self.component = None
        self.context = None
        self.message_body = None
        self.message_identifier = None
        self.recorded_time = None
        self.severity = None


class MongoDBLogJSONLPlugin(interface.JSONLPlugin):
    """JSON-L parser plugin for MongoDB log files."""

    NAME = "mongodb_log"
    DATA_FORMAT = "MongoDB log file"

    def _ParseRecord(self, parser_mediator, json_dict):
        """Parses a MongoDB log record.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers and
              other components, such as storage and dfVFS.
          json_dict (dict): JSON dictionary of the log record.
        """
        attributes = self._GetJSONValue(json_dict, "attr", default_value={})
        if not isinstance(attributes, dict):
            attributes = {}

        attribute_strings = []
        for name, value in attributes.items():
            if not isinstance(value, str):
                value = json.dumps(value, separators=(",", ":"))
            attribute_strings.append(f"{name:s}: {value:s}")

        date_time = None
        corrupted = False

        # The date and time is stored as: "t": {"$date": "2020-05-01T15:16:17.180Z"}
        time_value = self._GetJSONValue(json_dict, "t")
        if isinstance(time_value, dict):
            date_time, corrupted = self._ParseISO8601DateTimeString(
                parser_mediator, time_value, "$date"
            )
        elif time_value is not None:
            parser_mediator.ProduceWarning(
                f"Unable to parse value: t: {time_value!s} with error: unsupported "
                f"value type"
            )
            corrupted = True

        values = {}
        for name, value_type in (
            ("c", str),
            ("ctx", str),
            ("id", int),
            ("msg", str),
            ("s", str),
        ):
            value = self._GetJSONValue(json_dict, name)

            # Note that a JSON boolean value is an integer in Python.
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, value_type)
            ):
                parser_mediator.ProduceWarning(
                    f"Unable to parse value: {name:s}: {value!s} with error: "
                    f"unsupported value type"
                )
                corrupted = True
                value = None

            values[name] = value

        event_data = MongoDBLogEventData()
        event_data.attributes = ", ".join(attribute_strings) or None
        event_data.component = values["c"]
        event_data.context = values["ctx"]
        event_data.message_body = values["msg"]
        event_data.message_identifier = values["id"]
        event_data.recorded_time = date_time
        event_data.severity = values["s"]

        parser_mediator.ProduceEventData(event_data, corrupted=corrupted)

    def CheckRequiredFormat(self, json_dict):
        """Check if the log record has the minimal structure required by the plugin.

        Args:
          json_dict (dict): JSON dictionary of the log record.

        Returns:
          bool: True if this is the correct parser, False otherwise.
        """
        time_value = json_dict.get("t")
        component = json_dict.get("c")
        message_identifier = json_dict.get("id")
        message_body = json_dict.get("msg")
        severity = json_dict.get("s")

        if not isinstance(time_value, dict):
            return False

        date_time_string = time_value.get("$date")
        if not date_time_string or not isinstance(date_time_string, str):
            return False

        # Note that a JSON boolean value is an integer in Python.
        if isinstance(message_identifier, bool) or not isinstance(
            message_identifier, int
        ):
            return False

        if not isinstance(component, str) or not isinstance(severity, str):
            return False

        if not isinstance(message_body, str):
            return False

        date_time = dfdatetime_time_elements.TimeElementsInMicroseconds()

        try:
            date_time.CopyFromStringISO8601(date_time_string)
        except ValueError:
            return False

        return True


jsonl_parser.JSONLParser.RegisterPlugin(MongoDBLogJSONLPlugin)
