# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import pytest

from openjd.adaptor_runtime_client.connection import SERVER_ID_HEADER, http_connection


class TestHttpConnection:
    def test_connects_to_host_and_port(self) -> None:
        # WHEN
        conn = http_connection("127.0.0.1:1234/abc", timeout=3)

        # THEN
        assert (conn.host, conn.port, conn.timeout) == ("127.0.0.1", 1234, 3)

    def test_requests_carry_server_id(self) -> None:
        # GIVEN
        conn = http_connection("127.0.0.1:1234/abc")
        sent: list[bytes] = []
        conn.send = sent.append  # type: ignore[method-assign,assignment]

        # WHEN
        conn.putrequest("GET", "/action")
        conn.endheaders()

        # THEN
        assert f"{SERVER_ID_HEADER}: abc".encode() in b"".join(sent)

    def test_timeout_defaults_to_blocking(self) -> None:
        # WHEN
        conn = http_connection("127.0.0.1:1234/abc")

        # THEN
        assert conn.timeout is None

    @pytest.mark.parametrize(
        "server_path",
        [
            pytest.param("", id="empty"),
            pytest.param("127.0.0.1", id="no-port"),
            pytest.param(":1234", id="no-host"),
            pytest.param("127.0.0.1:", id="empty-port"),
            pytest.param("127.0.0.1:http/abc", id="named-port"),
            pytest.param("127.0.0.1:1234", id="no-id"),
            pytest.param("127.0.0.1:1234/", id="empty-id"),
            pytest.param("/tmp/.openjd_adaptor_server/1234", id="unix-socket-path"),
            pytest.param(r"\\.\pipe\AdaptorServerNamedPipe", id="named-pipe"),
        ],
    )
    def test_rejects_non_address(self, server_path: str) -> None:
        # WHEN
        with pytest.raises(ValueError) as raised:
            http_connection(server_path)

        # THEN
        assert raised.match("Expected a server address in the form 'host:port/id'")
