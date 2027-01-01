"""Playback state of the network and USB sources."""

import re
from dataclasses import dataclass
from datetime import datetime

from aioonkyo import Status, Zone, instruction, status
from homeassistant.components.media_player import MediaPlayerState
from homeassistant.util import dt as dt_util

from .const import InputSource

NET_SOURCES = frozenset(
    {
        InputSource.MUSIC_SERVER,
        InputSource.INTERNET_RADIO,
        InputSource.USB_FRONT,
        InputSource.USB_REAR,
        InputSource.NETWORK,
        InputSource.AIRPLAY,
        InputSource.BLUETOOTH,
    }
)

COMMAND_CODES = {
    Zone.MAIN: b"NTC",
    Zone.ZONE2: b"NTZ",
    Zone.ZONE3: b"NT3",
    Zone.ZONE4: b"NT4",
}

CODE_STATUS = b"NST"
CODE_TIME = b"NTM"
TEXT_CODES = {
    b"NTI": "title",
    b"NAT": "artist",
    b"NAL": "album",
}

# Fast forward and rewind are playback for Home Assistant.
PLAY_STATES = {
    b"P": MediaPlayerState.PLAYING,
    b"F": MediaPlayerState.PLAYING,
    b"R": MediaPlayerState.PLAYING,
    b"p": MediaPlayerState.PAUSED,
    b"S": MediaPlayerState.IDLE,
    b"E": MediaPlayerState.IDLE,
}

TEXT_MAX_LENGTH = 255
# The receiver sends the position every second: only jumps are worth a new state.
POSITION_TOLERANCE = 3

TIME_PATTERN = re.compile(rb"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})")


def _parse_time(value: bytes) -> int | None:
    """Return a duration in seconds, None if it is unknown."""
    if (match := TIME_PATTERN.fullmatch(value)) is None:
        return None
    hours, minutes, seconds = (int(group or 0) for group in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def _parse_text(value: bytes) -> str | None:
    """Return a printable and bounded text."""
    text = value.decode(errors="replace")
    text = "".join(char for char in text if char.isprintable()).strip()
    return text[:TEXT_MAX_LENGTH] or None


@dataclass
class NetPlayback:
    """Playback of the network module, shared by all the zones."""

    state: MediaPlayerState | None = None
    title: str | None = None
    artist: str | None = None
    album: str | None = None
    duration: int | None = None
    position: int | None = None
    position_updated_at: datetime | None = None

    def process_update(self, message: Status) -> bool:
        """Process a message, return True if something changed."""
        if not isinstance(message, status.Raw):
            return False
        value = b"" if message.parameter == b"N/A" else message.parameter

        if name := TEXT_CODES.get(message.raw_code):
            return self._set(name, _parse_text(value))
        if message.raw_code == CODE_STATUS:
            return self._set("state", PLAY_STATES.get(value[:1]))
        if message.raw_code == CODE_TIME:
            return self._process_time(value)
        return False

    def _set(self, name: str, value: object) -> bool:
        """Set a value, return True if it changed."""
        if getattr(self, name) == value:
            return False
        setattr(self, name, value)
        if name == "state" and self.position is not None:
            # Home Assistant computes the position from the time of the last update.
            self.position_updated_at = dt_util.utcnow()
        return True

    def _process_time(self, value: bytes) -> bool:
        """Process the elapsed time and the duration."""
        elapsed, _, total = value.partition(b"/")
        position = _parse_time(elapsed)
        changed = self._set("duration", _parse_time(total))

        now = dt_util.utcnow()
        expected = self.position
        if expected is not None and self.position_updated_at is not None:
            expected += (now - self.position_updated_at).total_seconds()
        if (
            position is not None
            and expected is not None
            and self.state is MediaPlayerState.PLAYING
            and abs(position - expected) < POSITION_TOLERANCE
        ):
            return changed
        if position == self.position:
            return changed

        self.position = position
        self.position_updated_at = None if position is None else now
        return True


def net_queries() -> list[instruction.Raw]:
    """Return the queries of the playback state."""
    return [
        instruction.Raw(code, b"QSTN") for code in (CODE_STATUS, *TEXT_CODES, CODE_TIME)
    ]
