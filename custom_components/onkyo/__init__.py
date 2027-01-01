"""The onkyo component."""

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    DOMAIN,
    OPTION_INPUT_SOURCES,
    OPTION_LISTENING_MODES,
    PLATFORMS,
    InputSource,
    ListeningMode,
)
from .coordinator import ChannelMutingCoordinator
from .migration import migrate_options
from .receiver import ReceiverManager, async_interview
from .services import async_setup_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class OnkyoData:
    """Config Entry data."""

    manager: ReceiverManager
    sources: dict[InputSource, str]
    sound_modes: dict[ListeningMode, str]
    channel_muting_coordinator: ChannelMutingCoordinator


type OnkyoConfigEntry = ConfigEntry[OnkyoData]


async def async_setup(hass: HomeAssistant, _: ConfigType) -> bool:
    """Set up Onkyo component."""
    async_setup_services(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: OnkyoConfigEntry) -> bool:
    """Migrate an old entry.

    Only the minor version changes: the integration included in Home Assistant uses
    the same settings, so it can load the entry too.
    """
    if entry.version > 1:
        return False

    if entry.minor_version < 2:
        hass.config_entries.async_update_entry(
            entry,
            data={CONF_HOST: entry.data[CONF_HOST]},
            options=migrate_options(entry.data, entry.options),
            minor_version=2,
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: OnkyoConfigEntry) -> bool:
    """Set up the Onkyo config entry."""
    host = entry.data[CONF_HOST]

    try:
        info = await async_interview(host)
    except TimeoutError as exc:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="interview_timeout",
            translation_placeholders={"host": host},
        ) from exc
    except OSError as exc:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="interview_error",
            translation_placeholders={"host": host},
        ) from exc

    manager = ReceiverManager(hass, entry, info)
    entry.runtime_data = OnkyoData(
        manager,
        {InputSource(k): v for k, v in entry.options[OPTION_INPUT_SOURCES].items()},
        {
            ListeningMode(k): v
            for k, v in entry.options.get(OPTION_LISTENING_MODES, {}).items()
        },
        ChannelMutingCoordinator(hass, entry, manager),
    )

    if error := await manager.start():
        try:
            await error
        except OSError as exc:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"host": host},
            ) from exc

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager.set_ready()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OnkyoConfigEntry) -> bool:
    """Unload Onkyo config entry."""
    entry.runtime_data.manager.start_unloading()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
