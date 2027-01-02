#!/usr/bin/env python3
"""Tests for the the zeromq queue."""

import errno
import os
import pickle
import threading
import unittest

import zmq

from plaso.lib import errors
from plaso.multi_process import zeromq_queue

from tests import test_lib as shared_test_lib


class _AttributePatch:
    """Context manager that temporarily replaces an attribute."""

    def __init__(self, target, attribute_name, value):
        """Initializes an attribute patch.

        Args:
          target (object): object or module whose attribute is replaced.
          attribute_name (str): name of the attribute to replace.
          value (object): temporary replacement value.
        """
        super().__init__()
        self._attribute_name = attribute_name
        self._had_attribute = False
        self._original_value = None
        self._target = target
        self._value = value

    def __enter__(self):
        """Replaces the attribute."""
        target_dict = getattr(self._target, "__dict__", None)
        if target_dict is not None:
            self._had_attribute = self._attribute_name in target_dict
            if self._had_attribute:
                self._original_value = target_dict[self._attribute_name]
        else:
            self._had_attribute = True
            self._original_value = getattr(self._target, self._attribute_name)
        setattr(self._target, self._attribute_name, self._value)

    def __exit__(self, unused_exception_type, unused_value, unused_traceback):
        """Restores the original attribute."""
        if self._had_attribute:
            setattr(self._target, self._attribute_name, self._original_value)
        else:
            delattr(self._target, self._attribute_name)


class TestThread:
    """Thread stand-in for testing.

    Attributes:
      join_calls (list[Optional[float]]): timeout values passed to join.
    """

    # The method names match those of threading.Thread.
    # pylint: disable=invalid-name

    def __init__(self, alive=True, exit_on_join=False):
        """Initializes a thread stand-in.

        Args:
          alive (Optional[bool]): value returned by is_alive.
          exit_on_join (Optional[bool]): True if the thread is no longer alive after
              join was called.
        """
        super().__init__()
        self._alive = alive
        self._exit_on_join = exit_on_join
        self.join_calls = []

    def is_alive(self):
        """Determines if the thread is alive.

        Returns:
          bool: True if the thread is alive.
        """
        return self._alive

    def join(self, timeout=None):
        """Records a join call.

        Args:
          timeout (Optional[float]): timeout in seconds.
        """
        self.join_calls.append(timeout)
        if self._exit_on_join:
            self._alive = False


class TestZMQContext:
    """ZeroMQ context stand-in for testing."""

    # The method names match those of zmq.Context.
    # pylint: disable=invalid-name

    def __init__(self, zmq_socket):
        """Initializes a ZeroMQ context stand-in.

        Args:
          zmq_socket (TestZMQSocket): socket returned by socket().
        """
        super().__init__()
        self._zmq_socket = zmq_socket

    def socket(self, socket_type):  # pylint: disable=unused-argument
        """Returns the configured test socket.

        Args:
          socket_type (int): ZeroMQ socket type constant.

        Returns:
          TestZMQSocket: test socket.
        """
        return self._zmq_socket


