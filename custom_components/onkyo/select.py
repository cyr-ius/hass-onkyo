"""Select platform: display brightness."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from aioonkyo import Status, instruction
from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import Undefined

from .entity import (
    OnkyoSettingDescription,
    OnkyoSettingEntity,
    async_setup_settings,
    raw_value,
)

if TYPE_CHECKING:
    from . import OnkyoConfigEntry

CODE_DIMMER = b"DIM"
DIMMER_CODES = {
    "bright": b"00",
    "dim": b"01",
    "dark": b"02",
    "off": b"03",
    "bright_led_off": b"08",
}
DIMMER_OPTIONS = {code: option for option, code in DIMMER_CODES.items()}


@dataclass(frozen=True, kw_only=True)
class OnkyoSelectDescription(OnkyoSettingDescription[str], SelectEntityDescription):
    """Description of a setting with a list of values."""


def _parse_dimmer(message: Status) -> str | None | Undefined:
    """Return the brightness of the display."""
    value = raw_value(message, CODE_DIMMER)
    if value is Undefined or value is None:
        return value
    return DIMMER_OPTIONS.get(value, Undefined)


SELECTS = (
    OnkyoSelectDescription(
        key="dimmer",
        translation_key="dimmer",
        entity_category=EntityCategory.CONFIG,
        options=list(DIMMER_CODES),
        query=instruction.Raw(CODE_DIMMER, b"QSTN"),
        parse=_parse_dimmer,
        command=lambda option: instruction.Raw(CODE_DIMMER, DIMMER_CODES[option]),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OnkyoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up select platform for config entry."""
    async_setup_settings(
        entry.runtime_data.manager, SELECTS, OnkyoSelect, async_add_entities
    )


class OnkyoSelect(OnkyoSettingEntity[str], SelectEntity):
    """Setting of the receiver with a list of values."""

    entity_description: OnkyoSelectDescription

    @override
    def update_value(self, value: str | None) -> None:
        """Update the value of the entity."""
        self._attr_current_option = value

    @override
    async def async_select_option(self, option: str) -> None:
        """Change the setting."""
        await self.async_send_value(option)
