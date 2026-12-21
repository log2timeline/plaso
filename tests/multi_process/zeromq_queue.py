#!/usr/bin/env python3
"""Tests for the the zeromq queue."""

import errno
import os
import pickle
import threading
import unittest
from unittest import mock

import zmq

from plaso.lib import errors
from plaso.multi_process import zeromq_queue

from tests import test_lib as shared_test_lib


class CreateDirectoryOnUnpickle:
    """Object that creates a directory when it is unpickled."""

    def __init__(self, path):
        """Initializes the object.

        Args:
          path (str): path of the directory to create when unpickled.
        """
        super().__init__()
        self._path = path

    def __reduce__(self):
        """Retrieves the function and arguments used to unpickle the object.

        Returns:
          tuple[function, tuple[str]]: function and arguments.
        """
        return os.mkdir, (self._path,)


class ZeroMQPullBindQueue(zeromq_queue.ZeroMQPullQueue):
    """A Plaso queue backed by a ZeroMQ PULL socket that binds to a port.

    This queue may only be used to pop items, not to push.
    """

    SOCKET_CONNECTION_TYPE = zeromq_queue.ZeroMQQueue.SOCKET_CONNECTION_BIND


class ZeroMQPushConnectQueue(zeromq_queue.ZeroMQPushQueue):
    """A Plaso queue backed by a ZeroMQ PUSH socket that connects to a port.

    This queue may only be used to push items, not to pop.
    """

    SOCKET_CONNECTION_TYPE = zeromq_queue.ZeroMQQueue.SOCKET_CONNECTION_CONNECT


class ZeroMQRequestBindQueue(zeromq_queue.ZeroMQRequestQueue):
    """A Plaso queue backed by a ZeroMQ REQ socket that binds to a port.

    This queue may only be used to pop items, not to push.
    """

    SOCKET_CONNECTION_TYPE = zeromq_queue.ZeroMQQueue.SOCKET_CONNECTION_BIND


class ZeroMQBufferedReplyConnectQueue(zeromq_queue.ZeroMQBufferedReplyQueue):
    """A Plaso queue backed by a ZeroMQ REP socket that connects to a port.

    This queue may only be used to pop items, not to push.
    """

    SOCKET_CONNECTION_TYPE = zeromq_queue.ZeroMQQueue.SOCKET_CONNECTION_CONNECT


