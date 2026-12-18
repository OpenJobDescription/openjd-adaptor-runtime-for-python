# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import socket
import threading
import time
from http import HTTPStatus
from http.client import HTTPConnection
from typing import Generator
from unittest.mock import patch

import pytest

from openjd.adaptor_runtime._http import (
    HTTPResponse,
    LoopbackHTTPServer,
    RequestHandler,
    ResourceRequestHandler,
)
from openjd.adaptor_runtime._osname import OSName
from openjd.adaptor_runtime_client.connection import SERVER_ID_HEADER, http_connection


class _TestResource(ResourceRequestHandler):
    """Base class of the endpoints that _EchoRequestHandler serves."""


class _WaitResource(_TestResource):
    """Waits until released, like GET /action does until an action is queued."""

    path = "/wait"
    release = threading.Event()

    def get(self) -> HTTPResponse:
        _WaitResource.release.wait(timeout=10)
        return HTTPResponse(HTTPStatus.OK, "released")


class _EchoResource(_TestResource):
    path = "/echo"

    def get(self) -> HTTPResponse:
        return HTTPResponse(HTTPStatus.OK, self.query_string_params["text"][0])

    def put(self) -> HTTPResponse:
        return HTTPResponse(HTTPStatus.OK, (self.body or b"").decode("utf-8"))


class _EchoRequestHandler(RequestHandler):
    def __init__(self, request, client_address, server) -> None:
        super().__init__(request, client_address, server, _TestResource)


