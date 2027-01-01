"""Diagnostics support for Onkyo."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import OnkyoConfigEntry

TO_REDACT = {CONF_HOST}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: OnkyoConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = entry.runtime_data

    return {
        "model_name": data.manager.info.model_name,
        "connected": data.manager.connected,
        "data": async_redact_data(entry.data, TO_REDACT),
        "options": dict(entry.options),
        "channel_muting": {
            channel.value: param.name
            for channel, param in data.channel_muting_coordinator.data.items()
        },
    }
