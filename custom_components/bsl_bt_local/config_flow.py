"""Config flow for BSL-BT Local."""

from __future__ import annotations

import logging
import re
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode

from .bluetooth import (
    BSLBluetoothError,
    BSLConnectionError,
    BSLDeviceNotFound,
    BSLNotSupported,
    async_validate_device,
    is_supported_service_info,
    normalize_address,
)
from .const import (
    CONF_ADDRESS,
    CONF_NAME,
    CONF_POLL_INTERVAL,
    CONF_UPDATE_MODE,
    DEFAULT_NAME,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    MODE_ACTIVE,
    MODE_PASSIVE,
    POLL_INTERVALS,
)

_LOGGER = logging.getLogger(__name__)

ADDRESS_RE = re.compile(
    r"^(?:[0-9A-F]{2}:){5}[0-9A-F]{2}$"
    r"|^[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}$"
)


class BSLBTConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for a BSL battery logger."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Configure each logger independently, including on HA 2024.8."""
        return BSLOptionsFlow(dict(config_entry.options))

    def __init__(self) -> None:
        super().__init__()
        self._discovered: dict[str, BluetoothServiceInfoBleak] = {}
        self._discovery_info: BluetoothServiceInfoBleak | None = None

    async def async_step_bluetooth(
        self,
        discovery_info: BluetoothServiceInfoBleak,
    ) -> ConfigFlowResult:
        """Handle Bluetooth discovery."""
        if not is_supported_service_info(discovery_info):
            return self.async_abort(reason="not_supported")

        address = normalize_address(discovery_info.address)
        name = discovery_info.name or self._default_name(address)
        self.context["title_placeholders"] = {"name": name}

        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()

        self._discovery_info = discovery_info
        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": name, "address": address},
        )

    async def async_step_bluetooth_confirm(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Confirm adding a discovered logger."""
        discovery_info = self._discovery_info
        if discovery_info is None:
            return self.async_abort(reason="unknown")

        address = normalize_address(discovery_info.address)
        name = discovery_info.name or self._default_name(address)

        if user_input is not None:
            error = await self._async_validate(address, name)
            if error is not None:
                return self.async_show_form(
                    step_id="bluetooth_confirm",
                    description_placeholders={"name": name, "address": address},
                    errors={"base": error},
                )
            return self.async_create_entry(
                title=name,
                data={CONF_ADDRESS: address},
            )

        return self.async_show_form(
            step_id="bluetooth_confirm",
            description_placeholders={"name": name, "address": address},
        )

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle manual setup."""
        self._refresh_discovered()
        if not self._discovered:
            return await self.async_step_manual()

        return self.async_show_menu(
            step_id="user",
            menu_options=["select_device", "manual"],
        )

    async def async_step_select_device(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Let the user pick a discovered Bluetooth device."""
        self._refresh_discovered()

        if user_input is not None:
            address = normalize_address(user_input[CONF_ADDRESS])
            info = self._discovered.get(address)
            name = (info.name if info else None) or self._default_name(address)
            return await self._async_finish(address, name, "select_device")

        choices = {
            address: f"{info.name or 'Unknown device'} ({address})"
            for address, info in self._discovered.items()
        }
        if not choices:
            return self.async_abort(reason="no_devices_found")

        return self.async_show_form(
            step_id="select_device",
            data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(choices)}),
        )

    async def async_step_manual(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Enter a Bluetooth address manually."""
        if user_input is not None:
            address = normalize_address(str(user_input[CONF_ADDRESS]))
            if not ADDRESS_RE.fullmatch(address):
                return self.async_show_form(
                    step_id="manual",
                    data_schema=self._manual_schema(),
                    errors={"base": "invalid_address"},
                )
            name = str(user_input.get(CONF_NAME) or "").strip()
            if not name:
                name = self._default_name(address)
            return await self._async_finish(address, name, "manual")

        return self.async_show_form(
            step_id="manual",
            data_schema=self._manual_schema(),
        )

    async def _async_finish(
        self,
        address: str,
        name: str,
        step_id: str,
    ) -> ConfigFlowResult:
        await self.async_set_unique_id(address)
        self._abort_if_unique_id_configured()

        error = await self._async_validate(address, name)
        if error is not None:
            if step_id == "manual":
                schema = self._manual_schema()
            else:
                self._refresh_discovered()
                choices = {
                    addr: f"{info.name or 'Unknown device'} ({addr})"
                    for addr, info in self._discovered.items()
                }
                if not choices:
                    return self.async_show_form(
                        step_id="manual",
                        data_schema=self._manual_schema(),
                        errors={"base": error},
                    )
                schema = vol.Schema({vol.Required(CONF_ADDRESS): vol.In(choices)})
            return self.async_show_form(
                step_id=step_id,
                data_schema=schema,
                errors={"base": error},
            )

        return self.async_create_entry(
            title=name,
            data={CONF_ADDRESS: address},
        )

    async def _async_validate(self, address: str, name: str) -> str | None:
        try:
            await async_validate_device(self.hass, address, name)
        except (BSLDeviceNotFound, BSLConnectionError):
            return "cannot_connect"
        except BSLNotSupported:
            return "not_supported"
        except BSLBluetoothError:
            return "cannot_connect"
        except Exception:
            _LOGGER.exception("Unexpected error validating BSL device %s", address)
            return "unknown"
        return None

    def _refresh_discovered(self) -> None:
        configured = {
            entry.unique_id
            for entry in self._async_current_entries()
            if entry.unique_id is not None
        }
        discovered: dict[str, BluetoothServiceInfoBleak] = {}
        for info in async_discovered_service_info(self.hass, connectable=True):
            address = normalize_address(info.address)
            if address in configured:
                continue
            discovered[address] = info
        self._discovered = dict(
            sorted(
                discovered.items(),
                key=lambda item: (item[1].name or item[0]).lower(),
            )
        )

    def _manual_schema(self) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_ADDRESS): str,
                vol.Optional(CONF_NAME): str,
            }
        )

    @staticmethod
    def _default_name(address: str) -> str:
        return f"{DEFAULT_NAME} {address[-5:]}"


class BSLOptionsFlow(OptionsFlow):
    """Offer an interval only when the user opts into sending requests."""

    def __init__(self, options: dict[str, Any]) -> None:
        super().__init__()
        self._saved = options

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if user_input[CONF_UPDATE_MODE] == MODE_ACTIVE:
                return await self.async_step_interval()
            return self.async_create_entry(
                title="", data={**self._saved, CONF_UPDATE_MODE: MODE_PASSIVE}
            )

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_UPDATE_MODE, default=self._saved.get(CONF_UPDATE_MODE, MODE_PASSIVE)
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[MODE_PASSIVE, MODE_ACTIVE],
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key=CONF_UPDATE_MODE,
                        )
                    ),
                }
            ),
        )

    async def async_step_interval(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    **self._saved,
                    CONF_UPDATE_MODE: MODE_ACTIVE,
                    CONF_POLL_INTERVAL: int(user_input[CONF_POLL_INTERVAL]),
                },
            )

        interval = self._saved.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
        return self.async_show_form(
            step_id="interval",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_POLL_INTERVAL, default=str(interval)): SelectSelector(
                        SelectSelectorConfig(
                            options=[str(seconds) for seconds in POLL_INTERVALS],
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key=CONF_POLL_INTERVAL,
                        )
                    ),
                }
            ),
        )
