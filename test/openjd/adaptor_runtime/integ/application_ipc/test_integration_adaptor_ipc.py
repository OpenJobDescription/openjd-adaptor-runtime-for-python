# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import codecs
import io
import http.client as _http_client
import threading as _threading
import time
from time import sleep as _sleep
from typing import Any, Callable, Dict, Generator
from unittest import mock as _mock

import pytest
from openjd.adaptor_runtime_client import Action as _Action

from openjd.adaptor_runtime.adaptors import Adaptor, SemanticVersion
from openjd.adaptor_runtime.application_ipc import ActionsQueue as _ActionsQueue
from .fake_app_client import FakeAppClient as _FakeAppClient
from openjd.adaptor_runtime.application_ipc import AdaptorServer as _AdaptorServer
from openjd.adaptor_runtime_client.connection import http_connection as _http_connection


@pytest.fixture
def adaptor():
    class FakeAdaptor(Adaptor):
        def __init__(self, path_mapping_rules):
            super().__init__({}, path_mapping_data={"path_mapping_rules": path_mapping_rules})

        def on_run(self, run_data: dict):
            return

        @property
        def integration_data_interface_version(self) -> SemanticVersion:
            return SemanticVersion(major=0, minor=1)

    path_mapping_rules = [
        {
            "source_path_format": "windows",
            "source_path": "Z:\\asset_storage1",
            "destination_os": "linux",
            "destination_path": "/mnt/shared/asset_storage1",
        },
        {
            "source_path_format": "windows",
            "source_path": "🌚\\🌒\\🌓\\🌔\\🌝\\🌖\\🌗\\🌘\\🌚",
            "destination_os": "linux",
            "destination_path": "🌝/🌖/🌗/🌘/🌚/🌒/🌓/🌔/🌝",
        },
    ]

    return FakeAdaptor(path_mapping_rules)


def start_test_server(test_server: _AdaptorServer):
    """This is the function responsible for starting the test server.

    Args:
        aq (_ActionsQueue): The queue containing the actions to be performed by application.
    """
    test_server.serve_forever()


def start_test_client(client: _FakeAppClient):
    """Given a client, this app will make the client poll for the next action.

    Args:
        client (_FakeAppClient): The client used in our tests.
    """
    client.poll()