class TestZMQSocket:
    """ZeroMQ socket stand-in for testing.

    Attributes:
      bound_addresses (list[str]): addresses passed to bind.
      close_calls (list[object]): linger arguments passed to close.
      closed (bool): True if the socket is closed.
      hwm (int): high water mark configured on the socket.
      poll_result (int): value returned by poll.
      recv_error (Optional[Exception]): exception raised by recv_pyobj.
      send_error (Optional[Exception]): default exception raised by send_pyobj.
      send_errors (list[Optional[Exception]]): per-call exceptions (or None) for
          send_pyobj. When exhausted, send_error is used.
    """

    # The method names match those of zmq.Socket.
    # pylint: disable=invalid-name

    def __init__(self):
        """Initializes a ZeroMQ socket stand-in."""
        super().__init__()
        self.bound_addresses = []
        self.close_calls = []
        self.closed = False
        self.hwm = 0
        self.poll_result = 0
        self.recv_error = None
        self.send_error = None
        self.send_errors = []

    def bind(self, address):
        """Records a bind address.

        Args:
          address (str): socket address.
        """
        self.bound_addresses.append(address)

    def close(self, linger=None):
        """Records closing the socket.

        Args:
          linger (Optional[int]): linger period in milliseconds.
        """
        self.close_calls.append(linger)
        self.closed = True

    def poll(self, timeout=None):  # pylint: disable=unused-argument
        """Returns the configured poll result.

        Args:
          timeout (Optional[int]): poll timeout in milliseconds.

        Returns:
          int: poll event bitmask.
        """
        return self.poll_result

    def recv_pyobj(self):
        """Raises the configured receive error if set."""
        if self.recv_error is not None:
            raise self.recv_error

    def send_pyobj(self, item, flags=0):  # pylint: disable=unused-argument
        """Raises a configured send error if present.

        Args:
          item (object): item to send.
          flags (Optional[int]): ZeroMQ send flags.
        """
        if self.send_errors:
            error = self.send_errors.pop(0)
            if error is not None:
                raise error
            return
        if self.send_error is not None:
            raise self.send_error

    def setsockopt(self, option, value):  # pylint: disable=unused-argument
        """Records setting a socket option.

        Args:
          option (int): ZeroMQ option constant.
          value (object): option value.
        """
        return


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

    def testCloseReleasesPort(self):
        """Tests that closing a queue releases the port it is bound to."""
        for abort in (False, True):
            test_queue = zeromq_queue.ZeroMQPushBindQueue(
                delay_open=False, linger_seconds=0, name="close_pushbind"
            )
            port = test_queue.port
            test_queue.Close(abort=abort)

            # Closing a queue that was already closed due to an abort condition
            # should not raise.
            test_queue.Close(abort=True)

            test_queue = zeromq_queue.ZeroMQPushBindQueue(
                delay_open=False, linger_seconds=0, name="close_pushbind", port=port
            )
            self.assertEqual(test_queue.port, port)
            test_queue.Close()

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
        fake_socket = TestZMQSocket()
        test_queue._zmq_context = TestZMQContext(fake_socket)

        test_queue._CreateZMQSocket()
        self.assertEqual(fake_socket.bound_addresses, ["tcp://127.0.0.1:55555"])

    def testSendAndReceiveErrors(self):
        """Tests _SendItem and _ReceiveItemOnActivity error handling."""
        test_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="send_recv_err", delay_open=True, linger_seconds=0
        )

        # _SendItem: zmq.error.Again and ZMQError(EINTR).
        fake_socket = TestZMQSocket()
        fake_socket.send_error = zmq.error.Again()
        self.assertFalse(test_queue._SendItem(fake_socket, "item"))

        fake_socket.send_error = zmq.error.ZMQError(errno.EINTR)
        self.assertFalse(test_queue._SendItem(fake_socket, "item", block=False))

        # _ReceiveItemOnActivity: Again and ZMQError(EINTR) and QueueEmpty.
        test_queue._zmq_socket = fake_socket
        fake_socket.poll_result = 1

        fake_socket.recv_error = zmq.error.Again()
        with self.assertRaises(zmq.error.Again):
            test_queue._ReceiveItemOnActivity(fake_socket)

        fake_socket.recv_error = zmq.error.ZMQError(errno.EINTR)
        with self.assertRaises(zmq.error.ZMQError):
            test_queue._ReceiveItemOnActivity(fake_socket)

        fake_socket.poll_result = 0
        with self.assertRaises(errors.QueueEmpty):
            test_queue._ReceiveItemOnActivity(fake_socket)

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

    def _CheckCloseWhileSocketInUse(self, test_queue, method_name, function):
        """Checks that Close does not close a socket that is being used.

        Args:
          test_queue (ZeroMQQueue): queue to test.
          method_name (str): name of the queue method that is called while the socket
              is being used.
          function (callable): function that uses the socket.
        """
        closed_values = []

        def _Close(*unused_args):
            # Close can be called by a signal handler or a different thread.
            test_queue.Close(abort=True)
            closed_values.append(test_queue._zmq_socket.closed)

        with _AttributePatch(test_queue, method_name, _Close):
            self.assertIsNone(function())

        self.assertEqual(closed_values, [False])

        test_queue.Close(abort=True)
        self.assertTrue(test_queue._zmq_socket.closed)

    def testCloseWhileSocketInUse(self):
        """Tests that Close does not close a socket that is being used."""
        test_queue = zeromq_queue.ZeroMQPushBindQueue(
            delay_open=False, linger_seconds=0, name="in_use_push"
        )
        self._CheckCloseWhileSocketInUse(
            test_queue, "_SendItem", lambda: test_queue.PushItem("item")
        )

        test_queue = ZeroMQPullBindQueue(
            delay_open=False, linger_seconds=0, name="in_use_pull"
        )
        self._CheckCloseWhileSocketInUse(
            test_queue, "_ReceiveItemOnActivity", test_queue.PopItem
        )

        # Without a connected peer the request cannot be sent and the socket is
        # recreated.
        test_queue = ZeroMQRequestBindQueue(
            delay_open=False, linger_seconds=0, name="in_use_request"
        )
        self._CheckCloseWhileSocketInUse(
            test_queue, "_CreateZMQSocket", test_queue.PopItem
        )

    def testPullQueueEdgeCases(self):
        """Tests ZeroMQPullQueue PushItem and PopItem edge cases."""
        test_queue = ZeroMQPullBindQueue(
            name="pull_edge", delay_open=True, linger_seconds=0, timeout_seconds=0
        )
        with self.assertRaises(errors.WrongQueueType):
            test_queue.PushItem("item")

        # Missing events after socket creation raises RuntimeError.
        test_queue._zmq_socket = TestZMQSocket()
        with self.assertRaises(RuntimeError):
            test_queue.PopItem()

        # Delayed open + timeout -> QueueEmpty.
        test_queue = ZeroMQPullBindQueue(
            name="pull_timeout", delay_open=True, linger_seconds=0, timeout_seconds=0
        )

        def _SetupEvents():
            test_queue._zmq_socket = TestZMQSocket()
            test_queue._closed_event = threading.Event()
            test_queue._terminate_event = threading.Event()
            test_queue.port = 12345

        def _RaiseQueueEmpty(unused_socket, deserialize=True):
            _ = deserialize
            raise errors.QueueEmpty()

        def _RaiseKeyboardInterrupt(unused_socket, deserialize=True):
            _ = deserialize
            raise KeyboardInterrupt()

        with (
            _AttributePatch(test_queue, "_CreateZMQSocket", _SetupEvents),
            _AttributePatch(test_queue, "_ReceiveItemOnActivity", _RaiseQueueEmpty),
        ):
            with self.assertRaises(errors.QueueEmpty):
                test_queue.PopItem()

        # KeyboardInterrupt closes with abort and re-raises.
        with _AttributePatch(
            test_queue, "_ReceiveItemOnActivity", _RaiseKeyboardInterrupt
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
        test_queue._zmq_socket = TestZMQSocket()
        with self.assertRaises(RuntimeError):
            test_queue.PushItem("item")

        # Delayed open + _SendItem False -> QueueFull.
        test_queue = zeromq_queue.ZeroMQPushBindQueue(
            name="push_full", delay_open=True, linger_seconds=0, timeout_seconds=0
        )

        def _SetupEvents():
            test_queue._zmq_socket = TestZMQSocket()
            test_queue._closed_event = threading.Event()
            test_queue._terminate_event = threading.Event()
            test_queue.port = 12345

        def _SendReturnsFalse(unused_socket, unused_item, block=True):
            _ = block
            return False

        def _SendRaisesKeyboardInterrupt(unused_socket, unused_item, block=True):
            _ = block
            raise KeyboardInterrupt()

        with (
            _AttributePatch(test_queue, "_CreateZMQSocket", _SetupEvents),
            _AttributePatch(test_queue, "_SendItem", _SendReturnsFalse),
        ):
            with self.assertRaises(errors.QueueFull):
                test_queue.PushItem("item")

        # KeyboardInterrupt closes with abort and re-raises.
        with _AttributePatch(test_queue, "_SendItem", _SendRaisesKeyboardInterrupt):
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
        test_queue._zmq_socket = TestZMQSocket()
        with self.assertRaises(RuntimeError):
            test_queue.PopItem()

        # Delayed open + send_pyobj Again -> recreates socket and receives item.
        test_queue = ZeroMQRequestBindQueue(
            name="req_again", delay_open=True, linger_seconds=0, timeout_seconds=10
        )
        fake_socket = TestZMQSocket()
        fake_socket.send_errors = [zmq.error.Again(), None]

        def _SetupEvents():
            test_queue._zmq_socket = fake_socket
            test_queue._closed_event = threading.Event()
            test_queue._terminate_event = threading.Event()
            test_queue.port = 12345

        receive_outcomes = [errors.QueueEmpty(), "received"]

        def _ReceiveOutcome(unused_socket, deserialize=True):
            _ = deserialize
            outcome = receive_outcomes.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

        def _NoOp():
            return

        def _RaiseKeyboardInterrupt(unused_socket, deserialize=True):
            _ = deserialize
            raise KeyboardInterrupt()

        with (
            _AttributePatch(test_queue, "_CreateZMQSocket", _SetupEvents),
            _AttributePatch(test_queue, "_ReceiveItemOnActivity", _ReceiveOutcome),
        ):
            item = test_queue.PopItem()
        self.assertEqual(item, "received")

        # send_pyobj Again past timeout -> raises QueueEmpty.
        test_queue.timeout_seconds = 0
        fake_socket.send_error = zmq.error.Again()
        with _AttributePatch(test_queue, "_CreateZMQSocket", _NoOp):
            with self.assertRaises(errors.QueueEmpty):
                test_queue.PopItem()

        # Once REQ is sent, receive keeps polling past timeout_seconds until an
        # item arrives instead of dropping the request.
        fake_socket.send_error = None
        receive_outcomes = [errors.QueueEmpty(), errors.QueueEmpty(), "delayed"]
        with _AttributePatch(test_queue, "_ReceiveItemOnActivity", _ReceiveOutcome):
            self.assertEqual(test_queue.PopItem(), "delayed")

        # KeyboardInterrupt during receive closes with abort and re-raises.
        fake_socket.send_error = None
        with _AttributePatch(
            test_queue, "_ReceiveItemOnActivity", _RaiseKeyboardInterrupt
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

        # PushItem without _closed_event (when socket creation didn't set it) ->
        # RuntimeError.
        with _AttributePatch(test_queue, "_CreateZMQSocket", lambda: None):
            with self.assertRaises(RuntimeError):
                test_queue.PushItem("item")

        # _ZeroMQResponder without events -> RuntimeError.
        with self.assertRaises(RuntimeError):
            test_queue._ZeroMQResponder(test_queue._queue)

        # PushItem with _closed_event unset and no socket calls _CreateZMQSocket.
        test_queue._closed_event = threading.Event()
        test_queue._terminate_event = threading.Event()
        create_calls = []

        def _RecordCreate():
            create_calls.append(True)

        with _AttributePatch(test_queue, "_CreateZMQSocket", _RecordCreate):
            test_queue.PushItem("item1")
        self.assertEqual(len(create_calls), 1)

        # Close when already closed -> QueueAlreadyClosed.
        test_queue.Close(abort=False)
        with self.assertRaises(errors.QueueAlreadyClosed):
            test_queue.Close(abort=False)

        # Close with abort=True when responder thread is still alive logs error and
        # does not close the socket.
        fake_socket = TestZMQSocket()
        test_queue._zmq_socket = fake_socket
        test_queue._zmq_context = (
            zmq.Context()
        )  # pylint: disable=abstract-class-instantiated
        fake_thread = TestThread(alive=True)
        test_queue._zmq_thread = fake_thread
        test_queue.Close(abort=True)
        self.assertEqual(len(fake_thread.join_calls), 1)
        self.assertEqual(fake_socket.close_calls, [])
        self.assertIsNotNone(test_queue._zmq_context)

        # Close with abort=True closes the socket and terminates the context once the
        # responder thread has exited.
        test_queue._zmq_thread = TestThread(alive=True, exit_on_join=True)
        test_queue.Close(abort=True)
        self.assertEqual(fake_socket.close_calls, [0])
        self.assertIsNone(test_queue._zmq_context)

        def _RaiseQueueEmpty(unused_socket, deserialize=True):
            _ = deserialize
            raise errors.QueueEmpty()

        def _ReceiveNone(unused_socket, deserialize=True):
            _ = deserialize

        def _SendFalse(unused_socket, unused_item, block=True):
            _ = block
            return False

        # _ZeroMQResponder: closed queue with item, QueueEmpty breaks loop.
        test_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            name="buf_resp1", delay_open=True, linger_seconds=0
        )
        test_queue._closed_event = threading.Event()
        test_queue._closed_event.set()
        test_queue._terminate_event = threading.Event()
        fake_socket = TestZMQSocket()
        test_queue._zmq_socket = fake_socket
        test_queue._queue.put("item_a")

        with _AttributePatch(test_queue, "_ReceiveItemOnActivity", _RaiseQueueEmpty):
            test_queue._ZeroMQResponder(test_queue._queue)
        self.assertEqual(len(fake_socket.close_calls), 1)

        # _ZeroMQResponder: _SendItem returns False -> breaks loop.
        test_queue = zeromq_queue.ZeroMQBufferedReplyBindQueue(
            name="buf_resp2", delay_open=True, linger_seconds=0
        )
        test_queue._closed_event = threading.Event()
        test_queue._closed_event.set()
        test_queue._terminate_event = threading.Event()
        fake_socket = TestZMQSocket()
        test_queue._zmq_socket = fake_socket
        test_queue._queue.put("item_b")

        with (
            _AttributePatch(test_queue, "_ReceiveItemOnActivity", _ReceiveNone),
            _AttributePatch(test_queue, "_SendItem", _SendFalse),
        ):
            test_queue._ZeroMQResponder(test_queue._queue)
        self.assertEqual(len(fake_socket.close_calls), 1)


if __name__ == "__main__":
    unittest.main()
