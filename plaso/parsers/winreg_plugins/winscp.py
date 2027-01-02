"""This file contains the WinSCP sessions Windows Registry plugin."""

from dfwinreg import errors as dfwinreg_errors

from plaso.containers import events
from plaso.parsers import winreg_parser
from plaso.parsers.winreg_plugins import interface


class WinSCPSessionEventData(events.EventData):
    """WinSCP session event data attribute container.

    Attributes:
      hostname (str): host name or IP address, provided by the HostName value.
      key_path (str): Windows Registry key path.
      last_written_time (dfdatetime.DateTimeValues): entry last written date and
          time.
      port_number (int): port number, provided by the PortNumber value.
      username (str): username, provided by the UserName value.
    """

    DATA_TYPE = "windows:registry:winscp:session"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.hostname = None
        self.key_path = None
        self.last_written_time = None
        self.port_number = None
        self.username = None


class WinSCPSessionsPlugin(interface.WindowsRegistryPlugin):
    """Windows Registry plugin for WinSCP sessions keys."""

    NAME = "winscp_sessions"
    DATA_FORMAT = "WinSCP sessions Registry data"

    FILTERS = frozenset(
        [
            interface.WindowsRegistryKeyPathFilter(
                "HKEY_CURRENT_USER\\Software\\Martin Prikryl\\WinSCP 2\\Sessions"
            )
        ]
    )

    def _GetIntegerValue(self, parser_mediator, registry_key, value_name):
        """Retrieves an integer value from a Windows Registry key.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          registry_key (dfwinreg.WinRegistryKey): Windows Registry key.
          value_name (str): name of the value.

        Returns:
          tuple: containing:

              int: value data or None if the value is not available, cannot be read
                  or does not contain an integer.
              bool: value to indicate the value data was corrupted.
        """
        registry_value = registry_key.GetValueByName(value_name)
        if not registry_value or not registry_value.DataIsInteger():
            return None, False

        value_integer = self._GetValueAsObject(
            parser_mediator, registry_key, registry_value
        )
        return value_integer, value_integer is None

    def _GetStringValue(self, parser_mediator, registry_key, value_name):
        """Retrieves a string value from a Windows Registry key.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          registry_key (dfwinreg.WinRegistryKey): Windows Registry key.
          value_name (str): name of the value.

        Returns:
          tuple: containing:

              str: value data or None if the value is not available, cannot be read,
                  is empty or does not contain a string.
              bool: value to indicate the value data was corrupted.
        """
        registry_value = registry_key.GetValueByName(value_name)
        if not registry_value or not registry_value.DataIsString():
            return None, False

        try:
            if not registry_value.data:
                return None, False

        except dfwinreg_errors.WinRegistryValueError as exception:
            parser_mediator.ProduceWarning(
                f"Unable to retrieve value data from value: {value_name:s} in key: "
                f"{registry_key.path:s} with error: {exception!s}"
            )
            return None, True

        value_string = self._GetValueAsObject(
            parser_mediator, registry_key, registry_value
        )
        return value_string or None, value_string is None

    def ExtractEvents(self, parser_mediator, registry_key, **kwargs):
        """Extracts events from a WinSCP sessions Windows Registry key.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          registry_key (dfwinreg.WinRegistryKey): Windows Registry key.
        """
        for subkey in registry_key.GetSubkeys():
            event_data = WinSCPSessionEventData()
            event_data.hostname, corrupted = self._GetStringValue(
                parser_mediator, subkey, "HostName"
            )
            event_data.key_path = subkey.path
            event_data.last_written_time = subkey.last_written_time
            event_data.port_number, value_corrupted = self._GetIntegerValue(
                parser_mediator, subkey, "PortNumber"
            )
            corrupted = corrupted or value_corrupted

            event_data.username, value_corrupted = self._GetStringValue(
                parser_mediator, subkey, "UserName"
            )
            corrupted = corrupted or value_corrupted

            parser_mediator.ProduceEventData(event_data, corrupted=corrupted)


winreg_parser.WinRegistryParser.RegisterPlugin(WinSCPSessionsPlugin)
