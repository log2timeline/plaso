#!/usr/bin/env python3
"""Tests for the CLI tools classes."""

import contextlib
import io
import locale
import os
import sys
import types
import unittest

import pytz

import plaso

from plaso.cli import tools
from plaso.lib import errors

from tests import test_lib as shared_test_lib
from tests.cli import test_lib


class FakeResource:
    """Fake resource module for testing."""

    RLIM_INFINITY = -1
    RLIMIT_DATA = 2

    def __init__(self):
        """Initializes a fake resource module."""
        super().__init__()
        self.raise_value_error = False
        self.setrlimit_calls = []

    # pylint: disable=invalid-name
    def getrlimit(self, unused_resource_type):
        """Retrieves a fake resource limit.

        Returns:
          tuple[int, int]: soft and hard resource limits.
        """
        return (1024, 1024)

    # pylint: disable=invalid-name
    def setrlimit(self, resource_type, limits):
        """Records or raises on a setrlimit call.

        Args:
          resource_type (int): resource identifier.
          limits (tuple[int, int]): soft and hard resource limits.

        Raises:
          ValueError: when raise_value_error is True.
        """
        self.setrlimit_calls.append((resource_type, limits))
        if self.raise_value_error:
            raise ValueError("cannot lower limit")


class FakeStdout(io.StringIO):
    """StringIO subclass that counts flush calls."""

    def __init__(self):
        """Initializes a fake stdout buffer."""
        super().__init__()
        self.flush_calls = 0

    # pylint: disable=invalid-name
    def flush(self):
        """Flushes the buffer and increments the call counter."""
        self.flush_calls += 1
        super().flush()


