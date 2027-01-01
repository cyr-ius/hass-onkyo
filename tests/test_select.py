"""Tests of the display brightness."""

from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from .conftest import Wait
from .fake_receiver import FakeReceiver

DIMMER = "select.tx_nr7100_display_brightness"


async def test_dimmer(
    hass: HomeAssistant, setup: MockConfigEntry, receiver: FakeReceiver, wait: Wait
) -> None:
    """The brightness is read and changed."""
    assert hass.states.get(DIMMER).state == "dim"
    await hass.services.async_call(
        "select", "select_option", {"entity_id": DIMMER, "option": "off"}
    )
    await wait(lambda: hass.states.get(DIMMER).state == "off")
    assert receiver.commands == [b"DIM03"]
