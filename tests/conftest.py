"""Fixtures of the Onkyo tests."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from unittest.mock import patch

import pytest
from aioonkyo import ReceiverInfo
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.onkyo.const import DOMAIN

from .fake_receiver import FakeReceiver

IDENTIFIER = "0009B0123456"

type Wait = Callable[[Callable[[], object]], Awaitable[None]]


@pytest.fixture(autouse=True)
def custom_integration(enable_custom_integrations: None) -> None:
    """Load this integration instead of the one of Home Assistant."""


@pytest.fixture
async def receiver(socket_enabled: None) -> AsyncGenerator[FakeReceiver]:
    """Start a receiver, found by the integration at any address.

    The connections stay limited to the loopback interface.
    """
    fake = FakeReceiver()
    await fake.start()

    async def interview(host: str) -> ReceiverInfo:
        return ReceiverInfo(
            host=host,
            ip="127.0.0.1",
            port=fake.port,
            model_name="TX-NR7100",
            identifier=IDENTIFIER,
        )

    with (
        patch("custom_components.onkyo.receiver.aioonkyo.interview", interview),
        patch("custom_components.onkyo.receiver.RECONNECT_DELAY", 0),
        patch("custom_components.onkyo.entity.POWER_ON_QUERY_DELAY", 0),
        patch("custom_components.onkyo.media_player.POWER_ON_QUERY_DELAY", 0),
        patch("custom_components.onkyo.coordinator.POWER_ON_QUERY_DELAY", 0),
    ):
        yield fake
    await fake.stop()


@pytest.fixture
def wait(hass: HomeAssistant) -> Wait:
    """Wait until a condition is true."""

    async def _wait(condition: Callable[[], object]) -> None:
        async with asyncio.timeout(5):
            while not condition():
                await asyncio.sleep(0.01)
        await hass.async_block_till_done()

    return _wait


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return the entry of the receiver."""
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        title="TX-NR7100",
        unique_id=IDENTIFIER,
        minor_version=2,
        data={"host": "127.0.0.1"},
        options={
            "volume_resolution": 80,
            "max_volume": 50.0,
            "input_sources": {"24": "Radio", "2B": "Streaming", "12": "TV"},
            "listening_modes": {"00": "Two speakers", "80": "Atmos"},
        },
    )
    config_entry.add_to_hass(hass)
    return config_entry


@pytest.fixture
async def setup(
    hass: HomeAssistant, entry: MockConfigEntry, receiver: FakeReceiver, wait: Wait
) -> MockConfigEntry:
    """Set up the integration, and wait for the answers of the receiver."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await wait(
        lambda: (
            (state := hass.states.get("media_player.tx_nr7100"))
            and "audio_information" in state.attributes
            and hass.states.get("select.tx_nr7100_display_brightness")
        )
    )
    receiver.commands.clear()
    return entry