class CLIToolTest(test_lib.CLIToolTestCase):
    """Tests for the CLI tool base class."""

    # pylint: disable=protected-access

    _EXPECTED_BASIC_OPTIONS = f"""\
usage: tool_test.py [-h] [--troubles] [-V]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  --troubles     Show troubleshooting information.
  -V, --version  Show the version information.
  -h, --help     Show this help message and exit.
"""

    _EXPECTED_INFORMATIONAL_OPTIONS = f"""\
usage: tool_test.py [-d] [-q] [-u]

Test argument parser.

{test_lib.ARGPARSE_OPTIONS:s}:
  -d, --debug       Enable debug output.
  -q, --quiet       Disable informational output.
  -u, --unattended  Enable unattended mode and do not ask the user for
                    additional input when needed, but terminate with an error
                    instead.
"""

    _EXPECTED_SEPARATOR_LINE = """\
--------------------------------------------------------------------------------
"""

    _EXPECTED_TIME_ZONE_OPTIONS = """\

************************************ Zones *************************************
                        Timezone : UTC Offset
--------------------------------------------------------------------------------
"""

    def testInitializeEncodingFallbacks(self):
        """Tests __init__ preferred encoding fallback paths."""

        def _EmptyEncoding(unused_do_setlocale=True):
            return ""

        def _BytesEncoding(unused_do_setlocale=True):
            return b"utf-8"

        original_getpreferredencoding = locale.getpreferredencoding
        try:
            locale.getpreferredencoding = _EmptyEncoding
            test_tool = tools.CLITool()
            self.assertEqual(test_tool.preferred_encoding, "utf-8")

            locale.getpreferredencoding = _BytesEncoding
            test_tool = tools.CLITool()
            self.assertEqual(test_tool.preferred_encoding, "utf-8")
        finally:
            locale.getpreferredencoding = original_getpreferredencoding

    def testEnforceProcessMemoryLimit(self):
        """Tests the _EnforceProcessMemoryLimit function."""
        test_tool = tools.CLITool()
        fake_resource = FakeResource()

        original_resource = tools.resource
        tools.resource = fake_resource
        try:
            test_tool._EnforceProcessMemoryLimit(0)
            self.assertEqual(fake_resource.setrlimit_calls, [(2, (-1, -1))])

            fake_resource.raise_value_error = True
            with self.assertLogs("cli", level="WARNING") as log_context:
                test_tool._EnforceProcessMemoryLimit(None)
            self.assertTrue(
                any("Unable to set memory limit" in msg for msg in log_context.output)
            )
        finally:
            tools.resource = original_resource

    def testGetPathSpecificationString(self):
        """Tests the _GetPathSpecificationString function."""
        test_tool = tools.CLITool()
        self.assertEqual(test_tool._GetPathSpecificationString(None), "N/A")

    def testPrintAndWaitUserWarning(self):
        """Tests _PrintUserWarning and _WaitUserWarning functions."""
        test_tool = tools.CLITool()

        stderr_buffer = io.StringIO()
        with contextlib.redirect_stderr(stderr_buffer):
            test_tool._PrintUserWarning("something went wrong")
        self.assertTrue(test_tool._has_user_warning)
        self.assertIn("WARNING: something went wrong", stderr_buffer.getvalue())

        sleep_calls = []

        def _RecordSleep(seconds):
            sleep_calls.append(seconds)

        stdout_buffer = io.StringIO()
        original_sleep = tools.time.sleep
        tools.time.sleep = _RecordSleep
        try:
            with contextlib.redirect_stdout(stdout_buffer):
                test_tool._WaitUserWarning()
        finally:
            tools.time.sleep = original_sleep
        self.assertEqual(sleep_calls, [15])
        self.assertIn("Waiting for 15 second", stdout_buffer.getvalue())

    def testEncodeString(self):
        """Tests the _EncodeString function."""
        test_tool = tools.CLITool()
        test_tool.preferred_encoding = "utf-8"

        encoded_string = test_tool._EncodeString("þriðja string")
        self.assertEqual(encoded_string, b"\xc3\xberi\xc3\xb0ja string")
        self.assertEqual(test_tool._encode_errors, "strict")

        test_tool.preferred_encoding = "ascii"

        with self.assertLogs("cli", level="ERROR"):
            encoded_string = test_tool._EncodeString("þriðja string")

        self.assertEqual(encoded_string, b"\\xferi\\xf0ja string")
        self.assertEqual(test_tool._encode_errors, "backslashreplace")

        # The error tolerant encoding is retained for subsequent strings.
        encoded_string = test_tool._EncodeString("ð")
        self.assertEqual(encoded_string, b"\\xf0")

    def testParseInformationalOptions(self):
        """Tests the _ParseInformationalOptions function."""
        test_tool = tools.CLITool()

        options = test_lib.TestOptions()
        options.debug = True
        options.quiet = True

        test_tool._ParseInformationalOptions(options)

    def testParseLogFileOptions(self):
        """Tests the _ParseLogFileOptions function."""
        test_tool = tools.CLITool()

        options = test_lib.TestOptions()
        options.log_file = "file.log"

        test_tool._ParseLogFileOptions(options)

        with shared_test_lib.TempDirectory() as temp_directory:
            options.log_file = os.path.join(temp_directory, "file.log")
            test_tool._ParseLogFileOptions(options)

            options.log_file = temp_directory
            with self.assertRaises(errors.BadConfigOption):
                test_tool._ParseLogFileOptions(options)

            options.log_file = os.path.join(temp_directory, "bogus") + os.sep
            with self.assertRaises(errors.BadConfigOption):
                test_tool._ParseLogFileOptions(options)

            options.log_file = os.path.join(temp_directory, "bogus", "file.log")
            with self.assertRaises(errors.BadConfigOption):
                test_tool._ParseLogFileOptions(options)

            if hasattr(os, "symlink") and sys.platform != "win32":
                broken_symlink = os.path.join(temp_directory, "broken.log")
                os.symlink(
                    os.path.join(temp_directory, "bogus", "file.log"), broken_symlink
                )
                options.log_file = broken_symlink
                with self.assertRaises(errors.BadConfigOption):
                    test_tool._ParseLogFileOptions(options)

    @unittest.skipIf(
        not hasattr(os, "geteuid") or os.geteuid() == 0,
        "requires a non-root user on a POSIX system",
    )
    def testParseLogFileOptionsReadOnlyDirectory(self):
        """Tests the _ParseLogFileOptions function with read-only paths."""
        test_tool = tools.CLITool()

        options = test_lib.TestOptions()

        with shared_test_lib.TempDirectory() as temp_directory:
            existing_log_file = os.path.join(temp_directory, "readonly.log")
            with open(existing_log_file, "w", encoding="utf-8"):
                pass

            os.chmod(existing_log_file, 0o400)
            try:
                options.log_file = existing_log_file
                with self.assertRaises(errors.BadConfigOption):
                    test_tool._ParseLogFileOptions(options)
            finally:
                os.chmod(existing_log_file, 0o600)

            options.log_file = os.path.join(temp_directory, "file.log")

            os.chmod(temp_directory, 0o500)
            try:
                with self.assertRaises(errors.BadConfigOption):
                    test_tool._ParseLogFileOptions(options)
            finally:
                os.chmod(temp_directory, 0o700)

            # Verify the Windows write-probe branch for both new and existing files.
            original_platform = tools.sys.platform
            tools.sys.platform = "win32"
            try:
                options.log_file = os.path.join(temp_directory, "win_new.log")
                test_tool._ParseLogFileOptions(options)

                options.log_file = existing_log_file
                test_tool._ParseLogFileOptions(options)

                os.chmod(existing_log_file, 0o400)
                try:
                    with self.assertRaises(errors.BadConfigOption):
                        test_tool._ParseLogFileOptions(options)
                finally:
                    os.chmod(existing_log_file, 0o600)

                options.log_file = os.path.join(temp_directory, "win_ro.log")
                os.chmod(temp_directory, 0o500)
                try:
                    with self.assertRaises(errors.BadConfigOption):
                        test_tool._ParseLogFileOptions(options)
                finally:
                    os.chmod(temp_directory, 0o700)
            finally:
                tools.sys.platform = original_platform

    def testPromptUserForInput(self):
        """Tests the _PromptUserForInput function."""
        input_reader = tools.FileObjectInputReader(io.BytesIO(b"an answer\n"))
        output_writer = test_lib.TestOutputWriter()
        test_tool = tools.CLITool(
            input_reader=input_reader, output_writer=output_writer
        )

        input_string = test_tool._PromptUserForInput("A question")
        self.assertEqual(input_string, "an answer\n")

        output = output_writer.ReadOutput()
        self.assertEqual(output, "A question: ")

    def testAddBasicOptions(self):
        """Tests the AddBasicOptions function."""
        argument_parser = self._GetTestArgumentParser("tool_test.py")

        test_tool = tools.CLITool()
        test_tool.AddBasicOptions(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_BASIC_OPTIONS)

    def testAddInformationalOptions(self):
        """Tests the AddInformationalOptions function."""
        argument_parser = self._GetTestArgumentParser("tool_test.py")

        test_tool = tools.CLITool()
        test_tool.AddInformationalOptions(argument_parser)

        output = self._RunArgparseFormatHelp(argument_parser)
        self.assertEqual(output, self._EXPECTED_INFORMATIONAL_OPTIONS)

    # TODO: add test for AddLogFileOptions

    def testCheckOutDated(self):
        """Tests the CheckOutDated function."""
        cli_tool = tools.CLITool()

        cli_tool.CheckOutDated()

        stderr_buffer = io.StringIO()
        original_version = plaso.__version__
        plaso.__version__ = "20200101"
        try:
            with (
                contextlib.redirect_stderr(stderr_buffer),
                self.assertLogs("cli", level="WARNING") as log_context,
            ):
                cli_tool.CheckOutDated()
        finally:
            plaso.__version__ = original_version
        self.assertTrue(cli_tool._has_user_warning)
        self.assertIn("more than 6 months old", stderr_buffer.getvalue())
        self.assertTrue(
            any("more than 6 months old" in msg for msg in log_context.output)
        )

    def testGetCommandLineArguments(self):
        """Tests the GetCommandLineArguments function."""
        cli_tool = tools.CLITool()
        cli_tool.preferred_encoding = "UTF-8"

        command_line_arguments = cli_tool.GetCommandLineArguments()
        self.assertIsNotNone(command_line_arguments)

        original_argv = sys.argv
        original_stdin = sys.stdin
        fake_stdin = types.SimpleNamespace(encoding=None)
        try:
            sys.argv = []
            self.assertEqual(cli_tool.GetCommandLineArguments(), "")

            sys.argv = [b"tool", b"arg"]
            sys.stdin = fake_stdin
            self.assertEqual(cli_tool.GetCommandLineArguments(), "tool arg")

            sys.argv = [b"tool", b"\xff\xfe"]
            with self.assertLogs("cli", level="ERROR"):
                result = cli_tool.GetCommandLineArguments()
            self.assertEqual(result, "tool \\xff\\xfe")
        finally:
            sys.argv = original_argv
            sys.stdin = original_stdin

    def testListTimeZones(self):
        """Tests the ListTimeZones function."""
        output_writer = test_lib.TestBinaryOutputWriter()
        cli_tool = tools.CLITool(output_writer=output_writer)

        cli_tool.ListTimeZones()

        string = output_writer.ReadOutput()
        self.assertTrue(string[:4], self._EXPECTED_TIME_ZONE_OPTIONS)

        original_all_timezones = pytz.all_timezones
        original_timezone = pytz.timezone

        def _FlakyTimezone(name):
            if name == "UTC":
                raise AssertionError("bad zone")
            return original_timezone(name)

        pytz.all_timezones = ["UTC", "US/Eastern"]
        pytz.timezone = _FlakyTimezone
        try:
            with self.assertLogs("cli", level="ERROR") as log_context:
                cli_tool.ListTimeZones()
        finally:
            pytz.all_timezones = original_all_timezones
            pytz.timezone = original_timezone
        self.assertTrue(
            any("Unable to determine information" in msg for msg in log_context.output)
        )

    def testParseNumericOption(self):
        """Tests the ParseNumericOption function."""
        output_writer = test_lib.TestBinaryOutputWriter()
        cli_tool = tools.CLITool(output_writer=output_writer)

        options = test_lib.TestOptions()

        numeric_value = cli_tool.ParseNumericOption(options, "buffer_size")
        self.assertIsNone(numeric_value)

        numeric_value = cli_tool.ParseNumericOption(
            options, "buffer_size", default_value=0
        )
        self.assertEqual(numeric_value, 0)

        options.buffer_size = "10"

        numeric_value = cli_tool.ParseNumericOption(options, "buffer_size")
        self.assertEqual(numeric_value, 10)

        numeric_value = cli_tool.ParseNumericOption(options, "buffer_size", base=16)
        self.assertEqual(numeric_value, 16)

        options.buffer_size = "bogus"

        with self.assertRaises(errors.BadConfigOption):
            cli_tool.ParseNumericOption(options, "buffer_size")

        options.buffer_size = (1, "bogus")

        with self.assertRaises(errors.BadConfigOption):
            cli_tool.ParseNumericOption(options, "buffer_size")

    def testParseStringOption(self):
        """Tests the ParseStringOption function."""
        encoding = sys.stdin.encoding

        # Note that sys.stdin.encoding can be None.
        if not encoding:
            encoding = locale.getpreferredencoding()

        cli_tool = tools.CLITool()
        cli_tool.preferred_encoding = "UTF-8"

        expected_string = "Test Unicode string"
        options = test_lib.TestOptions()
        options.test = expected_string

        string = cli_tool.ParseStringOption(options, "test")
        self.assertEqual(string, expected_string)

        options = test_lib.TestOptions()

        string = cli_tool.ParseStringOption(options, "test")
        self.assertIsNone(string)

        string = cli_tool.ParseStringOption(
            options, "test", default_value=expected_string
        )
        self.assertEqual(string, expected_string)

        options = test_lib.TestOptions()
        options.test = expected_string.encode(encoding)

        string = cli_tool.ParseStringOption(options, "test")
        self.assertEqual(string, expected_string)

        if encoding and encoding.upper() == "UTF-8":
            options = test_lib.TestOptions()
            options.test = (
                b"\xad\xfd\xab\x73\x99\xc7\xb4\x78\xd0\x8c\x8a\xee\x6d\x6a\xcb\x90"
            )

            with self.assertRaises(errors.BadConfigOption):
                cli_tool.ParseStringOption(options, "test")

        # Test bytes value when sys.stdin.encoding is None.
        fake_stdin = types.SimpleNamespace(encoding=None)
        options = test_lib.TestOptions()
        options.test = b"hello"
        original_stdin = sys.stdin
        sys.stdin = fake_stdin
        try:
            self.assertEqual(cli_tool.ParseStringOption(options, "test"), "hello")
        finally:
            sys.stdin = original_stdin

        # Test non-string / non-bytes option raises BadConfigOption.
        options = test_lib.TestOptions()
        options.test = 12345
        with self.assertRaises(errors.BadConfigOption):
            cli_tool.ParseStringOption(options, "test")

    def testPrintSeparatorLine(self):
        """Tests the PrintSeparatorLine function."""
        output_writer = test_lib.TestOutputWriter()
        cli_tool = tools.CLITool(output_writer=output_writer)

        cli_tool.PrintSeparatorLine()
        string = output_writer.ReadOutput()
        self.assertEqual(string, self._EXPECTED_SEPARATOR_LINE)


