"""Refused logins, reauthentication, polling and use of the single admin session."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.tplink_re200.api import (
    RE200AuthError,
    RE200Client,
    RE200ConnectionError,
    RE200LoginRefusedError,
    RE200SessionError,
)

from .test_api import _conn_err, _http_401

CLIENTS = "sensor.tp_link_re200_connected_clients"
LED = "switch.tp_link_re200_led"
RESTART = "button.tp_link_re200_restart"


def _reply(*lines: str):
    return _http_401("\r\n".join(lines))


BUSY = ("00007", "00000", "00000", "salt", "table")
LOCKED = ("00007", "00001", "00010", "salt", "table")


def _http_status(status: int):
    error = _http_401("")
    error.__cause__.response.status_code = status
    return error


class Clock:
    """A monotonic clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock():
    fake = Clock()
    with patch("custom_components.tplink_re200.api._monotonic", fake):
        yield fake


def _reauth_flows(hass):
    flows = hass.config_entries.flow.async_progress_by_handler("tplink_re200")
    return [f for f in flows if f["context"]["source"] == "reauth"]


async def _poll(hass, entry):
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


def _logins(fake_router) -> int:
    return sum(router.authorize_calls for router in fake_router.instances)


@pytest.mark.parametrize(
    "lines",
    [
        ("00007", "00006"),
        ("00007", "00003", "00001", "salt", "table", "00000"),
        ("00007", "00005", "00004"),
    ],
)
def test_wrong_password_replies(fake_router, lines):
    fake_router.authorize_errors = [_reply(*lines)]
    with pytest.raises(RE200AuthError):
        RE200Client("192.0.2.10", "pw").login()


@pytest.mark.parametrize(
    "lines",
    [
        BUSY,
        LOCKED,
        ("00007", "00002"),
        ("00007", "00003", "00000"),
        ("00007", "00003"),
        ("00007", "00005", "salt"),
        ("00007", "00004", "00001"),
        ("00007", "00099"),
        ("00006", "00006"),
        ("garbage",),
        (),
    ],
)
def test_other_refusals_are_temporary(fake_router, lines):
    fake_router.authorize_errors = [_reply(*lines)]
    with pytest.raises(RE200LoginRefusedError):
        RE200Client("192.0.2.10", "pw").login()


def test_refusal_message_keeps_codes_only(fake_router):
    fake_router.authorize_errors = [_reply("00007", "00000", "00000", "12345", "table")]
    with pytest.raises(RE200LoginRefusedError) as err:
        RE200Client("192.0.2.10", "pw").login()
    assert str(err.value) == "Login refused (codes: 00007 00000 00000)"


def test_lockout_pauses_logins(fake_router, clock):
    client = RE200Client("192.0.2.10", "pw")
    fake_router.authorize_errors = [_reply(*LOCKED)]
    with pytest.raises(RE200LoginRefusedError):
        client.fetch()
    clock.now += 599
    with pytest.raises(RE200LoginRefusedError, match="locked out"):
        client.fetch()
    with pytest.raises(RE200LoginRefusedError):
        client.set_led(False)
    assert _logins(fake_router) == 1
    clock.now += 1
    assert client.fetch().device.mac
    assert _logins(fake_router) == 2


def _logouts(fake_router) -> int:
    return sum(router.logout_calls for router in fake_router.instances)


def test_each_poll_has_its_own_session(fake_router):
    client = RE200Client("192.0.2.10", "pw")
    for number in (1, 2):
        assert client.fetch().device.mac
        assert (_logins(fake_router), _logouts(fake_router)) == (number, number)
    client.logout()  # nothing held, so nothing to close
    assert _logouts(fake_router) == 2


def test_firmware_check_has_its_own_session(fake_router):
    RE200Client("192.0.2.10", "pw").check_firmware()
    assert (_logins(fake_router), _logouts(fake_router)) == (1, 1)


@pytest.mark.parametrize("operation", ["fetch", "check_firmware"])
@pytest.mark.parametrize(
    "error",
    [_http_401(), _http_status(403), ValueError("Padding is incorrect.")],
    ids=["401", "403", "unreadable"],
)
def test_lost_session_is_not_taken_back(fake_router, operation, error):
    fake_router.post_errors = [error]
    with pytest.raises(RE200SessionError):
        getattr(RE200Client("192.0.2.10", "pw"), operation)()
    assert (_logins(fake_router), _logouts(fake_router)) == (1, 1)


def test_failed_poll_logs_out(fake_router):
    fake_router.post_errors = [_conn_err()]
    with pytest.raises(RE200ConnectionError):
        RE200Client("192.0.2.10", "pw").fetch()
    assert (_logins(fake_router), _logouts(fake_router)) == (1, 1)


def test_logout_failure_is_ignored(fake_router):
    client = RE200Client("192.0.2.10", "pw")
    with patch.object(fake_router, "logout", side_effect=_conn_err()):
        assert client.fetch().device.mac
    assert client.fetch().device.mac


