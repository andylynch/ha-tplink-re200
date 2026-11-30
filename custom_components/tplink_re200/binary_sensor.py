"""Binary sensors for the TP-Link RE200."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RE200ConfigEntry
from .api import RE200Data
from .coordinator import RE200Coordinator
from .entity import RE200Entity


@dataclass(frozen=True, kw_only=True)
class RE200BinarySensorDescription(BinarySensorEntityDescription):
    """Describes an RE200 binary sensor."""

    value_fn: Callable[[RE200Data], bool | None]


BINARY_SENSORS: tuple[RE200BinarySensorDescription, ...] = (
    RE200BinarySensorDescription(
        key="gateway_link",
        translation_key="gateway_link",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda d: d.gateway_link,
    ),
    RE200BinarySensorDescription(
        key="uplink_2g",
        translation_key="uplink_2g",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda d: d.uplinks["2g"].signal > 0,
    ),
    RE200BinarySensorDescription(
        key="uplink_5g",
        translation_key="uplink_5g",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=lambda d: d.uplinks["5g"].signal > 0,
    ),
    RE200BinarySensorDescription(
        key="internet",
        translation_key="internet",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.internet,
    ),
)


PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RE200ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(RE200BinarySensor(coordinator, d) for d in BINARY_SENSORS)


class RE200BinarySensor(RE200Entity, BinarySensorEntity):
    """An RE200 binary sensor."""

    entity_description: RE200BinarySensorDescription

    def __init__(
        self, coordinator: RE200Coordinator, description: RE200BinarySensorDescription
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.data.device.mac}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.entity_description.value_fn(self.coordinator.data)