class CLIInputReaderTest(test_lib.CLIToolTestCase):
    """Tests for the command line interface input reader interface."""

    def testInitialize(self):
        """Tests the __init__ function."""
        input_reader = tools.CLIInputReader()
        self.assertIsNotNone(input_reader)


class CLIOutputWriterTest(test_lib.CLIToolTestCase):
    """Tests for the command line interface output writer interface."""

    def testFlush(self):
        """Tests the Flush function."""
        output_writer = tools.CLIOutputWriter()
        output_writer.Flush()

    def testInitialize(self):
        """Tests the __init__ function."""
        output_writer = tools.CLIOutputWriter()
        self.assertIsNotNone(output_writer)


class FileObjectInputReaderTest(unittest.TestCase):
    """Tests for the file object command line interface input reader."""

    def testInitialize(self):
        """Tests the __init__ function."""
        input_reader = tools.StdinInputReader()
        self.assertIsNotNone(input_reader)

    _TEST_DATA = (
        b"A first string\n"
        b"A 2nd string\n"
        b"\xc3\xberi\xc3\xb0ja string\n"
        b"\xff\xfef\x00j\x00\xf3\x00r\x00\xf0\x00a\x00 \x00b\x00a\x00n\x00d\x00"
    )

    _TEST_STRING_DATA = "A first string\nA 2nd string\nþriðja string\n"

    def testReadASCII(self):
        """Tests the Read function with ASCII encoding."""
        file_object = io.BytesIO(self._TEST_DATA)
        input_reader = tools.FileObjectInputReader(file_object, encoding="ascii")

        string = input_reader.Read()
        self.assertEqual(string, "A first string\n")

        string = input_reader.Read()
        self.assertEqual(string, "A 2nd string\n")

        # UTF-8 string with non-ASCII characters.
        string = input_reader.Read()
        self.assertEqual(string, "\\xc3\\xberi\\xc3\\xb0ja string\n")

        # UTF-16 string with non-ASCII characters.
        string = input_reader.Read()
        expected_string = (
            "\\xff\\xfef\x00j\x00\\xf3\x00r\x00\\xf0\x00a\x00 \x00b\x00a\x00n\x00d\x00"
        )
        self.assertEqual(string, expected_string)

    def testReadUTF8(self):
        """Tests the Read function with UTF-8 encoding."""
        file_object = io.BytesIO(self._TEST_DATA)
        input_reader = tools.FileObjectInputReader(file_object)

        string = input_reader.Read()
        self.assertEqual(string, "A first string\n")

        string = input_reader.Read()
        self.assertEqual(string, "A 2nd string\n")

        # UTF-8 string with non-ASCII characters.
        string = input_reader.Read()
        self.assertEqual(string, "þriðja string\n")

        # UTF-16 string with non-ASCII characters.
        string = input_reader.Read()
        expected_string = (
            "\\xff\\xfef\x00j\x00\\xf3\x00r\x00\\xf0\x00a\x00 \x00b\x00a\x00n\x00d\x00"
        )
        self.assertEqual(string, expected_string)

    def testReadUnicode(self):
        """Tests the Read function on a unicode string."""
        file_object = io.StringIO(self._TEST_STRING_DATA)
        input_reader = tools.FileObjectInputReader(file_object)
        string = input_reader.Read()
        self.assertEqual(string, "A first string\n")

        string = input_reader.Read()
        self.assertEqual(string, "A 2nd string\n")

        string = input_reader.Read()
        self.assertEqual(string, "þriðja string\n")


