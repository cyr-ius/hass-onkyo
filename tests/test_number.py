"""Tests of the tone and sleep timer."""

from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from .conftest import Wait
from .fake_receiver import FakeReceiver

BASS = "number.tx_nr7100_bass"
SLEEP = "number.tx_nr7100_sleep_timer"


async def test_numbers(
    hass: HomeAssistant, setup: MockConfigEntry, receiver: FakeReceiver, wait: Wait
) -> None:
    """The settings are read, changed, and unknown in standby."""
    assert hass.states.get(BASS).state == "2"
    assert hass.states.get("number.tx_nr7100_treble").state == "-4"
    assert hass.states.get(SLEEP).state == "0"
    assert hass.states.get("number.tx_nr7100_zone_2_bass") is None

    for entity_id, value in ((BASS, -3), (SLEEP, 45), (SLEEP, 0)):
        await hass.services.async_call(
            "number", "set_value", {"entity_id": entity_id, "value": value}
        )
    await wait(lambda: len(receiver.commands) == 3)
    assert receiver.commands == [b"TFRB-3", b"SLP2D", b"SLPOFF"]

    receiver.send(b"SLP1E")
    await wait(lambda: hass.states.get(SLEEP).state == "30")
    receiver.send(b"TFRN/A")
    await wait(lambda: hass.states.get(BASS).state == "unknown")
    receiver.values[b"TFR"] = b"B+AT00"
    receiver.send(b"PWR01")
    await wait(lambda: hass.states.get(BASS).state == "10")
