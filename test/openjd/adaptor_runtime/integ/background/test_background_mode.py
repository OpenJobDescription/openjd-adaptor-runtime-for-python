# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import json
import os
import pathlib
import re
import socket
import sys
import time
from http import HTTPStatus
from typing import Generator
from unittest.mock import patch
from pathlib import Path

import psutil
import pytest

import openjd.adaptor_runtime._entrypoint as runtime_entrypoint
from openjd.adaptor_runtime.adaptors import AdaptorState
from openjd.adaptor_runtime_client.connection import http_connection
from openjd.adaptor_runtime._background.frontend_runner import (
    FrontendRunner,
    HTTPError,
)
from openjd.adaptor_runtime._background.loaders import (
    ConnectionSettingsFileLoader,
)

mod_path = (Path(__file__).parent.parent).resolve()
sys.path.append(str(mod_path))

if (_pypath := os.environ.get("PYTHONPATH")) is not None:
    os.environ["PYTHONPATH"] = os.pathsep.join((_pypath, str(mod_path)))
else:
    os.environ["PYTHONPATH"] = str(mod_path)

# Add the module path to PYTHONPATH for subprocesses
os.environ["PYTEST_XDIST_WORKER_PYTHONPATH"] = str(mod_path)

from AdaptorExample import AdaptorExample  # noqa: E402


