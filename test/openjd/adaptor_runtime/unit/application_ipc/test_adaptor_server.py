# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from unittest.mock import MagicMock

import pytest

from openjd.adaptor_runtime.application_ipc import ActionsQueue, AdaptorServer


class TestAdaptorServer:
    @pytest.fixture
    def server(self):
        server = AdaptorServer(ActionsQueue(), MagicMock())
        yield server
        server.server_close()

    def test_server_path_is_loopback_address(self, server: AdaptorServer) -> None:
        # THEN
        assert server.server_path == f"127.0.0.1:{server.server_address[1]}"

    def test_socket_path_is_deprecated_alias_of_server_path(self, server: AdaptorServer) -> None:
        # WHEN
        with pytest.warns(DeprecationWarning):
            socket_path = server.socket_path
        with pytest.warns(DeprecationWarning):
            server.socket_path = "127.0.0.1:1"

        # THEN
        assert socket_path == f"127.0.0.1:{server.server_address[1]}"
        assert server.server_path == "127.0.0.1:1"
        assert server.address == socket_path
