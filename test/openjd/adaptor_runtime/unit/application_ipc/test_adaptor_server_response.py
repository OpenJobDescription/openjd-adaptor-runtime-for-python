# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import threading
from http import HTTPStatus
from unittest.mock import MagicMock

from openjd.adaptor_runtime._http import HTTPResponse
from openjd.adaptor_runtime.application_ipc import ActionsQueue, AdaptorServer
from openjd.adaptor_runtime.application_ipc._adaptor_server_response import (
    AdaptorServerResponseGenerator,
)
from openjd.adaptor_runtime_client import Action


class TestGenerateActionGetResponse:
    def _generator(
        self, actions: ActionsQueue, client_connected=lambda: True
    ) -> AdaptorServerResponseGenerator:
        server = MagicMock(spec=AdaptorServer)
        server.actions_queue = actions
        server.closing = threading.Event()
        return AdaptorServerResponseGenerator(
            server, HTTPResponse, {}, client_connected=client_connected
        )

    def test_responds_with_next_action(self) -> None:
        # GIVEN
        actions = ActionsQueue()
        actions.enqueue_action(Action("print", {"message": "hi"}))

        # WHEN
        response = self._generator(actions).generate_action_get_response()

        # THEN
        assert response.status == HTTPStatus.OK
        assert response.body == str(Action("print", {"message": "hi"}))
        assert len(actions) == 0

    def test_waits_for_an_action(self) -> None:
        # GIVEN
        actions = ActionsQueue()
        timer = threading.Timer(0.1, lambda: actions.enqueue_action(Action("close")))
        timer.start()

        # WHEN
        response = self._generator(actions).generate_action_get_response()

        # THEN
        timer.join()
        assert response.status == HTTPStatus.OK
        assert response.body == str(Action("close"))

    def test_stops_waiting_when_client_disconnects(self) -> None:
        # GIVEN
        actions = ActionsQueue()
        connected = iter([True, True, False])

        # WHEN
        response = self._generator(actions, lambda: next(connected)).generate_action_get_response()

        # THEN
        assert response.status == HTTPStatus.SERVICE_UNAVAILABLE

    def test_leaves_action_for_next_client_when_client_disconnected(self) -> None:
        # GIVEN
        actions = ActionsQueue()
        actions.enqueue_action(Action("close"))

        # WHEN
        response = self._generator(actions, lambda: False).generate_action_get_response()

        # THEN
        assert response.status == HTTPStatus.SERVICE_UNAVAILABLE
        assert len(actions) == 1

    def test_stops_waiting_when_server_shuts_down(self) -> None:
        # GIVEN
        actions = ActionsQueue()
        generator = self._generator(actions)
        timer = threading.Timer(0.1, generator.server.closing.set)
        timer.start()

        # WHEN
        response = generator.generate_action_get_response()

        # THEN
        timer.join()
        assert response.status == HTTPStatus.SERVICE_UNAVAILABLE
        assert response.body == "The server is shutting down."
