# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""
Tests for how the background mode handles processes that die and connections that misbehave.

Each test runs a real backend process and checks that the frontend fails quickly instead of
hanging, and that the backend keeps serving the frontend when other connections misbehave.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import socket
import sys
import threading
import time
from http import HTTPStatus
from typing import Generator
from unittest.mock import patch

import psutil
import pytest

import openjd.adaptor_runtime._entrypoint as runtime_entrypoint
from openjd.adaptor_runtime._background.frontend_runner import FrontendRunner
from openjd.adaptor_runtime_client.connection import SERVER_ID_HEADER

mod_path = (pathlib.Path(__file__).parent.parent).resolve()
sys.path.append(str(mod_path))
if (_pypath := os.environ.get("PYTHONPATH")) is not None:
    os.environ["PYTHONPATH"] = os.pathsep.join((_pypath, str(mod_path)))
else:
    os.environ["PYTHONPATH"] = str(mod_path)

from AdaptorExample import AdaptorExample  # noqa: E402

# How long the backend may take to answer the frontend.
_FAIL_FAST_S = 2.0

# How long the frontend may take to report that the backend is gone. Windows retries a connection
# to a closed port for about 2 seconds before it is refused.
_BACKEND_GONE_S = 5.0


@pytest.fixture(autouse=True)
def backend_config(tmp_path: pathlib.Path) -> Generator[None, None, None]:
    config_path = tmp_path / "configuration.json"
    config_path.write_text(json.dumps({"log_level": "DEBUG"}), encoding="utf-8")
    with patch.dict(os.environ, {runtime_entrypoint._ENV_CONFIG_PATH_PREFIX: str(config_path)}):
        yield


@pytest.fixture
def connection_file_path(tmp_path: pathlib.Path) -> pathlib.Path:
    connection_dir = tmp_path / "connection_dir"
    connection_dir.mkdir()
    return connection_dir / "connection.json"


@pytest.fixture
def backend(
    connection_file_path: pathlib.Path, caplog: pytest.LogCaptureFixture
) -> Generator[tuple[FrontendRunner, psutil.Process], None, None]:
    caplog.set_level(0)
    frontend = FrontendRunner(timeout_s=5.0)
    frontend.init(
        adaptor_module=sys.modules[AdaptorExample.__module__],
        connection_file_path=connection_file_path,
    )
    match = re.search("Started backend process. PID: ([0-9]+)", caplog.text)
    assert match is not None
    backend_proc = psutil.Process(int(match.group(1)))

    yield frontend, backend_proc

    _kill_tree(backend_proc)


class TestBackendKilled:
    """The backend process is killed without a chance to clean up."""

    def test_heartbeat_fails_fast(self, backend: tuple[FrontendRunner, psutil.Process]) -> None:
        # GIVEN
        frontend, backend_proc = backend
        _kill_tree(backend_proc)

        # WHEN
        start = time.monotonic()
        with pytest.raises(OSError):
            frontend._heartbeat()

        # THEN
        assert time.monotonic() - start < _BACKEND_GONE_S

    def test_run_fails_fast_when_killed_mid_run(
        self, backend: tuple[FrontendRunner, psutil.Process]
    ) -> None:
        # GIVEN
        frontend, backend_proc = backend
        frontend.start()
        errors: list[Exception] = []

        def run() -> None:
            try:
                frontend.run({"one": 1})
            except Exception as e:
                errors.append(e)

        run_thread = threading.Thread(target=run)
        run_thread.start()
        time.sleep(0.2)  # on_run takes about 0.5s

        # WHEN
        _kill_tree(backend_proc)
        run_thread.join(timeout=frontend._timeout_s + _BACKEND_GONE_S)

        # THEN
        assert not run_thread.is_alive(), "run() hung after the backend was killed"
        assert len(errors) == 1
        assert isinstance(errors[0], OSError)

    def test_new_frontend_reports_leftover_connection_file(
        self,
        backend: tuple[FrontendRunner, psutil.Process],
        connection_file_path: pathlib.Path,
    ) -> None:
        # GIVEN
        _, backend_proc = backend
        _kill_tree(backend_proc)
        assert connection_file_path.exists()

        # WHEN
        with pytest.raises(FileExistsError):
            FrontendRunner().init(
                adaptor_module=sys.modules[AdaptorExample.__module__],
                connection_file_path=connection_file_path,
            )


