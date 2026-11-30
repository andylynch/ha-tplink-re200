"""Diagnostics for the TP-Link RE200."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from . import RE200ConfigEntry

TO_REDACT = {CONF_HOST, CONF_PASSWORD, "mac", "ip", "bssid", "ssid", "name"}


def _redact_clients(data: dict[str, Any]) -> dict[str, Any]:
    data["clients"] = [async_redact_data(c, TO_REDACT) for c in data["clients"].values()]
    return data


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: RE200ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = _redact_clients(asdict(entry.runtime_data.coordinator.data))
    data["device"] = async_redact_data(data["device"], TO_REDACT)
    data["uplinks"] = {k: async_redact_data(v, TO_REDACT) for k, v in data["uplinks"].items()}
    data["extended_ssids"] = dict.fromkeys(data["extended_ssids"], "**REDACTED**")
    firmware = entry.runtime_data.firmware_coordinator.data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "data": data,
        "firmware": asdict(firmware) if firmware else None,
    }
