# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import json
import logging
import socketserver
import urllib.parse as urllib_parse
from threading import Event, Lock
from .server_response import ServerResponseGenerator, AsyncFutureRunner
from ..adaptors import AdaptorRunner
from .._http import HTTPResponse, LoopbackHTTPServer, RequestHandler, ResourceRequestHandler
from .log_buffers import LogBuffer

_logger = logging.getLogger(__name__)


class BackgroundHTTPServer(LoopbackHTTPServer):
    """
    HTTP server for the background mode of the adaptor runtime.

    This server stores the stateful information of the adaptor backend.
    """

    def __init__(
        self,
        adaptor_runner: AdaptorRunner,
        shutdown_event: Event,
        *,
        log_buffer: LogBuffer | None = None,
    ) -> None:
        super().__init__(BackgroundRequestHandler)
        self._adaptor_runner = adaptor_runner
        self._shutdown_event = shutdown_event
        # Set by /shutdown. The shutdown event is set only after the response is sent, so that the
        # backend does not exit before the frontend gets its response.
        self._shutdown_requested = Event()
        self._future_runner = AsyncFutureRunner()
        self._log_buffer = log_buffer
        # Held while a PUT request changes state, so that state changes such as /run and /cancel
        # are handled one at a time and in order.
        self._put_lock = Lock()


class BackgroundRequestHandler(RequestHandler):
    """
    Class that handles HTTP requests to a BackgroundHTTPServer.

    Note: The "server" argument passed to this class must be an instance of BackgroundHTTPServer.
    """

    def __init__(
        self, request: bytes, client_address: tuple[str, int], server: socketserver.BaseServer
    ) -> None:
        if not isinstance(server, BackgroundHTTPServer):
            raise TypeError(
                "Received incompatible server class. "
                f"Expected {BackgroundHTTPServer.__name__}, but got {type(server)}"
            )
        super().__init__(
            request,
            client_address,
            server,
            BackgroundResourceRequestHandler,
        )

    def do_PUT(self) -> None:
        server: BackgroundHTTPServer = self.server  # type: ignore[assignment]
        handler = self._handlers.get(urllib_parse.urlparse(self.path).path, self._DEFAULT_HANDLER)

        def put() -> HTTPResponse:
            # Read the body first, so that a client that is slow to send it doesn't hold up
            # other requests. The handler for unknown paths doesn't read requests.
            if handler is not self._DEFAULT_HANDLER:
                handler.body
            with server._put_lock:
                return handler.put()

        try:
            self._do_request(put)
        finally:
            # Shut down only after the response is sent, or failed to send, so that the backend
            # doesn't exit before the frontend gets its response.
            if isinstance(handler, ShutdownHandler) and server._shutdown_requested.is_set():
                server._shutdown_event.set()


class BackgroundResourceRequestHandler(ResourceRequestHandler):
    """
    Base class that handles HTTP requests for a specific resource.

    This class only works with a BackgroundHTTPServer.
    """

    @property
    def server(self) -> BackgroundHTTPServer:
        """
        Property to "lazily type check" the HTTP server class this handler is used in.

        This is required because the socketserver.BaseRequestHandler.__init__ method actually
        handles the request. This means the self.handler.server variable is not set until that
        init method is called, so we need to do this type check outside of the init chain.

        Raises:
            TypeError: Raised when the HTTP server class is not BackgroundHTTPServer.
        """

        if not isinstance(self.handler.server, BackgroundHTTPServer):
            raise TypeError(
                f"Incompatible HTTP server class. Expected {BackgroundHTTPServer.__name__}, got: "
                + type(self.handler.server).__name__
            )

        return self.handler.server

    @property
    def server_response(self):
        """
        This property is similar to the server property. self.body variable is not set until the
        init method is called.
        """
        if not hasattr(self, "_server_response"):
            body = json.loads(self.body.decode(encoding="utf-8")) if self.body else {}
            self._server_response = ServerResponseGenerator(
                self.server, HTTPResponse, body, self.query_string_params
            )
        return self._server_response


class HeartbeatHandler(BackgroundResourceRequestHandler):
    """
    Handler for the heartbeat resource
    """

    path: str = "/heartbeat"

    def get(self) -> HTTPResponse:
        return self.server_response.generate_heartbeat_get_response()


class ShutdownHandler(BackgroundResourceRequestHandler):
    """
    Handler for the shutdown resource.
    """

    path: str = "/shutdown"

    def put(self) -> HTTPResponse:
        return self.server_response.generate_shutdown_put_response()


class RunHandler(BackgroundResourceRequestHandler):
    """
    Handler for the run resource.
    """

    path: str = "/run"

    def put(self) -> HTTPResponse:
        return self.server_response.generate_run_put_response()


class StartHandler(BackgroundResourceRequestHandler):
    """
    Handler for the start resource.
    """

    path: str = "/start"

    def put(self) -> HTTPResponse:
        return self.server_response.generate_start_put_response()


class StopHandler(BackgroundResourceRequestHandler):
    """
    Handler for the stop resource.
    """

    path: str = "/stop"

    def put(self) -> HTTPResponse:
        return self.server_response.generate_stop_put_response()


class CancelHandler(BackgroundResourceRequestHandler):
    """
    Handler for the cancel resource.
    """

    path: str = "/cancel"

    def put(self) -> HTTPResponse:
        return self.server_response.generate_cancel_put_response()
