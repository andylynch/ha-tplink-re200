"""Sensors for the TP-Link RE200."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RE200ConfigEntry
from .api import RE200Data
from .coordinator import RE200Coordinator
from .entity import RE200Entity


@dataclass(frozen=True, kw_only=True)
class RE200SensorDescription(SensorEntityDescription):
    """Describes an RE200 sensor."""

    value_fn: Callable[[RE200Data], str | int | None]
    attrs_fn: Callable[[RE200Data], dict[str, Any]] | None = None


def _clients_attrs(data: RE200Data) -> dict[str, Any]:
    """List the online clients (excluded from the recorder: it changes and is large)."""
    online = sorted(
        (c for c in data.clients.values() if c.online),
        key=lambda c: ((c.name or "").lower(), c.mac),
    )
    return {"clients": [{"mac": c.mac, "name": c.name, "ip": c.ip, "band": c.band} for c in online]}


def _uplink_attrs(band: str) -> Callable[[RE200Data], dict[str, Any]]:
    return lambda d: {"ssid": d.uplinks[band].ssid, "bssid": d.uplinks[band].bssid}


def _band_sensors(band: str) -> tuple[RE200SensorDescription, ...]:
    return (
        RE200SensorDescription(
            key=f"uplink_signal_{band}",
            translation_key=f"uplink_signal_{band}",
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d: d.uplinks[band].signal,
            attrs_fn=_uplink_attrs(band),
        ),
        RE200SensorDescription(
            key=f"uplink_bars_{band}",
            translation_key=f"uplink_bars_{band}",
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=lambda d: d.uplinks[band].signal_bars,
        ),
        RE200SensorDescription(
            key=f"channel_{band}",
            translation_key=f"channel_{band}",
            entity_category=EntityCategory.DIAGNOSTIC,
            value_fn=lambda d: d.uplinks[band].channel,
        ),
    )


UPLINK_BAND_STATES = {
    "none": "none",
    "2.4 GHz": "band_2g",
    "5 GHz": "band_5g",
    "both": "both",
}


SENSORS: tuple[RE200SensorDescription, ...] = (
    *_band_sensors("2g"),
    *_band_sensors("5g"),
    RE200SensorDescription(
        key="uplink_bands",
        translation_key="uplink_bands",
        device_class=SensorDeviceClass.ENUM,
        options=list(UPLINK_BAND_STATES.values()),
        value_fn=lambda d: UPLINK_BAND_STATES.get(d.uplink_bands) if d.uplink_bands else None,
        attrs_fn=lambda d: {"high_speed_mode": d.high_speed_mode},
    ),
    RE200SensorDescription(
        key="connected_clients",
        translation_key="connected_clients",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: sum(1 for c in d.clients.values() if c.online),
        attrs_fn=_clients_attrs,
    ),
    RE200SensorDescription(
        key="firmware",
        translation_key="firmware_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.device.sw_version,
    ),
    RE200SensorDescription(
        key="ip_address",
        translation_key="ip_address",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.device.ip,
    ),
)


PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RE200ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(RE200Sensor(coordinator, d) for d in SENSORS)


class RE200Sensor(RE200Entity, SensorEntity):
    """An RE200 sensor."""

    entity_description: RE200SensorDescription
    # The client list changes constantly and is large: keep it out of the database.
    _unrecorded_attributes = frozenset({"clients"})

    def __init__(self, coordinator: RE200Coordinator, description: RE200SensorDescription) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.data.device.mac}_{description.key}"

    @property
    def native_value(self) -> str | int | None:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        if fn := self.entity_description.attrs_fn:
            return fn(self.coordinator.data)
        return None
