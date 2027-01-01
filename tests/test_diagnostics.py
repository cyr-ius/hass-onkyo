"""Tests of the diagnostics."""

from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.onkyo.diagnostics import async_get_config_entry_diagnostics

from .conftest import IDENTIFIER


async def test_diagnostics(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    """The address and the serial number are not exported."""
    result = await async_get_config_entry_diagnostics(hass, setup)
    assert result["model_name"] == "TX-NR7100"
    assert result["connected"]
    assert "127.0.0.1" not in str(result)
    assert IDENTIFIER not in str(result)