class TestMisbehavingConnections:
    """Other connections to the backend misbehave while the frontend uses it."""

    @pytest.mark.parametrize(
        "payload",
        [
            b"",
            b"GET /heartbeat HTTP/1.1\r\nHost: 127.0.0.1",
            b"PUT /run HTTP/1.1\r\nContent-Length: 1000\r\n\r\n{",
            b"\x00\xff\xfe not http at all \r\n\r\n",
            b"GET /" + b"a" * 100_000 + b" HTTP/1.1\r\n\r\n",
            b"GET /heartbeat HTTP/1.1\r\n" + b"X-Header: value\r\n" * 200 + b"\r\n",
        ],
        ids=[
            "idle",
            "partial headers",
            "short body without a server ID",
            "garbage",
            "huge request line",
            "too many headers",
        ],
    )
    def test_serves_frontend_while_connection_misbehaves(
        self, backend: tuple[FrontendRunner, psutil.Process], payload: bytes
    ) -> None:
        # GIVEN
        frontend, _ = backend
        with _connect(frontend) as sock:
            sock.sendall(payload)

            # THEN
            _assert_served(frontend)

    def test_serves_frontend_with_many_idle_connections(
        self, backend: tuple[FrontendRunner, psutil.Process]
    ) -> None:
        # GIVEN
        frontend, _ = backend
        socks = [_connect(frontend) for _ in range(200)]
        try:
            # THEN
            _assert_served(frontend)
        finally:
            for sock in socks:
                sock.close()

    def test_serves_frontend_after_clients_disconnect_mid_request(
        self, backend: tuple[FrontendRunner, psutil.Process]
    ) -> None:
        # GIVEN
        frontend, _ = backend
        for _ in range(20):
            with _connect(frontend) as sock:
                sock.sendall(_request(frontend, "PUT", "/run", body=b'{"one": 1}')[:-5])

        # THEN
        _assert_served(frontend)

    def test_serves_frontend_while_request_body_stalls(
        self, backend: tuple[FrontendRunner, psutil.Process]
    ) -> None:
        # GIVEN
        frontend, _ = backend
        with _connect(frontend) as sock:
            sock.sendall(_request(frontend, "PUT", "/run", body=b'{"one": 1}')[:-5])
            time.sleep(0.2)  # Let the request reach the backend

            # THEN
            _assert_served(frontend)

    def test_serves_frontend_when_clients_never_read_responses(
        self, backend: tuple[FrontendRunner, psutil.Process]
    ) -> None:
        # GIVEN
        frontend, _ = backend
        socks = [_connect(frontend) for _ in range(20)]
        try:
            for sock in socks:
                sock.sendall(_request(frontend, "GET", "/heartbeat"))

            # THEN
            _assert_served(frontend)
        finally:
            for sock in socks:
                sock.close()

    def test_rejects_request_without_server_id(
        self, backend: tuple[FrontendRunner, psutil.Process]
    ) -> None:
        # GIVEN
        frontend, _ = backend
        with _connect(frontend) as sock:
            sock.sendall(_request(frontend, "PUT", "/shutdown", server_id=None))

            # WHEN
            status_line = sock.makefile("rb").readline()

        # THEN
        assert status_line.split()[1] == str(int(HTTPStatus.MISDIRECTED_REQUEST)).encode()
        frontend._heartbeat()

    def test_shutdown_is_not_held_up_by_idle_connection(
        self,
        backend: tuple[FrontendRunner, psutil.Process],
        connection_file_path: pathlib.Path,
    ) -> None:
        # GIVEN
        frontend, backend_proc = backend
        with _connect(frontend):
            # WHEN
            frontend.shutdown()

            # THEN
            backend_proc.wait(timeout=_BACKEND_GONE_S)
        assert not connection_file_path.exists()


def _assert_served(frontend: FrontendRunner) -> None:
    """Asserts the backend answers the frontend's heartbeats and commands promptly."""
    start = time.monotonic()
    frontend._heartbeat()
    # /cancel changes no state when nothing is running, but it takes the same lock as /run
    frontend._send_request("PUT", "/cancel")
    assert time.monotonic() - start < _FAIL_FAST_S


def _address(frontend: FrontendRunner) -> tuple[str, int, str]:
    assert frontend.connection_settings is not None
    host_port, _, server_id = frontend.connection_settings.socket.partition("/")
    host, port = host_port.rsplit(":", 1)
    return host, int(port), server_id


def _connect(frontend: FrontendRunner) -> socket.socket:
    host, port, _ = _address(frontend)
    return socket.create_connection((host, port), timeout=5)


def _request(
    frontend: FrontendRunner,
    method: str,
    path: str,
    body: bytes = b"",
    server_id: str | None = "",
) -> bytes:
    host, port, real_id = _address(frontend)
    headers = [f"{method} {path} HTTP/1.1", f"Host: {host}:{port}"]
    if server_id is not None:
        headers.append(f"{SERVER_ID_HEADER}: {server_id or real_id}")
    headers.append(f"Content-Length: {len(body)}")
    return ("\r\n".join(headers) + "\r\n\r\n").encode() + body


def _kill_tree(proc: psutil.Process) -> None:
    try:
        children = proc.children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for p in [proc, *children]:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass  # It already exited
    psutil.wait_procs([proc, *children], timeout=5)
