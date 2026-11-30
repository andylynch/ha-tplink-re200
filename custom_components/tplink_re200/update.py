"""Firmware update entity for the TP-Link RE200 (notification only, no install)."""

from __future__ import annotations

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RE200ConfigEntry
from .api import FirmwareCheck
from .coordinator import RE200Coordinator, RE200FirmwareCoordinator
from .entity import RE200Entity, device_url

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RE200ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the firmware update entity."""
    data = entry.runtime_data
    async_add_entities([RE200FirmwareUpdate(data.coordinator, data.firmware_coordinator)])


class RE200FirmwareUpdate(RE200Entity, UpdateEntity):
    """Reports whether newer RE200 firmware exists; install is done in the RE200 web UI."""

    _attr_translation_key = "firmware"
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_entity_category = EntityCategory.CONFIG
    _attr_supported_features = UpdateEntityFeature.RELEASE_NOTES

    def __init__(
        self, coordinator: RE200Coordinator, firmware_coordinator: RE200FirmwareCoordinator
    ) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        self._firmware_coordinator = firmware_coordinator
        self._attr_unique_id = f"{coordinator.data.device.mac}_firmware_update"

    async def async_added_to_hass(self) -> None:
        """Also listen to the firmware coordinator."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._firmware_coordinator.async_add_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()

    @property
    def _check(self) -> FirmwareCheck | None:
        return self._firmware_coordinator.data

    @property
    def installed_version(self) -> str | None:
        """Return the installed firmware version."""
        if self.coordinator.data:
            return self.coordinator.data.device.sw_version
        return self._check.installed if self._check else None

    @property
    def latest_version(self) -> str | None:
        """Return the latest version, unknown until a check has succeeded."""
        check = self._check
        if check is None:
            return None
        return check.latest if check.update_available else self.installed_version

    @property
    def release_url(self) -> str:
        """Link to the RE200's web UI, where the update is installed."""
        return device_url(self.coordinator)

    @property
    def release_summary(self) -> str | None:
        """Return TP-Link's announcement title."""
        check = self._check
        if check is None or not check.update_available or not check.title:
            return None
        return check.title[:255]

    async def async_release_notes(self) -> str | None:
        """Return the release notes."""
        check = self._check
        if check is None or not check.update_available:
            return None
        url = device_url(self.coordinator)
        parts = [
            f"**[Install on the RE200]({url})**: sign in and open "
            "Firmware Upgrade (under System Tools)."
        ]
        if check.release_date:
            parts.append(f"Release date: {check.release_date}")
        if check.release_notes:
            parts.append(check.release_notes)
        return "\n\n".join(parts)
