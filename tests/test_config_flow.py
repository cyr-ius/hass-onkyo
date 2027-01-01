"""Tests of the config and options flows."""

from collections.abc import AsyncGenerator
from unittest.mock import patch

import pytest
from aioonkyo import ReceiverInfo
from homeassistant.config_entries import SOURCE_SSDP, SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo
from pytest_homeassistant.common import MockConfigEntry

from custom_components.onkyo.const import DOMAIN

from .conftest import IDENTIFIER
from .fake_receiver import FakeReceiver

INTERVIEW = "custom_components.onkyo.receiver.aioonkyo.interview"
CHOICES = {
    "volume_resolution": 80,
    "max_volume": 60,
    "input_sources": ["24", "12"],
    "listening_modes": ["00"],
}


async def test_manual(hass: HomeAssistant, receiver: FakeReceiver) -> None:
    """The user enters an address, then chooses the sources and sound modes."""
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "manual"})

    with patch(INTERVIEW, side_effect=TimeoutError):
        result = await flow.async_configure(result["flow_id"], {"host": "127.0.0.2"})
    assert result["errors"] == {"base": "cannot_connect"}

    result = await flow.async_configure(result["flow_id"], {"host": "127.0.0.1"})
    assert result["step_id"] == "configure_receiver"
    result = await flow.async_configure(result["flow_id"], CHOICES)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == IDENTIFIER
    assert result["data"] == {"host": "127.0.0.1"}
    assert result["options"] == {
        "volume_resolution": 80,
        "max_volume": 60,
        "input_sources": {"24": "FM", "12": "TV"},
        "listening_modes": {"00": "STEREO"},
    }


async def test_discovery(hass: HomeAssistant, receiver: FakeReceiver) -> None:
    """The user picks one of the receivers found on the network."""

    async def discover(_address: str) -> AsyncGenerator[ReceiverInfo]:
        yield ReceiverInfo(
            host="127.0.0.1",
            ip="127.0.0.1",
            model_name="TX-RZ50",
            identifier=IDENTIFIER,
        )

    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    with (
        patch("custom_components.onkyo.receiver.aioonkyo.discover", discover),
        patch(
            "custom_components.onkyo.receiver.network"
            ".async_get_ipv4_broadcast_addresses",
            return_value=["255.255.255.255"],
        ),
    ):
        result = await flow.async_configure(
            result["flow_id"], {"next_step_id": "eiscp_discovery"}
        )
    result = await flow.async_configure(result["flow_id"], {"device": IDENTIFIER})
    assert result["step_id"] == "configure_receiver"
    assert result["description_placeholders"]["name"] == "TX-RZ50 (127.0.0.1)"


@pytest.mark.parametrize("configured", [False, True])
async def test_ssdp(
    hass: HomeAssistant,
    receiver: FakeReceiver,
    entry: MockConfigEntry,
    configured: bool,
) -> None:
    """A discovered receiver is offered, or its new address is saved."""
    if not configured:
        await hass.config_entries.async_remove(entry.entry_id)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_SSDP},
        data=SsdpServiceInfo(
            ssdp_usn="usn",
            ssdp_st="st",
            ssdp_location="http://127.0.0.5:8888/description.xml",
            upnp={},
        ),
    )
    if configured:
        assert result["reason"] == "already_configured"
        assert entry.data["host"] == "127.0.0.5"
    else:
        assert result["step_id"] == "configure_receiver"


async def test_reconfigure(
    hass: HomeAssistant, receiver: FakeReceiver, entry: MockConfigEntry
) -> None:
    """A new address keeps the options."""
    options = dict(entry.options)
    hass.config_entries.async_update_entry(entry, data={"host": "192.0.2.1"})
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {"host": "127.0.0.1"}
    assert entry.options == options


async def test_options(
    hass: HomeAssistant, receiver: FakeReceiver, entry: MockConfigEntry
) -> None:
    """Sources and sound modes are chosen, then renamed."""
    flow = hass.config_entries.options
    result = await flow.async_init(entry.entry_id)
    result = await flow.async_configure(
        result["flow_id"],
        {**CHOICES, "input_sources": ["24", "23"], "listening_modes": ["00", "11"]},
    )
    assert result["step_id"] == "names"

    names = {
        # The name chosen before is the default one.
        "input_sources": {"CD ··· TV/CD": "Radio"},
        "listening_modes": {"PURE AUDIO ··· PURE DIRECT": "Pure"},
    }
    result = await flow.async_configure(result["flow_id"], names)
    assert result["errors"] == {"base": "invalid_names"}

    names["input_sources"] = {"FM": "Radio", "CD ··· TV/CD": "Disc"}
    result = await flow.async_configure(result["flow_id"], names)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["input_sources"] == {"24": "Radio", "23": "Disc"}
    assert entry.options["listening_modes"] == {"00": "Two speakers", "11": "Pure"}


async def test_options_without_choice(
    hass: HomeAssistant, receiver: FakeReceiver, entry: MockConfigEntry
) -> None:
    """The choice of sources and sound modes is optional."""
    flow = hass.config_entries.options
    result = await flow.async_init(entry.entry_id)
    result = await flow.async_configure(
        result["flow_id"], {**CHOICES, "input_sources": [], "listening_modes": []}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["input_sources"] == {}
