"""Base entity for the TP-Link RE200."""

from __future__ import annotations

from homeassistant.const import CONF_HOST
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import RE200Coordinator


def device_url(coordinator: RE200Coordinator) -> str:
    """Return the RE200's web UI address, preferring the IP it reports now."""
    ip = coordinator.data.device.ip if coordinator.data else None
    return f"http://{ip or coordinator.config_entry.data[CONF_HOST]}"


class RE200Entity(CoordinatorEntity[RE200Coordinator]):
    """Base class for RE200 entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RE200Coordinator) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        device = coordinator.data.device
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_NETWORK_MAC, device.mac)},
            identifiers={(DOMAIN, device.mac)},
            manufacturer="TP-Link",
            model="RE200",
            name="TP-Link RE200",
            hw_version=device.hw_version,
            sw_version=device.sw_version,
            # HA's device card has no IP line; model_id shows as "RE200 (<ip>)".
            model_id=device.ip,
            configuration_url=device_url(coordinator),
        )
