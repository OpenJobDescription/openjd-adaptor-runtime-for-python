# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

"""
Property-based tests for the background server.

The server runs in this process with a real adaptor runner and a fake adaptor, and is reached over
real loopback connections. Hypothesis generates the requests and the order of commands.

Set OPENJD_PROPERTY_TEST_SCALE to run more examples, for example 10 when looking for rare races.
Pass --timeout 0 to pytest with it, because larger scales take longer than the default timeout.
"""

from __future__ import annotations

import json
import os
import random
import socket
import threading
import time
from http import HTTPStatus
from http.client import HTTPResponse
from threading import Event
from typing import Any, Generator

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from openjd.adaptor_runtime._background.http_server import BackgroundHTTPServer
from openjd.adaptor_runtime._background.log_buffers import InMemoryLogBuffer
from openjd.adaptor_runtime._background.model import AdaptorState
from openjd.adaptor_runtime.adaptors import Adaptor, AdaptorRunner, SemanticVersion
from openjd.adaptor_runtime_client.connection import SERVER_ID_HEADER, http_connection

# How long the server may take to answer any request. This is the frontend's request timeout.
_RESPONSE_TIMEOUT_S = 5.0

_SCALE = int(os.environ.get("OPENJD_PROPERTY_TEST_SCALE", "1"))


class _FakeAdaptor(Adaptor):
    """An adaptor whose steps take a short, random amount of time."""

    def __init__(self) -> None:
        super().__init__({})

    @property
    def integration_data_interface_version(self) -> SemanticVersion:
        return SemanticVersion(major=0, minor=1)

    def _work(self) -> None:
        time.sleep(random.uniform(0, 0.02))

    def on_start(self) -> None:
        self._work()

    def on_run(self, run_data: dict) -> None:
        self._work()

    def on_stop(self) -> None:
        self._work()

    def on_cleanup(self) -> None:
        self._work()

    def on_cancel(self) -> None:
        self._work()


class _Server:
    """A background server running on a thread, which records errors in its request threads."""

    def __init__(self) -> None:
        self.server = BackgroundHTTPServer(
            AdaptorRunner(adaptor=_FakeAdaptor()), Event(), log_buffer=InMemoryLogBuffer()
        )
        self.errors: list[str] = []
        original_handle_error = self.server.handle_error

        def handle_error(request: Any, client_address: Any) -> None:
            import traceback

            self.errors.append(traceback.format_exc())
            original_handle_error(request, client_address)

        self.server.handle_error = handle_error  # type: ignore[method-assign]
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    @property
    def address(self) -> tuple[str, int]:
        host, port = self.server.socket.getsockname()[:2]
        return host, port

    def request(self, method: str, path: str, body: str | None = None) -> HTTPResponse:
        conn = http_connection(self.server.server_path, timeout=_RESPONSE_TIMEOUT_S)
        try:
            conn.request(method, path, body=body)
            response = conn.getresponse()
            response.read()
            return response
        finally:
            conn.close()

    def heartbeat(self) -> dict:
        conn = http_connection(self.server.server_path, timeout=_RESPONSE_TIMEOUT_S)
        try:
            conn.request("GET", "/heartbeat")
            response = conn.getresponse()
            assert response.status == HTTPStatus.OK
            return json.loads(response.read())
        finally:
            conn.close()

    def close(self) -> None:
        start = time.monotonic()
        self.server.shutdown()
        self.thread.join(timeout=_RESPONSE_TIMEOUT_S)
        assert not self.thread.is_alive(), "The server did not shut down"
        assert time.monotonic() - start < _RESPONSE_TIMEOUT_S
        # Let work that is still running finish before the next test
        self.server._future_runner._thread_pool.shutdown(wait=True)


@pytest.fixture
def server() -> Generator[_Server, None, None]:
    server = _Server()
    yield server
    server.close()


_PATHS = ["/heartbeat", "/run", "/start", "/stop", "/cancel", "/shutdown", "/", "/action"]
_METHODS = ["GET", "PUT", "POST", "DELETE", "HEAD", "OPTIONS"]
_text = st.text(
    alphabet=st.characters(min_codepoint=0x21, max_codepoint=0x7E, exclude_characters="%"),
    max_size=20,
)


