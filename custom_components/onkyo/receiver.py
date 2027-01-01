"""Onkyo receiver."""

import asyncio
import contextlib
import logging
import socket
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import aioonkyo
from aioonkyo import Instruction, Receiver, ReceiverInfo, Status, connect, query
from aioonkyo.common import OnkyoError
from homeassistant.components import network
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import DEVICE_DISCOVERY_TIMEOUT, DEVICE_INTERVIEW_TIMEOUT, DOMAIN, ZONES

if TYPE_CHECKING:
    from . import OnkyoConfigEntry

_LOGGER = logging.getLogger(__name__)

RECONNECT_DELAY = 5

HEADER_SIZE = 16
MAX_DATA_SIZE = 64 * 1024
MESSAGE_TIMEOUT = 5.0

# An unplugged receiver is detected after about 60 seconds, without any eISCP
# traffic: queries could prevent the automatic standby of the receiver.
KEEPALIVE_OPTIONS = {
    "TCP_KEEPIDLE": 30,
    "TCP_KEEPINTVL": 10,
    "TCP_KEEPCNT": 3,
}


@dataclass
class Callbacks:
    """Receiver callbacks."""

    connect: list[Callable[[bool], Awaitable[None]]] = field(default_factory=list)
    disconnect: list[Callable[[], Awaitable[None]]] = field(default_factory=list)
    update: list[Callable[[Status], Awaitable[None]]] = field(default_factory=list)

    def clear(self) -> None:
        """Clear all callbacks."""
        self.connect.clear()
        self.disconnect.clear()
        self.update.clear()


class _BoundedReader:
    """Limit the size and the duration of a message: aioonkyo does not.

    The errors are OSError, which aioonkyo handles as a lost connection.
    """

    def __init__(self, reader: asyncio.StreamReader) -> None:
        """Wrap the reader of a connection."""
        self._reader = reader

    async def readexactly(self, size: int) -> bytes:
        """Read a part of a message."""
        if not 0 <= size <= MAX_DATA_SIZE:
            raise ConnectionError(f"Invalid message size: {size}")
        if size == HEADER_SIZE:
            # Wait for the next message as long as needed.
            return await self._reader.readexactly(size)
        async with asyncio.timeout(MESSAGE_TIMEOUT):
            return await self._reader.readexactly(size)


def _protect_connection(receiver: Receiver) -> None:
    """Make an unusable connection fail, so that it is opened again."""
    # aioonkyo has no public access to the reader and the socket, and Home Assistant
    # chooses its version: a receiver must still work if they are renamed.
    try:
        receiver._reader = _BoundedReader(receiver._reader)
        sock = receiver._writer.get_extra_info("socket")
    except AttributeError:
        _LOGGER.warning("This version of aioonkyo does not limit the messages")
        return
    if sock is None:
        return
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        for name, value in KEEPALIVE_OPTIONS.items():
            if (option := getattr(socket, name, None)) is not None:
                sock.setsockopt(socket.IPPROTO_TCP, option, value)
    except OSError as exc:
        _LOGGER.debug("Cannot enable TCP keepalive: %s", exc)


class ReceiverManager:
    """Receiver manager."""

    def __init__(
        self, hass: HomeAssistant, entry: OnkyoConfigEntry, info: ReceiverInfo
    ) -> None:
        """Init receiver manager."""
        self.hass = hass
        self.entry = entry
        self.info = info
        self.receiver: Receiver | None = None
        self.connected = False
        self.callbacks = Callbacks()
        self._started = asyncio.Event()
        self._ready = asyncio.Event()

    def set_ready(self) -> None:
        """Signal that platforms are set up and callbacks are registered."""
        self._ready.set()

    async def start(self) -> Awaitable[None] | None:
        """Start the receiver manager run.

        Returns `None`, if everything went fine.
        Returns an awaitable with exception set, if something went wrong.
        """
        manager_task = self.entry.async_create_background_task(
            self.hass, self._run(), "run_connection"
        )
        wait_for_started_task = asyncio.create_task(self._started.wait())
        done, _ = await asyncio.wait(
            (manager_task, wait_for_started_task), return_when=asyncio.FIRST_COMPLETED
        )
        if manager_task in done:
            # Something went wrong, so let's return the manager task,
            # so that it can be awaited to error out
            wait_for_started_task.cancel()
            await asyncio.wait((wait_for_started_task,))
            return manager_task

        return None

    async def _run(self) -> None:
        """Keep the connection to the receiver open."""
        reconnect = False
        while True:
            try:
                async with connect(self.info, retry=reconnect) as self.receiver:
                    _protect_connection(self.receiver)
                    self.connected = True
                    self._started.set()
                    await self._ready.wait()
                    _LOGGER.info("Connected: %s", self.info.model_name)
                    await self._listen(reconnect)
            except (OnkyoError, HomeAssistantError, OSError) as exc:
                if not self._started.is_set():
                    raise
                # An unreadable message must not end the task: nothing would
                # reconnect the receiver.
                _LOGGER.warning("Connection to the receiver lost: %r", exc)
            finally:
                self.connected = False
                await self.on_disconnect()

            _LOGGER.info("Disconnected: %s", self.info.model_name)
            reconnect = True
            await asyncio.sleep(RECONNECT_DELAY)

    async def _listen(self, reconnect: bool) -> None:
        """Process the messages until the connection is closed."""
        assert self.receiver is not None
        await self.on_connect(reconnect)
        while message := await self.receiver.read():
            await self.on_update(message)

    async def on_connect(self, reconnect: bool) -> None:
        """Receiver (re)connected."""

        # Discover what zones are available for the receiver by querying the power.
        # If we get a response for the specific zone, it means it is available.
        for zone in ZONES:
            await self.write(query.Power(zone))

        for callback in self.callbacks.connect:
            await callback(reconnect)

    async def on_disconnect(self) -> None:
        """Receiver disconnected."""
        for callback in self.callbacks.disconnect:
            await callback()

    async def on_update(self, message: Status) -> None:
        """New message from the receiver."""
        for callback in self.callbacks.update:
            await callback(message)

    async def write(self, message: Instruction) -> None:
        """Write message to the receiver."""
        if self.receiver is None or not self.connected:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_connected"
            )
        try:
            await self.receiver.write(message)
        except (OnkyoError, OSError, RuntimeError) as exc:
            # aioonkyo raises RuntimeError once the connection is closed.
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_connected"
            ) from exc

    def start_unloading(self) -> None:
        """Start unloading."""
        self.callbacks.clear()


async def async_interview(host: str) -> ReceiverInfo:
    """Interview the receiver."""
    async with asyncio.timeout(DEVICE_INTERVIEW_TIMEOUT):
        return await aioonkyo.interview(host)


async def async_discover(hass: HomeAssistant) -> Iterable[ReceiverInfo]:
    """Discover receivers."""
    all_infos: dict[str, ReceiverInfo] = {}

    async def collect_infos(address: str) -> None:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(DEVICE_DISCOVERY_TIMEOUT):
                async for info in aioonkyo.discover(address):
                    all_infos.setdefault(info.identifier, info)

    broadcast_addrs = await network.async_get_ipv4_broadcast_addresses(hass)
    await asyncio.gather(*(collect_infos(str(address)) for address in broadcast_addrs))

    return all_infos.values()
