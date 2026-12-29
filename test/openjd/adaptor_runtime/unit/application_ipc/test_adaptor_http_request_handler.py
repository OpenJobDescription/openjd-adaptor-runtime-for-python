# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import io
import json
import threading
from http import HTTPStatus as _HTTPStatus
from unittest.mock import MagicMock

import pytest

from openjd.adaptor_runtime_client import Action as _Action

from openjd.adaptor_runtime.application_ipc import ActionsQueue as _ActionsQueue
from openjd.adaptor_runtime.application_ipc import AdaptorServer as _AdaptorServer
from openjd.adaptor_runtime.application_ipc._http_request_handler import (
    ActionEndpoint,
)
from openjd.adaptor_runtime.application_ipc._http_request_handler import (
    PathMappingEndpoint,
)
from openjd.adaptor_runtime.application_ipc._http_request_handler import (
    PathMappingRulesEndpoint,
)
from openjd.adaptor_runtime._http.request_handler import HTTPResponse

from ..adaptors.fake_adaptor import FakeAdaptor


class TestPathMappingEndpoint:
    @staticmethod
    def _handler(adaptor, body: bytes) -> PathMappingEndpoint:
        mock_request_handler = MagicMock()
        mock_request_handler.server = MagicMock(spec=_AdaptorServer)
        mock_request_handler.server.adaptor = adaptor
        mock_request_handler.headers = {"Content-Length": str(len(body))}
        mock_request_handler.rfile = io.BytesIO(body)
        return PathMappingEndpoint(mock_request_handler)

    def test_post_internal_error(self):
        # GIVEN
        adaptor = MagicMock()
        adaptor.map_path.side_effect = Exception("Something bad happened")
        handler = self._handler(adaptor, b'{"path": "a"}')

        # WHEN
        response = handler.post()

        # THEN
        assert response == HTTPResponse(_HTTPStatus.INTERNAL_SERVER_ERROR, "Something bad happened")

    @pytest.mark.parametrize(
        ("body", "message"),
        [
            pytest.param(b"", "The request body is not valid JSON.", id="empty"),
            pytest.param(b"{", "The request body is not valid JSON.", id="malformed"),
            pytest.param(b'"\xff"', "The request body is not valid JSON.", id="not-utf8"),
            pytest.param(b"{}", "Missing path in request body.", id="no-path"),
            pytest.param(b'["path"]', "Missing path in request body.", id="not-an-object"),
            pytest.param(b'{"path": null}', "Missing path in request body.", id="null-path"),
            pytest.param(b'{"path": 1}', "Missing path in request body.", id="number-path"),
        ],
    )
    def test_post_bad_body_returns_bad_request(self, body: bytes, message: str):
        # WHEN
        response = self._handler(FakeAdaptor({}), body).post()

        # THEN
        assert response == HTTPResponse(_HTTPStatus.BAD_REQUEST, message)

    def test_post_returns_mapped_path(self):
        # GIVEN
        SOURCE_PATH = "Z:\\asset_storage1"
        DEST_PATH = "/mnt/shared/asset_storage1"
        adaptor = FakeAdaptor(
            {},
            path_mapping_data={
                "path_mapping_rules": [
                    {
                        "source_path_format": "windows",
                        "source_path": SOURCE_PATH,
                        "destination_os": "linux",
                        "destination_path": DEST_PATH,
                    }
                ]
            },
        )
        body = json.dumps({"path": SOURCE_PATH + "\\somefile.png", "unknown": 1}).encode()

        # WHEN
        response = self._handler(adaptor, body).post()

        # THEN
        assert response == HTTPResponse(
            _HTTPStatus.OK, json.dumps({"path": DEST_PATH + "/somefile.png"})
        )


class TestPathMappingRulesEndpoint:
    def test_get_returns_rules(self):
        # GIVEN
        SOURCE_PATH = "Z:\\asset_storage1"
        DEST_PATH = "/mnt/shared/asset_storage1"
        rules = {
            "source_path_format": "Windows",
            "source_path": SOURCE_PATH,
            "destination_os": "Linux",
            "destination_path": DEST_PATH,
        }
        adaptor = FakeAdaptor(
            {},
            path_mapping_data={"path_mapping_rules": [rules]},
        )
        mock_request_handler = MagicMock()
        mock_server = MagicMock(spec=_AdaptorServer)
        mock_server.adaptor = adaptor
        mock_request_handler.server = mock_server
        mock_request_handler.path = "localhost:8080/path_mapping_rules"

        handler = PathMappingRulesEndpoint(mock_request_handler)

        # WHEN
        response = handler.get()

        # THEN
        assert response == HTTPResponse(_HTTPStatus.OK, json.dumps({"path_mapping_rules": [rules]}))


class TestActionEndpoint:
    def test_get_returns_action(self):
        # GIVEN
        mock_request_handler = MagicMock()
        mock_server = MagicMock(spec=_AdaptorServer)
        mock_server.actions_queue = _ActionsQueue()
        mock_server.closing = threading.Event()
        mock_request_handler.server = mock_server

        a1 = _Action("a1", {"arg1": "val1"})
        mock_server.actions_queue.enqueue_action(a1)

        handler = ActionEndpoint(mock_request_handler)

        # WHEN
        response = handler.get()

        # THEN
        assert response == HTTPResponse(_HTTPStatus.OK, str(a1))
