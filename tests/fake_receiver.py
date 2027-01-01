"""A receiver that speaks eISCP on the loopback interface."""

import asyncio

HEADER_SIZE = 16


def packet(message: bytes) -> bytes:
    """Build the packet of a message, for example b"PWR01"."""
    data = b"!1" + message + b"\x1a\r\n"
    return (
        b"ISCP"
        + HEADER_SIZE.to_bytes(4)
        + len(data).to_bytes(4)
        + b"\x01\x00\x00\x00"
        + data
    )


class FakeReceiver:
    """Keep the settings of a receiver, and answer to its clients."""

    def __init__(self) -> None:
        """Initialize the settings; the other ones are not available."""
        self.values = {
            b"PWR": b"01",
            b"ZPW": b"00",
            b"MVL": b"28",
            b"AMT": b"00",
            b"SLI": b"24",
            b"LMD": b"00",
            b"HDO": b"01",
            b"PRS": b"05",
            b"TFR": b"B+2T-4",
            b"SLP": b"OFF",
            b"DIM": b"01",
            b"CMT": b"00" * 13,
            b"IFA": b"HDMI 1,PCM,48 kHz,2.0 ch,",
        }
        self.commands: list[bytes] = []
        self.connections = 0
        self._server: asyncio.Server | None = None
        self._writer: asyncio.StreamWriter | None = None

    @property
    def port(self) -> int:
        """Return the port of the receiver."""
        return self._server.sockets[0].getsockname()[1]

    async def start(self) -> None:
        """Accept the connections."""
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)

    async def stop(self) -> None:
        """Close everything."""
        self._server.close()
        self.drop()

    def drop(self) -> None:
        """Close the connection."""
        if self._writer is not None:
            self._writer.close()

    def send(self, message: bytes) -> None:
        """Send a message that nobody asked for."""
        self.send_raw(packet(message))

    def send_raw(self, data: bytes) -> None:
        """Send any data."""
        self._writer.write(data)

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Answer to a client."""
        self._writer = writer
        self.connections += 1
        try:
            while True:
                header = await reader.readexactly(HEADER_SIZE)
                data = await reader.readexactly(int.from_bytes(header[8:12]))
                self._process(data.strip()[2:])
        except asyncio.IncompleteReadError, OSError:
            writer.close()

    def _process(self, message: bytes) -> None:
        """Process a query or a command."""
        code, value = message[:3], message[3:]
        if value != b"QSTN":
            self.commands.append(message)
            if code in self.values and value not in (b"UP", b"DOWN"):
                self.values[code] = value
        self.send(code + self.values.get(code, b"N/A"))
