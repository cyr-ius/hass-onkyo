"""Config flow for Onkyo."""

import logging
from collections.abc import Mapping
from typing import Any, override

import probatio
from aioonkyo import ReceiverInfo
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_DEVICE, CONF_HOST
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
)
from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo
from yarl import URL

from . import OnkyoConfigEntry
from .const import (
    DOMAIN,
    OPTION_INPUT_SOURCES,
    OPTION_LISTENING_MODES,
    OPTION_MAX_VOLUME,
    OPTION_MAX_VOLUME_DEFAULT,
    OPTION_VOLUME_RESOLUTION,
    OPTION_VOLUME_RESOLUTION_DEFAULT,
    VOLUME_RESOLUTION_MAX,
    InputSource,
    ListeningMode,
)
from .receiver import async_discover, async_interview
from .util import get_meaning

_LOGGER = logging.getLogger(__name__)

# Default names, by code of the protocol.
DEFAULT_NAMES: dict[str, dict[str, str]] = {
    OPTION_INPUT_SOURCES: {source.value: get_meaning(source) for source in InputSource},
    OPTION_LISTENING_MODES: dict(
        sorted(
            ((mode.value, get_meaning(mode)) for mode in ListeningMode),
            key=lambda item: item[1].casefold(),
        )
    ),
}


