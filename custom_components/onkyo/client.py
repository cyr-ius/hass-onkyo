"""Hardened eISCP client."""

from __future__ import annotations

import select
import time

from eiscp import eISCP
from eiscp.core import ISCPMessage, eISCPPacket, filter_for_message

HEADER_SIZE = 16
# The size announced by the peer is a 32-bit field: never trust it.
MAX_DATA_SIZE = 64 * 1024
MESSAGE_TIMEOUT = 5.0


class OnkyoClient(eISCP):
    """eISCP client that always gives control back to its caller.

    The reader of the library loops forever when the peer closes the connection
    in the middle of a message. Every error raised while reading here leaves the
    stream in an unknown state: the caller must disconnect.
    """

    def get(self, timeout: float = 0.1) -> str | None:
        """Return the next message, or None if none arrives before the timeout."""
        self._ensure_socket_connected()
        if not select.select([self.command_socket], [], [], timeout or 0)[0]:
            return None

        deadline = time.monotonic() + MESSAGE_TIMEOUT
        try:
            header = eISCPPacket.parse_header(self._read(HEADER_SIZE, deadline))
        except (AssertionError, UnicodeDecodeError) as error:
            raise ConnectionError("Invalid eISCP header") from error
        if header.data_size > MAX_DATA_SIZE:
            raise ConnectionError(f"eISCP message too large: {header.data_size}")
        return ISCPMessage.parse(self._read(header.data_size, deadline).decode())

    def raw(self, iscp_message: str) -> str:
        """Send a low-level message and return the response."""
        deadline = time.monotonic() + MESSAGE_TIMEOUT
        # Drop the pending messages to find the response to this one.
        while self.get(0):
            if time.monotonic() > deadline:
                raise TimeoutError("The receiver does not stop sending messages")
        self.send(iscp_message)
        return filter_for_message(self.get, iscp_message)

    def _read(self, size: int, deadline: float) -> bytes:
        """Read exactly size bytes before the deadline."""
        data = b""
        while len(data) < size:
            remaining = max(0, deadline - time.monotonic())
            if not select.select([self.command_socket], [], [], remaining)[0]:
                raise TimeoutError("Incomplete eISCP message")
            chunk = self.command_socket.recv(size - len(data))
            if not chunk:
                raise ConnectionError("Connection closed by the receiver")
            data += chunk
        return data
