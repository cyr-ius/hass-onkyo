"""Number platform: tone and sleep timer."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from aioonkyo import Code, Kind, Status, Zone, command, instruction, query, status
from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
)
from homeassistant.const import EntityCategory, UnitOfTime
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

CODE_SLEEP = b"SLP"
SLEEP_MAX = 90


@dataclass(frozen=True, kw_only=True)
class OnkyoNumberDescription(OnkyoSettingDescription[int], NumberEntityDescription):
    """Description of a numeric setting."""


def _tone_description(zone: Zone, control: str) -> OnkyoNumberDescription:
    """Describe the bass or treble level of a zone."""

    def parse(message: Status) -> int | None | Undefined:
        match message:
            case status.Tone() if message.zone is zone:
                return getattr(message, control)
            case status.NotAvailable(kind=Kind.TONE) if message.zone is zone:
                return None
        return Undefined

    main = zone is Zone.MAIN
    return OnkyoNumberDescription(
        key=control if main else f"{zone.value}-{control}",
        translation_key=control if main else f"zone_{control}",
        translation_placeholders=(
            None if main else {"zone": zone.value.removeprefix("zone")}
        ),
        entity_category=EntityCategory.CONFIG,
        native_min_value=-10,
        native_max_value=10,
        native_step=1,
        native_unit_of_measurement="dB",
        query=query.Tone(zone),
        parse=parse,
        command=lambda value: command.Tone(zone, **{control: value}),
    )


def _parse_sleep(message: Status) -> int | None | Undefined:
    """Return the remaining minutes of the sleep timer."""
    value = raw_value(message, CODE_SLEEP)
    if value is Undefined or value is None:
        return value
    if value == b"OFF":
        return 0
    try:
        minutes = int(value, 16)
    except ValueError:
        return Undefined
    return minutes if 0 <= minutes <= SLEEP_MAX else Undefined


def _sleep_command(minutes: int) -> instruction.Raw:
    """Build the command of the sleep timer."""
    return instruction.Raw(CODE_SLEEP, f"{minutes:02X}".encode() if minutes else b"OFF")


NUMBERS = (
    *(
        _tone_description(zone, control)
        for zone in Zone
        if Code.get_from_kind_zone(Kind.TONE, zone) is not None
        for control in ("bass", "treble")
    ),
    OnkyoNumberDescription(
        key="sleep",
        translation_key="sleep",
        device_class=NumberDeviceClass.DURATION,
        native_min_value=0,
        native_max_value=SLEEP_MAX,
        native_step=1,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        query=instruction.Raw(CODE_SLEEP, b"QSTN"),
        parse=_parse_sleep,
        command=_sleep_command,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OnkyoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up number platform for config entry."""
    async_setup_settings(
        entry.runtime_data.manager, NUMBERS, OnkyoNumber, async_add_entities
    )


class OnkyoNumber(OnkyoSettingEntity[int], NumberEntity):
    """Numeric setting of the receiver."""

    entity_description: OnkyoNumberDescription

    @override
    def update_value(self, value: int | None) -> None:
        """Update the value of the entity."""
        self._attr_native_value = value

    @override
    async def async_set_native_value(self, value: float) -> None:
        """Change the setting."""
        await self.async_send_value(round(value))