@st.composite
def _http_requests(draw: st.DrawFn, address: tuple[str, int], server_id: str) -> bytes:
    """Requests that are mostly well formed, with random parts the server must cope with."""
    method = draw(st.sampled_from(_METHODS) | _text.filter(bool))
    path = draw(st.sampled_from(_PATHS) | _text.map(lambda t: "/" + t))
    query = draw(
        st.none()
        | st.dictionaries(st.sampled_from(["ack_id", "path", "x"]) | _text, _text, max_size=3).map(
            lambda d: "&".join(f"{k}={v}" for k, v in d.items())
        )
        | st.just("ack_id=a&ack_id=b")
    )
    target = path + (f"?{query}" if query else "")
    headers = {}
    if draw(st.booleans()):
        headers["Host"] = "%s:%d" % address
    if draw(st.integers(0, 9)) > 0:
        headers[SERVER_ID_HEADER] = draw(st.just(server_id) | _text)
    body = draw(
        st.just(b"")
        | st.binary(max_size=200)
        | st.recursive(
            st.none() | st.booleans() | st.integers() | st.text(max_size=10),
            lambda children: st.lists(children, max_size=3)
            | st.dictionaries(st.text(max_size=5), children, max_size=3),
            max_leaves=5,
        ).map(lambda v: json.dumps(v).encode())
    )
    length = draw(st.just(len(body)) | st.integers(-1, 300) | st.none())
    if length is not None:
        headers["Content-Length"] = str(length)
    extra = draw(st.dictionaries(_text.filter(bool), _text, max_size=3))
    lines = [f"{method} {target} HTTP/1.1"] + [f"{k}: {v}" for k, v in {**extra, **headers}.items()]
    return ("\r\n".join(lines) + "\r\n\r\n").encode() + body


class TestMalformedRequests:
    @settings(
        max_examples=300 * _SCALE,
        deadline=None,
        suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
    )
    @given(data=st.data())
    def test_server_survives_any_request(self, server: _Server, data: st.DataObject) -> None:
        # GIVEN
        raw = data.draw(
            _http_requests(server.address, server.server.server_id) | st.binary(max_size=300)
        )

        # WHEN
        with socket.create_connection(server.address, timeout=_RESPONSE_TIMEOUT_S) as sock:
            sock.sendall(raw)
            sock.shutdown(socket.SHUT_WR)  # The server sees the end of a partial request
            reply = b""
            while chunk := sock.recv(65536):
                reply += chunk

        # THEN
        if reply.startswith(b"HTTP/"):
            assert HTTPStatus(int(reply.split(maxsplit=2)[1]))
        elif reply:
            # http.server treats a request line without a version as HTTP/0.9, so it sends only
            # the body of its error response.
            assert b"Error response" in reply, reply
        assert server.errors == [], server.errors[-1]
        server.heartbeat()


class _CommandSequence(RuleBasedStateMachine):
    """Sends random commands to a background server, some of them at the same time."""

    def __init__(self) -> None:
        super().__init__()
        self.server = _Server()
        self.rejected = 0

    def _command(self, command: str) -> int:
        body = json.dumps({"one": 1}) if command == "/run" else None
        status = self.server.request("PUT", command, body).status
        assert status in (
            HTTPStatus.OK,
            HTTPStatus.BAD_REQUEST,
        ), status
        return status

    @rule(command=st.sampled_from(["/start", "/run", "/stop", "/cancel"]))
    def command(self, command: str) -> None:
        self._command(command)

    @rule(
        commands=st.lists(
            st.sampled_from(["/start", "/run", "/stop", "/cancel", "/heartbeat"]),
            min_size=2,
            max_size=4,
        )
    )
    def concurrent_commands(self, commands: list[str]) -> None:
        results: list[Any] = []

        def send(command: str) -> None:
            try:
                if command == "/heartbeat":
                    results.append(self.server.heartbeat())
                else:
                    results.append(self._command(command))
            except Exception as e:
                results.append(e)

        threads = [threading.Thread(target=send, args=(c,)) for c in commands]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=_RESPONSE_TIMEOUT_S * 2)
        assert not any(t.is_alive() for t in threads), "A request did not get a response"
        errors = [r for r in results if isinstance(r, Exception)]
        assert errors == [], errors

    @rule(seconds=st.floats(0, 0.05))
    def wait(self, seconds: float) -> None:
        time.sleep(seconds)

    @invariant()
    def server_is_healthy(self) -> None:
        # The heartbeat times out after the frontend's request timeout. It usually takes a few
        # milliseconds, but a connection can take a second on a busy host when loopback drops it
        # and the client retries, so a tighter limit would fail for reasons unrelated to the server.
        heartbeat = self.server.heartbeat()
        assert AdaptorState(heartbeat["state"])
        assert self.server.errors == [], self.server.errors[-1]

    def teardown(self) -> None:
        self.server.close()


TestCommandSequences = _CommandSequence.TestCase
TestCommandSequences.settings = settings(
    max_examples=15 * _SCALE,
    stateful_step_count=12,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
