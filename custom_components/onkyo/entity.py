"""Base entities of the Onkyo integration."""

from abc import abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, override

from aioonkyo import Instruction, Status, Zone, status
from homeassistant.core import CALLBACK_TYPE
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.typing import Undefined

from .const import DOMAIN, POWER_ON_QUERY_DELAY
from .receiver import ReceiverManager


def raw_value(message: Status, code: bytes) -> bytes | None | Undefined:
    """Return the value of a message that aioonkyo does not decode.

    None means "not available", Undefined that the message has another code.
    """
    if not isinstance(message, status.Raw) or message.raw_code != code:
        return Undefined
    return None if message.parameter == b"N/A" else message.parameter


class OnkyoEntity(Entity):
    """Entity of a receiver."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    _added = False

    def __init__(self, manager: ReceiverManager) -> None:
        """Initialize the entity."""
        self._manager = manager
        info = manager.info
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, info.identifier)},
            manufacturer="Onkyo",
            model=info.model_name,
            name=info.model_name,
        )

    @property
    @override
    def available(self) -> bool:
        """Return if entity is available."""
        return self._manager.connected

    @override
    async def async_added_to_hass(self) -> None:
        """Entity has been added to hass."""
        await super().async_added_to_hass()
        self._added = True

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Entity will be removed from hass."""
        self._added = False
        await super().async_will_remove_from_hass()

    def write_state(self) -> None:
        """Write the state, unless the entity is disabled or not added yet."""
        if self._added:
            self.async_write_ha_state()


@dataclass(frozen=True, kw_only=True)
class OnkyoSettingDescription[ValueT](EntityDescription):
    """Description of a receiver setting."""

    query: Instruction
    # Returns None when the setting is not available at the moment,
    # and Undefined when the message is about something else.
    parse: Callable[[Status], ValueT | None | Undefined]
    command: Callable[[ValueT], Instruction]


class OnkyoSettingEntity[ValueT](OnkyoEntity):
    """Entity of a receiver setting."""

    entity_description: OnkyoSettingDescription[ValueT]

    def __init__(
        self, manager: ReceiverManager, description: OnkyoSettingDescription[ValueT]
    ) -> None:
        """Initialize the entity."""
        super().__init__(manager)
        self.entity_description = description
        self._attr_unique_id = f"{manager.info.identifier}-{description.key}"

    @abstractmethod
    def update_value(self, value: ValueT | None) -> None:
        """Update the value of the entity."""

    async def async_send_value(self, value: ValueT) -> None:
        """Send a new value, and read back the one the receiver applied."""
        await self._manager.write(self.entity_description.command(value))
        await self._manager.write(self.entity_description.query)


def async_setup_settings(
    manager: ReceiverManager,
    descriptions: tuple[OnkyoSettingDescription[Any], ...],
    entity_class: type[OnkyoSettingEntity[Any]],
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add an entity for each setting the receiver gives a value for."""
    entities: dict[str, OnkyoSettingEntity[Any]] = {}
    cancel_query: CALLBACK_TYPE | None = None

    async def query_settings() -> None:
        for description in descriptions:
            await manager.write(description.query)

    def cancel_pending() -> None:
        nonlocal cancel_query
        if cancel_query is not None:
            cancel_query()
            cancel_query = None

    async def delayed_query(_now: datetime) -> None:
        nonlocal cancel_query
        cancel_query = None
        await query_settings()

    async def connect_callback(_reconnect: bool) -> None:
        await query_settings()

    async def disconnect_callback() -> None:
        cancel_pending()
        for entity in entities.values():
            entity.write_state()

    async def update_callback(message: Status) -> None:
        nonlocal cancel_query
        match message:
            case status.Power(zone=Zone.MAIN, param=status.Power.Param.ON):
                # Most settings are not available in standby.
                cancel_pending()
                cancel_query = async_call_later(
                    manager.hass, POWER_ON_QUERY_DELAY, delayed_query
                )
                return

        for description in descriptions:
            value = description.parse(message)
            if value is Undefined:
                continue
            entity = entities.get(description.key)
            if entity is not None:
                entity.update_value(value)
                entity.write_state()
            elif value is not None:
                entity = entity_class(manager, description)
                entity.update_value(value)
                entities[description.key] = entity
                async_add_entities([entity])

    manager.entry.async_on_unload(cancel_pending)
    manager.callbacks.connect.append(connect_callback)
    manager.callbacks.disconnect.append(disconnect_callback)
    manager.callbacks.update.append(update_callback)
