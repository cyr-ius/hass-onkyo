"""Tests of the eISCP client."""

import socket
import struct

import pytest

from custom_components.onkyo.client import MAX_DATA_SIZE, OnkyoClient


def _header(size: int) -> bytes:
    return struct.pack("! 4s I I b 3s", b"ISCP", 16, size, 1, b"\0\0\0")


@pytest.mark.parametrize(
    "sent",
    [
        pytest.param(b"", id="closed before the header"),
        pytest.param(_header(50) + b"!1", id="closed in the body"),
        pytest.param(_header(MAX_DATA_SIZE + 1), id="oversized message"),
    ],
)
def test_get_stops_on_broken_stream(sent: bytes) -> None:
    """A truncated or oversized message raises instead of looping forever."""
    client = OnkyoClient("receiver.invalid")
    client.command_socket, peer = socket.socketpair()
    with client.command_socket, peer:
        peer.sendall(sent)
        peer.shutdown(socket.SHUT_WR)
        with pytest.raises(ConnectionError):
            client.get()
