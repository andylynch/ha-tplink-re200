"""Data update coordinator for the TP-Link RE200."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import FirmwareCheck, RE200AuthError, RE200Client, RE200Data, RE200Error
from .const import DOMAIN, FIRMWARE_SCAN_INTERVAL, SCAN_INTERVAL

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


class RE200Coordinator(DataUpdateCoordinator[RE200Data]):
    """Polls the RE200 every minute."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry, client: RE200Client) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> RE200Data:
        try:
            return await self.hass.async_add_executor_job(self.client.fetch)
        except RE200AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except RE200Error as err:
            raise UpdateFailed(f"Error communicating with RE200: {err}") from err


class RE200FirmwareCoordinator(DataUpdateCoordinator[FirmwareCheck]):
    """Asks the RE200 to check for new firmware once a week."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        client: RE200Client,
        main: RE200Coordinator,
    ) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} firmware",
            update_interval=FIRMWARE_SCAN_INTERVAL,
        )
        self.client = client
        self._main = main

    async def _async_update_data(self) -> FirmwareCheck:
        installed = self._main.data.device.sw_version if self._main.data else None
        try:
            return await self.hass.async_add_executor_job(self.client.check_firmware, installed)
        except RE200AuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except RE200Error as err:
            raise UpdateFailed(f"Error checking RE200 firmware: {err}") from err
