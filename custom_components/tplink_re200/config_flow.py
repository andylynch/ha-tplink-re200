"""Config flow for the TP-Link RE200."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from .api import RE200AuthError, RE200Client, RE200Data, RE200Error, probe_model
from .const import DEFAULT_HOST, DOMAIN

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _validate(host: str, password: str) -> RE200Data:
    """Log in and fetch once (blocking)."""
    client = RE200Client(host, password)
    try:
        client.login()
        return client.fetch()
    finally:
        try:
            client.logout()
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Logout after validation failed", exc_info=True)


class RE200ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for the RE200."""

    VERSION = 1

    _discovered_host: str | None = None

    async def _try(self, host: str, password: str) -> tuple[RE200Data | None, str | None]:
        try:
            data = await self.hass.async_add_executor_job(_validate, host, password)
        except RE200AuthError:
            return None, "invalid_auth"
        except RE200Error:
            return None, "cannot_connect"
        except Exception:
            _LOGGER.exception("Unexpected exception during validation")
            return None, "unknown"
        return data, None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        host = DEFAULT_HOST
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            data, error = await self._try(host, user_input[CONF_PASSWORD])
            if error or data is None:
                errors["base"] = error or "unknown"
            else:
                await self.async_set_unique_id(data.device.mac)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(
                    title=f"RE200 ({host})",
                    data={CONF_HOST: host, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=host): str,
                    vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
                }
            ),
            errors=errors,
        )

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """Handle DHCP discovery."""
        await self.async_set_unique_id(format_mac(discovery_info.macaddress))
        self._abort_if_unique_id_configured(updates={CONF_HOST: discovery_info.ip})

        model = await self.hass.async_add_executor_job(probe_model, discovery_info.ip)
        if not isinstance(model, str) or not model.upper().startswith("RE200"):
            return self.async_abort(reason="not_re200")

        self._discovered_host = discovery_info.ip
        self.context["title_placeholders"] = {"name": f"RE200 ({discovery_info.ip})"}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the password of a discovered RE200."""
        host = self._discovered_host
        if host is None:
            return self.async_abort(reason="not_re200")
        errors: dict[str, str] = {}
        if user_input is not None:
            data, error = await self._try(host, user_input[CONF_PASSWORD])
            if error or data is None:
                errors["base"] = error or "unknown"
            else:
                await self.async_set_unique_id(data.device.mac, raise_on_progress=False)
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(
                    title=f"RE200 ({host})",
                    data={CONF_HOST: host, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )

        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"host": host},
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new password."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            _data, error = await self._try(entry.data[CONF_HOST], user_input[CONF_PASSWORD])
            if error:
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the host of the RE200 (it keeps its password and identity)."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        host = entry.data[CONF_HOST]
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            data, error = await self._try(host, entry.data[CONF_PASSWORD])
            if error or data is None:
                errors["base"] = error or "unknown"
            else:
                # The new host must be the same extender.
                await self.async_set_unique_id(data.device.mac)
                self._abort_if_unique_id_mismatch()
                # Only retitle entries still carrying the default title.
                title = (
                    f"RE200 ({host})"
                    if entry.title == f"RE200 ({entry.data[CONF_HOST]})"
                    else entry.title
                )
                return self.async_update_reload_and_abort(
                    entry, title=title, data_updates={CONF_HOST: host}
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema({vol.Required(CONF_HOST, default=host): str}),
            errors=errors,
        )