class ZeroMQQueuesTest(shared_test_lib.BaseTestCase):
    """Tests for ZeroMQ queues."""

    # pylint: disable=protected-access

    _QUEUE_CLASSES = frozenset(
        [zeromq_queue.ZeroMQPushBindQueue, ZeroMQPullBindQueue, ZeroMQRequestBindQueue]
    )

    def _testItemTransferred(self, push_queue, pop_queue):
        """Tests than item can be transferred between two queues."""
        item = f"This is an item going from {push_queue.name:s} to {pop_queue.name:s}"
        push_queue.PushItem(item)

        popped_item = pop_queue.PopItem()
        self.assertEqual(item, popped_item)

    def testBufferedReplyQueue(self):
        """Tests for the buffered reply queue."""
        test_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            name="bufferedreply_bind", delay_open=False, linger_seconds=1
        )
        test_queue.PushItem("This is a test item.")
        test_queue.Close(abort=True)
        with self.assertRaises(errors.QueueAlreadyClosed):
            test_queue.PushItem("This shouldn't work")

    def testBufferedReplyQueueRequestNotDeserialized(self):
        """Tests that the buffered reply queue does not deserialize requests."""
        test_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            name="bufferedreply_request", delay_open=False, linger_seconds=1
        )
        test_queue.PushItem("This is a test item.")

        zmq_context = zmq.Context()  # pylint: disable=abstract-class-instantiated
        zmq_socket = zmq_context.socket(zmq.REQ)
        zmq_socket.setsockopt(zmq.RCVTIMEO, 10000)
        zmq_socket.setsockopt(zmq.LINGER, 0)

        try:
            with shared_test_lib.TempDirectory() as temp_directory:
                path = os.path.join(temp_directory, "unpickled")

                zmq_socket.connect(f"tcp://127.0.0.1:{test_queue.port:d}")
                zmq_socket.send(pickle.dumps(CreateDirectoryOnUnpickle(path)))

                # The request is answered with the item, without the request being
                # unpickled.
                self.assertEqual(zmq_socket.recv_pyobj(), "This is a test item.")
                self.assertFalse(os.path.exists(path))

        finally:
            zmq_socket.close()
            zmq_context.term()
            test_queue.Close(abort=True)

    def testPushPullQueues(self):
        """Tests than an item can be transferred between push and pull queues."""
        push_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="pushpull_pushbind", delay_open=False, linger_seconds=1
        )
        pull_queue = zeromq_queue.ZeroMQPullConnectQueue(
            name="pushpull_pullconnect",
            delay_open=False,
            port=push_queue.port,
            linger_seconds=1,
        )
        self._testItemTransferred(push_queue, pull_queue)
        push_queue.Close()
        pull_queue.Close()
        pull_queue = ZeroMQPullBindQueue(
            name="pushpull_pullbind", delay_open=False, linger_seconds=1
        )
        push_queue = ZeroMQPushConnectQueue(
            name="pushpull_pushconnect",
            delay_open=False,
            port=pull_queue.port,
            linger_seconds=1,
        )
        self._testItemTransferred(push_queue, pull_queue)
        push_queue.Close()
        pull_queue.Close()

    def testQueueStart(self):
        """Tests that delayed creation of ZeroMQ sockets occurs correctly."""
        for queue_class in self._QUEUE_CLASSES:
            queue_name = f"queuestart_{queue_class.__name__:s}"
            test_queue = queue_class(name=queue_name, delay_open=True, linger_seconds=1)

            message = f"{queue_name:s} socket already exists."
            self.assertIsNone(test_queue._zmq_socket, message)
            test_queue.Open()
            self.assertIsNotNone(test_queue._zmq_socket)
            test_queue.Close()

    def testRequestAndBufferedReplyQueues(self):
        """Tests REQ and buffered REP queue pairs."""
        reply_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            name="requestbufferedreply_replybind", delay_open=False, linger_seconds=1
        )
        request_queue = zeromq_queue.ZeroMQRequestConnectQueue(
            name="requestbufferedreply_requestconnect",
            delay_open=False,
            port=reply_queue.port,
            linger_seconds=1,
        )
        self._testItemTransferred(reply_queue, request_queue)
        reply_queue.Close()
        request_queue.Close()
        request_queue = ZeroMQRequestBindQueue(
            name="requestbufferedreply_requestbind", delay_open=False, linger_seconds=1
        )
        reply_queue = ZeroMQBufferedReplyConnectQueue(
            name="requestbufferedreply_replyconnect",
            delay_open=False,
            port=request_queue.port,
            linger_seconds=0,
        )
        self._testItemTransferred(reply_queue, request_queue)
        reply_queue.Close()
        request_queue.Close()

    def testEmptyBufferedQueues(self):
        """Tests the Empty method for buffered queues."""
        queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            name="requestbufferedreply_replybind",
            delay_open=False,
            linger_seconds=1,
            buffer_max_size=3,
            timeout_seconds=2,
            buffer_timeout_seconds=1,
        )
        try:
            while True:
                queue.PushItem("item", block=False)
        except errors.QueueFull:
            # Queue is now full
            pass

        with self.assertRaises(errors.QueueFull):
            queue.PushItem("item", block=False)

        queue.Empty()
        # We should now be able to push another item without an exception.
        queue.PushItem("item")
        queue.Empty()
        queue.Close()

    def testSocketCreation(self):
        """Tests that ZeroMQ sockets are created when a new queue is created."""
        for queue_class in self._QUEUE_CLASSES:
            queue_name = f"socket_creation_{queue_class.__name__:s}"
            test_queue = queue_class(
                name=queue_name, delay_open=False, linger_seconds=1
            )
            self.assertIsNotNone(test_queue._zmq_socket)
            test_queue.Close()

    def testConnectWithoutPortRaisesValueError(self):
        """Tests that connect queues require a port."""
        with self.assertRaises(ValueError):
            zeromq_queue.ZeroMQPullConnectQueue(name="no_port", port=None)

    def testIsBoundIsConnectedIsEmptyAndOpenAlreadyStarted(self):
        """Tests IsBound, IsConnected, IsEmpty, and Open error handling."""
        bind_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="test_bind", delay_open=True, linger_seconds=0
        )
        self.assertFalse(bind_queue.IsBound())
        self.assertFalse(bind_queue.IsConnected())
        self.assertFalse(bind_queue.IsEmpty())

        bind_queue.Open()
        try:
            self.assertTrue(bind_queue.IsBound())
            self.assertFalse(bind_queue.IsConnected())

            with self.assertRaises(errors.QueueAlreadyStarted):
                bind_queue.Open()

            # Recreating socket closes the old socket.
            old_socket = bind_queue._zmq_socket
            bind_queue.port = None
            bind_queue._CreateZMQSocket()
            self.assertTrue(old_socket.closed)
        finally:
            bind_queue.Close(abort=True)
            if bind_queue._zmq_socket:
                bind_queue._zmq_socket.close(0)
            if bind_queue._zmq_context:
                bind_queue._zmq_context.term()

        connect_queue = zeromq_queue.ZeroMQPullConnectQueue(
            name="test_connect", delay_open=True, port=55555, linger_seconds=0
        )
        self.assertTrue(connect_queue.IsConnected())
        self.assertFalse(connect_queue.IsBound())

    def testCreateZMQSocketBindWithExplicitPort(self):
        """Tests _CreateZMQSocket binding to an explicit port."""
        test_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="explicit_port", delay_open=True, port=55555, linger_seconds=0
        )
        mock_socket = mock.MagicMock()
        mock_context = mock.MagicMock()
        mock_context.socket.return_value = mock_socket
        test_queue._zmq_context = mock_context

        test_queue._CreateZMQSocket()
        mock_socket.bind.assert_called_once_with("tcp://127.0.0.1:55555")

    def testSendAndReceiveErrors(self):
        """Tests _SendItem and _ReceiveItemOnActivity error handling."""
        test_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="send_recv_err", delay_open=True, linger_seconds=0
        )

        # _SendItem: zmq.error.Again and ZMQError(EINTR).
        mock_socket = mock.MagicMock()
        mock_socket.send_pyobj.side_effect = zmq.error.Again()
        self.assertFalse(test_queue._SendItem(mock_socket, "item"))

        mock_socket.send_pyobj.side_effect = zmq.error.ZMQError(errno.EINTR)
        self.assertFalse(test_queue._SendItem(mock_socket, "item", block=False))

        # _ReceiveItemOnActivity: Again and ZMQError(EINTR) and QueueEmpty.
        test_queue._zmq_socket = mock_socket
        mock_socket.poll.return_value = 1

        mock_socket.recv_pyobj.side_effect = zmq.error.Again()
        with self.assertRaises(zmq.error.Again):
            test_queue._ReceiveItemOnActivity(mock_socket)

        mock_socket.recv_pyobj.side_effect = zmq.error.ZMQError(errno.EINTR)
        with self.assertRaises(zmq.error.ZMQError):
            test_queue._ReceiveItemOnActivity(mock_socket)

        mock_socket.poll.return_value = 0
        with self.assertRaises(errors.QueueEmpty):
            test_queue._ReceiveItemOnActivity(mock_socket)

    def testCloseErrorPaths(self):
        """Tests ZeroMQQueue.Close error conditions."""
        test_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="close_err", delay_open=True, linger_seconds=0
        )
        with self.assertRaises(RuntimeError):
            test_queue.Close()

        test_queue._closed_event = threading.Event()
        test_queue._terminate_event = threading.Event()
        test_queue.Close()
        with self.assertRaises(errors.QueueAlreadyClosed):
            test_queue.Close(abort=False)

    def testPullQueueEdgeCases(self):
        """Tests ZeroMQPullQueue PushItem and PopItem edge cases."""
        test_queue = ZeroMQPullBindQueue(
            name="pull_edge", delay_open=True, linger_seconds=0, timeout_seconds=0
        )
        with self.assertRaises(errors.WrongQueueType):
            test_queue.PushItem("item")

        # Missing events after socket creation raises RuntimeError.
        test_queue._zmq_socket = mock.MagicMock()
        with self.assertRaises(RuntimeError):
            test_queue.PopItem()

        # Delayed open + timeout -> QueueEmpty.
        test_queue = ZeroMQPullBindQueue(
            name="pull_timeout", delay_open=True, linger_seconds=0, timeout_seconds=0
        )
        with (
            mock.patch.object(test_queue, "_CreateZMQSocket") as mock_create,
            mock.patch.object(
                test_queue, "_ReceiveItemOnActivity", side_effect=errors.QueueEmpty
            ),
        ):

            def _SetupEvents():
                test_queue._zmq_socket = mock.MagicMock()
                test_queue._closed_event = threading.Event()
                test_queue._terminate_event = threading.Event()
                test_queue.port = 12345

            mock_create.side_effect = _SetupEvents
            with self.assertRaises(errors.QueueEmpty):
                test_queue.PopItem()

        # KeyboardInterrupt closes with abort and re-raises.
        with mock.patch.object(
            test_queue, "_ReceiveItemOnActivity", side_effect=KeyboardInterrupt
        ):
            with self.assertRaises(KeyboardInterrupt):
                test_queue.PopItem()
        self.assertTrue(test_queue._terminate_event.is_set())

        # When both closed and terminated, PopItem returns None.
        self.assertIsNone(test_queue.PopItem())

    def testPushQueueEdgeCases(self):
        """Tests ZeroMQPushQueue PopItem and PushItem edge cases."""
        test_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="push_edge", delay_open=True, linger_seconds=0, timeout_seconds=0
        )
        with self.assertRaises(errors.WrongQueueType):
            test_queue.PopItem()

        # Missing terminate event raises RuntimeError.
        test_queue._zmq_socket = mock.MagicMock()
        with self.assertRaises(RuntimeError):
            test_queue.PushItem("item")

        # Delayed open + _SendItem False -> QueueFull.
        test_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="push_full", delay_open=True, linger_seconds=0, timeout_seconds=0
        )
        with (
            mock.patch.object(test_queue, "_CreateZMQSocket") as mock_create,
            mock.patch.object(test_queue, "_SendItem", return_value=False),
        ):

            def _SetupEvents():
                test_queue._zmq_socket = mock.MagicMock()
                test_queue._closed_event = threading.Event()
                test_queue._terminate_event = threading.Event()
                test_queue.port = 12345

            mock_create.side_effect = _SetupEvents
            with self.assertRaises(errors.QueueFull):
                test_queue.PushItem("item")

        # KeyboardInterrupt closes with abort and re-raises.
        with mock.patch.object(test_queue, "_SendItem", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                test_queue.PushItem("item")
        self.assertTrue(test_queue._terminate_event.is_set())

    def testRequestQueueEdgeCases(self):
        """Tests ZeroMQRequestQueue PushItem and PopItem edge cases."""
        test_queue = ZeroMQRequestBindQueue(
            name="req_edge", delay_open=True, linger_seconds=0, timeout_seconds=0
        )
        with self.assertRaises(errors.WrongQueueType):
            test_queue.PushItem("item")

        # Missing terminate event raises RuntimeError.
        test_queue._zmq_socket = mock.MagicMock()
        with self.assertRaises(RuntimeError):
            test_queue.PopItem()

        # Delayed open + send_pyobj Again -> recreates socket and raises QueueEmpty.
        test_queue = ZeroMQRequestBindQueue(
            name="req_again", delay_open=True, linger_seconds=0, timeout_seconds=10
        )
        mock_socket = mock.MagicMock()
        mock_socket.send_pyobj.side_effect = [zmq.error.Again(), None]

        def _SetupEvents():
            test_queue._zmq_socket = mock_socket
            test_queue._closed_event = threading.Event()
            test_queue._terminate_event = threading.Event()
            test_queue.port = 12345

        with (
            mock.patch.object(test_queue, "_CreateZMQSocket", side_effect=_SetupEvents),
            mock.patch.object(
                test_queue,
                "_ReceiveItemOnActivity",
                side_effect=[errors.QueueEmpty, "received"],
            ),
        ):
            item = test_queue.PopItem()
        self.assertEqual(item, "received")

        # send_pyobj Again past timeout -> raises QueueEmpty.
        test_queue.timeout_seconds = 0
        mock_socket.send_pyobj.side_effect = zmq.error.Again()
        with mock.patch.object(test_queue, "_CreateZMQSocket"):
            with self.assertRaises(errors.QueueEmpty):
                test_queue.PopItem()

        # KeyboardInterrupt during receive closes with abort and re-raises.
        mock_socket.send_pyobj.side_effect = None
        with mock.patch.object(
            test_queue, "_ReceiveItemOnActivity", side_effect=KeyboardInterrupt
        ):
            with self.assertRaises(KeyboardInterrupt):
                test_queue.PopItem()
        self.assertTrue(test_queue._terminate_event.is_set())

        # Terminated queue returns None.
        self.assertIsNone(test_queue.PopItem())

    def testBufferedReplyQueueEdgeCases(self):
        """Tests ZeroMQBufferedReplyQueue error paths and _ZeroMQResponder."""
        test_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            name="buf_edge", delay_open=True, linger_seconds=0, timeout_seconds=1
        )
        with self.assertRaises(errors.WrongQueueType):
            test_queue.PopItem()

        # Close without events -> RuntimeError.
        with self.assertRaises(RuntimeError):
            test_queue.Close()

        # PushItem without _closed_event -> RuntimeError.
        with self.assertRaises(RuntimeError):
            test_queue.PushItem("item")

        # _ZeroMQResponder without events -> RuntimeError.
        with self.assertRaises(RuntimeError):
            test_queue._ZeroMQResponder(test_queue._queue)

        # PushItem with _closed_event unset and no socket calls _CreateZMQSocket.
        test_queue._closed_event = threading.Event()
        test_queue._terminate_event = threading.Event()
        with mock.patch.object(test_queue, "_CreateZMQSocket") as mock_create:
            test_queue.PushItem("item1")
            mock_create.assert_called_once()

        # Close when already closed -> QueueAlreadyClosed.
        test_queue.Close(abort=False)
        with self.assertRaises(errors.QueueAlreadyClosed):
            test_queue.Close(abort=False)

        # Close with abort=True when responder thread is still alive logs error.
        mock_thread = mock.MagicMock()
        mock_thread.is_alive.return_value = True
        test_queue._zmq_thread = mock_thread
        test_queue.Close(abort=True)
        mock_thread.join.assert_called_once()

        # _ZeroMQResponder: closed queue with item, QueueEmpty breaks loop.
        test_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            name="buf_resp1", delay_open=True, linger_seconds=0
        )
        test_queue._closed_event = threading.Event()
        test_queue._closed_event.set()
        test_queue._terminate_event = threading.Event()
        test_queue._zmq_socket = mock.MagicMock()
        test_queue._queue.put("item_a")

        with mock.patch.object(
            test_queue, "_ReceiveItemOnActivity", side_effect=errors.QueueEmpty
        ):
            test_queue._ZeroMQResponder(test_queue._queue)
        test_queue._zmq_socket.close.assert_called_once()

        # _ZeroMQResponder: _SendItem returns False -> breaks loop.
        test_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            name="buf_resp2", delay_open=True, linger_seconds=0
        )
        test_queue._closed_event = threading.Event()
        test_queue._closed_event.set()
        test_queue._terminate_event = threading.Event()
        test_queue._zmq_socket = mock.MagicMock()
        test_queue._queue.put("item_b")

        with (
            mock.patch.object(test_queue, "_ReceiveItemOnActivity", return_value=None),
            mock.patch.object(test_queue, "_SendItem", return_value=False),
        ):
            test_queue._ZeroMQResponder(test_queue._queue)
        test_queue._zmq_socket.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
