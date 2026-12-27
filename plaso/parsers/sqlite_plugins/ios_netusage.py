"""SQLite parser plugin for iOS netusage.sqlite database files."""

import math

from plaso.containers import events
from plaso.parsers import sqlite
from plaso.parsers.sqlite_plugins import interface


class IOSNetusageProcessEventData(events.EventData):
    """iOS netusage process event data.

    Attributes:
      process_name (str): name of the process.
      start_time (dfdatetime.DateTimeValues): date and time the start of the network
          connection was established.
      wifi_in (int): bytes received via wifi.
      wifi_out (int): bytes sent via wifi.
      wired_in (int): bytes received via wired connection.
      wired_out (int): bytes sent via wired connection.
      wireless_wan_in (int): bytes received via cellular connection.
      wireless_wan_out (int): bytes sent via cellular connection.
    """

    DATA_TYPE = "ios:netusage:process"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.process_name = None
        self.start_time = None
        self.wifi_in = None
        self.wifi_out = None
        self.wired_in = None
        self.wired_out = None
        self.wireless_wan_in = None
        self.wireless_wan_out = None


class IOSNetusageRouteEventData(events.EventData):
    """iOS netusage connection event data.

    Attributes:
      bytes_in (int): number of bytes received.
      bytes_out (int): number of bytes sent.
      network_identifier (str): name of network.
      network_signature (str): signature of network.
      network_type (int): integer indicating network type.
      start_time (dfdatetime.DateTimeValues): date and time the start of the network
          connection was established.
    """

    DATA_TYPE = "ios:netusage:route"

    def __init__(self):
        """Initializes event data."""
        super().__init__(data_type=self.DATA_TYPE)
        self.bytes_in = None
        self.bytes_out = None
        self.network_identifier = None
        self.network_signature = None
        self.network_type = None
        self.start_time = None


