"""Tests of the channel muting."""

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from .conftest import Wait
from .fake_receiver import FakeReceiver

CENTER = "switch.tx_nr7100_mute_center"


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_channel_muting(
    hass: HomeAssistant, entry: MockConfigEntry, receiver: FakeReceiver, wait: Wait
) -> None:
    """Muting a channel keeps the other ones."""
    receiver.values[b"CMT"] = b"01" + b"00" * 12
    assert await hass.config_entries.async_setup(entry.entry_id)
    await wait(lambda: hass.states.get(CENTER))
    assert hass.states.get("switch.tx_nr7100_mute_front_left").state == "on"
    assert hass.states.get(CENTER).state == "off"

    await hass.services.async_call("switch", "turn_on", {"entity_id": CENTER})
    await wait(lambda: hass.states.get(CENTER).state == "on")
    assert receiver.commands == [b"CMT010001" + b"00" * 10]


async def test_disabled_by_default(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    """The 13 switches are added only on demand."""
    assert hass.states.async_entity_ids("switch") == []
