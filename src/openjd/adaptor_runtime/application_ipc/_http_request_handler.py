# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import socket
from http import HTTPStatus
from typing import TYPE_CHECKING

from ._adaptor_server_response import AdaptorServerResponseGenerator
from .._http import HTTPResponse, RequestHandler, ResourceRequestHandler

if TYPE_CHECKING:  # pragma: no cover because pytest will think we should test for this.
    from ._adaptor_server import AdaptorServer


class AdaptorHTTPRequestHandler(RequestHandler):
    """This is the HTTPRequestHandler to be used by the Adaptor Server. This class is
    where we will dequeue the actions from the queue and pass it in a response to a client.
    """

    server: AdaptorServer  # This is here for type hinting.

    def __init__(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
        server: AdaptorServer,
    ) -> None:
        super().__init__(request, client_address, server, AdaptorResourceRequestHandler)


class AdaptorResourceRequestHandler(ResourceRequestHandler):
    """
    Base class that handles HTTP requests for a specific resource.

    This class only works with an AdaptorServer.
    """

    server: AdaptorServer  # This is just for type hinting

    @property
    def server_response(self):
        """
        The response generator for this request.
        """
        if not hasattr(self, "_server_response"):
            self._server_response = AdaptorServerResponseGenerator(
                self.server,
                client_connected=self.handler.client_connected,
            )
        return self._server_response


class PathMappingEndpoint(AdaptorResourceRequestHandler):
    path = "/path_mapping"

    def post(self) -> HTTPResponse:
        """
        POST Handler for the Path Mapping Endpoint. The path is sent in a JSON body rather than the
        query string, because JSON can carry any path, including one that isn't valid Unicode.

        Returns:
            HTTPResponse: A body and response code to send to the DCC Client
        """
        try:
            return self.server_response.generate_path_mapping_post_response(self.body)
        except Exception as e:
            return HTTPResponse(HTTPStatus.INTERNAL_SERVER_ERROR, body=str(e))


class PathMappingRulesEndpoint(AdaptorResourceRequestHandler):
    path = "/path_mapping_rules"

    def get(self) -> HTTPResponse:
        """
        GET Handler for the Path Mapping Rules Endpoint

        Returns:
            HTTPResponse: A body and response code to send to the DCC Client
        """
        return self.server_response.generate_path_mapping_rules_get_response()


class ActionEndpoint(AdaptorResourceRequestHandler):
    path = "/action"

    def get(self) -> HTTPResponse:
        """
        GET handler for the Action end point of the Adaptor Server that communicates with the client
        spawned in the DCC.

        Returns:
            HTTPResponse: A body and response code to send to the DCC Client
        """
        return self.server_response.generate_action_get_response()
