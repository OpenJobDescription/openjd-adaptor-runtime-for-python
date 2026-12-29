# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from http import HTTPStatus
import json
import signal
import threading
from signal import Signals
from types import FrameType as _FrameType
from typing import (
    Any as _Any,
    Dict as _Dict,
    List as _List,
    Optional as _Optional,
)
from unittest import mock

import pytest
from _pytest.capture import CaptureFixture as _CaptureFixture

from openjd.adaptor_runtime._osname import OSName
from openjd.adaptor_runtime_client import (
    Action as _Action,
    ClientInterface as _ClientInterface,
    PathMappingRule as _PathMappingRule,
)
from openjd.adaptor_runtime_client import http_client_interface


class FakeClient(_ClientInterface):
    """Since we need to override the DCC Client (because it's an interface).
    We are going to use this FakeClient for our testing.
    """

    def __init__(self, server_path: str) -> None:
        super().__init__(server_path)
        self.actions.update({"hello_world": self.hello_world})

    def hello_world(self, args: _Optional[_Dict[str, _Any]]) -> None:
        print(f"args = {args}")

    def graceful_shutdown(self, signum: int, frame: _Optional[_FrameType]) -> None:
        print(f"Received {Signals(signum).name} signal.")

    # This function needs to be overridden.
    def close(self, args: _Optional[_Dict[str, _Any]]) -> None:
        pass


