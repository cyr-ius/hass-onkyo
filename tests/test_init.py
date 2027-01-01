"""Tests of the setup, migration and connection."""

import json
import socket
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_STATE_CHANGED, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, async_capture_events

from custom_components.onkyo.const import DOMAIN

from .conftest import IDENTIFIER, Wait
from .fake_receiver import HEADER_SIZE, FakeReceiver, packet

PLAYER = "media_player.tx_nr7100"
COMPONENT = Path(__file__).parent.parent / "custom_components" / "onkyo"


async def test_migrate_old_entry(
    hass: HomeAssistant, receiver: FakeReceiver, wait: Wait
) -> None:
    """An entry of version 1.7 keeps its entity, sources, modes and names."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=IDENTIFIER,
        data={"host": "127.0.0.1", "name": "Salon", "max_volume": 70},
        options={
            "sources": {"fm": "Radio", "usb": "Key", "video2": "Cable"},
            "sounds_mode": {"stereo": "Stereo", "dolby-surround": "Atmos", "movie": ""},
            "max_volume": 70,
            "receiver_max_volume": 82,
        },
    )
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(
        "media_player",
        DOMAIN,
        f"{IDENTIFIER}_main",
        config_entry=entry,
        suggested_object_id="living_room",
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await wait(lambda: hass.states.get("media_player.living_room"))

    assert entry.data == {"host": "127.0.0.1"}
    assert entry.options == {
        "volume_resolution": 82,
        "max_volume": 70.0,
        "input_sources": {
            "24": "Radio",
            "29": "Key",
            "2A": "Key (rear)",
            "01": "Cable",
        },
        "listening_modes": {"00": "Stereo", "80": "Atmos"},
    }
    state = hass.states.get("media_player.living_room")
    assert state.attributes["source_list"] == ["Radio", "Key", "Cable", "Key (rear)"]
    assert state.attributes["sound_mode_list"] == ["Stereo", "Atmos"]


async def test_migrate_core_entry(hass: HomeAssistant, receiver: FakeReceiver) -> None:
    """An entry of the integration of Home Assistant is used as it is."""
    options = {
        "volume_resolution": 50,
        "max_volume": 100,
        "input_sources": {"12": "TV"},
        "listening_modes": {"04": "THX"},
    }
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "127.0.0.1"}, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.options == options


async def test_reconnect(
    hass: HomeAssistant, setup: MockConfigEntry, receiver: FakeReceiver, wait: Wait
) -> None:
    """A lost connection and an unreadable message both lead to a reconnection."""
    states = async_capture_events(hass, EVENT_STATE_CHANGED)

    def player_states() -> list[str]:
        return [
            event.data["new_state"].state
            for event in states
            if event.data["entity_id"] == PLAYER
        ]

    receiver.drop()
    await wait(lambda: player_states()[:2] == [STATE_UNAVAILABLE, STATE_ON])

    receiver.values[b"AMT"] = b"01"
    receiver.send_raw(b"garbage" * 10)
    await wait(lambda: hass.states.get(PLAYER).attributes.get("is_volume_muted"))
    assert receiver.connections == 3


@pytest.mark.parametrize(
    "data",
    [
        # Truncated: the rest of the message never comes.
        packet(b"NTITitle")[:-4],
        b"ISCP" + HEADER_SIZE.to_bytes(4) + b"\xff\xff\xff\xff" + b"\x01\x00\x00\x00",
        b"ISCP" + bytes(4) + bytes(4) + b"\x01\x00\x00\x00",
    ],
    ids=["truncated", "too large", "invalid header"],
)
async def test_invalid_message(
    hass: HomeAssistant,
    setup: MockConfigEntry,
    receiver: FakeReceiver,
    wait: Wait,
    data: bytes,
) -> None:
    """A message that cannot be read leads to a new connection."""
    with patch("custom_components.onkyo.receiver.MESSAGE_TIMEOUT", 0.05):
        receiver.send_raw(data)
        await wait(lambda: receiver.connections == 2)


async def test_renamed_attributes(
    hass: HomeAssistant, entry: MockConfigEntry, receiver: FakeReceiver, wait: Wait
) -> None:
    """The receiver works with a version of aioonkyo that has other attributes."""
    with patch(
        "custom_components.onkyo.receiver._BoundedReader", side_effect=AttributeError
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await wait(lambda: hass.states.get(PLAYER))


async def test_unload(
    hass: HomeAssistant, setup: MockConfigEntry, receiver: FakeReceiver
) -> None:
    """The connection is closed when the entry is unloaded."""
    manager = setup.runtime_data.manager
    # The loss of an unplugged receiver is detected by the system.
    sock = manager.receiver._writer.get_extra_info("socket")
    assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE)

    assert await hass.config_entries.async_unload(setup.entry_id)
    assert setup.state is ConfigEntryState.NOT_LOADED
    assert not manager.connected


async def test_receiver_offline(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The setup is tried again later when the receiver does not answer."""
    with patch(
        "custom_components.onkyo.receiver.aioonkyo.interview", side_effect=TimeoutError
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


def test_translations() -> None:
    """Every language has the same keys."""

    def keys(value: object, path: str = "") -> set[str]:
        if not isinstance(value, dict):
            return {path}
        return {key for name in value for key in keys(value[name], f"{path}.{name}")}

    strings = json.loads((COMPONENT / "strings.json").read_text())
    english = json.loads((COMPONENT / "translations/en.json").read_text())
    french = json.loads((COMPONENT / "translations/fr.json").read_text())
    assert keys(strings) == keys(english) == keys(french)
