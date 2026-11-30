"""Switches for the TP-Link RE200."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RE200ConfigEntry
from .api import RE200AuthError, RE200Client, RE200Data, RE200Error
from .const import DOMAIN
from .coordinator import RE200Coordinator
from .entity import RE200Entity


@dataclass(frozen=True, kw_only=True)
class RE200SwitchDescription(SwitchEntityDescription):
    """Describes an RE200 switch."""

    value_fn: Callable[[RE200Data], bool | None]
    set_fn: Callable[[RE200Client, bool], None]
    icon_on: str
    icon_off: str


def _extended(band: str) -> RE200SwitchDescription:
    return RE200SwitchDescription(
        key=f"extended_wifi_{band}",
        translation_key=f"extended_wifi_{band}",
        entity_category=EntityCategory.CONFIG,
        icon_on="mdi:wifi",
        icon_off="mdi:wifi-off",
        value_fn=lambda d: d.extended_enabled.get(band),
        set_fn=lambda c, on: c.set_extended_wifi(band, on),
    )


SWITCHES: tuple[RE200SwitchDescription, ...] = (
    RE200SwitchDescription(
        key="led",
        translation_key="led",
        entity_category=EntityCategory.CONFIG,
        icon_on="mdi:led-on",
        icon_off="mdi:led-off",
        value_fn=lambda d: d.led_on,
        set_fn=lambda c, on: c.set_led(on),
    ),
    _extended("2g"),
    _extended("5g"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RE200ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up switches."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        RE200Switch(coordinator, entry.runtime_data.client, d)
        for d in SWITCHES
        if d.value_fn(coordinator.data) is not None
    )


class RE200Switch(RE200Entity, SwitchEntity):
    """An RE200 setting that can be switched on and off."""

    entity_description: RE200SwitchDescription

    def __init__(
        self,
        coordinator: RE200Coordinator,
        client: RE200Client,
        description: RE200SwitchDescription,
    ) -> None:
        """Initialise the switch."""
        super().__init__(coordinator)
        self.entity_description = description
        self._client = client
        self._attr_unique_id = f"{coordinator.data.device.mac}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def icon(self) -> str:
        """Return the icon for the current state."""
        d = self.entity_description
        return d.icon_on if self.is_on else d.icon_off

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the setting on."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the setting off."""
        await self._async_set(False)

    async def _async_set(self, on: bool) -> None:
        await async_write(self.hass, self.coordinator, self.entity_description.set_fn, on)
        await self.coordinator.async_refresh()


async def async_write(
    hass: HomeAssistant, coordinator: RE200Coordinator, func: Callable[..., None], *args: Any
) -> None:
    """Run a blocking client write; turn failures into HomeAssistantError."""
    try:
        await hass.async_add_executor_job(func, coordinator.client, *args)
    except RE200Error as err:
        if isinstance(err, RE200AuthError):
            coordinator.config_entry.async_start_reauth(hass)
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="write_failed",
            translation_placeholders={"error": str(err)},
        ) from err
