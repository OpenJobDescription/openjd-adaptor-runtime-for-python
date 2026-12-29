# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import socket
import socketserver
import threading
import uuid
from typing import Any

LOOPBACK_HOST = "127.0.0.1"


class LoopbackHTTPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    """
    Server that listens on a port the OS picks on the IPv4 loopback address.

    server_path is the "host:port/id" address that clients connect to. The ID is unique to this
    server, so a client with a stale address is turned away by whatever server later gets the port.
    Each request is handled on its own thread, so a request that waits (such as GET /action) does not
    hold up other requests.
    """

    # Request threads don't keep the process alive, and closing the server doesn't wait for them.
    daemon_threads = True
    block_on_close = False

    # The port is picked by the OS, so there is never a reason to reuse one. On Windows,
    # SO_REUSEADDR would also let another socket bind the same port.
    allow_reuse_address = False

    # Queue as many connections as the OS allows while they wait to be accepted, so that a burst of
    # connections doesn't make new ones, such as the frontend's, wait for the client to retry.
    request_queue_size = socket.SOMAXCONN

    def __init__(self, handler_class: Any) -> None:
        super().__init__((LOOPBACK_HOST, 0), handler_class)
        self.server_id = uuid.uuid4().hex
        self.server_path = "%s:%d/%s" % (*self.socket.getsockname()[:2], self.server_id)
        # Set when the server starts shutting down, so that requests that wait can stop waiting.
        self.closing = threading.Event()

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # pragma: is-posix
            # Stops other sockets on Windows from binding the same port.
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def shutdown(self) -> None:
        self.closing.set()
        super().shutdown()
        self.server_close()
