#!/usr/bin/env python3
"""Tests for PowerShell transcript log text parser plugin."""

import io
import unittest

from plaso.parsers import mediator as parsers_mediator
from plaso.parsers import text_parser
from plaso.parsers.text_plugins import powershell_transcript

from tests.parsers.text_plugins import test_lib


class PowerShellTranscriptLogTextPluginTest(test_lib.TextPluginTestCase):
    """Tests for PowerShell transcript log text parser plugin."""

    def testCheckRequiredFormat(self):
        """Tests for the CheckRequiredFormat function."""
        plugin = powershell_transcript.PowerShellTranscriptLogTextPlugin()
        parser_mediator = parsers_mediator.ParserMediator()

        file_object = io.BytesIO(
            b"**********************\n" b"Windows PowerShell transcript start\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertTrue(plugin.CheckRequiredFormat(parser_mediator, text_reader))

        # Check non-matching format.
        file_object = io.BytesIO(
            b"Jan 22 07:52:33 myhostname.myhost.com client[30840]: INFO No new "
            b"content in image.dd.\n"
        )
        text_reader = text_parser.EncodedTextReader(file_object)
        text_reader.ReadLines()

        self.assertFalse(plugin.CheckRequiredFormat(parser_mediator, text_reader))

    def testProcess(self):
        """Tests the Process function ."""
        plugin = powershell_transcript.PowerShellTranscriptLogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["powershell_transcript.txt"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "build_version": "10.0.17763.1852",
            "clr_version": "4.0.30319.42000",
            "commands": "PS C:\\Windows\\system32> whoami; msedgewin10\\ieuser",
            "compatible_versions": "1.0, 2.0, 3.0, 4.0, 5.0, 5.1.17763.1852",
            "data_type": "powershell:transcript_log:entry",
            "edition": "Desktop",
            "host_application": (
                "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"
            ),
            "machine": "MSEDGEWIN10 (Microsoft Windows NT 10.0.17763.0)",
            "process_identifier": "6456",
            "remoting_protocol_version": "2.3",
            "runas_user": "MSEDGEWIN10\\IEUser",
            "serialization_version": "1.1.0.1",
            "start_time": "2022-07-21T02:37:49",
            "username": "MSEDGEWIN10\\IEUser",
            "version": "5.1.17763.1852",
            "ws_man_stack_version": "3.0",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessGerman(self):
        """Tests the Process function on a file with German locale."""
        plugin = powershell_transcript.PowerShellTranscriptLogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["powershell_transcript_ger.txt"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 3)

        # The transcript has no footer.
        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        expected_event_values = {
            "build_version": "10.0.19041.1682",
            "clr_version": "4.0.30319.42000",
            "commands": (
                "Die Aufzeichnung wurde gestartet. "
                'Die Ausgabedatei ist "C:\\Users\\User\\'
                "Documents\\PowerShell_transcript.MySystem."
                'rvARGulQ.20220824122111.txt".; PS C:\\Users\\User> whoami; '
                "de\\User; PS C:\\Users\\User> echo $null >> filename; "
                "PS C:\\Users\\User> ping 8.8.8.8; Ping wird ausgeführt für "
                "8.8.8.8 mit 32 Bytes Daten:; Zeitüberschreitung der "
                "Anforderung.; Ping-Statistik für 8.8.8.8:; Pakete: "
                "Gesendet = 1, Empfangen = 0, Verloren = 1; (100% Verlust),"
                '; STRG-C; PS C:\\Users\\User> TerminatingError(): "Die '
                'Pipeline wurde beendet."; >> TerminatingError(): "Die '
                'Pipeline wurde beendet."; PS C:\\Users\\User> Get-Content '
                ".\\myfile.txt; VERBOSE: Simple Test"
            ),
            "compatible_versions": "1.0, 2.0, 3.0, 4.0, 5.0, 5.1.19041.1682",
            "data_type": "powershell:transcript_log:entry",
            "edition": "Desktop",
            "host_application": (
                "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"
            ),
            "machine": "MySystem (Microsoft Windows NT 10.0.19044.0)",
            "process_identifier": "18716",
            "remoting_protocol_version": "2.3",
            "runas_user": "DE\\User",
            "serialization_version": "1.1.0.1",
            "start_time": "2022-08-24T12:21:11",
            "username": "DE\\User",
            "version": "5.1.19041.1682",
            "ws_man_stack_version": "3.0",
        }
        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "build_version": "10.0.19041.1682",
            "clr_version": "4.0.30319.42000",
            "commands": (
                "PS C:\\Users\\User\\Documents> "
                "ping 127.0.0.1 -n 5; Ping wird ausgeführt "
                "für 127.0.0.1 mit 32 Bytes Daten:; Antwort "
                "von 127.0.0.1: Bytes=32 Zeit<1ms TTL=128; "
                "Antwort von 127.0.0.1: Bytes=32 Zeit<1ms TTL=128; "
                "Antwort von 127.0.0.1: Bytes=32 Zeit<1ms TTL=128; "
                "Antwort von 127.0.0.1: Bytes=32 Zeit=1ms TTL=128; "
                "Antwort von 127.0.0.1: Bytes=32 Zeit<1ms TTL=128; "
                "Ping-Statistik für 127.0.0.1:; Pakete: Gesendet = 5, "
                "Empfangen = 5, Verloren = 0; (0% Verlust),; Ca. "
                "Zeitangaben in Millisek.:; Minimum = 0ms, Maximum "
                "= 1ms, Mittelwert = 0ms"
            ),
            "compatible_versions": "1.0, 2.0, 3.0, 4.0, 5.0, 5.1.19041.1682",
            "data_type": "powershell:transcript_log:entry",
            "edition": "Desktop",
            "host_application": (
                "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"
            ),
            "machine": "MySystem (Microsoft Windows NT 10.0.19044.0)",
            "process_identifier": "18716",
            "remoting_protocol_version": "2.3",
            "runas_user": "DE\\User",
            "serialization_version": "1.1.0.1",
            "start_time": "2022-08-24T12:31:14",
            "username": "DE\\User",
            "version": "5.1.19041.1682",
            "ws_man_stack_version": "3.0",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "commands": "PS C:\\Users\\User> rm .\\filename",
            "data_type": "powershell:transcript_log:entry",
            "start_time": "2022-08-24T12:42:37",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 2)
        self.CheckEventData(event_data, expected_event_values)

    def testProcessIncomplete(self):
        """Tests the Process function on a file without footer."""
        plugin = powershell_transcript.PowerShellTranscriptLogTextPlugin()
        storage_writer = self._ParseTextFileWithPlugin(
            ["powershell_transcript_incomplete.txt"], plugin
        )

        number_of_event_data = storage_writer.GetNumberOfAttributeContainers(
            "event_data"
        )
        self.assertEqual(number_of_event_data, 2)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "extraction_warning"
        )
        self.assertEqual(number_of_warnings, 1)

        number_of_warnings = storage_writer.GetNumberOfAttributeContainers(
            "recovery_warning"
        )
        self.assertEqual(number_of_warnings, 0)

        generator = storage_writer.GetAttributeContainers("extraction_warning")
        test_warnings = list(generator)
        test_warning = test_warnings[0]
        self.assertIsNotNone(test_warning)
        self.assertEqual(
            test_warning.message,
            "missing PowerShell transcript footer, file is likely incomplete.",
        )

        # Command output that contains "Windows PowerShell" is not a footer.
        expected_event_values = {
            "commands": (
                "PS C:\\Users\\user> (Get-Host).Name; Windows PowerShell ISE Host"
            ),
            "data_type": "powershell:transcript_log:entry",
            "start_time": "2023-04-02T10:15:00",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 0)
        self.CheckEventData(event_data, expected_event_values)

        expected_event_values = {
            "commands": "PS C:\\Users\\user> whoami; host\\user",
            "data_type": "powershell:transcript_log:entry",
            "start_time": "2023-04-02T10:15:30",
        }

        event_data = storage_writer.GetAttributeContainerByIndex("event_data", 1)
        self.CheckEventData(event_data, expected_event_values)

    def testParseRecordWithEmptyLine(self):
        """Tests the _ParseRecord function with an empty line between separators."""
        # pylint: disable=protected-access
        plugin = powershell_transcript.PowerShellTranscriptLogTextPlugin()
        plugin._event_data = powershell_transcript.PowerShellTranscriptLogEventData()

        for line in ("\n", "  \n"):
            structure = plugin._LOG_LINE.parse_string(line)
            plugin._ParseRecord(None, "log_line", structure)

        self.assertFalse(plugin._has_footer)
        self.assertIsNone(plugin._event_data.start_time)

        structure = plugin._LOG_LINE.parse_string(
            "Command start time: 20230402101530\n"
        )
        plugin._ParseRecord(None, "log_line", structure)

        self.assertIsNotNone(plugin._event_data.start_time)

    def testParseRecordWithAppendedTranscript(self):
        """Tests the _ParseRecord function with a transcript after a footer."""
        # pylint: disable=protected-access
        plugin = powershell_transcript.PowerShellTranscriptLogTextPlugin()
        plugin._event_data = powershell_transcript.PowerShellTranscriptLogEventData()

        for line in (
            "Windows PowerShell transcript end\n",
            "End time: 20230402101530\n",
            "Windows PowerShell transcript start\n",
            "Start time: 20230402111530\n",
        ):
            structure = plugin._LOG_LINE.parse_string(line)
            plugin._ParseRecord(None, "log_line", structure)

        self.assertTrue(plugin._has_footer)
        self.assertEqual(
            plugin._event_data.start_time.CopyToDateTimeString(),
            "2023-04-02 11:15:30",
        )

        plugin._in_command_history = True

        structure = plugin._LOG_LINE.parse_string("PS C:\\Users\\user> whoami\n")
        plugin._ParseRecord(None, "log_line", structure)

        self.assertFalse(plugin._has_footer)


if __name__ == "__main__":
    unittest.main()