class TestAdaptorIPC:
    """Integration tests to for the Adaptor IPC."""

    @pytest.mark.parametrize(
        argnames=("source_path", "dest_path"),
        argvalues=[
            ("Z:\\asset_storage1\\somefile.png", "/mnt/shared/asset_storage1/somefile.png"),
            ("🌚\\🌒\\🌓\\🌔\\🌝\\🌖\\🌗\\🌘\\🌚", "🌝/🌖/🌗/🌘/🌚/🌒/🌓/🌔/🌝"),
        ],
    )
    def test_map_path(self, adaptor: Adaptor, source_path: str, dest_path: str):
        # GIVEN
        test_server = _AdaptorServer(_ActionsQueue(), adaptor)
        server_thread = _threading.Thread(target=start_test_server, args=(test_server,))
        server_thread.start()

        # Create a client passing in the port number from the server.
        client = _FakeAppClient(test_server.server_path)
        mapped_path = client.map_path(source_path)

        # Giving time to avoid a race condition in which we close the thread before setup.
        _sleep(1)

        # Cleanup
        test_server.shutdown()
        server_thread.join()

        # THEN
        assert mapped_path == dest_path

    @_mock.patch.object(_FakeAppClient, "close")
    @_mock.patch.object(_FakeAppClient, "hello_world")
    def test_action_performed(
        self, mocked_hw: _mock.Mock, mocked_close: _mock.Mock, adaptor: Adaptor
    ):
        """This test will confirm an action was performed on the client."""
        # The argument for the hello world action.
        hw_args = {"foo": "barr"}

        # Create an action queue with actions enqueued
        aq = _ActionsQueue()
        aq.enqueue_action(_Action("hello_world", hw_args))
        aq.enqueue_action(_Action("close"))

        # Create a server and pass the actions queue.
        test_server = _AdaptorServer(aq, adaptor)

        # Create thread for the AdaptorServer.
        server_thread = _threading.Thread(target=start_test_server, args=(test_server,))
        server_thread.start()

        # Create a client passing in the port number from the server.
        client = _FakeAppClient(test_server.server_path)

        # Create a thread for the client.
        client_thread = _threading.Thread(target=start_test_client, args=(client,))
        client_thread.start()

        # Giving time to avoid a race condition in which we close the thread before setup.
        _sleep(1)

        # Cleanup
        test_server.shutdown()
        server_thread.join()
        client_thread.join()

        # Confirming the test ran successfully.
        mocked_hw.assert_called_once_with(hw_args)
        mocked_close.assert_called_once()

    @_mock.patch.object(_FakeAppClient, "close")
    @_mock.patch.object(_FakeAppClient, "hello_world")
    def test_long_polling(self, mocked_hw: _mock.Mock, mocked_close: _mock.Mock, adaptor: Adaptor):
        """This test will test long polling works as expected."""
        # The argument for the hello world action.
        hw_args = {"foo": "barr"}

        # Create an action queue with actions enqueued
        aq = _ActionsQueue()
        aq.enqueue_action(_Action("hello_world", hw_args))

        # Create a server and pass the actions queue.
        test_server = _AdaptorServer(aq, adaptor)

        # Create thread for the AdaptorServer.
        server_thread = _threading.Thread(target=start_test_server, args=(test_server,))
        server_thread.start()

        # Create a client passing in the port number from the server.
        client = _FakeAppClient(test_server.server_path)

        # Create a thread for the client.
        client_thread = _threading.Thread(target=start_test_client, args=(client,))
        client_thread.start()

        # Giving time to avoid a race condition in which we close the thread before setup.
        _sleep(1)

        # Confirming the test ran successfully.
        mocked_hw.assert_called_once_with(hw_args)

        # Sleeping while the client is running to simulate a delay in enqueuing an action.
        # We are going to sleep for less than the REQUEST_TIMEOUT.
        _sleep(2)

        # Verifying close wasn't called.
        assert not mocked_close.called

        def enqueue_close_action():
            """This is the function to enqueue the close action."""
            aq.enqueue_action(_Action("close"))

        # Creating a thread to delay the close action to "force" long polling on the client.
        close_thread = _threading.Thread(target=enqueue_close_action)
        close_thread.start()

        # Cleanup
        # Ensure the close action is enqueued before shutting down the server.
        close_thread.join()
        # Sleep a while to let `close` to be called
        time.sleep(0.5)
        test_server.shutdown()
        server_thread.join()
        client_thread.join()

        # Verifying the test was successful.
        mocked_close.assert_called_once()

    @pytest.fixture
    def running_server(self, adaptor: Adaptor) -> Generator[_AdaptorServer, None, None]:
        test_server = _AdaptorServer(_ActionsQueue(), adaptor)
        server_thread = _threading.Thread(target=start_test_server, args=(test_server,))
        server_thread.start()
        try:
            yield test_server
        finally:
            test_server.shutdown()
            server_thread.join()

    @staticmethod
    def _request(
        test_server: _AdaptorServer, method: str, path: str, headers: Dict[str, str] = {}
    ) -> _http_client.HTTPResponse:
        conn = _http_connection(test_server.server_path, timeout=5)
        conn.request(method, path, headers=headers)
        response = conn.getresponse()
        response.read()
        conn.close()
        return response

    def test_server_listens_on_loopback(self, running_server: _AdaptorServer):
        # THEN
        port = running_server.server_address[1]
        assert running_server.server_path == f"127.0.0.1:{port}/{running_server.server_id}"

    def test_adaptor_ipc_with_incorrect_request_path(self, running_server: _AdaptorServer):
        # WHEN
        response = self._request(running_server, "GET", "/none")

        # THEN
        assert response.status == 501

    def test_adaptor_ipc_with_incorrect_request_method(self, running_server: _AdaptorServer):
        # WHEN
        response = self._request(running_server, "POST", "/action")

        # THEN
        assert response.status == 501

    def test_error_response_has_its_body(self, running_server: _AdaptorServer):
        # GIVEN
        conn = _http_connection(running_server.server_path, timeout=5)

        # WHEN
        conn.request("POST", "/path_mapping", body="{}")
        response = conn.getresponse()
        body = response.read()
        conn.close()

        # THEN
        assert response.status == 400
        assert body == b"Missing path in request body."

    @pytest.mark.parametrize(
        ("source_path", "dest_path"),
        [
            pytest.param("", "", id="empty"),
            pytest.param(" ", " ", id="space"),
            pytest.param("a&path=b?c#d%20+e;f=g", "a&path=b?c#d%20+e;f=g", id="url-syntax"),
            pytest.param("/a/line\nbreak\r\ttab\"'", "/a/line\nbreak\r\ttab\"'", id="control"),
            # How os.fsdecode() represents a Linux file name that isn't valid UTF-8, and a Windows
            # file name with an unpaired surrogate.
            pytest.param("/a/caf\udce9.ma", "/a/caf\udce9.ma", id="not-unicode"),
            pytest.param(
                "Z:\\asset_storage1\\caf\udce9.ma",
                "/mnt/shared/asset_storage1/caf\udce9.ma",
                id="not-unicode-mapped",
            ),
            pytest.param("/a/日本.ma", "/a/日本.ma", id="not-in-cp1252"),
            # Longer than the 64 KiB that the server allows for a request line.
            pytest.param("/" + "a" * 100_000, "/" + "a" * 100_000, id="long"),
        ],
    )
    @pytest.mark.parametrize(
        "make_stdout",
        [
            pytest.param(lambda: io.TextIOWrapper(io.BytesIO(), encoding="utf-8"), id="utf-8"),
            pytest.param(lambda: io.TextIOWrapper(io.BytesIO(), encoding="cp1252"), id="cp1252"),
            # Applications can replace stdout with an object that doesn't report its encoding.
            pytest.param(lambda: codecs.getwriter("cp1252")(io.BytesIO()), id="no-encoding"),
            pytest.param(lambda: None, id="no-stdout"),
        ],
    )
    def test_map_path_with_unusual_path(
        self,
        running_server: _AdaptorServer,
        source_path: str,
        dest_path: str,
        make_stdout: Callable[[], Any],
    ):
        # GIVEN
        client = _FakeAppClient(running_server.server_path)

        # WHEN
        with _mock.patch("sys.stdout", make_stdout()):
            mapped = client.map_path(source_path)

        # THEN
        assert mapped == dest_path

    def test_map_path_error_with_path_that_is_not_unicode(self, running_server: _AdaptorServer):
        # GIVEN
        client = _FakeAppClient(running_server.server_path)

        # WHEN
        with _mock.patch.object(
            running_server.adaptor, "map_path", side_effect=ValueError("cannot map /a\udce9")
        ):
            with pytest.raises(RuntimeError) as exc_info:
                client.map_path("/a\udce9")

        # THEN
        assert "Status: 500, Response: 'cannot map /a\\udce9'" in str(exc_info.value)

    def test_map_path_while_waiting_for_action(self, running_server: _AdaptorServer):
        # GIVEN
        client = _FakeAppClient(running_server.server_path)
        waiting = _threading.Thread(target=client._request_next_action)
        waiting.start()

        # WHEN
        mapped = client.map_path("Z:\\asset_storage1\\file.ma")

        # THEN
        assert mapped == "/mnt/shared/asset_storage1/file.ma"
        running_server.actions_queue.enqueue_action(_Action("close"))
        waiting.join(timeout=5)
        assert not waiting.is_alive()

    @pytest.mark.parametrize(
        "headers",
        [
            pytest.param({"Origin": "https://example.com"}, id="origin"),
            pytest.param({"Sec-Fetch-Site": "cross-site"}, id="sec-fetch"),
            pytest.param({"Host": "attacker.example"}, id="rebound-host"),
        ],
    )
    def test_browser_request_can_not_map_path(
        self, running_server: _AdaptorServer, headers: Dict[str, str]
    ):
        # WHEN
        response = self._request(running_server, "POST", "/path_mapping", headers)

        # THEN
        assert response.status == 403

    @pytest.mark.parametrize(
        "headers",
        [
            pytest.param({"Origin": "https://example.com"}, id="origin"),
            pytest.param({"Sec-Fetch-Site": "cross-site"}, id="sec-fetch"),
            pytest.param({"Host": "attacker.example"}, id="rebound-host"),
        ],
    )
    def test_browser_request_does_not_take_action(
        self, running_server: _AdaptorServer, headers: Dict[str, str]
    ):
        # GIVEN
        running_server.actions_queue.enqueue_action(_Action("a1"))

        # WHEN
        response = self._request(running_server, "GET", "/action", headers)

        # THEN
        assert response.status == 403
        assert len(running_server.actions_queue) == 1
        # The application's own client still gets the action.
        assert self._request(running_server, "GET", "/action").status == 200
        assert len(running_server.actions_queue) == 0