def _names_selector(option: str) -> SelectSelector:
    """Build the selector of the sources or listening modes."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=code, label=name)
                for code, name in DEFAULT_NAMES[option].items()
            ],
            multiple=True,
            mode=SelectSelectorMode.DROPDOWN,
        )
    )


HOST_SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): TextSelector()})
OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(OPTION_VOLUME_RESOLUTION): NumberSelector(
            NumberSelectorConfig(
                min=1, max=VOLUME_RESOLUTION_MAX, step=1, mode=NumberSelectorMode.BOX
            )
        ),
        probatio.Required(OPTION_MAX_VOLUME): NumberSelector(
            NumberSelectorConfig(min=1, max=100, mode=NumberSelectorMode.BOX)
        ),
        probatio.Required(OPTION_INPUT_SOURCES, default=list): _names_selector(
            OPTION_INPUT_SOURCES
        ),
        probatio.Required(OPTION_LISTENING_MODES, default=list): _names_selector(
            OPTION_LISTENING_MODES
        ),
    }
)


def _build_options(
    user_input: Mapping[str, Any], current: Mapping[str, Any]
) -> dict[str, Any]:
    """Convert the form to options, and keep the names already chosen."""
    return {
        OPTION_VOLUME_RESOLUTION: int(user_input[OPTION_VOLUME_RESOLUTION]),
        OPTION_MAX_VOLUME: user_input[OPTION_MAX_VOLUME],
        **{
            option: {
                code: current.get(option, {}).get(code, DEFAULT_NAMES[option][code])
                for code in user_input[option]
            }
            for option in DEFAULT_NAMES
        },
    }


class OnkyoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Onkyo config flow."""

    VERSION = 1
    MINOR_VERSION = 2

    _receiver_info: ReceiverInfo
    _discovered_infos: dict[str, ReceiverInfo]

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a flow initialized by the user."""
        return self.async_show_menu(
            step_id="user", menu_options=["eiscp_discovery", "manual"]
        )

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle manual device entry."""
        errors = {}
        suggested_values: Mapping[str, Any] | None = user_input

        if user_input is not None:
            host = user_input[CONF_HOST]
            try:
                info = await async_interview(host)
            except OSError as exc:
                _LOGGER.warning("No receiver found at %s: %r", host, exc)
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(info.identifier, raise_on_progress=False)
                if self.source == SOURCE_RECONFIGURE:
                    self._abort_if_unique_id_mismatch()
                    return self.async_update_reload_and_abort(
                        self._get_reconfigure_entry(), data={CONF_HOST: host}
                    )
                self._abort_if_unique_id_configured()
                self._receiver_info = info
                return await self.async_step_configure_receiver()
        elif self.source == SOURCE_RECONFIGURE:
            suggested_values = self._get_reconfigure_entry().data

        return self.async_show_form(
            step_id="manual",
            data_schema=self.add_suggested_values_to_schema(
                HOST_SCHEMA, suggested_values
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address of the receiver."""
        return await self.async_step_manual()

    async def async_step_eiscp_discovery(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start eiscp discovery and handle user device selection."""
        if user_input is not None:
            self._receiver_info = self._discovered_infos[user_input[CONF_DEVICE]]
            await self.async_set_unique_id(
                self._receiver_info.identifier, raise_on_progress=False
            )
            self._abort_if_unique_id_configured(
                updates={CONF_HOST: self._receiver_info.host}
            )
            return await self.async_step_configure_receiver()

        try:
            infos = await async_discover(self.hass)
        except OSError:
            _LOGGER.exception("Discovery failed")
            return self.async_abort(reason="unknown")

        current_unique_ids = self._async_current_ids(include_ignore=False)
        self._discovered_infos = {
            info.identifier: info
            for info in infos
            if info.identifier not in current_unique_ids
        }
        if not self._discovered_infos:
            return self.async_abort(reason="no_devices_found")

        return self.async_show_form(
            step_id="eiscp_discovery",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_DEVICE): probatio.In(
                        {
                            identifier: f"{info.model_name} ({info.host})"
                            for identifier, info in self._discovered_infos.items()
                        }
                    )
                }
            ),
        )

    @override
    async def async_step_ssdp(
        self, discovery_info: SsdpServiceInfo
    ) -> ConfigFlowResult:
        """Handle flow initialized by SSDP discovery."""
        host = URL(discovery_info.ssdp_location or "").host
        if host is None:
            return self.async_abort(reason="cannot_connect")
        self._async_abort_entries_match({CONF_HOST: host})

        try:
            info = await async_interview(host)
        except OSError as exc:
            _LOGGER.debug("No receiver found at %s: %r", host, exc)
            return self.async_abort(reason="cannot_connect")

        await self.async_set_unique_id(info.identifier)
        self._abort_if_unique_id_configured(updates={CONF_HOST: info.host})

        self._receiver_info = info
        self.context["title_placeholders"] = {
            "name": f"{info.model_name} ({info.host})"
        }
        return await self.async_step_configure_receiver()

    async def async_step_configure_receiver(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the volume, sources and listening modes of a new receiver."""
        info = self._receiver_info
        if user_input is not None:
            return self.async_create_entry(
                title=info.model_name,
                data={CONF_HOST: info.host},
                options=_build_options(user_input, {}),
            )

        return self.async_show_form(
            step_id="configure_receiver",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA,
                {
                    OPTION_VOLUME_RESOLUTION: OPTION_VOLUME_RESOLUTION_DEFAULT,
                    OPTION_MAX_VOLUME: OPTION_MAX_VOLUME_DEFAULT,
                },
            ),
            description_placeholders={"name": f"{info.model_name} ({info.host})"},
        )

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: OnkyoConfigEntry) -> OptionsFlowWithReload:
        """Return the options flow."""
        return OnkyoOptionsFlowHandler()


class OnkyoOptionsFlowHandler(OptionsFlowWithReload):
    """Handle an options flow for Onkyo."""

    _options: dict[str, Any]

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the volume, sources and listening modes."""
        current = self.config_entry.options

        if user_input is not None:
            self._options = _build_options(user_input, current)
            if any(self._options[option] for option in DEFAULT_NAMES):
                return await self.async_step_names()
            return self.async_create_entry(data=self._options)

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA,
                {
                    **current,
                    **{
                        option: list(current.get(option, {}))
                        for option in DEFAULT_NAMES
                    },
                },
            ),
        )

    async def async_step_names(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Rename the selected sources and listening modes."""
        errors = {}
        if user_input is not None:
            # The fields of the form are the default names.
            for option, defaults in DEFAULT_NAMES.items():
                names = {
                    code: user_input[option][defaults[code]].strip()
                    for code in self._options[option]
                }
                self._options[option] = names
                # Home Assistant selects a source or a mode by its name.
                if "" in names.values() or len(set(names.values())) != len(names):
                    errors["base"] = "invalid_names"
            if not errors:
                return self.async_create_entry(data=self._options)

        return self.async_show_form(
            step_id="names",
            data_schema=probatio.Schema(
                {
                    probatio.Required(option): section(
                        probatio.Schema(
                            {
                                probatio.Required(
                                    defaults[code], default=name
                                ): TextSelector()
                                for code, name in self._options[option].items()
                            }
                        )
                    )
                    for option, defaults in DEFAULT_NAMES.items()
                    if self._options[option]
                }
            ),
            errors=errors,
        )
