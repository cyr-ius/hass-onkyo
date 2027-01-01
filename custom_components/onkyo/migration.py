"""Migration of the config entries created before version 2.0."""

import logging
from collections.abc import Mapping
from typing import Any

from .const import (
    OPTION_INPUT_SOURCES,
    OPTION_LISTENING_MODES,
    OPTION_MAX_VOLUME,
    OPTION_MAX_VOLUME_DEFAULT,
    OPTION_VOLUME_RESOLUTION,
    OPTION_VOLUME_RESOLUTION_DEFAULT,
    VOLUME_RESOLUTION_MAX,
)

_LOGGER = logging.getLogger(__name__)

OLD_OPTION_RECEIVER_MAX_VOLUME = "receiver_max_volume"
OLD_OPTION_SOUNDS_MODE = "sounds_mode"
OLD_OPTION_SOURCES = "sources"

USB_FRONT = "29"
USB_REAR = "2A"

# Names used by the onkyo-eiscp library ("aiplay" is its spelling).
SOURCE_CODES = {
    "video1": "00",
    "video2": "01",
    "video3": "02",
    "video4": "03",
    "video5": "04",
    "video6": "05",
    "video7": "06",
    "dvd": "10",
    "strm-box": "11",
    "tv": "12",
    "tape-1": "20",
    "tape2": "21",
    "phono": "22",
    "cd": "23",
    "fm": "24",
    "am": "25",
    "tuner": "26",
    "music-server": "27",
    "internet-radio": "28",
    "usb": USB_FRONT,
    "network": "2B",
    "aiplay": "2D",
    "bluetooth": "2E",
    "usb-dac-in": "2F",
    "multi-ch": "30",
    "xm": "31",
    "sirius": "32",
    "dab": "33",
    "universal-port": "40",
    "line": "41",
    "line2": "42",
    "optical": "44",
    "coaxial": "45",
    "hdmi-5": "55",
    "hdmi-6": "56",
    "hdmi-7": "57",
}

# The "movie", "game", "auto" and "surr" commands have no entry: they cycle through
# several modes, and the receiver never reports them as the current mode.
SOUND_MODE_CODES = {
    "stereo": "00",
    "direct": "01",
    "surround": "02",
    "game-rpg": "03",
    "thx": "04",
    "game-action": "05",
    "game-rock": "06",
    "mono-movie": "07",
    "orchestra": "08",
    "unplugged": "09",
    "studio-mix": "0A",
    "tv-logic": "0B",
    "all-ch-stereo": "0C",
    "theater-dimensional": "0D",
    "game-sports": "0E",
    "mono": "0F",
    "pure-audio": "11",
    "multiplex": "12",
    "full-mono": "13",
    "surround-enhancer": "14",
    "dts-surround-sensation": "15",
    "audyssey-dsx": "16",
    "whole-house": "1F",
    "stage": "23",
    "action": "25",
    "music": "26",
    "sports": "2E",
    "straight-decode": "40",
    "dolby-ex": "41",
    "thx-cinema": "42",
    "thx-surround-ex": "43",
    "thx-music": "44",
    "thx-games": "45",
    "cinema2": "50",
    "s-music": "51",
    "s-games": "52",
    "dolby-surround": "80",
    "pliix-music": "81",
    "neural-x": "82",
    "neo-x-music": "83",
    "dolby-surround-thx-cinema": "84",
    "dts-neural-x-thx-cinema": "85",
    "pliix-game": "86",
    "neural-surr": "87",
    "neural-surround": "88",
    "dolby-surround-thx-games": "89",
    "dts-neural-x-thx-games": "8A",
    "dolby-surround-thx-music": "8B",
    "dts-neural-x-thx-music": "8C",
    "neural-thx-cinema": "8D",
    "neural-thx-music": "8E",
    "neural-thx-games": "8F",
    "pliiz-height": "90",
    "neo-6-cinema-dts-surround-sensation": "91",
    "neo-6-music-dts-surround-sensation": "92",
    "neural-digital-music": "93",
    "pliiz-height-thx-cinema": "94",
    "pliiz-height-thx-music": "95",
    "pliiz-height-thx-games": "96",
    "s2-cinema": "97",
    "s2-music": "98",
    "s2-games": "99",
    "neo-x-game": "9A",
    "plii-movie-audyssey-dsx": "A0",
    "plii-music-audyssey-dsx": "A1",
    "plii-game-audyssey-dsx": "A2",
    "neo-6-cinema-audyssey-dsx": "A3",
    "neo-6-music-audyssey-dsx": "A4",
    "neural-surround-audyssey-dsx": "A5",
    "neural-digital-music-audyssey-dsx": "A6",
    "dolby-ex-audyssey-dsx": "A7",
    "auto-surround": "FF",
}


def _migrate_names(
    kind: str, names: Mapping[str, str], codes: Mapping[str, str]
) -> dict[str, str]:
    """Replace the names of the old library with the codes of the protocol."""
    migrated: dict[str, str] = {}
    for name, label in names.items():
        if code := codes.get(name):
            migrated[code] = label
        else:
            _LOGGER.warning("The %s %s is no longer supported: removed", kind, name)
    return migrated


def migrate_options(data: Mapping[str, Any], options: Mapping[str, Any]) -> dict:
    """Convert the options of an entry created before version 2.0."""
    if OPTION_INPUT_SOURCES in options:
        # Entry created by the integration included in Home Assistant.
        return dict(options)

    old = {**data, **options}
    old_sources = old.get(OLD_OPTION_SOURCES) or {}
    sources = _migrate_names("source", old_sources, SOURCE_CODES)
    if label := old_sources.get("usb"):
        # The old name covered both ports.
        sources[USB_REAR] = f"{label} (rear)"

    return {
        OPTION_VOLUME_RESOLUTION: min(
            old.get(OLD_OPTION_RECEIVER_MAX_VOLUME, OPTION_VOLUME_RESOLUTION_DEFAULT),
            VOLUME_RESOLUTION_MAX,
        ),
        OPTION_MAX_VOLUME: float(old.get(OPTION_MAX_VOLUME, OPTION_MAX_VOLUME_DEFAULT)),
        OPTION_INPUT_SOURCES: sources,
        OPTION_LISTENING_MODES: _migrate_names(
            "sound mode", old.get(OLD_OPTION_SOUNDS_MODE) or {}, SOUND_MODE_CODES
        ),
    }
