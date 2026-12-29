# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import select
import socket
from http import HTTPStatus
from http.client import HTTPMessage
from typing import Generator
from unittest.mock import MagicMock, Mock, patch

import pytest

from openjd.adaptor_runtime._background.http_server import BackgroundRequestHandler
from openjd.adaptor_runtime._http.request_handler import (
    HTTPResponse,
    RequestHandler,
)
from openjd.adaptor_runtime_client.connection import SERVER_ID_HEADER


@pytest.fixture
def fake_request_handler() -> BackgroundRequestHandler:
    class FakeBackgroundRequestHandler(BackgroundRequestHandler):
        path: str = "/fake"

        def __init__(self) -> None:
            self.headers = _headers(**{SERVER_ID_HEADER: "id"})
            self.server = MagicMock(server_id="id")

        def _rejection_reason(self) -> None:
            return None

    return FakeBackgroundRequestHandler()


class TestRequestHandler:
    """
    Tests for the RequestHandler class.
    """

    @patch.object(BackgroundRequestHandler, "_respond")
    def test_do_request(
        self,
        mock_respond: MagicMock,
        fake_request_handler: BackgroundRequestHandler,
    ):
        # GIVEN
        func = Mock()

        # WHEN
        fake_request_handler._do_request(func)

        # THEN
        func.assert_called_once()
        mock_respond.assert_called_once_with(func.return_value)

    @patch.object(BackgroundRequestHandler, "_respond")
    def test_do_request_responds_with_error_when_request_handler_raises(
        self,
        mock_respond: MagicMock,
        fake_request_handler: BackgroundRequestHandler,
        caplog: pytest.LogCaptureFixture,
    ):
        # GIVEN
        func = Mock()
        exc = Exception()
        func.side_effect = exc

        # WHEN
        fake_request_handler._do_request(func)

        # THEN
        func.assert_called_once()
        assert "Failed to handle request: " in caplog.text
        mock_respond.assert_called_once_with(HTTPResponse(HTTPStatus.INTERNAL_SERVER_ERROR))

    @patch.object(BackgroundRequestHandler, "send_header")
    @patch.object(BackgroundRequestHandler, "send_response")
    @patch.object(BackgroundRequestHandler, "end_headers")
    def test_respond_with_success(
        self,
        mock_end_headers: MagicMock,
        mock_send_response: MagicMock,
        mock_send_header: MagicMock,
        fake_request_handler: BackgroundRequestHandler,
    ):
        # GIVEN
        response = HTTPResponse(HTTPStatus.OK)

        # WHEN
        fake_request_handler._respond(response)

        # THEN
        mock_send_response.assert_called_once_with(response.status)
        mock_end_headers.assert_called_once()

    @patch.object(BackgroundRequestHandler, "send_header")
    @patch.object(BackgroundRequestHandler, "send_response")
    @patch.object(BackgroundRequestHandler, "end_headers")
    def test_respond_with_error(
        self,
        mock_end_headers: MagicMock,
        mock_send_response: MagicMock,
        mock_send_header: MagicMock,
        fake_request_handler: BackgroundRequestHandler,
    ):
        # GIVEN
        response = HTTPResponse(HTTPStatus.INTERNAL_SERVER_ERROR)

        # WHEN
        fake_request_handler._respond(response)

        # THEN
        mock_send_response.assert_called_once_with(response.status)
        mock_send_header.assert_called_once_with("Content-Length", "0")
        mock_end_headers.assert_called_once()

    @patch.object(BackgroundRequestHandler, "send_header")
    @patch.object(BackgroundRequestHandler, "send_response")
    @patch.object(BackgroundRequestHandler, "end_headers")
    def test_respond_with_body(
        self,
        mock_end_headers: MagicMock,
        mock_send_response: MagicMock,
        mock_send_header: MagicMock,
        fake_request_handler: BackgroundRequestHandler,
    ):
        # GIVEN
        mock_wfile = MagicMock()
        fake_request_handler.wfile = mock_wfile
        body = "hello world"
        response = HTTPResponse(HTTPStatus.OK, body)

        # WHEN
        fake_request_handler._respond(response)

        # THEN
        mock_send_response.assert_called_once_with(response.status)
        mock_end_headers.assert_called_once()
        mock_send_header.assert_called_once_with("Content-Length", str(len(body.encode("utf-8"))))
        mock_wfile.write.assert_called_once_with(body.encode("utf-8"))


def _headers(**headers: str) -> HTTPMessage:
    message = HTTPMessage()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    return message