class TestClientInterface:
    @pytest.mark.parametrize(
        argnames=("original_path", "new_path"),
        argvalues=[
            ("original/path", "new/path"),
            ("🌚\\🌒\\🌓\\🌔\\🌝\\🌖\\🌗\\🌘\\🌚", "🌝/🌖/🌗/🌘/🌚/🌒/🌓/🌔/🌝"),
        ],
    )
    @mock.patch("http.client.HTTPConnection.close")
    @mock.patch("http.client.HTTPConnection.request")
    @mock.patch("http.client.HTTPConnection.getresponse")
    def test_map_path(
        self,
        mocked_HTTPConnection_getresponse: mock.Mock,
        mocked_HTTPConnection_request: mock.Mock,
        mocked_HTTPConnection_close: mock.Mock,
        original_path: str,
        new_path: str,
    ) -> None:
        # GIVEN
        mocked_response = mock.Mock()
        mocked_response.status = 200
        mocked_response.read.return_value = json.dumps({"path": new_path}).encode("utf-8")
        mocked_response.length = len(mocked_response.read.return_value)
        mocked_HTTPConnection_getresponse.return_value = mocked_response

        dcc_client = FakeClient("127.0.0.1:1234/id")

        # WHEN
        mapped = dcc_client.map_path(original_path)

        # THEN
        assert mapped == new_path
        mocked_HTTPConnection_request.assert_has_calls(
            [
                mock.call(
                    "POST",
                    "/path_mapping",
                    body=json.dumps({"path": original_path}).encode("utf-8"),
                    headers={"Content-type": "application/json"},
                ),
            ]
        )
        mocked_HTTPConnection_close.assert_has_calls(
            [
                mock.call(),
            ]
        )

    @pytest.mark.parametrize(
        argnames="rules",
        argvalues=[
            (
                [
                    {
                        "source_path_format": "one",
                        "source_path": "here",
                        "destination_os": "two",
                        "destination_path": "there",
                    }
                ]
            ),
        ],
    )
    @mock.patch("http.client.HTTPConnection.close")
    @mock.patch("http.client.HTTPConnection.request")
    @mock.patch("http.client.HTTPConnection.getresponse")
    def test_path_mapping_rules(
        self,
        mocked_HTTPConnection_getresponse: mock.Mock,
        mocked_HTTPConnection_request: mock.Mock,
        mocked_HTTPConnection_close: mock.Mock,
        rules: _List[_Any],
    ) -> None:
        # GIVEN
        mocked_response = mock.Mock()
        mocked_response.status = 200
        mocked_response.read.return_value = json.dumps({"path_mapping_rules": rules}).encode(
            "utf-8"
        )
        mocked_response.length = len(mocked_response.read.return_value)
        mocked_HTTPConnection_getresponse.return_value = mocked_response

        dcc_client = FakeClient("127.0.0.1:1234/id")

        # WHEN
        expected = dcc_client.path_mapping_rules()

        # THEN
        assert len(expected) == len(rules)
        for i in range(0, len(expected)):
            assert _PathMappingRule(**rules[i]) == expected[i]

        mocked_HTTPConnection_request.assert_has_calls(
            [
                mock.call(
                    "GET",
                    "/path_mapping_rules",
                    body=None,
                    headers={"Content-type": "application/json"},
                ),
            ]
        )
        mocked_HTTPConnection_close.assert_has_calls(
            [
                mock.call(),
            ]
        )

    @mock.patch("http.client.HTTPConnection.close")
    @mock.patch("http.client.HTTPConnection.request")
    @mock.patch("http.client.HTTPConnection.getresponse")
    def test_path_mapping_rules_throws_nonvalid_json(
        self,
        mock_getresponse: mock.Mock,
        mock_request: mock.Mock,
        mock_close: mock.Mock,
    ):
        # GIVEN
        mock_response = mock.Mock()
        mock_response.status = HTTPStatus.OK
        mock_response.read.return_value = "bad json".encode("utf-8")
        mock_getresponse.return_value = mock_response
        client = FakeClient("127.0.0.1:1234/id")

        # WHEN
        with pytest.raises(RuntimeError) as raised_err:
            client.path_mapping_rules()

        # THEN
        assert "Expected JSON string from /path_mapping_rules endpoint, but got error: " in str(
            raised_err.value
        )
        mock_request.assert_called_once_with(
            "GET", "/path_mapping_rules", body=None, headers={"Content-type": "application/json"}
        )
        mock_getresponse.assert_called_once()
        mock_close.assert_called_once()

    @mock.patch("http.client.HTTPConnection.close")
    @mock.patch("http.client.HTTPConnection.request")
    @mock.patch("http.client.HTTPConnection.getresponse")
    def test_path_mapping_rules_throws_not_list(
        self,
        mock_getresponse: mock.Mock,
        mock_request: mock.Mock,
        mock_close: mock.Mock,
    ):
        # GIVEN
        response_val = {"path_mapping_rules": "this-is-not-a-list"}
        mock_response = mock.Mock()
        mock_response.status = HTTPStatus.OK
        mock_response.read.return_value = json.dumps(response_val).encode("utf-8")
        mock_getresponse.return_value = mock_response
        client = FakeClient("127.0.0.1:1234/id")

        # WHEN
        with pytest.raises(RuntimeError) as raised_err:
            client.path_mapping_rules()

        # THEN
        assert (
            f"Expected list for path_mapping_rules, but got: {response_val['path_mapping_rules']}"
            in str(raised_err.value)
        )
        mock_request.assert_called_once_with(
            "GET", "/path_mapping_rules", body=None, headers={"Content-type": "application/json"}
        )
        mock_getresponse.assert_called_once()
        mock_close.assert_called_once()

    @mock.patch("http.client.HTTPConnection.close")
    @mock.patch("http.client.HTTPConnection.request")
    @mock.patch("http.client.HTTPConnection.getresponse")
    def test_path_mapping_rules_throws_not_path_mapping_rule(
        self,
        mock_getresponse: mock.Mock,
        mock_request: mock.Mock,
        mock_close: mock.Mock,
    ):
        # GIVEN
        response_val = {"path_mapping_rules": ["not-a-rule-dict"]}
        mock_response = mock.Mock()
        mock_response.status = HTTPStatus.OK
        mock_response.read.return_value = json.dumps(response_val).encode("utf-8")
        mock_getresponse.return_value = mock_response
        client = FakeClient("127.0.0.1:1234/id")

        # WHEN
        with pytest.raises(RuntimeError) as raised_err:
            client.path_mapping_rules()

        # THEN
        assert (
            f"Expected PathMappingRule object, but got: not-a-rule-dict\nAll rules: {response_val['path_mapping_rules']}"
            in str(raised_err.value)
        )
        mock_request.assert_called_once_with(
            "GET", "/path_mapping_rules", body=None, headers={"Content-type": "application/json"}
        )
        mock_getresponse.assert_called_once()
        mock_close.assert_called_once()

    @mock.patch("http.client.HTTPConnection.close")
    @mock.patch("http.client.HTTPConnection.request")
    @mock.patch("http.client.HTTPConnection.getresponse")
    def test_map_path_error(
        self,
        mocked_HTTPConnection_getresponse: mock.Mock,
        mocked_HTTPConnection_request: mock.Mock,
        mocked_HTTPConnection_close: mock.Mock,
    ) -> None:
        # GIVEN
        ORIGINAL_PATH = "some/path"
        REASON = "Could not process request."
        mocked_response = mock.Mock()
        mocked_response.status = 500
        mocked_response.read.return_value = REASON.encode("utf-8")
        mocked_response.length = len(mocked_response.read.return_value)
        mocked_HTTPConnection_getresponse.return_value = mocked_response

        dcc_client = FakeClient("127.0.0.1:1234/id")

        # WHEN
        with pytest.raises(RuntimeError) as exc_info:
            dcc_client.map_path(ORIGINAL_PATH)

        # THEN
        mocked_HTTPConnection_request.assert_has_calls(
            [
                mock.call(
                    "POST",
                    "/path_mapping",
                    body=json.dumps({"path": ORIGINAL_PATH}).encode("utf-8"),
                    headers={"Content-type": "application/json"},
                ),
            ]
        )
        mocked_HTTPConnection_close.assert_has_calls(
            [
                mock.call(),
            ]
        )
        assert str(exc_info.value) == (
            f"ERROR: Failed to get a mapped path for path '{ORIGINAL_PATH}'. "
            f"Server response: Status: {mocked_response.status}, Response: '{REASON}'"
        )

    @mock.patch("http.client.HTTPConnection.close")
    @mock.patch("http.client.HTTPConnection.request")
    @mock.patch("http.client.HTTPConnection.getresponse")
    def test_request_next_action(
        self,
        mocked_HTTPConnection_getresponse: mock.Mock,
        mocked_HTTPConnection_request: mock.Mock,
        mocked_HTTPConnection_close: mock.Mock,
    ) -> None:
        mocked_response = mock.Mock()
        mocked_response.status = HTTPStatus.OK
        mocked_response.reason = "mocked_reason"
        mocked_response.length = None

        mocked_HTTPConnection_getresponse.return_value = mocked_response

        server_path = "127.0.0.1:1234/id"
        dcc_client = FakeClient(server_path)
        assert dcc_client.server_path == server_path
        status, reason, action = dcc_client._request_next_action()

        assert action is None

        a1 = _Action("a1")
        bytes_a1 = bytes(str(a1), "utf-8")

        mocked_response.read.return_value = bytes_a1
        mocked_response.length = len(bytes_a1)

        status, reason, action = dcc_client._request_next_action()
        mocked_HTTPConnection_request.assert_has_calls(
            [
                mock.call(
                    "GET", "/action", body=None, headers={"Content-type": "application/json"}
                ),
                mock.call(
                    "GET", "/action", body=None, headers={"Content-type": "application/json"}
                ),
            ]
        )
        mocked_HTTPConnection_close.assert_has_calls(
            [
                mock.call(),
                mock.call(),
            ]
        )

        assert status == HTTPStatus.OK
        assert reason == "mocked_reason"
        assert str(action) == str(a1)

    @mock.patch("http.client.HTTPConnection.close")
    @mock.patch("http.client.HTTPConnection.request")
    @mock.patch("http.client.HTTPConnection.getresponse")
    def test_request_next_action_ignores_error_body(
        self,
        mocked_HTTPConnection_getresponse: mock.Mock,
        mocked_HTTPConnection_request: mock.Mock,
        mocked_HTTPConnection_close: mock.Mock,
    ) -> None:
        # GIVEN
        body = b"This request is for another server."
        mocked_response = mock.Mock()
        mocked_response.status = HTTPStatus.MISDIRECTED_REQUEST
        mocked_response.reason = "Misdirected Request"
        mocked_response.length = len(body)
        mocked_response.read.return_value = body
        mocked_HTTPConnection_getresponse.return_value = mocked_response
        dcc_client = FakeClient("127.0.0.1:1234/id")

        # WHEN
        status, reason, action = dcc_client._request_next_action()

        # THEN
        assert status == HTTPStatus.MISDIRECTED_REQUEST
        assert reason == "Misdirected Request"
        assert action is None

    @mock.patch("http.client.HTTPConnection.close")
    @mock.patch("http.client.HTTPConnection.request")
    @mock.patch("http.client.HTTPConnection.getresponse")
    @mock.patch("http.client.HTTPConnection.__init__", return_value=None)
    def test_connects_to_server_path(
        self,
        mocked_HTTPConnection_init: mock.Mock,
        mocked_HTTPConnection_getresponse: mock.Mock,
        mocked_HTTPConnection_request: mock.Mock,
        mocked_HTTPConnection_close: mock.Mock,
    ) -> None:
        # GIVEN
        mocked_HTTPConnection_getresponse.return_value.length = None
        dcc_client = FakeClient("127.0.0.1:1234/id")

        # WHEN
        dcc_client._request_next_action()

        # THEN
        mocked_HTTPConnection_init.assert_called_once_with("127.0.0.1", 1234, timeout=None)

    @mock.patch.object(http_client_interface._signal, "signal")
    def test_registers_shutdown_signal(self, mocked_signal: mock.Mock) -> None:
        # WHEN
        dcc_client = FakeClient("127.0.0.1:1234/id")

        # THEN
        expected = signal.SIGBREAK if OSName.is_windows() else signal.SIGTERM  # type: ignore[attr-defined]
        mocked_signal.assert_called_once_with(expected, dcc_client.graceful_shutdown)

    @mock.patch.object(http_client_interface._signal, "signal")
    def test_ignores_signal_error_in_sub_interpreter(self, mocked_signal: mock.Mock) -> None:
        # GIVEN
        mocked_signal.side_effect = ValueError(
            "signal only works in main thread of the main interpreter"
        )

        # WHEN
        dcc_client = FakeClient("127.0.0.1:1234/id")

        # THEN
        assert dcc_client.server_path == "127.0.0.1:1234/id"
        mocked_signal.assert_called_once()

    @mock.patch.object(http_client_interface._signal, "signal")
    def test_does_not_register_signal_off_main_thread(self, mocked_signal: mock.Mock) -> None:
        # WHEN
        thread = threading.Thread(target=FakeClient, args=("127.0.0.1:1234/id",))
        thread.start()
        thread.join()

        # THEN
        mocked_signal.assert_not_called()

    def test_socket_path_is_deprecated_alias_of_server_path(self) -> None:
        # WHEN
        with pytest.warns(DeprecationWarning):
            client = _ClientInterface.__new__(FakeClient)
            _ClientInterface.__init__(client, socket_path="127.0.0.1:1234/id")

        # THEN
        assert client.server_path == "127.0.0.1:1234/id"
        with pytest.warns(DeprecationWarning):
            assert client.socket_path == "127.0.0.1:1234/id"  # type: ignore[attr-defined]
        with pytest.warns(DeprecationWarning):
            client.socket_path = "127.0.0.1:1/id"  # type: ignore[attr-defined]
        assert client.server_path == "127.0.0.1:1/id"

    def test_rejects_both_server_path_and_socket_path(self) -> None:
        # WHEN
        with pytest.warns(DeprecationWarning), pytest.raises(ValueError):
            _ClientInterface.__init__(
                _ClientInterface.__new__(FakeClient), "127.0.0.1:1/id", socket_path="127.0.0.1:2/id"
            )

    def test_requires_server_address(self) -> None:
        # WHEN
        with pytest.raises(TypeError, match="server_path"):
            _ClientInterface.__init__(_ClientInterface.__new__(FakeClient))


