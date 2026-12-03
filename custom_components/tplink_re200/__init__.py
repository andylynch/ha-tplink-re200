"""The TP-Link RE200 integration."""

from __future__ import annotations

import contextlib
import logging
from dataclasses import dataclass
from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_time_interval

from .api import RE200Client
from .const import DOMAIN, KEEP_ALIVE_INTERVAL
from .coordinator import RE200Coordinator, RE200FirmwareCoordinator
from .entity import device_url

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DEVICE_TRACKER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.UPDATE,
]


@dataclass
class RE200RuntimeData:
    """Objects shared by the platforms of one entry."""

    client: RE200Client
    coordinator: RE200Coordinator
    firmware_coordinator: RE200FirmwareCoordinator


type RE200ConfigEntry = ConfigEntry[RE200RuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: RE200ConfigEntry) -> bool:
    """Set up the integration from a config entry."""
    client = RE200Client(entry.data[CONF_HOST], entry.data[CONF_PASSWORD])
    coordinator = RE200Coordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    firmware_coordinator = RE200FirmwareCoordinator(hass, entry, client, coordinator)
    entry.runtime_data = RE200RuntimeData(client, coordinator, firmware_coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def _sync_device_address() -> None:
        """Keep the device card's Visit link current if the RE200's address changes."""
        if not coordinator.data:
            return
        registry = dr.async_get(hass)
        device = registry.async_get_device(identifiers={(DOMAIN, coordinator.data.device.mac)})
        url = device_url(coordinator)
        if device and device.configuration_url != url:
            registry.async_update_device(device.id, configuration_url=url)

    entry.async_on_unload(coordinator.async_add_listener(_sync_device_address))

    async def _keep_alive(_now: datetime) -> None:
        await hass.async_add_executor_job(client.keep_alive)

    entry.async_on_unload(
        async_track_time_interval(hass, _keep_alive, KEEP_ALIVE_INTERVAL, cancel_on_shutdown=True)
    )
    # Not awaited as part of setup: a cloud or no-internet failure must not fail the entry.
    entry.async_create_background_task(
        hass, firmware_coordinator.async_refresh(), f"{DOMAIN} first firmware check"
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RE200ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:

        def _logout() -> None:
            with contextlib.suppress(Exception):
                entry.runtime_data.client.logout()

        await hass.async_add_executor_job(_logout)
    return unloaded