class TestDaemonMode:
    """
    Tests for background daemon mode.
    """

    @pytest.fixture(autouse=True)
    def mock_runtime_logger_level(self, tmpdir: pathlib.Path):
        # Set up a config file for the backend process
        config = {"log_level": "DEBUG"}
        config_path = os.path.join(tmpdir, "configuration.json")
        with open(config_path, mode="w", encoding="utf-8") as f:
            json.dump(config, f)

        # Override the default config path to the one we just created
        with (patch.dict(os.environ, {runtime_entrypoint._ENV_CONFIG_PATH_PREFIX: config_path}),):
            yield

    @pytest.fixture
    def connection_file_path(self, tmp_path: pathlib.Path) -> pathlib.Path:
        connection_dir = os.path.join(tmp_path.absolute(), "connection_dir")
        os.mkdir(connection_dir)
        return pathlib.Path(connection_dir) / "connection.json"

    @pytest.fixture
    def initialized_setup(
        self,
        connection_file_path: pathlib.Path,
        caplog: pytest.LogCaptureFixture,
    ) -> Generator[tuple[FrontendRunner, psutil.Process], None, None]:
        caplog.set_level(0)
        frontend = FrontendRunner(timeout_s=5.0)
        frontend.init(
            adaptor_module=sys.modules[AdaptorExample.__module__],
            connection_file_path=connection_file_path,
        )

        match = re.search("Started backend process. PID: ([0-9]+)", caplog.text)
        assert match is not None
        pid = int(match.group(1))
        backend_proc = psutil.Process(pid)

        yield (frontend, backend_proc)

        try:
            backend_proc.kill()
        except psutil.NoSuchProcess:
            pass  # Already stopped

    def test_init(
        self,
        initialized_setup: tuple[FrontendRunner, psutil.Process],
        connection_file_path: pathlib.Path,
    ) -> None:
        # GIVEN
        _, backend_proc = initialized_setup

        # THEN
        assert os.path.exists(connection_file_path)

        connection_settings = ConnectionSettingsFileLoader(connection_file_path).load()
        host, port = _host_and_port(connection_settings.socket)
        assert host == "127.0.0.1"
        # On Windows, a virtual environment's python.exe runs the interpreter in a child process.
        assert any(
            conn.laddr == (host, port) and conn.status == psutil.CONN_LISTEN
            for proc in [backend_proc, *backend_proc.children(recursive=True)]
            for conn in proc.net_connections(kind="tcp4")
        )

    def test_shutdown(
        self,
        initialized_setup: tuple[FrontendRunner, psutil.Process],
        connection_file_path: pathlib.Path,
    ) -> None:
        # GIVEN
        frontend, backend_proc = initialized_setup
        conn_settings = ConnectionSettingsFileLoader(connection_file_path).load()

        # WHEN
        frontend.shutdown()

        # THEN
        assert _wait_for_file_deletion(str(connection_file_path), timeout_s=1)

        # "Assert" the process exits after requesting shutdown.
        # The "assertion" fails if we time out waiting.
        backend_proc.wait(timeout=1)

        with pytest.raises(ConnectionRefusedError):
            socket.create_connection(_host_and_port(conn_settings.socket), timeout=5).close()

    def test_start(
        self,
        initialized_setup: tuple[FrontendRunner, psutil.Process],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        # GIVEN
        frontend, _ = initialized_setup

        # WHEN
        frontend.start()

        # THEN
        assert "on_start" in caplog.text

    def test_unknown_request_path(
        self,
        initialized_setup: tuple[FrontendRunner, psutil.Process],
    ) -> None:
        # GIVEN
        frontend, _ = initialized_setup

        # WHEN
        with pytest.raises(HTTPError) as raised_err:
            frontend._send_request("GET", "/unknown")

        # THEN
        assert raised_err.value.response.status == HTTPStatus.NOT_IMPLEMENTED

    def test_unknown_request_method(
        self,
        initialized_setup: tuple[FrontendRunner, psutil.Process],
    ) -> None:
        # GIVEN
        frontend, _ = initialized_setup

        # WHEN
        with pytest.raises(HTTPError) as raised_err:
            frontend._send_request("POST", "/start")

        # THEN
        assert raised_err.value.response.status == HTTPStatus.NOT_IMPLEMENTED

    @pytest.mark.parametrize(
        argnames=["run_data"],
        argvalues=[
            [[{"one": 1}]],
            [[{"one": 1}, {"two": 2}]],
        ],
        ids=["runs once", "runs consecutively"],
    )
    def test_run(
        self,
        run_data: list[dict],
        initialized_setup: tuple[FrontendRunner, psutil.Process],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        # GIVEN
        frontend, _ = initialized_setup

        for data in run_data:
            # WHEN
            frontend.run(data)

            # THEN
            assert f"on_run: {data}" in caplog.text

    def test_stop(
        self,
        initialized_setup: tuple[FrontendRunner, psutil.Process],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        # GIVEN
        frontend, _ = initialized_setup

        # WHEN
        frontend.stop()

        # THEN
        assert "on_stop" in caplog.text

    def test_heartbeat_acks(
        self,
        initialized_setup: tuple[FrontendRunner, psutil.Process],
    ) -> None:
        # GIVEN
        frontend, _ = initialized_setup
        response = frontend._heartbeat()

        # WHEN
        new_response = frontend._heartbeat(response.output.id)

        # THEN
        assert f"Received ACK for chunk: {response.output.id}" in new_response.output.output

    class TestBrowserRequests:
        """
        Tests that the backend rejects requests that come from a web browser.
        """

        @pytest.mark.parametrize(
            "headers",
            [
                pytest.param({"Origin": "https://example.com"}, id="origin"),
                pytest.param({"Sec-Fetch-Mode": "no-cors"}, id="sec-fetch"),
                pytest.param({"Host": "attacker.example"}, id="rebound-host"),
            ],
        )
        def test_rejects_browser_request(
            self,
            initialized_setup: tuple[FrontendRunner, psutil.Process],
            connection_file_path: pathlib.Path,
            headers: dict[str, str],
        ) -> None:
            # GIVEN
            frontend, _ = initialized_setup
            server_path = ConnectionSettingsFileLoader(connection_file_path).load().socket
            conn = http_connection(server_path, timeout=5)

            # WHEN
            conn.request("PUT", "/start", headers=headers)
            response = conn.getresponse()
            conn.close()

            # THEN
            assert response.status == HTTPStatus.FORBIDDEN
            # The rejected request did not start the adaptor, and the frontend still works.
            heartbeat = frontend._heartbeat()
            assert heartbeat.state == AdaptorState.NOT_STARTED
            assert "on_start" not in heartbeat.output.output

        def test_accepts_frontend_request(
            self, initialized_setup: tuple[FrontendRunner, psutil.Process]
        ) -> None:
            # GIVEN
            frontend, _ = initialized_setup

            # WHEN
            try:
                frontend._heartbeat()
            except HTTPError as e:
                pytest.fail(f"Request failed with an unexpected status code: {e}")


def _host_and_port(server_path: str) -> tuple[str, int]:
    host, port = server_path.partition("/")[0].rsplit(":", 1)
    return host, int(port)


def _wait_for_file_deletion(path: str, timeout_s: float) -> bool:
    start = time.time()
    while os.path.exists(path):
        if time.time() - start < timeout_s:
            time.sleep(0.01)
        else:
            return False
    return True
