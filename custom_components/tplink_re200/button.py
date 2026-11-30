"""Buttons for the TP-Link RE200."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RE200ConfigEntry
from .coordinator import RE200Coordinator
from .entity import RE200Entity
from .switch import async_write

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RE200ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up buttons."""
    async_add_entities([RE200RestartButton(entry.runtime_data.coordinator)])


class RE200RestartButton(RE200Entity, ButtonEntity):
    """Restarts the RE200 (it is offline for about a minute)."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RE200Coordinator) -> None:
        """Initialise the button."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.data.device.mac}_restart"

    async def async_press(self) -> None:
        """Restart the extender."""
        await async_write(self.hass, self.coordinator, lambda client: client.reboot())
