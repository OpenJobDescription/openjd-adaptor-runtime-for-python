# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

from http.client import HTTPConnection as _HTTPConnection
from typing import Any as _Any
from typing import Optional as _Optional

SERVER_ID_HEADER = "X-OpenJD-Adaptor-Server-Id"
"""Header that names the server a request is for, so that a stale address that another server now
listens on does not reach that server."""


class _ServerConnection(_HTTPConnection):
    """HTTP connection whose requests carry the ID of the server they are for."""

    def __init__(self, host: str, port: int, server_id: str, timeout: _Optional[float]) -> None:
        super().__init__(host, port, timeout=timeout)
        self.server_id = server_id

    def putrequest(self, method: str, url: str, *args: _Any, **kwargs: _Any) -> None:
        super().putrequest(method, url, *args, **kwargs)
        self.putheader(SERVER_ID_HEADER, self.server_id)


def http_connection(server_path: str, timeout: _Optional[float] = None) -> _HTTPConnection:
    """
    Returns an HTTP connection to the adaptor server at server_path.

    Args:
        server_path (str): The "host:port/id" address of the server.
        timeout (float, optional): Socket timeout in seconds, or None to block.

    Raises:
        ValueError: Raised when server_path is not a "host:port/id" address.
    """
    address, _, server_id = server_path.partition("/")
    host, _, port = address.rpartition(":")
    if not host or not port.isdigit() or not server_id:
        raise ValueError(
            f"Expected a server address in the form 'host:port/id', got: {server_path!r}"
        )
    return _ServerConnection(host, int(port), server_id, timeout)
