"""Tests of the coordinator."""

import socket
import threading

from eiscp.core import eISCPPacket
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.onkyo.client import OnkyoClient
from custom_components.onkyo.coordinator import OnkyoUpdateCoordinator


def _answer_standby(peer: socket.socket) -> None:
    """Answer every request with the standby state."""
    with peer:
        while peer.recv(1024):
            peer.sendall(eISCPPacket("!1PWR00\x1a\r\n").get_raw())


async def test_poll_reconnects_after_connection_loss(
    hass: HomeAssistant, monkeypatch
) -> None:
    """A poll that fails closes the connection, and the next one reopens it."""
    connections: list[socket.socket] = []
    threads: list[threading.Thread] = []

    def connect(client: OnkyoClient) -> None:
        if client.command_socket is not None:
            return
        client.command_socket, peer = socket.socketpair()
        connections.append(peer)
        if len(connections) == 1:
            peer.close()  # the receiver restarts
        else:
            threads.append(threading.Thread(target=_answer_standby, args=(peer,)))
            threads[-1].start()

    monkeypatch.setattr(OnkyoClient, "_ensure_socket_connected", connect)
    entry = MockConfigEntry(
        domain="onkyo",
        data={"host": "receiver.invalid"},
        options={"sources": {}, "receiver_max_volume": 80, "max_volume": 100},
    )
    coordinator = OnkyoUpdateCoordinator(hass, entry)
    coordinator.model_name = "TX-NR609"
    coordinator._zones = []

    await coordinator.async_refresh()
    assert not coordinator.last_update_success
    await coordinator.async_refresh()
    coordinator.receiver.disconnect()
    for thread in threads:
        thread.join(timeout=5)

    assert coordinator.last_update_success
    assert coordinator.data["main"]["pwstate"] == "off"