class IOSNetusagePlugin(interface.SQLitePlugin):
    """SQLite parser plugin for iOS netusage database."""

    NAME = "ios_netusage"
    DATA_FORMAT = "iOS network usage SQLite database (netusage.sqlite) file"

    REQUIRED_STRUCTURE = {
        "ZLIVEROUTEPERF": frozenset(
            ["ZTIMESTAMP", "ZKIND", "ZBYTESIN", "ZBYTESOUT", "ZHASNETWORKATTACHMENT"]
        ),
        "ZNETWORKATTACHMENT": frozenset(["Z_PK", "ZIDENTIFIER", "ZNETSIGNATURE"]),
        "ZLIVEUSAGE": frozenset(
            [
                "ZTIMESTAMP",
                "ZWIFIIN",
                "ZWIFIOUT",
                "ZWWANIN",
                "ZWWANOUT",
                "ZWIREDIN",
                "ZWIREDOUT",
                "ZHASPROCESS",
            ]
        ),
        "ZPROCESS": frozenset(["Z_PK", "ZPROCNAME"]),
    }

    QUERIES = [
        (
            """
       SELECT 
         ZLIVEROUTEPERF.ZTIMESTAMP, 
         ZLIVEROUTEPERF.ZKIND, 
         ZLIVEROUTEPERF.ZBYTESIN, 
         ZLIVEROUTEPERF.ZBYTESOUT, 
         ZNETWORKATTACHMENT.ZIDENTIFIER, 
         HEX(ZNETWORKATTACHMENT.ZNETSIGNATURE) as ZNETSIGNATURE
       FROM ZLIVEROUTEPERF
       LEFT JOIN ZNETWORKATTACHMENT 
       ON ZLIVEROUTEPERF.ZHASNETWORKATTACHMENT = ZNETWORKATTACHMENT.Z_PK""",
            "ParseNetusageRouteRow",
        ),
        (
            """
         SELECT
           ZLIVEUSAGE.ZTIMESTAMP,
           ZPROCESS.ZPROCNAME,
           ZLIVEUSAGE.ZWIFIIN,
           ZLIVEUSAGE.ZWIFIOUT,
           ZLIVEUSAGE.ZWWANIN,
           ZLIVEUSAGE.ZWWANOUT,
           ZLIVEUSAGE.ZWIREDIN,
           ZLIVEUSAGE.ZWIREDOUT
         FROM ZLIVEUSAGE 
         LEFT JOIN ZPROCESS 
         ON ZPROCESS.Z_PK = ZLIVEUSAGE.ZHASPROCESS""",
            "ParseNetusageProcessRow",
        ),
    ]

    SCHEMAS = [
        {
            "ZLIVEROUTEPERF": (
                "CREATE TABLE ZLIVEROUTEPERF (Z_PK INTEGER PRIMARY KEY, "
                "Z_ENT INTEGER, Z_OPT INTEGER, ZKIND INTEGER, ZHASNETWORKATTACHMENT "
                "INTEGER, ZADMINDISABLES FLOAT, ZBYTESIN FLOAT, ZBYTESOUT FLOAT, "
                "ZCAPTIVITYREDIRECTS FLOAT, ZCERTERRORS FLOAT, ZCONNATTEMPTS FLOAT, "
                "ZCONNSUCCESSES FLOAT, ZDATASTALLS FLOAT, ZEPOCHS FLOAT, ZFAULTYSTAY "
                "FLOAT, ZLOWLQMSTAY FLOAT, ZLOWQSTAY FLOAT, ZLQMTRANSITIONCOUNT "
                "FLOAT, ZOVERALLSTAY FLOAT, ZOVERALLSTAYM2 FLOAT, ZPACKETSIN FLOAT, "
                "ZPACKETSOUT FLOAT, ZRETXBYTES FLOAT, ZRTTAVG FLOAT, ZRTTMIN FLOAT, "
                "ZRTTVAR FLOAT, ZRXDUPEBYTES FLOAT, ZRXOOOBYTES FLOAT, ZTIMESTAMP "
                "TIMESTAMP, ZTOPDOWNLOADRATE FLOAT )"
            ),
            "ZNETWORKATTACHMENT": (
                "CREATE TABLE ZNETWORKATTACHMENT ( Z_PK INTEGER PRIMARY KEY, "
                "Z_ENT INTEGER, Z_OPT INTEGER, ZATTRS INTEGER, ZISHOTSPOT INTEGER, "
                "ZISKNOWNGOOD INTEGER, ZISLOWINTERNETDL INTEGER, "
                "ZISLOWINTERNETUL INTEGER, ZKIND INTEGER, ZWASLASTFAILED INTEGER, "
                "ZFIRSTTIMESTAMP TIMESTAMP, ZOVERALLSTAYMEAN FLOAT, "
                "ZOVERALLSTAYVAR FLOAT, ZTIMESTAMP TIMESTAMP, ZVELO FLOAT, "
                "ZIDENTIFIER VARCHAR, ZSERVICE VARCHAR, ZNETSIGNATURE BLOB )"
            ),
            "ZLIVEUSAGE": (
                "CREATE TABLE ZLIVEUSAGE ( Z_PK INTEGER PRIMARY KEY, Z_ENT INTEGER, "
                "Z_OPT INTEGER, ZKIND INTEGER, ZMETADATA INTEGER, ZTAG INTEGER, "
                "ZHASPROCESS INTEGER, Z15_HASPROCESS INTEGER, ZALLFLOWS FLOAT, "
                "ZBILLCYCLEEND TIMESTAMP, ZJUMBOFLOWS FLOAT, ZTIMESTAMP TIMESTAMP, "
                "ZWIFIIN FLOAT, ZWIFIOUT FLOAT, ZWIREDIN FLOAT, ZWIREDOUT FLOAT, "
                "ZWWANIN FLOAT, ZWWANOUT FLOAT, ZXIN FLOAT, ZXOUT FLOAT )"
            ),
            "ZPROCESS": (
                "CREATE TABLE ZPROCESS ( Z_PK INTEGER PRIMARY KEY, Z_ENT INTEGER, "
                "Z_OPT INTEGER, ZFIRSTTIMESTAMP TIMESTAMP, ZTIMESTAMP TIMESTAMP, "
                "ZBUNDLENAME VARCHAR, ZPROCNAME VARCHAR )"
            ),
        }
    ]

    REQUIRES_SCHEMA_MATCH = False

    @classmethod
    def _ParseByteCount(cls, value):
        """Converts a numeric byte count value to an integer.

        Args:
          value (object): column value.

        Returns:
          int: integer byte count or None if not a finite number.
        """
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        ):
            return int(value)
        return None

    # pylint: disable=unused-argument
    def ParseNetusageRouteRow(self, parser_mediator, query, row, **unused_kwargs):
        """Parses a Netusage route row.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          query (str): query that created the row.
          row (sqlite3.Row): row.
        """
        query_hash = hash(query)

        bytes_in = self._GetRowValue(query_hash, row, "ZBYTESIN")
        bytes_out = self._GetRowValue(query_hash, row, "ZBYTESOUT")

        event_data = IOSNetusageRouteEventData()
        event_data.bytes_in = self._ParseByteCount(bytes_in)
        event_data.bytes_out = self._ParseByteCount(bytes_out)
        event_data.network_identifier = self._GetRowValue(
            query_hash, row, "ZIDENTIFIER"
        )
        event_data.network_signature = self._GetRowValue(
            query_hash, row, "ZNETSIGNATURE"
        )
        event_data.network_type = self._GetRowValue(query_hash, row, "ZKIND")
        event_data.start_time = self._GetCocoaTimeRowValue(
            query_hash, row, "ZTIMESTAMP"
        )

        parser_mediator.ProduceEventData(event_data)

    # pylint: disable=unused-argument
    def ParseNetusageProcessRow(self, parser_mediator, query, row, **unused_kwargs):
        """Parses a Netusage process row.

        Args:
          parser_mediator (ParserMediator): mediates interactions between parsers
              and other components, such as storage and dfVFS.
          query (str): query that created the row.
          row (sqlite3.Row): row.
        """
        query_hash = hash(query)

        wifi_in = self._GetRowValue(query_hash, row, "ZWIFIIN")
        wifi_out = self._GetRowValue(query_hash, row, "ZWIFIOUT")
        wired_in = self._GetRowValue(query_hash, row, "ZWIREDIN")
        wired_out = self._GetRowValue(query_hash, row, "ZWIREDOUT")
        wireless_wan_in = self._GetRowValue(query_hash, row, "ZWWANIN")
        wireless_wan_out = self._GetRowValue(query_hash, row, "ZWWANOUT")

        event_data = IOSNetusageProcessEventData()
        event_data.process_name = self._GetRowValue(query_hash, row, "ZPROCNAME")
        event_data.start_time = self._GetCocoaTimeRowValue(
            query_hash, row, "ZTIMESTAMP"
        )
        event_data.wifi_in = self._ParseByteCount(wifi_in)
        event_data.wifi_out = self._ParseByteCount(wifi_out)
        event_data.wired_in = self._ParseByteCount(wired_in)
        event_data.wired_out = self._ParseByteCount(wired_out)
        event_data.wireless_wan_in = self._ParseByteCount(wireless_wan_in)
        event_data.wireless_wan_out = self._ParseByteCount(wireless_wan_out)

        parser_mediator.ProduceEventData(event_data)


sqlite.SQLiteParser.RegisterPlugin(IOSNetusagePlugin)
