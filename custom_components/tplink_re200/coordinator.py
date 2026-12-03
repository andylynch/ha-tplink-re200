"""Data update coordinator for the TP-Link RE200."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING

from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import (
    FW_STATUS_NO_INTERNET,
    FirmwareCheck,
    RE200AuthError,
    RE200Client,
    RE200Data,
    RE200Error,
    RE200FirmwareCheckError,
    RE200SessionTakenError,
)
from .const import AUTH_FAILURE_LIMIT, DOMAIN, FIRMWARE_SCAN_INTERVAL, SCAN_INTERVAL

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from . import RE200ConfigEntry

_LOGGER = logging.getLogger(__name__)

# Consecutive wrong-password polls per entry id. Kept outside the coordinator so that
# setup retries, which build a new one, keep counting.
AUTH_FAILURES: HassKey[dict[str, int]] = HassKey(f"{DOMAIN}_auth_failures")


class RE200Coordinator(DataUpdateCoordinator[RE200Data]):
    """Polls the RE200 every five minutes."""

    config_entry: RE200ConfigEntry

    def __init__(
        self, hass: HomeAssistant, config_entry: RE200ConfigEntry, client: RE200Client
    ) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        failures = hass.data.setdefault(AUTH_FAILURES, {})
        entry_id = config_entry.entry_id
        self._failures = failures
        # Any successful login, from a poll or a user action, proves the password.
        client.on_login = lambda: failures.pop(entry_id, None)

    async def _async_update_data(self) -> RE200Data:
        entry_id = self.config_entry.entry_id
        try:
            data = await self.hass.async_add_executor_job(self.client.fetch)
        except RE200AuthError as err:
            count = self._failures.get(entry_id, 0) + 1
            if count >= AUTH_FAILURE_LIMIT:
                self._failures.pop(entry_id, None)
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN, translation_key="auth_failed"
                ) from err
            self._failures[entry_id] = count
            raise self._update_failed(err) from err
        except RE200SessionTakenError as err:
            self._failures.pop(entry_id, None)
            if self.data is None:
                raise self._update_failed(err) from err
            # Someone is using the app or web UI: keep the last readings.
            return self.data
        except RE200Error as err:
            self._failures.pop(entry_id, None)
            raise self._update_failed(err) from err
        self._failures.pop(entry_id, None)
        return data

    @staticmethod
    def _update_failed(err: RE200Error) -> UpdateFailed:
        return UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": str(err)},
        )


class RE200FirmwareCoordinator(DataUpdateCoordinator[FirmwareCheck]):
    """Asks the RE200 to check for new firmware once a week."""

    config_entry: RE200ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: RE200ConfigEntry,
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
        # Outcome of the latest check, successful or not, for the diagnostic sensors.
        self.last_checked: datetime | None = None
        self.last_result: str | None = None

    async def _async_update_data(self) -> FirmwareCheck:
        installed = self._main.data.device.sw_version if self._main.data else None
        self.last_checked = dt_util.utcnow()
        try:
            check = await self.hass.async_add_executor_job(self.client.check_firmware, installed)
        except RE200FirmwareCheckError as err:
            self.last_result = (
                "no_internet" if err.status == FW_STATUS_NO_INTERNET else "check_failed"
            )
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="firmware_check_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except RE200Error as err:
            # Includes a refused login: only polling asks the user for the password.
            self.last_result = "check_failed"
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="firmware_check_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self.last_result = "update_available" if check.update_available else "up_to_date"
        return check