@pytest.fixture
def server() -> Generator[LoopbackHTTPServer, None, None]:
    server = LoopbackHTTPServer(_EchoRequestHandler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join()


def _address(server: LoopbackHTTPServer) -> tuple[str, int]:
    host, port = server.server_address[:2]
    return str(host), port


def _connect(server: LoopbackHTTPServer) -> HTTPConnection:
    return http_connection(server.server_path, timeout=5)


def _connect_to(server_path: str) -> HTTPConnection:
    return http_connection(server_path, timeout=5)


class TestLoopbackHTTPServer:
    def test_listens_on_loopback_port_picked_by_os(self, server: LoopbackHTTPServer) -> None:
        # THEN
        host, port = server.server_address[:2]
        assert host == "127.0.0.1"
        assert port != 0
        assert server.server_path == f"127.0.0.1:{port}/{server.server_id}"

    def test_each_server_gets_its_own_port_and_id(self) -> None:
        # WHEN
        first = LoopbackHTTPServer(_EchoRequestHandler)
        second = LoopbackHTTPServer(_EchoRequestHandler)

        # THEN
        try:
            assert first.server_address != second.server_address
            assert first.server_id != second.server_id
        finally:
            first.server_close()
            second.server_close()

    def test_does_not_allow_address_reuse(self, server: LoopbackHTTPServer) -> None:
        # THEN
        assert server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) == 0

    @pytest.mark.skipif(not OSName.is_windows(), reason="Windows-specific socket option")
    def test_binds_port_exclusively_on_windows(
        self, server: LoopbackHTTPServer
    ) -> None:  # pragma: is-posix
        # THEN
        assert server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE) != 0  # type: ignore[attr-defined]

    def test_get(self, server: LoopbackHTTPServer) -> None:
        # GIVEN
        conn = _connect(server)

        # WHEN
        conn.request("GET", "/echo?text=hello")
        response = conn.getresponse()

        # THEN
        assert response.status == HTTPStatus.OK
        assert response.read() == b"hello"

    def test_put(self, server: LoopbackHTTPServer) -> None:
        # GIVEN
        conn = _connect(server)

        # WHEN
        conn.request("PUT", "/echo", body=b'{"hello": "world"}')
        response = conn.getresponse()

        # THEN
        assert response.status == HTTPStatus.OK
        assert response.read() == b'{"hello": "world"}'

    @pytest.mark.parametrize(
        "headers",
        [
            pytest.param({}, id="missing"),
            pytest.param({SERVER_ID_HEADER: "another-server"}, id="other-server"),
        ],
    )
    def test_rejects_request_for_another_server(
        self, server: LoopbackHTTPServer, headers: dict[str, str]
    ) -> None:
        # GIVEN
        conn = HTTPConnection(*_address(server), timeout=5)

        # WHEN
        with patch.object(_EchoResource, "get") as mock_get:
            conn.request("GET", "/echo?text=hello", headers=headers)
            response = conn.getresponse()

        # THEN
        assert response.status == HTTPStatus.MISDIRECTED_REQUEST
        assert response.read() == b"This request is for another server."
        mock_get.assert_not_called()

    def test_stale_address_does_not_reach_server_on_same_port(self) -> None:
        # GIVEN
        old = LoopbackHTTPServer(_EchoRequestHandler)
        stale_path = old.server_path
        port = old.server_address[1]
        old.server_close()
        with patch.object(
            LoopbackHTTPServer, "server_bind", lambda s: s.socket.bind(("127.0.0.1", port))
        ):
            new = LoopbackHTTPServer(_EchoRequestHandler)
        thread = threading.Thread(target=new.serve_forever)
        thread.start()

        # WHEN
        conn = _connect_to(stale_path)
        conn.request("GET", "/echo?text=hello")
        response = conn.getresponse()

        # THEN
        try:
            assert new.socket.getsockname()[1] == port
            assert response.status == HTTPStatus.MISDIRECTED_REQUEST
        finally:
            new.shutdown()
            thread.join()

    def test_access_log_goes_to_debug_logger(
        self, server: LoopbackHTTPServer, caplog: pytest.LogCaptureFixture, capsys
    ) -> None:
        # GIVEN
        caplog.set_level("DEBUG")
        conn = _connect(server)

        # WHEN
        conn.request("GET", "/echo?text=hello")
        conn.getresponse().read()

        # THEN
        assert '"GET /echo?text=hello HTTP/1.1" 200' in caplog.text
        # http.server writes its access log to stderr as "<host> - - [<date>] <request>"
        assert "127.0.0.1 - - [" not in capsys.readouterr().err

    def test_unknown_path_is_not_implemented(self, server: LoopbackHTTPServer) -> None:
        # GIVEN
        conn = _connect(server)

        # WHEN
        conn.request("GET", "/unknown")
        response = conn.getresponse()

        # THEN
        assert response.status == HTTPStatus.NOT_IMPLEMENTED

    @pytest.mark.parametrize(
        "headers",
        [
            pytest.param({"Origin": "https://example.com"}, id="origin"),
            pytest.param({"Sec-Fetch-Mode": "no-cors"}, id="sec-fetch-mode"),
            pytest.param({"Sec-Fetch-Site": "cross-site"}, id="sec-fetch-site"),
            pytest.param({"Sec-Fetch-Dest": "empty"}, id="sec-fetch-dest"),
            pytest.param({"Host": "attacker.example"}, id="rebound-host"),
            pytest.param({"Host": "localhost"}, id="localhost"),
        ],
    )
    def test_rejects_browser_requests(
        self, server: LoopbackHTTPServer, headers: dict[str, str]
    ) -> None:
        # GIVEN
        conn = _connect(server)

        # WHEN
        conn.request("GET", "/echo?text=hello", headers=headers)
        response = conn.getresponse()

        # THEN
        assert response.status == HTTPStatus.FORBIDDEN
        assert b"hello" not in response.read()

    def test_rejected_put_does_not_run(self, server: LoopbackHTTPServer) -> None:
        # GIVEN
        conn = _connect(server)

        # WHEN
        with patch.object(_EchoResource, "put") as mock_put:
            conn.request("PUT", "/echo", body=b"x", headers={"Origin": "null"})
            response = conn.getresponse()

        # THEN
        assert response.status == HTTPStatus.FORBIDDEN
        mock_put.assert_not_called()

    def test_stalled_connection_does_not_block_other_requests(
        self, server: LoopbackHTTPServer
    ) -> None:
        # GIVEN
        stalled = socket.create_connection(_address(server))
        stalled.sendall(b"GET /echo?text=")  # Never finishes the request line
        conn = _connect(server)

        # WHEN
        conn.request("GET", "/echo?text=hello")
        response = conn.getresponse()

        # THEN
        try:
            assert response.status == HTTPStatus.OK
            assert response.read() == b"hello"
        finally:
            stalled.close()

    @patch.object(RequestHandler, "timeout", 0.5)
    def test_stalled_connection_is_closed_after_timeout(self, server: LoopbackHTTPServer) -> None:
        # GIVEN
        stalled = socket.create_connection(_address(server), timeout=5)
        stalled.sendall(b"GET /echo?text=")  # Never finishes the request line

        # WHEN
        received = stalled.recv(1024)

        # THEN
        assert received == b""  # The server closed the connection
        stalled.close()

    def test_waiting_request_does_not_block_other_requests(
        self, server: LoopbackHTTPServer
    ) -> None:
        # GIVEN
        _WaitResource.release.clear()
        waiting = _connect(server)
        waiting.request("GET", "/wait")
        conn = _connect(server)

        # WHEN
        conn.request("GET", "/echo?text=hello")
        response = conn.getresponse()

        # THEN
        try:
            assert response.status == HTTPStatus.OK
            assert response.read() == b"hello"
        finally:
            _WaitResource.release.set()
        assert waiting.getresponse().read() == b"released"

    def test_shutdown_does_not_wait_for_waiting_request(self) -> None:
        # GIVEN
        _WaitResource.release.clear()
        server = LoopbackHTTPServer(_EchoRequestHandler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        waiting = _connect(server)
        waiting.request("GET", "/wait")

        # WHEN
        start = time.monotonic()
        server.shutdown()
        thread.join()

        # THEN
        try:
            assert time.monotonic() - start < 5
        finally:
            _WaitResource.release.set()
            waiting.close()

    def test_host_check_uses_bound_address(self, server: LoopbackHTTPServer) -> None:
        # GIVEN
        address = server.server_path
        server.server_path = "127.0.0.1:1"
        conn = _connect_to(address)

        # WHEN
        conn.request("GET", "/echo?text=hello")
        response = conn.getresponse()

        # THEN
        assert response.status == HTTPStatus.OK

    def test_error_response_has_its_body(self, server: LoopbackHTTPServer) -> None:
        # GIVEN
        conn = _connect(server)

        # WHEN
        conn.request("GET", "/echo?text=hello", headers={"Origin": "null"})
        response = conn.getresponse()

        # THEN
        assert response.status == HTTPStatus.FORBIDDEN
        assert response.getheader("Content-Length") == "0"
        assert response.read() == b""

    def test_shutdown_closes_the_port(self) -> None:
        # GIVEN
        server = LoopbackHTTPServer(_EchoRequestHandler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        address = _address(server)

        # WHEN
        server.shutdown()
        thread.join()

        # THEN
        with pytest.raises(ConnectionRefusedError):
            socket.create_connection(address, timeout=5).close()

    def test_queues_connections_while_not_accepting(self) -> None:
        # GIVEN
        server = LoopbackHTTPServer(_EchoRequestHandler)  # Not serving, so it accepts nothing
        socks: list[socket.socket] = []
        try:
            # WHEN
            for _ in range(50):
                socks.append(socket.create_connection(_address(server), timeout=1))

            # THEN
            assert len(socks) == 50
        finally:
            for sock in socks:
                sock.close()
            server.server_close()

    def test_shutdown_signals_closing(self) -> None:
        # GIVEN
        server = LoopbackHTTPServer(_EchoRequestHandler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        assert not server.closing.is_set()

        # WHEN
        server.shutdown()
        thread.join()

        # THEN
        assert server.closing.is_set()
