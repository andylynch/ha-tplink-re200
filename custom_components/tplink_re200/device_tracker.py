"""Device trackers for clients connected to the TP-Link RE200."""

from __future__ import annotations

from typing import Any

from homeassistant.components.device_tracker import ScannerEntity, SourceType
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import RE200ConfigEntry
from .api import Client
from .coordinator import RE200Coordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RE200ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up device trackers, adding new clients as they appear."""
    coordinator = entry.runtime_data.coordinator
    added: set[str] = set()

    @callback
    def _add_new() -> None:
        new = [mac for mac in coordinator.data.clients if mac not in added]
        if not new:
            return
        added.update(new)
        async_add_entities(RE200ClientTracker(coordinator, mac) for mac in new)

    _add_new()
    entry.async_on_unload(coordinator.async_add_listener(_add_new))


class RE200ClientTracker(CoordinatorEntity[RE200Coordinator], ScannerEntity):
    """A client seen by the extender.

    Disabled by default (ScannerEntity's default): most network clients are not worth
    tracking, so users enable the ones they want.
    """

    _attr_source_type = SourceType.ROUTER

    def __init__(self, coordinator: RE200Coordinator, mac: str) -> None:
        """Initialise the tracker."""
        super().__init__(coordinator)
        self._mac = mac
        self._attr_mac_address = mac
        self._last: Client | None = coordinator.data.clients.get(mac)
        # Link to (or create) the client's device by MAC, as HA 2026.11+ requires for
        # scanner trackers. Name it after the client, else HA names a new device after the
        # config entry. (HA 2026.10 ignores this: its ScannerEntity.device_info is final.)
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_NETWORK_MAC, mac)}, name=self.name
        )

    @property
    def _client(self) -> Client | None:
        client = self.coordinator.data.clients.get(self._mac)
        if client is not None:
            self._last = client
        return client

    @property
    def name(self) -> str:
        """Return the client name, or its MAC."""
        client = self._client or self._last
        return (client.name if client and client.name else None) or self._mac

    @property
    def ip_address(self) -> str | None:
        """Return the IP address."""
        client = self._client or self._last
        return client.ip if client else None

    @property
    def hostname(self) -> str | None:
        """Return the hostname."""
        client = self._client or self._last
        return client.name if client else None

    @property
    def is_connected(self) -> bool:
        """Return whether the client is online."""
        client = self._client
        return client is not None and client.online

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra attributes."""
        client = self._client or self._last
        return {"band": client.band if client else None, "via": "RE200"}
