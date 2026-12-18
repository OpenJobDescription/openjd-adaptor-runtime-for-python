# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""
Tests for how the adaptor server and the application client handle processes that die.

Each test runs the example application client in a real subprocess, as an adaptor does.
"""

from __future__ import annotations

import os
import pathlib
import signal
import socket
import subprocess
import sys
import threading
import time
from typing import Generator

import psutil
import pytest

from openjd.adaptor_runtime._osname import OSName
from openjd.adaptor_runtime.adaptors import Adaptor, SemanticVersion
from openjd.adaptor_runtime.application_ipc import ActionsQueue, AdaptorServer
from openjd.adaptor_runtime_client import Action

_CLIENT_SCRIPT = (
    pathlib.Path(__file__).parent.parent / "AdaptorExample" / "adaptor_client.py"
).resolve()

# How long a client may take to exit after its server is gone.
_FAIL_FAST_S = 5.0


class _FakeAdaptor(Adaptor):
    def __init__(self) -> None:
        super().__init__({})

    def on_run(self, run_data: dict) -> None:
        return

    @property
    def integration_data_interface_version(self) -> SemanticVersion:
        return SemanticVersion(major=0, minor=1)


@pytest.fixture
def actions() -> ActionsQueue:
    return ActionsQueue()


@pytest.fixture
def server(actions: ActionsQueue) -> Generator[AdaptorServer, None, None]:
    server = AdaptorServer(actions, _FakeAdaptor())
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=5)


class _Client:
    """The example application client, running in a subprocess."""

    def __init__(self, server_path: str) -> None:
        kwargs: dict = {}
        if OSName.is_windows():  # pragma: is-posix
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        self.proc = subprocess.Popen(
            [sys.executable, "-u", str(_CLIENT_SCRIPT), server_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            **kwargs,
        )
        self.lines: list[str] = []
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.append(line.rstrip("\n"))

    def wait_for_line(self, text: str, timeout_s: float = _FAIL_FAST_S) -> bool:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if any(text in line for line in self.lines):
                return True
            time.sleep(0.02)
        return False

    @property
    def output(self) -> str:
        return "\n".join(self.lines)

    def kill(self) -> None:
        # On Windows, a virtual environment's python.exe runs the interpreter in a child process,
        # so kill the whole tree.
        procs = [psutil.Process(self.proc.pid)]
        procs += procs[0].children(recursive=True)
        for p in procs:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass  # It already exited
        psutil.wait_procs(procs, timeout=5)
        self.proc.wait(timeout=5)


@pytest.fixture
def clients() -> Generator[list[_Client], None, None]:
    clients: list[_Client] = []
    yield clients
    for client in clients:
        if client.proc.poll() is None:
            client.kill()


def _start_client(clients: list[_Client], server_path: str) -> _Client:
    client = _Client(server_path)
    clients.append(client)
    return client


def _wait_for_waiting_request(
    server: AdaptorServer, client: _Client, timeout_s: float = _FAIL_FAST_S
) -> None:
    """Waits until the client has a GET /action waiting on the server."""
    port = server.socket.getsockname()[1]
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        # The server end of the connection is in this process
        if any(
            conn.laddr[1] == port and conn.raddr and conn.status == psutil.CONN_ESTABLISHED
            for conn in psutil.Process().net_connections(kind="tcp4")
        ):
            time.sleep(0.2)  # Let the request reach the action queue
            return
        time.sleep(0.02)
    raise TimeoutError(f"The client did not connect to the server. Output:\n{client.output}")


class TestClientKilled:
    def test_next_action_goes_to_next_client(
        self, server: AdaptorServer, actions: ActionsQueue, clients: list[_Client]
    ) -> None:
        # GIVEN
        first = _start_client(clients, server.server_path)
        _wait_for_waiting_request(server, first)
        first.kill()

        # WHEN
        actions.enqueue_action(Action("print", {"message": "after the first client died"}))
        second = _start_client(clients, server.server_path)

        # THEN
        assert second.wait_for_line(
            "App: after the first client died"
        ), f"The action was not delivered to the second client. Output:\n{second.output}"
        actions.enqueue_action(Action("close"))
        assert second.proc.wait(timeout=_FAIL_FAST_S) == 0


class TestServerGone:
    def test_client_exits_when_server_shuts_down(
        self, actions: ActionsQueue, clients: list[_Client]
    ) -> None:
        # GIVEN
        server = AdaptorServer(actions, _FakeAdaptor())
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        client = _start_client(clients, server.server_path)
        _wait_for_waiting_request(server, client)

        # WHEN
        server.shutdown()
        thread.join(timeout=5)

        # THEN
        try:
            client.proc.wait(timeout=_FAIL_FAST_S)
        except subprocess.TimeoutExpired:
            pytest.fail("The client hung after the server shut down")
        assert client.proc.returncode != 0

    def test_client_exits_when_server_is_not_listening(self, clients: list[_Client]) -> None:
        # GIVEN
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        # WHEN
        client = _start_client(clients, f"127.0.0.1:{port}/id")

        # THEN
        assert client.proc.wait(timeout=_FAIL_FAST_S) != 0
        assert "ConnectionRefusedError" in client.output

    def test_client_exits_when_address_is_for_another_server(
        self, server: AdaptorServer, clients: list[_Client]
    ) -> None:
        # GIVEN
        stale_path = server.server_path.rpartition("/")[0] + "/another-server"

        # WHEN
        client = _start_client(clients, stale_path)

        # THEN
        assert client.proc.wait(timeout=_FAIL_FAST_S) != 0
        assert "421" in client.output


@pytest.mark.skipif(OSName.is_windows(), reason="Windows sends SIGBREAK with a console event")
class TestClientSignaled:
    def test_calls_graceful_shutdown_on_sigterm(
        self, server: AdaptorServer, clients: list[_Client]
    ) -> None:
        # GIVEN
        client = _start_client(clients, server.server_path)
        _wait_for_waiting_request(server, client)

        # WHEN
        os.kill(client.proc.pid, signal.SIGTERM)

        # THEN
        assert client.wait_for_line(f"received signal: {int(signal.SIGTERM)}"), client.output
