# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import json
from http import HTTPStatus
from time import sleep
from typing import TYPE_CHECKING, Callable

from .._http import HTTPResponse

if TYPE_CHECKING:  # pragma: no cover because pytest will think we should test for this.
    from ._adaptor_server import AdaptorServer


class AdaptorServerResponseGenerator:
    """
    This class is used for generating responses for all requests to the Adaptor server.
    Response methods follow format: `generate_{request_path}_{method}_response`
    """

    def __init__(
        self,
        server: AdaptorServer,
        client_connected: Callable[[], bool] = lambda: True,
    ) -> None:
        """
        Response generator

        Args:
            server: The server used for communication.
            client_connected: Returns whether the client is still connected.
        """
        self.server = server
        self.client_connected = client_connected

    def generate_path_mapping_post_response(self, body: bytes | None) -> HTTPResponse:
        """
        Handle POST request to /path_mapping path.

        Args:
            body: A JSON object with the "path" to map. Other keys are ignored.

        Returns:
            HTTPResponse: A body and response code to send to the DCC Client
        """

        try:
            request = json.loads(body or b"")
        except ValueError:
            return HTTPResponse(HTTPStatus.BAD_REQUEST, "The request body is not valid JSON.")

        path = request.get("path") if isinstance(request, dict) else None
        if not isinstance(path, str):
            return HTTPResponse(HTTPStatus.BAD_REQUEST, "Missing path in request body.")

        return HTTPResponse(HTTPStatus.OK, json.dumps({"path": self.server.adaptor.map_path(path)}))

    def generate_path_mapping_rules_get_response(self) -> HTTPResponse:
        """
        Handle GET request to /path_mapping_rules path.

        Returns:
            HTTPResponse: A body and response code to send to the DCC Client
        """
        return HTTPResponse(
            HTTPStatus.OK,
            json.dumps(
                {
                    "path_mapping_rules": [
                        rule.to_dict() for rule in self.server.adaptor.path_mapping_rules
                    ]
                }
            ),
        )

    def generate_action_get_response(self) -> HTTPResponse:
        """
        Handle GET request to /action path.

        Returns:
            HTTPResponse: A body and response code to send to the DCC Client
        """
        # We are going to wait until we have an action in the queue. This
        # could happen between tasks. Stop waiting if no one will receive the action, so that
        # it stays in the queue for the next client.
        while True:
            if self.server.closing.is_set():
                return HTTPResponse(HTTPStatus.SERVICE_UNAVAILABLE, "The server is shutting down.")
            if not self.client_connected():
                return HTTPResponse(HTTPStatus.SERVICE_UNAVAILABLE)
            action = self.server.actions_queue.dequeue_action()
            if action is not None:
                break
            sleep(0.01)

        return HTTPResponse(HTTPStatus.OK, str(action))