class TestPerformAction:
    @mock.patch.object(_ClientInterface, "_perform_action")
    def test_poll(self, mocked_perform_action: mock.Mock, capsys: _CaptureFixture) -> None:
        a1 = _Action("render", {"arg1": "val1"})
        a2 = _Action("close")

        with mock.patch.object(
            _ClientInterface,
            "_request_next_action",
            side_effect=[
                (404, "Not found", a1),
                (200, "OK", None),
                (200, "OK", a1),
                (200, "OK", a2),
            ],
        ):
            dcc_client = FakeClient("127.0.0.1:1234/id")
            dcc_client.poll()

            mocked_perform_action.assert_has_calls([mock.call(a1), mock.call(a2)])

            assert (
                "An error was raised when trying to connect to the server: 404 Not found\n"
                in capsys.readouterr().err
            )

    @pytest.mark.parametrize(
        "status", [HTTPStatus.FORBIDDEN, HTTPStatus.MISDIRECTED_REQUEST], ids=["403", "421"]
    )
    @mock.patch.object(_ClientInterface, "_perform_action")
    def test_poll_stops_when_server_rejects_client(
        self, mocked_perform_action: mock.Mock, status: HTTPStatus
    ) -> None:
        # GIVEN
        with mock.patch.object(
            _ClientInterface,
            "_request_next_action",
            side_effect=[(status, status.phrase, None)],
        ) as mocked_request_next_action:
            dcc_client = FakeClient("127.0.0.1:1234/id")

            # WHEN
            with pytest.raises(RuntimeError) as raised:
                dcc_client.poll()

        # THEN
        assert f"{int(status)} {status.phrase}" in str(raised.value)
        mocked_request_next_action.assert_called_once()
        mocked_perform_action.assert_not_called()

    def test_perform_action(self) -> None:
        a1 = _Action("hello_world", {"arg1": "Hello!", "arg2": "How are you?"})

        with mock.patch.object(FakeClient, "hello_world") as mocked_hello_world:
            dcc_client = FakeClient("127.0.0.1:1234/id")
            dcc_client._perform_action(a1)

        mocked_hello_world.assert_called_once_with(a1.args)

    def test_perform_nonvalid_action(self, capsys: _CaptureFixture) -> None:
        a2 = _Action("nonvalid")
        dcc_client = FakeClient("127.0.0.1:1234/id")
        dcc_client._perform_action(a2)

        assert (
            capsys.readouterr().err
            == f"ERROR: Attempted to perform the following action: {a2}. But this action doesn't "
            "exist in the actions dictionary.\n"
        )