class TestRejectionReason:
    """
    Tests for the RequestHandler._rejection_reason() method
    """

    @pytest.fixture
    def mock_handler(self) -> MagicMock:
        mock_handler = MagicMock(spec=RequestHandler)
        mock_handler._BROWSER_HEADERS = RequestHandler._BROWSER_HEADERS
        mock_handler.connection = MagicMock()
        mock_handler.connection.getsockname.return_value = ("127.0.0.1", 1234)
        return mock_handler

    def test_accepts_request_to_server_address(self, mock_handler: MagicMock) -> None:
        # GIVEN
        mock_handler.headers = _headers(Host="127.0.0.1:1234", Accept_Encoding="identity")

        # WHEN
        result = RequestHandler._rejection_reason(mock_handler)

        # THEN
        assert result is None

    @pytest.mark.parametrize(
        "host",
        [
            pytest.param(None, id="missing"),
            pytest.param("localhost:1234", id="hostname"),
            pytest.param("attacker.example:1234", id="rebound-hostname"),
            pytest.param("127.0.0.1:4321", id="other-port"),
            pytest.param("127.0.0.1", id="no-port"),
        ],
    )
    def test_rejects_other_host(self, mock_handler: MagicMock, host: str | None) -> None:
        # GIVEN
        mock_handler.headers = _headers() if host is None else _headers(Host=host)

        # WHEN
        result = RequestHandler._rejection_reason(mock_handler)

        # THEN
        assert result == "its Host header is not 127.0.0.1:1234"

    @pytest.mark.parametrize("header", RequestHandler._BROWSER_HEADERS)
    def test_rejects_browser_headers(self, mock_handler: MagicMock, header: str) -> None:
        # GIVEN
        mock_handler.headers = _headers(Host="127.0.0.1:1234")
        mock_handler.headers[header] = "value"

        # WHEN
        result = RequestHandler._rejection_reason(mock_handler)

        # THEN
        assert result == f"it has browser headers {[header]}"

    def test_browser_header_names_are_case_insensitive(self, mock_handler: MagicMock) -> None:
        # GIVEN
        mock_handler.headers = _headers(Host="127.0.0.1:1234", origin="http://example.com")

        # WHEN
        result = RequestHandler._rejection_reason(mock_handler)

        # THEN
        assert result == "it has browser headers ['Origin']"


class TestDoRequest:
    """
    Tests for the RequestHandler._do_request() method
    """

    @pytest.fixture
    def mock_handler(self) -> MagicMock:
        mock_handler = MagicMock(spec=RequestHandler)
        mock_handler._rejection_reason.return_value = None
        mock_handler.headers = _headers(**{SERVER_ID_HEADER: "id"})
        mock_handler.server = MagicMock(server_id="id")
        return mock_handler

    def test_does_request_when_not_rejected(self, mock_handler: MagicMock) -> None:
        # GIVEN
        mock_func = Mock()

        # WHEN
        RequestHandler._do_request(mock_handler, mock_func)

        # THEN
        mock_handler._rejection_reason.assert_called_once()
        mock_func.assert_called_once()
        mock_handler._respond.assert_called_once_with(mock_func.return_value)

    def test_responds_with_forbidden_when_rejected(
        self, mock_handler: MagicMock, caplog: pytest.LogCaptureFixture
    ):
        # GIVEN
        mock_handler._rejection_reason.return_value = "it is from a browser"
        mock_func = Mock()

        # WHEN
        RequestHandler._do_request(mock_handler, mock_func)

        # THEN
        mock_func.assert_not_called()
        assert "Rejected request: it is from a browser" in caplog.text
        mock_handler._respond.assert_called_once_with(HTTPResponse(HTTPStatus.FORBIDDEN))

    @pytest.mark.parametrize("server_id", [None, "other"])
    def test_responds_with_misdirected_for_another_server(
        self, mock_handler: MagicMock, server_id: str | None, caplog: pytest.LogCaptureFixture
    ):
        # GIVEN
        mock_handler.headers = (
            _headers() if server_id is None else _headers(**{SERVER_ID_HEADER: server_id})
        )
        mock_func = Mock()

        # WHEN
        RequestHandler._do_request(mock_handler, mock_func)

        # THEN
        mock_func.assert_not_called()
        assert "Rejected request for another server" in caplog.text
        mock_handler._respond.assert_called_once_with(
            HTTPResponse(HTTPStatus.MISDIRECTED_REQUEST, "This request is for another server.")
        )


class TestClientConnected:
    @pytest.fixture
    def connection(self) -> Generator[tuple[socket.socket, socket.socket], None, None]:
        server_end, client_end = socket.socketpair()
        yield server_end, client_end
        server_end.close()
        client_end.close()

    def _handler(self, server_end: socket.socket) -> MagicMock:
        handler = MagicMock(spec=RequestHandler)
        handler.connection = server_end
        return handler

    def test_true_while_client_waits(self, connection: tuple[socket.socket, socket.socket]) -> None:
        # GIVEN
        server_end, _ = connection

        # THEN
        assert RequestHandler.client_connected(self._handler(server_end))

    def test_true_when_client_sent_more_data(
        self, connection: tuple[socket.socket, socket.socket]
    ) -> None:
        # GIVEN
        server_end, client_end = connection
        client_end.sendall(b"GET")
        select.select([server_end], [], [], 5)

        # THEN
        assert RequestHandler.client_connected(self._handler(server_end))
        assert server_end.recv(3) == b"GET", "The check consumed the client's data"

    def test_false_when_client_closed(
        self, connection: tuple[socket.socket, socket.socket]
    ) -> None:
        # GIVEN
        server_end, client_end = connection
        client_end.close()
        # On Windows, socketpair() uses loopback TCP, so the close takes a moment to arrive
        select.select([server_end], [], [], 5)

        # THEN
        assert not RequestHandler.client_connected(self._handler(server_end))

    def test_false_when_connection_fails(
        self, connection: tuple[socket.socket, socket.socket]
    ) -> None:
        # GIVEN
        server_end, _ = connection
        handler = self._handler(server_end)
        handler.connection = MagicMock(spec=socket.socket)
        handler.connection.recv.side_effect = ConnectionResetError()

        # WHEN
        with patch.object(select, "select", return_value=([handler.connection], [], [])):
            connected = RequestHandler.client_connected(handler)

        # THEN
        assert not connected
