# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

from __future__ import annotations

import json
import logging
import re

import time
from concurrent.futures import Future
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from typing import Callable, Dict, TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .http_server import BackgroundHTTPServer


from .._http import HTTPResponse
from .._utils._constants import _OPENJD_FAIL_STDOUT_PREFIX
from .model import (
    AdaptorState,
    AdaptorStatus,
    BufferedOutput,
    DataclassJSONEncoder,
    HeartbeatResponse,
)

_logger = logging.getLogger(__name__)


class AsyncFutureRunner:
    """
    Class that models an asynchronous worker thread using concurrent.futures.
    """

    _WAIT_FOR_START_INTERVAL = 0.01

    def __init__(self) -> None:
        self._thread_pool = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="AdaptorRuntimeBackendWorkerThread"
        )
        self._future: Future | None = None

    def submit(self, fn: Callable, *args, **kwargs) -> None:
        if self.is_running:
            raise Exception("Cannot submit new task while another task is running")
        self._future = self._thread_pool.submit(fn, *args, **kwargs)

    @property
    def is_running(self) -> bool:
        if self._future is None:
            return False
        return self._future.running()

    @property
    def has_started(self) -> bool:
        if self._future is None:
            return False  # pragma: no cover
        return self._future.running() or self._future.done()

    def wait_for_start(self):
        """Blocks until the Future has started"""
        while not self.has_started:
            time.sleep(self._WAIT_FOR_START_INTERVAL)


class ServerResponseGenerator:
    """
    This class is used for generating responses for all requests to the server.
    Response methods follow format: `generate_{request_path}_{method}_response`
    """

    _ACK_ID_KEY = "ack_id"

    def __init__(
        self,
        server: BackgroundHTTPServer,
        response_fn: Callable,
        body: Dict | None = None,
        query_string_params: Dict[str, Any] | None = None,
    ):
        """
        Response generator

        Args:
            server: The server used for communication.
            response_fn: The function used to return the result to the client.
            body: The request body sent by the client.
            query_string_params: The request parameters sent by the client.
        """
        self.server = server
        self.response_method = response_fn
        self.body = body
        self.query_string_params = query_string_params

    def generate_cancel_put_response(self) -> HTTPResponse:
        """
        Handle PUT request to /cancel path.

        Returns:
            HTTPResponse
        """
        if not (
            self.server._future_runner.is_running
            and self.server._adaptor_runner.state in [AdaptorState.START, AdaptorState.RUN]
        ):
            return self.response_method(HTTPStatus.OK, body="No action required")

        return self.submit(
            self.server._adaptor_runner._cancel,
            force_immediate=True,
        )

    def _parse_ack_id(self) -> str | None:
        """
        Parses chunk ID ACK from the query string. Returns None if the chunk ID ACK was not found.
        """
        if self.query_string_params and self._ACK_ID_KEY in self.query_string_params:
            ack_ids: list[str] = self.query_string_params[self._ACK_ID_KEY]
            if len(ack_ids) > 1:
                raise ValueError(
                    f"Expected one value for {self._ACK_ID_KEY}, but found: {len(ack_ids)}"
                )
            return ack_ids[0]

        return None

    def generate_heartbeat_get_response(self) -> HTTPResponse:
        """
        Handle Get request to /heartbeat path.

        Returns:
            HTTPResponse
        """

        # Failure messages are in the form: "<log-level>: openjd_fail: <message>"
        _FAILURE_REGEX = f"^(?:\\w+: )?{re.escape(_OPENJD_FAIL_STDOUT_PREFIX)}"

        failed = False
        if not self.server._log_buffer:
            output = BufferedOutput(BufferedOutput.EMPTY, "")
        else:
            # Check for chunk ID ACKs
            ack_id = self._parse_ack_id()
            if ack_id:
                if self.server._log_buffer.clear(ack_id):
                    _logger.debug(f"Received ACK for chunk: {ack_id}")
                else:
                    _logger.warning(f"Received ACK for old or invalid chunk: {ack_id}")

            output = self.server._log_buffer.chunk()

            if re.search(_FAILURE_REGEX, output.output, re.MULTILINE):
                failed = True

        status = (
            AdaptorStatus.WORKING if self.server._future_runner.is_running else AdaptorStatus.IDLE
        )

        heartbeat = HeartbeatResponse(
            state=self.server._adaptor_runner.state, status=status, output=output, failed=failed
        )
        return self.response_method(HTTPStatus.OK, json.dumps(heartbeat, cls=DataclassJSONEncoder))

    def generate_shutdown_put_response(self) -> HTTPResponse:
        """
        Handle Put request to /shutdown path.

        Returns:
            HTTPResponse
        """

        self.server._shutdown_requested.set()
        return self.response_method(HTTPStatus.OK)

    def generate_run_put_response(self) -> HTTPResponse:
        """
        Handle Put request to /run path.

        Returns:
            HTTPResponse
        """
        if self.server._future_runner.is_running:
            return self.response_method(HTTPStatus.BAD_REQUEST)

        return self.submit(
            self.server._adaptor_runner._run,
            self.body if self.body else {},
        )

    def generate_start_put_response(self) -> HTTPResponse:
        """
        Handle Put request to /start path.

        Returns:
            HTTPResponse
        """
        if self.server._future_runner.is_running:
            return self.response_method(HTTPStatus.BAD_REQUEST)

        return self.submit(self.server._adaptor_runner._start)

    def generate_stop_put_response(self) -> HTTPResponse:
        """
        Handle Put request to /stop path.

        Returns:
            HTTPResponse
        """

        if self.server._future_runner.is_running:
            return self.response_method(HTTPStatus.BAD_REQUEST)

        return self.submit(self._stop_adaptor)

    def _stop_adaptor(self) -> None:  # pragma: no cover
        """
        Stop and clean up the adaptor runner.
        """
        try:
            self.server._adaptor_runner._stop()
            _logger.info("Daemon background process stopped.")
        finally:
            self.server._adaptor_runner._cleanup()

    @staticmethod
    def submit_task(
        server: BackgroundHTTPServer,
        fn: Callable,
        *args,
        force_immediate=False,
        **kwargs,
    ):
        """
        Submits work to the server.

        Args:
            force_immediate (bool): Force the server to immediately start the work. This work will
            be performed concurrently with any ongoing work.
        """
        future_runner = server._future_runner if not force_immediate else AsyncFutureRunner()
        try:
            future_runner.submit(fn, *args, **kwargs)
        except Exception as e:
            _logger.error(f"Failed to submit work: {e}")
            raise e
        future_runner.wait_for_start()

    def submit(self, fn: Callable, *args, force_immediate=False, **kwargs) -> HTTPResponse:
        """
        Submits work to the server and generate a response for the client.

        Args:
            force_immediate (bool): Force the server to immediately start the work. This work will
            be performed concurrently with any ongoing work.

        Returns:
            HTTPResponse
        """
        try:
            ServerResponseGenerator.submit_task(
                self.server, fn, *args, force_immediate=force_immediate, **kwargs
            )
        except Exception as e:
            return self.response_method(HTTPStatus.INTERNAL_SERVER_ERROR, body=str(e))

        return self.response_method(HTTPStatus.OK)
