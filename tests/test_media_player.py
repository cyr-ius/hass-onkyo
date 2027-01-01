"""Tests of the media player."""

from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant.common import MockConfigEntry

from .conftest import Wait
from .fake_receiver import FakeReceiver

PLAYER = "media_player.tx_nr7100"


async def call(hass: HomeAssistant, service: str, **data: Any) -> None:
    """Call a service on the main zone."""
    domain, _, name = service.rpartition(".")
    await hass.services.async_call(
        domain or "media_player", name, {"entity_id": PLAYER, **data}, blocking=True
    )


async def test_state(
    hass: HomeAssistant, setup: MockConfigEntry, receiver: FakeReceiver
) -> None:
    """The entity shows the chosen names, and only the chosen values."""
    state = hass.states.get(PLAYER)
    assert state.state == "on"
    assert state.attributes["source"] == "Radio"
    assert state.attributes["source_list"] == ["Radio", "Streaming", "TV"]
    assert state.attributes["sound_mode"] == "Two speakers"
    assert state.attributes["sound_mode_list"] == ["Two speakers", "Atmos"]
    # 40 steps out of 80, with a maximum of 50 %.
    assert state.attributes["volume_level"] == 1
    assert state.attributes["preset"] == 5
    assert state.attributes["video_out"] == "yes,out"
    assert state.attributes["audio_information"]["input_signal_format"] == "PCM"
    assert hass.states.get("media_player.tx_nr7100_zone_2").state == "off"
    assert hass.states.get("media_player.tx_nr7100_zone_3") is None


@pytest.mark.parametrize(
    ("service", "data", "command"),
    [
        ("turn_off", {}, b"PWR00"),
        # 0.29 * 80 * 50 % = 11.6 steps
        ("volume_set", {"volume_level": 0.29}, b"MVL0C"),
        ("volume_up", {}, b"MVLUP"),
        ("volume_mute", {"is_volume_muted": True}, b"AMT01"),
        ("select_source", {"source": "TV"}, b"SLI12"),
        ("select_sound_mode", {"sound_mode": "Atmos"}, b"LMD80"),
        (
            "play_media",
            {"media_content_type": "radio", "media_content_id": "10"},
            b"PRS0A",
        ),
        ("onkyo.select_hdmi_output", {"hdmi_output": "sub"}, b"HDO03"),
        ("onkyo.select_hdmi_output", {"hdmi_output": "up"}, b"HDOUP"),
    ],
)
async def test_commands(
    hass: HomeAssistant,
    setup: MockConfigEntry,
    receiver: FakeReceiver,
    wait: Wait,
    service: str,
    data: dict[str, Any],
    command: bytes,
) -> None:
    """Each service sends its command."""
    await call(hass, service, **data)
    await wait(lambda: receiver.commands)
    assert receiver.commands == [command]


async def test_invalid_values(
    hass: HomeAssistant, setup: MockConfigEntry, receiver: FakeReceiver
) -> None:
    """Values that were not chosen are refused, with an error for the user."""
    for service, data in (
        ("select_source", {"source": "CD"}),
        ("select_sound_mode", {"sound_mode": "Mono"}),
        ("play_media", {"media_content_type": "radio", "media_content_id": "x"}),
        ("play_media", {"media_content_type": "radio", "media_content_id": "41"}),
    ):
        with pytest.raises(ServiceValidationError):
            await call(hass, service, **data)
    assert receiver.commands == []

    with (
        patch.object(
            setup.runtime_data.manager.receiver, "write", side_effect=RuntimeError
        ),
        pytest.raises(HomeAssistantError),
    ):
        await call(hass, "volume_up")


async def test_network_playback(
    hass: HomeAssistant, setup: MockConfigEntry, receiver: FakeReceiver, wait: Wait
) -> None:
    """The playback is shown and controlled, only for the network sources."""
    for message in (
        b"NSTP--",
        "NTIÉtoile\x07".encode(),
        b"NATArtist",
        b"NALN/A",
        b"NTM00:10/03:20",
    ):
        receiver.send(message)
    receiver.send(b"AMT01")
    await wait(lambda: hass.states.get(PLAYER).attributes.get("is_volume_muted"))
    assert hass.states.get(PLAYER).state == "on"
    assert "media_title" not in hass.states.get(PLAYER).attributes

    receiver.send(b"SLI2B")
    await wait(lambda: hass.states.get(PLAYER).state == "playing")
    attributes = hass.states.get(PLAYER).attributes
    assert attributes["source"] == "Streaming"
    assert attributes["media_title"] == "Étoile"
    assert attributes["media_artist"] == "Artist"
    assert "media_album_name" not in attributes
    assert attributes["media_duration"] == 200
    assert attributes["media_position"] == 10

    # The position sent every second does not change the state.
    receiver.send(b"NTM00:11/03:20")
    receiver.send(b"NSTp--")
    await wait(lambda: hass.states.get(PLAYER).state == "paused")
    assert hass.states.get(PLAYER).attributes["media_position"] == 10

    await call(hass, "media_play")
    await call(hass, "media_next_track")
    await wait(lambda: len(receiver.commands) == 2)
    assert receiver.commands == [b"NTCPLAY", b"NTCTRUP"]
