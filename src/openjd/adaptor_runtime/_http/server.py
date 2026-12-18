# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import socket
import socketserver
from typing import Any

LOOPBACK_HOST = "127.0.0.1"


class LoopbackHTTPServer(socketserver.TCPServer):
    """
    Server that listens on a port the OS picks on the IPv4 loopback address.

    server_path is the "host:port" address that clients connect to.
    """

    address: str
    """The "host:port" address the server is bound to."""

    # The port is picked by the OS, so there is never a reason to reuse one. On Windows,
    # SO_REUSEADDR would also let another socket bind the same port.
    allow_reuse_address = False

    def __init__(self, handler_class: Any) -> None:
        super().__init__((LOOPBACK_HOST, 0), handler_class)
        self.address = "%s:%d" % self.socket.getsockname()[:2]
        self.server_path = self.address

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # pragma: is-posix
            # Stops other sockets on Windows from binding the same port.
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def shutdown(self) -> None:
        super().shutdown()
        self.server_close()
