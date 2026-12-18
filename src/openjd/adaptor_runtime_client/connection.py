# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

from http.client import HTTPConnection as _HTTPConnection
from typing import Optional as _Optional


def http_connection(server_path: str, timeout: _Optional[float] = None) -> _HTTPConnection:
    """
    Returns an HTTP connection to the adaptor server at server_path.

    Args:
        server_path (str): The "host:port" address of the server.
        timeout (float, optional): Socket timeout in seconds, or None to block.

    Raises:
        ValueError: Raised when server_path is not a "host:port" address.
    """
    host, _, port = server_path.rpartition(":")
    if not host or not port.isdigit():
        raise ValueError(f"Expected a server address in the form 'host:port', got: {server_path!r}")
    return _HTTPConnection(host, int(port), timeout=timeout)
