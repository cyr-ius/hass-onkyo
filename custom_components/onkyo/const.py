"""Constants for the Onkyo integration."""

from aioonkyo import HDMIOutputParam, InputSourceParam, ListeningModeParam, Zone
from homeassistant.const import Platform

DOMAIN = "onkyo"

PLATFORMS = [
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SWITCH,
]

DEVICE_INTERVIEW_TIMEOUT = 5
DEVICE_DISCOVERY_TIMEOUT = 5

# The receiver answers "not available" to most queries while it starts.
POWER_ON_QUERY_DELAY = 4

# Number of volume steps of the receiver. Usual values: 50, 80, 100 and 200.
OPTION_VOLUME_RESOLUTION = "volume_resolution"
OPTION_VOLUME_RESOLUTION_DEFAULT = 80
VOLUME_RESOLUTION_MAX = 200

OPTION_MAX_VOLUME = "max_volume"
OPTION_MAX_VOLUME_DEFAULT = 100.0

OPTION_INPUT_SOURCES = "input_sources"
OPTION_LISTENING_MODES = "listening_modes"

InputSource = InputSourceParam
ListeningMode = ListeningModeParam
HDMIOutput = HDMIOutputParam

ZONES = (Zone.MAIN, Zone.ZONE2, Zone.ZONE3, Zone.ZONE4)

HDMI_OUTPUT_NAMES = {
    HDMIOutput.ANALOG: "no,analog",
    HDMIOutput.MAIN: "yes,out",
    HDMIOutput.SUB: "out-sub,sub,hdbaset",
    HDMIOutput.BOTH: "both,sub",
    HDMIOutput.BOTH_MAIN: "both",
    HDMIOutput.BOTH_SUB: "both",
}

# Codes of the values accepted by the select_hdmi_output service.
HDMI_OUTPUT_CODES = {
    "no": "00",
    "analog": "00",
    "yes": "01",
    "out": "01",
    "out-sub": "02",
    "hdbaset": "02",
    "sub": "03",
    "both": "05",
    "up": "UP",
}
