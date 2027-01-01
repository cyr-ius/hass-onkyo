"""Media player platform."""

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any, override

from aioonkyo import (
    Code,
    Instruction,
    Kind,
    Status,
    Zone,
    command,
    instruction,
    query,
    status,
)
from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .const import (
    DOMAIN,
    HDMI_OUTPUT_CODES,
    HDMI_OUTPUT_NAMES,
    OPTION_MAX_VOLUME,
    OPTION_VOLUME_RESOLUTION,
    POWER_ON_QUERY_DELAY,
    InputSource,
    ListeningMode,
)
from .entity import OnkyoEntity
from .net import COMMAND_CODES, NET_SOURCES, NetPlayback, net_queries
from .receiver import ReceiverManager
from .util import get_meaning

if TYPE_CHECKING:
    from . import OnkyoConfigEntry

_LOGGER = logging.getLogger(__name__)

SUPPORTED_FEATURES_BASE = (
    MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.PLAY_MEDIA
)
SUPPORTED_FEATURES_VOLUME = (
    MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_MUTE
    | MediaPlayerEntityFeature.VOLUME_STEP
)
SUPPORTED_FEATURES_NET = (
    MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.STOP
    | MediaPlayerEntityFeature.NEXT_TRACK
    | MediaPlayerEntityFeature.PREVIOUS_TRACK
)

RADIO_SOURCES = (
    InputSource.FM,
    InputSource.AM,
    InputSource.TUNER,
    InputSource.DAB,
)

ATTR_PRESET = "preset"
ATTR_AUDIO_INFORMATION = "audio_information"
ATTR_VIDEO_INFORMATION = "video_information"
ATTR_VIDEO_OUT = "video_out"

QUERY_AV_INFO_DELAY = 8