class StdinInputReaderTest(unittest.TestCase):
    """Tests for the stdin command line interface input reader."""

    def testInitialize(self):
        """Tests the __init__ function."""
        input_reader = tools.StdinInputReader()
        self.assertIsNotNone(input_reader)

    def testRead(self):
        """Tests the Read function."""
        fake_stdout = FakeStdout()
        original_stdin = sys.stdin
        original_stdout = sys.stdout
        sys.stdin = io.StringIO("line1\n")
        sys.stdout = fake_stdout
        try:
            input_reader = tools.StdinInputReader()
            self.assertEqual(input_reader.Read(), "line1\n")
        finally:
            sys.stdin = original_stdin
            sys.stdout = original_stdout
        self.assertEqual(fake_stdout.flush_calls, 1)


class FileObjectOutputWriterTest(unittest.TestCase):
    """Tests for the file object command line interface output writer."""

    def _ReadOutput(self, file_object):
        """Reads all output added since the last call to ReadOutput.

        Args:
          file_object (file): file-like object.

        Returns:
          str: output data.
        """
        file_object.seek(0, os.SEEK_SET)
        output_data = file_object.read()

        file_object.seek(0, os.SEEK_SET)
        file_object.truncate(0)
        return output_data

    def testFlush(self):
        """Tests the Flush function."""
        file_object = FakeStdout()
        output_writer = tools.FileObjectOutputWriter(file_object)
        output_writer.Flush()
        self.assertEqual(file_object.flush_calls, 1)

    def testWriteAscii(self):
        """Tests the Write function with ASCII encoding."""
        file_object = io.BytesIO()
        output_writer = tools.FileObjectOutputWriter(file_object, encoding="ascii")

        output_writer.Write("A first string\n")

        byte_stream = self._ReadOutput(file_object)
        self.assertEqual(byte_stream, b"A first string\n")

        # Unicode string with non-ASCII characters.
        output_writer.Write("þriðja string\n")

        byte_stream = self._ReadOutput(file_object)
        self.assertEqual(byte_stream, b"\\xferi\\xf0ja string\n")

    def testWriteUtf8(self):
        """Tests the Write function with UTF-8 encoding."""
        file_object = io.BytesIO()
        output_writer = tools.FileObjectOutputWriter(file_object)

        output_writer.Write("A first string\n")

        byte_stream = self._ReadOutput(file_object)
        self.assertEqual(byte_stream, b"A first string\n")

        # Unicode string with non-ASCII characters.
        output_writer.Write("þriðja string\n")

        byte_stream = self._ReadOutput(file_object)
        self.assertEqual(byte_stream, b"\xc3\xberi\xc3\xb0ja string\n")


class StdoutOutputWriterTest(unittest.TestCase):
    """Tests for the stdout command line interface output writer."""

    def testFlush(self):
        """Tests the Flush function."""
        fake_stdout = FakeStdout()
        original_stdout = sys.stdout
        sys.stdout = fake_stdout
        try:
            output_writer = tools.StdoutOutputWriter()
            output_writer.Flush()
        finally:
            sys.stdout = original_stdout
        self.assertEqual(fake_stdout.flush_calls, 1)

    def testWriteAscii(self):
        """Tests the Write function with ASCII encoding."""
        output_writer = tools.StdoutOutputWriter(encoding="ascii")
        output_writer.Write("A first string\n")


if __name__ == "__main__":
    unittest.main()
