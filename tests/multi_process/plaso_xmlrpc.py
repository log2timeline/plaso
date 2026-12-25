#!/usr/bin/env python3
"""Tests for the XML RPC server and client."""

import threading
import unittest

from plaso.multi_process import plaso_xmlrpc

from tests import test_lib as shared_test_lib


class XMLProcessStatusRPCServerTest(shared_test_lib.BaseTestCase):
    """Tests for the XML process status threaded RPC server."""

    # pylint: disable=protected-access

    _TIMEOUT = 30

    def testStopWithRequestInProgress(self):
        """Tests the Stop function while a response is in progress."""
        callback_event = threading.Event()
        response_event = threading.Event()

        def GetStatus():
            """Retrieves the status, when the test allows it.

            Returns:
              dict[str, str]: status.
            """
            callback_event.set()
            response_event.wait(self._TIMEOUT)
            return {"processing_status": "completed"}

        rpc_server = plaso_xmlrpc.XMLProcessStatusRPCServer(GetStatus)
        self.assertTrue(rpc_server.Start("localhost", 0))

        _, port = rpc_server._xmlrpc_server.server_address

        rpc_client = plaso_xmlrpc.XMLProcessStatusRPCClient()
        self.assertTrue(rpc_client.Open("localhost", port))

        results = []
        client_thread = threading.Thread(
            target=lambda: results.append(rpc_client.CallFunction())
        )
        stop_thread = threading.Thread(target=rpc_server.Stop)

        client_thread.start()
        try:
            self.assertTrue(callback_event.wait(self._TIMEOUT))

            stop_thread.start()

            # Stop should wait for the response, which is longer than the time between
            # checks if the server should shut down.
            stop_thread.join(timeout=5 * rpc_server._SHUTDOWN_POLL_INTERVAL)
            self.assertTrue(stop_thread.is_alive())

        finally:
            response_event.set()
            client_thread.join()
            stop_thread.join()

        self.assertEqual(results, [{"processing_status": "completed"}])


if __name__ == "__main__":
    unittest.main()
