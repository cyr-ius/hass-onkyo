"""Onkyo services."""

import probatio
from homeassistant.components.media_player import DOMAIN as MEDIA_PLAYER_DOMAIN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import service

from .const import DOMAIN, HDMI_OUTPUT_CODES

ATTR_HDMI_OUTPUT = "hdmi_output"
SERVICE_SELECT_HDMI_OUTPUT = "select_hdmi_output"


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register Onkyo services."""
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_SELECT_HDMI_OUTPUT,
        entity_domain=MEDIA_PLAYER_DOMAIN,
        schema={
            probatio.Required(ATTR_HDMI_OUTPUT): probatio.In(list(HDMI_OUTPUT_CODES))
        },
        func="async_select_output",
    )
