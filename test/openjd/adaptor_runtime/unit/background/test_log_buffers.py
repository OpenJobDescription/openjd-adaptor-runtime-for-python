# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

import os
from typing import Tuple
from unittest.mock import MagicMock, patch

import pytest

from openjd.adaptor_runtime._background.log_buffers import (
    InMemoryLogBuffer,
    LogBuffer,
)
from openjd.adaptor_runtime._background.model import BufferedOutput


@pytest.fixture(autouse=True)
def mocked_chunk_id():
    with patch.object(LogBuffer, "_create_id") as mock_create_id:
        chunk_id = "id"
        mock_create_id.return_value = chunk_id
        yield chunk_id, mock_create_id


class TestInMemoryLogBuffer:
    """
    Tests for InMemoryLogBuffer.
    """

    @patch.object(LogBuffer, "_format")
    def test_chunk_creates_new_chunk(
        self,
        mock_format: MagicMock,
        mocked_chunk_id: Tuple[str, MagicMock],
    ):
        # GIVEN
        chunk_id, mock_create_id = mocked_chunk_id
        mock_format.return_value = "output"
        buffer = InMemoryLogBuffer()
        buffer._buffer = [MagicMock()]

        # WHEN
        output = buffer.chunk()

        # THEN
        assert output.id == chunk_id
        assert output.output == mock_format.return_value
        mock_create_id.assert_called_once()
        assert len(buffer._buffer) == 0
        assert buffer._last_chunk == output

    @patch.object(LogBuffer, "_format")
    def test_chunk_uses_last_chunk(
        self,
        mock_format: MagicMock,
        mocked_chunk_id: Tuple[str, MagicMock],
    ):
        # GIVEN
        chunk_id, mock_create_id = mocked_chunk_id
        mock_format.return_value = "output"
        buffer = InMemoryLogBuffer()
        buffer._buffer = [MagicMock()]
        last_chunk = BufferedOutput("id", "last_chunk")
        buffer._last_chunk = last_chunk

        # WHEN
        output = buffer.chunk()

        # THEN
        assert output.id == chunk_id
        assert output.output == os.linesep.join([last_chunk.output, mock_format.return_value])
        mock_create_id.assert_called_once()
        assert len(buffer._buffer) == 0
        assert buffer._last_chunk == output

    def test_clear_clears_chunk(self):
        # GIVEN
        last_chunk = BufferedOutput("id", "last_chunk")
        buffer = InMemoryLogBuffer()
        buffer._last_chunk = last_chunk

        # WHEN
        cleared = buffer.clear(last_chunk.id)

        # THEN
        assert cleared
        assert buffer._last_chunk is None

    def test_clear_no_op_if_wrong_id(self):
        # GIVEN
        last_chunk = BufferedOutput("id", "last_chunk")
        buffer = InMemoryLogBuffer()
        buffer._last_chunk = last_chunk

        # WHEN
        cleared = buffer.clear("wrong_id")

        # THEN
        assert not cleared
        assert buffer._last_chunk == last_chunk
