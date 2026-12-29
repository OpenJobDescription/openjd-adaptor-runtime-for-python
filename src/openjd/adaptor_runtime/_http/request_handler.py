# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import abc
import logging
import select
import socket
import urllib.parse as urllib_parse
from dataclasses import dataclass
from http import HTTPStatus, server
from typing import Callable, Iterator, Type

from ...adaptor_runtime_client.connection import SERVER_ID_HEADER
from .server import LoopbackHTTPServer

_logger = logging.getLogger(__name__)


class RequestHandler(server.BaseHTTPRequestHandler):
    """
    Class that handles HTTP requests to a LoopbackHTTPServer.

    Requests that come from a web browser are rejected, so that a web page cannot reach the server
    through the loopback address. Any other process on the host can send requests. Browsers that send
    neither Origin nor Sec-Fetch-* headers (such as Safari before 16.4) are only stopped by the Host
    check when the page uses a host name other than the loopback address.
    """

    # Headers that browsers add to requests and other HTTP clients don't.
    _BROWSER_HEADERS = ("Origin", "Sec-Fetch-Site", "Sec-Fetch-Mode", "Sec-Fetch-Dest")

    # Seconds to wait on a connection that stops sending, so it can't hold up the server.
    timeout = 10

    server: LoopbackHTTPServer  # This is here for type hinting.

    _DEFAULT_HANDLER: ResourceRequestHandler
    _HANDLER_TYPE: Type[ResourceRequestHandler]

    _handlers: dict[str, ResourceRequestHandler]

    def __init__(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
        server: LoopbackHTTPServer,
        handler_type: Type[ResourceRequestHandler],
    ) -> None:
        self._DEFAULT_HANDLER = _DefaultRequestHandler(self)
        self._HANDLER_TYPE = handler_type

        def _subclasses(
            cls: Type[ResourceRequestHandler],
        ) -> Iterator[Type[ResourceRequestHandler]]:
            for sc in cls.__subclasses__():
                yield from _subclasses(sc)
                yield sc

        self._handlers = {
            sc.path: sc(self)
            for sc in _subclasses(self._HANDLER_TYPE)
            if sc is not _DefaultRequestHandler
        }
        super().__init__(request, client_address, server)

    def do_GET(self) -> None:
        parsed_path = urllib_parse.urlparse(self.path)
        handler = self._handlers.get(parsed_path.path, self._DEFAULT_HANDLER)
        self._do_request(handler.get)

    def do_POST(self) -> None:
        parsed_path = urllib_parse.urlparse(self.path)
        handler = self._handlers.get(parsed_path.path, self._DEFAULT_HANDLER)
        self._do_request(handler.post)

    def do_PUT(self) -> None:
        parsed_path = urllib_parse.urlparse(self.path)
        handler = self._handlers.get(parsed_path.path, self._DEFAULT_HANDLER)
        self._do_request(handler.put)

    def log_message(self, format: str, *args) -> None:
        # The base class writes an access log line for every request to stderr.
        _logger.debug(f"{self.address_string()} - {format % args}")

    def _do_request(self, func: Callable[[], HTTPResponse]) -> None:
        rejection = self._rejection_reason()
        if rejection:
            _logger.warning(f"Rejected request: {rejection}")
            self._respond(HTTPResponse(HTTPStatus.FORBIDDEN))
            return

        if self.headers.get(SERVER_ID_HEADER) != self.server.server_id:
            _logger.warning("Rejected request for another server")
            self._respond(
                HTTPResponse(HTTPStatus.MISDIRECTED_REQUEST, "This request is for another server.")
            )
            return

        try:
            response = func()
        except Exception as e:
            _logger.error(f"Failed to handle request: {e}")
            response = HTTPResponse(HTTPStatus.INTERNAL_SERVER_ERROR)

        self._respond(response)

    def _rejection_reason(self) -> str | None:
        """Returns why the request must be rejected, or None if it can be handled."""
        browser_headers = [h for h in self._BROWSER_HEADERS if h in self.headers]
        if browser_headers:
            return f"it has browser headers {browser_headers}"
        # A web page that resolves its own host name to the loopback address still sends its
        # host name, so this rejects DNS rebinding.
        # The local end of the connection is the address the client connected to.
        expected_host = "%s:%d" % self.connection.getsockname()[:2]
        if self.headers.get("Host") != expected_host:
            return f"its Host header is not {expected_host}"
        return None

    def client_connected(self) -> bool:
        """
        Returns whether the client is still connected. Only call this while the request is
        waiting for something to respond with, because the client sends nothing more until then.
        """
        try:
            if not select.select([self.connection], [], [], 0)[0]:
                return True
            # The connection is readable but the client sends nothing more, so it has closed.
            return self.connection.recv(1, socket.MSG_PEEK) != b""
        except ValueError:  # pragma: no cover
            # select() can't check file descriptors above FD_SETSIZE, so assume the client waits.
            return True
        except OSError:
            return False

    def _respond(self, response: HTTPResponse) -> None:
        self.send_response(response.status)
        path_to_log = self.path.replace("\r\n", "").replace("\n", "")
        _logger.debug(f"Sending status code {response.status} for request to {path_to_log}")

        if response.body:
            # An error message can include a path that isn't valid Unicode.
            body = response.body.encode("utf-8", errors="backslashreplace")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_header("Content-Length", "0")
            self.end_headers()


@dataclass
class HTTPResponse:
    """
    Dataclass to model an HTTP response.
    """

    status: HTTPStatus
    body: str | None = None


class ResourceRequestHandler(abc.ABC):
    """
    Base class that handles HTTP requests for a specific resource.
    """

    path: str = "/"

    def __init__(
        self,
        handler: RequestHandler,
    ) -> None:
        self.handler = handler

    def get(self) -> HTTPResponse:
        """
        Handles HTTP GET
        """
        return HTTPResponse(HTTPStatus.NOT_IMPLEMENTED, None)

    def post(self) -> HTTPResponse:
        """
        Handles HTTP POST
        """
        return HTTPResponse(HTTPStatus.NOT_IMPLEMENTED, None)

    def put(self) -> HTTPResponse:
        """
        Handles HTTP PUT
        """
        return HTTPResponse(HTTPStatus.NOT_IMPLEMENTED, None)

    @property
    def server(self) -> LoopbackHTTPServer:
        """
        The server that received the request.
        """
        return self.handler.server

    @property
    def query_string_params(self) -> dict[str, list[str]]:
        """
        Gets the query string parameters for the request.

        Note: Parameter values are stored in an array to support duplicate keys
        """
        if not hasattr(self, "_query_string_params"):
            parsed_path = urllib_parse.urlparse(self.handler.path)
            self._query_string_params = urllib_parse.parse_qs(parsed_path.query)
        return self._query_string_params

    @property
    def body(self) -> bytes | None:
        """
        Gets the request body or None if there was no body.
        """
        if not hasattr(self, "_body"):
            body_length = int(self.handler.headers.get("Content-Length", 0))
            self._body = self.handler.rfile.read(body_length) if body_length else None
        return self._body


class _DefaultRequestHandler(ResourceRequestHandler):
    """
    Request handler that always returns 501 Not Implemented (see base class implementation)
    """