def test_forbidden_login_is_a_connection_error(fake_router):
    fake_router.authorize_errors = [_http_status(403)]
    with pytest.raises(RE200ConnectionError):
        RE200Client("192.0.2.10", "pw").fetch()


@pytest.mark.parametrize("status", [401, 403])
def test_write_retries_a_lost_session(fake_router, status):
    client = RE200Client("192.0.2.10", "pw")
    fake_router.post_errors = [_http_status(status)]
    client.set_led(False)
    assert (_logins(fake_router), _logouts(fake_router)) == (2, 1)
    assert client.fetch().led_on is False


def test_reboot_does_not_log_out(fake_router):
    RE200Client("192.0.2.10", "pw").reboot()
    fake_router.reboot.assert_called_once_with()
    assert (_logins(fake_router), _logouts(fake_router)) == (1, 0)


async def test_poll_interval(hass, setup_entry, fake_router):
    coordinator = setup_entry.runtime_data.coordinator
    assert coordinator.update_interval == timedelta(minutes=5)
    fake_router.read_text = fake_router.read_text.replace("ip 192.0.2.62", "ip 192.0.2.63", 1)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5, seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert coordinator.data.device.ip == "192.0.2.63"


async def test_lost_session_keeps_readings(hass, setup_entry, fake_router):
    logins = _logins(fake_router)
    fake_router.challenges = 1
    await _poll(hass, setup_entry)
    assert hass.states.get(CLIENTS).state == "3"
    assert _logins(fake_router) == logins + 1
    fake_router.authorize_errors = [_conn_err()]
    await _poll(hass, setup_entry)
    assert hass.states.get(CLIENTS).state == STATE_UNAVAILABLE


async def test_switch_and_restart(hass, setup_entry, fake_router):
    await hass.services.async_call("switch", "turn_off", {"entity_id": LED}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(LED).state == STATE_OFF
    await hass.services.async_call("button", "press", {"entity_id": RESTART}, blocking=True)
    fake_router.reboot.assert_called_once_with()


async def test_firmware_refusal_does_not_start_reauth(hass, setup_entry, fake_router):
    for _ in range(4):
        fake_router.authorize_errors = [_http_401()]
        await setup_entry.runtime_data.firmware_coordinator.async_refresh()
        await hass.async_block_till_done()
    assert not _reauth_flows(hass)


async def _rejected_poll(hass, entry, fake_router):
    """Poll once with the password refused."""
    fake_router.authorize_errors = [_http_401()]
    await _poll(hass, entry)


async def test_single_rejection(hass, setup_entry, fake_router):
    await _rejected_poll(hass, setup_entry, fake_router)
    assert hass.states.get(CLIENTS).state == STATE_UNAVAILABLE
    assert not _reauth_flows(hass)
    await _poll(hass, setup_entry)
    assert hass.states.get(CLIENTS).state == "3"


async def test_three_rejections_start_reauth(hass, setup_entry, fake_router):
    for expected in (0, 0, 1):
        await _rejected_poll(hass, setup_entry, fake_router)
        assert len(_reauth_flows(hass)) == expected


@pytest.mark.parametrize("between", ["success", "busy", "write"])
async def test_rejection_count_resets(hass, setup_entry, fake_router, between):
    await _rejected_poll(hass, setup_entry, fake_router)
    await _rejected_poll(hass, setup_entry, fake_router)
    if between == "success":
        await _poll(hass, setup_entry)
    elif between == "busy":
        fake_router.authorize_errors = [_reply(*BUSY)]
        await _poll(hass, setup_entry)
    else:
        await hass.async_add_executor_job(setup_entry.runtime_data.client.set_led, False)
    await _rejected_poll(hass, setup_entry, fake_router)
    await _rejected_poll(hass, setup_entry, fake_router)
    assert not _reauth_flows(hass)


async def test_busy_never_starts_reauth(hass, setup_entry, fake_router):
    for _ in range(5):
        fake_router.authorize_errors = [_reply(*BUSY)]
        await _poll(hass, setup_entry)
    assert not _reauth_flows(hass)


async def test_wrong_password_at_startup(hass, mock_entry, fake_router):
    mock_entry.add_to_hass(hass)
    fake_router.authorize_errors = [_http_401(), _http_401(), _http_401()]
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    for _ in range(2):
        assert mock_entry.state is ConfigEntryState.SETUP_RETRY
        assert not _reauth_flows(hass)
        await hass.config_entries.async_reload(mock_entry.entry_id)
        await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.SETUP_ERROR
    assert len(_reauth_flows(hass)) == 1


async def test_write_refused_reports_failure(hass, setup_entry, fake_router):
    fake_router.authorize_errors = [_reply(*BUSY)]
    with pytest.raises(HomeAssistantError, match="Login refused"):
        await hass.services.async_call("switch", "turn_off", {"entity_id": LED}, blocking=True)
    assert not _reauth_flows(hass)