AUDIO_INFORMATION_ITEMS = (
    "audio_input_port",
    "input_signal_format",
    "input_frequency",
    "input_channels",
    "listening_mode",
    "output_channels",
    "output_frequency",
    "precision_quartz_lock_system",
    "auto_phase_control_delay",
    "auto_phase_control_phase",
    "upmix_mode",
)
VIDEO_INFORMATION_ITEMS = (
    "video_input_port",
    "input_resolution",
    "input_color_schema",
    "input_color_depth",
    "video_output_port",
    "output_resolution",
    "output_color_schema",
    "output_color_depth",
    "picture_mode",
    "input_hdr",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OnkyoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up media player platform for config entry."""
    data = entry.runtime_data
    manager = data.manager
    playback = NetPlayback()
    entities: dict[Zone, OnkyoMediaPlayer] = {}

    async def connect_callback(reconnect: bool) -> None:
        for message in net_queries():
            await manager.write(message)
        if reconnect:
            for entity in entities.values():
                if entity.enabled:
                    await entity.query_state()

    async def disconnect_callback() -> None:
        for entity in entities.values():
            entity.cancel_pending()
            entity.write_state()

    async def update_callback(message: Status) -> None:
        if isinstance(message, status.Raw):
            if playback.process_update(message):
                for entity in entities.values():
                    entity.update_playback()
            return

        zone = message.zone
        if (entity := entities.get(zone)) is not None:
            if entity.enabled:
                entity.process_update(message)
        elif not isinstance(message, status.NotAvailable):
            # When we receive a valid status for a zone, then
            # that zone is available on the receiver,
            # so we create the entity for it.
            _LOGGER.debug("Discovered %s on %s", zone, manager.info.model_name)
            entity = OnkyoMediaPlayer(
                manager,
                zone,
                playback,
                volume_resolution=entry.options[OPTION_VOLUME_RESOLUTION],
                max_volume=entry.options[OPTION_MAX_VOLUME],
                sources=data.sources,
                sound_modes=data.sound_modes,
            )
            entities[zone] = entity
            async_add_entities([entity])

    manager.callbacks.connect.append(connect_callback)
    manager.callbacks.disconnect.append(disconnect_callback)
    manager.callbacks.update.append(update_callback)


class OnkyoMediaPlayer(OnkyoEntity, MediaPlayerEntity):
    """Onkyo Receiver Media Player (one per each zone)."""

    _attr_device_class = MediaPlayerDeviceClass.RECEIVER

    _supports_audio_info: bool = False
    _supports_video_info: bool = False

    _query_state_unsub: CALLBACK_TYPE | None = None
    _query_av_info_unsub: CALLBACK_TYPE | None = None

    def __init__(
        self,
        manager: ReceiverManager,
        zone: Zone,
        playback: NetPlayback,
        *,
        volume_resolution: int,
        max_volume: float,
        sources: dict[InputSource, str],
        sound_modes: dict[ListeningMode, str],
    ) -> None:
        """Initialize the Onkyo Receiver."""
        super().__init__(manager)
        self._zone = zone
        self._playback = playback
        self._power_on: bool | None = None
        self._current_source: InputSource | None = None

        self._attr_unique_id = f"{manager.info.identifier}_{zone.value}"
        if zone is Zone.MAIN:
            self._attr_name = None
        else:
            self._attr_translation_key = "zone"
            self._attr_translation_placeholders = {
                "zone": zone.value.removeprefix("zone")
            }

        # Receiver steps for the full volume of Home Assistant.
        self._volume_range = volume_resolution * max_volume / 100

        zone_sources = InputSource.for_zone(zone)
        self._source_mapping = {
            key: value for key, value in sources.items() if key in zone_sources
        }
        self._rev_source_mapping = {
            value: key for key, value in self._source_mapping.items()
        }

        zone_sound_modes = ListeningMode.for_zone(zone)
        self._sound_mode_mapping = {
            key: value for key, value in sound_modes.items() if key in zone_sound_modes
        }
        self._rev_sound_mode_mapping = {
            value: key for key, value in self._sound_mode_mapping.items()
        }

        self._attr_source_list = list(self._rev_source_mapping)
        self._attr_sound_mode_list = list(self._rev_sound_mode_mapping)

        # The features of the other zones are added when the receiver reports them.
        self._features = SUPPORTED_FEATURES_BASE
        if zone is Zone.MAIN:
            self._features |= (
                SUPPORTED_FEATURES_VOLUME | MediaPlayerEntityFeature.SELECT_SOUND_MODE
            )

        self._attr_extra_state_attributes = {}
        self._refresh_playback()

    @override
    async def async_added_to_hass(self) -> None:
        """Entity has been added to hass."""
        await super().async_added_to_hass()
        await self.query_state()

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Entity will be removed from hass."""
        self.cancel_pending()
        await super().async_will_remove_from_hass()

    async def query_state(self) -> None:
        """Query the receiver for all the info, that we care about."""
        messages: list[Instruction] = [
            query.Power(self._zone),
            query.Volume(self._zone),
            query.Muting(self._zone),
            query.InputSource(self._zone),
            query.TunerPreset(self._zone),
        ]
        if Code.get_from_kind_zone(Kind.LISTENING_MODE, self._zone) is not None:
            messages.append(query.ListeningMode(self._zone))
        if self._zone is Zone.MAIN:
            messages += [
                query.HDMIOutput(),
                query.AudioInformation(),
                query.VideoInformation(),
            ]
        for message in messages:
            await self._manager.write(message)

    def cancel_pending(self) -> None:
        """Cancel the pending work."""
        if self._query_state_unsub is not None:
            self._query_state_unsub()
            self._query_state_unsub = None
        if self._query_av_info_unsub is not None:
            self._query_av_info_unsub()
            self._query_av_info_unsub = None

    @override
    async def async_turn_on(self) -> None:
        """Turn the media player on."""
        await self._manager.write(
            command.Power(self._zone, command.Power.Param.ON),
        )

    @override
    async def async_turn_off(self) -> None:
        """Turn the media player off."""
        await self._manager.write(
            command.Power(self._zone, command.Power.Param.STANDBY)
        )

    @override
    async def async_set_volume_level(self, volume: float) -> None:
        """Set volume level, range 0..1.

        The full volume of a receiver is usually far too loud: the maximum volume
        option is the volume of the receiver for the full volume of Home Assistant.
        """
        await self._manager.write(
            command.Volume(self._zone, round(volume * self._volume_range))
        )

    @override
    async def async_volume_up(self) -> None:
        """Increase volume by 1 step."""
        await self._manager.write(
            command.Volume(self._zone, command.Volume.Param.UP),
        )

    @override
    async def async_volume_down(self) -> None:
        """Decrease volume by 1 step."""
        await self._manager.write(
            command.Volume(self._zone, command.Volume.Param.DOWN),
        )

    @override
    async def async_mute_volume(self, mute: bool) -> None:
        """Mute the volume."""
        param = command.Muting.Param.ON if mute else command.Muting.Param.OFF
        await self._manager.write(command.Muting(self._zone, param))

    @override
    async def async_select_source(self, source: str) -> None:
        """Select input source."""
        if source not in self._rev_source_mapping:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_source",
                translation_placeholders={
                    "invalid_source": source,
                    "entity_id": self.entity_id,
                },
            )
        await self._manager.write(
            command.InputSource(self._zone, self._rev_source_mapping[source])
        )

    @override
    async def async_select_sound_mode(self, sound_mode: str) -> None:
        """Select listening sound mode."""
        if sound_mode not in self._rev_sound_mode_mapping:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_sound_mode",
                translation_placeholders={
                    "invalid_sound_mode": sound_mode,
                    "entity_id": self.entity_id,
                },
            )
        await self._manager.write(
            command.ListeningMode(self._zone, self._rev_sound_mode_mapping[sound_mode])
        )

    async def async_select_output(self, hdmi_output: str) -> None:
        """Set hdmi-out."""
        await self._manager.write(
            instruction.Raw(b"HDO", HDMI_OUTPUT_CODES[hdmi_output].encode())
        )

    @override
    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Play radio station by preset number."""
        try:
            if media_type.lower() != "radio":
                raise ValueError(media_type)
            message = command.TunerPreset(self._zone, int(media_id))
        except ValueError as exc:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_media"
            ) from exc
        if self._current_source not in RADIO_SOURCES:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="not_radio_source"
            )
        await self._manager.write(message)

    async def _send_net_command(self, key: bytes) -> None:
        """Press a key of the network and USB player."""
        await self._manager.write(instruction.Raw(COMMAND_CODES[self._zone], key))

    @override
    async def async_media_play(self) -> None:
        """Start the playback."""
        await self._send_net_command(b"PLAY")

    @override
    async def async_media_pause(self) -> None:
        """Pause the playback."""
        await self._send_net_command(b"PAUSE")

    @override
    async def async_media_stop(self) -> None:
        """Stop the playback."""
        await self._send_net_command(b"STOP")

    @override
    async def async_media_next_track(self) -> None:
        """Play the next track."""
        await self._send_net_command(b"TRUP")

    @override
    async def async_media_previous_track(self) -> None:
        """Play the previous track."""
        await self._send_net_command(b"TRDN")

    def _refresh_playback(self) -> None:
        """Compute the state, which depends on the power, source and playback."""
        is_net = bool(self._power_on) and self._current_source in NET_SOURCES
        playback = self._playback if is_net else NetPlayback()

        if self._power_on is None:
            self._attr_state = None
        elif not self._power_on:
            self._attr_state = MediaPlayerState.OFF
        else:
            self._attr_state = playback.state or MediaPlayerState.ON

        self._attr_supported_features = self._features | (
            SUPPORTED_FEATURES_NET if is_net else MediaPlayerEntityFeature(0)
        )
        self._attr_media_content_type = MediaType.MUSIC if is_net else None
        self._attr_media_title = playback.title
        self._attr_media_artist = playback.artist
        self._attr_media_album_name = playback.album
        self._attr_media_duration = playback.duration
        self._attr_media_position = playback.position
        self._attr_media_position_updated_at = playback.position_updated_at

    def update_playback(self) -> None:
        """Show the new playback state of the network module."""
        if self._power_on and self._current_source in NET_SOURCES:
            self._refresh_playback()
            self.write_state()

    def process_update(self, message: status.Known) -> None:
        """Process update."""
        match message:
            case status.Power(param=power):
                power_on = power is status.Power.Param.ON
                if power_on and not self._power_on:
                    self._query_state_delayed()
                self._power_on = power_on

            case status.Volume(param=volume):
                self._features |= SUPPORTED_FEATURES_VOLUME
                self._attr_volume_level = min(1, volume / self._volume_range)

            case status.Muting(param=muting):
                self._attr_is_volume_muted = muting is status.Muting.Param.ON

            case status.InputSource(param=source):
                self._current_source = source
                self._attr_source = self._source_mapping.get(
                    source, get_meaning(source)
                )
                self._query_av_info_delayed()

            case status.ListeningMode(param=sound_mode):
                self._features |= MediaPlayerEntityFeature.SELECT_SOUND_MODE
                self._attr_sound_mode = self._sound_mode_mapping.get(
                    sound_mode, get_meaning(sound_mode)
                )
                self._query_av_info_delayed()

            case status.HDMIOutput(param=hdmi_output):
                self._set_attribute(ATTR_VIDEO_OUT, HDMI_OUTPUT_NAMES[hdmi_output])
                self._query_av_info_delayed()

            case status.TunerPreset(param=preset):
                self._set_attribute(ATTR_PRESET, preset)

            case status.AudioInformation():
                self._supports_audio_info = True
                self._set_information(
                    ATTR_AUDIO_INFORMATION, message, AUDIO_INFORMATION_ITEMS
                )

            case status.VideoInformation():
                self._supports_video_info = True
                self._set_information(
                    ATTR_VIDEO_INFORMATION, message, VIDEO_INFORMATION_ITEMS
                )

            case status.NotAvailable(kind=Kind.AUDIO_INFORMATION):
                # Not available right now, but still supported
                self._supports_audio_info = True
                return

            case status.NotAvailable(kind=Kind.VIDEO_INFORMATION):
                # Not available right now, but still supported
                self._supports_video_info = True
                return

            case status.FLDisplay():
                # The display changed, maybe because of a new signal.
                self._query_av_info_delayed()
                return

            case _:
                return

        self._refresh_playback()
        self.write_state()

    def _set_attribute(self, name: str, value: Any) -> None:
        """Set an extra state attribute."""
        self._attr_extra_state_attributes = {
            **self._attr_extra_state_attributes,
            name: value,
        }

    def _set_information(
        self,
        name: str,
        message: status.AudioInformation | status.VideoInformation,
        items: tuple[str, ...],
    ) -> None:
        """Set the attribute of the audio or video signal."""
        values = {item: getattr(message, item) for item in items}
        self._set_attribute(
            name, {item: value for item, value in values.items() if value is not None}
        )

    def _query_state_delayed(self) -> None:
        """Query the state once the receiver is started."""
        if self._query_state_unsub is not None:
            self._query_state_unsub()

        async def coro(_now: datetime) -> None:
            self._query_state_unsub = None
            await self.query_state()

        self._query_state_unsub = async_call_later(
            self._manager.hass, POWER_ON_QUERY_DELAY, coro
        )

    def _query_av_info_delayed(self) -> None:
        """Query the audio and video signals once they are stable."""
        if self._zone is not Zone.MAIN or self._query_av_info_unsub is not None:
            return

        async def coro(_now: datetime) -> None:
            self._query_av_info_unsub = None
            if self._supports_audio_info:
                await self._manager.write(query.AudioInformation())
            if self._supports_video_info:
                await self._manager.write(query.VideoInformation())

        self._query_av_info_unsub = async_call_later(
            self._manager.hass, QUERY_AV_INFO_DELAY, coro
        )
