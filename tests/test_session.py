"""Refused logins, reauthentication, polling and sharing the single admin session."""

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
    RE200SessionTakenError,
)

from .test_api import _conn_err, _http_401

CLIENTS = "sensor.tp_link_re200_connected_clients"
LED = "switch.tp_link_re200_led"
RESTART = "button.tp_link_re200_restart"


def _reply(*lines: str):
    return _http_401("\r\n".join(lines))


BUSY = ("00007", "00000", "00000", "salt", "table")
LOCKED = ("00007", "00001", "00010", "salt", "table")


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


@pytest.mark.parametrize(
    "error", [_http_401(), ValueError("Padding is incorrect.")], ids=["401", "unreadable"]
)
def test_taken_session_is_left_alone(fake_router, clock, error):
    client = RE200Client("192.0.2.10", "pw")
    client.fetch()
    fake_router.post_errors = [error]
    with pytest.raises(RE200SessionTakenError):
        client.fetch()
    clock.now += 200
    with pytest.raises(RE200SessionTakenError):
        client.fetch()
    with pytest.raises(RE200SessionTakenError):
        client.check_firmware()
    client.logout()
    assert _logins(fake_router) == 1
    # Not logged in, so there is no session of ours to close.
    assert fake_router.instances[0].logout_calls == 0
    clock.now += 95  # a poll running slightly early still logs in
    assert client.fetch().device.mac
    assert _logins(fake_router) == 2


def test_login_challenge_means_taken(fake_router, clock):
    client = RE200Client("192.0.2.10", "pw")
    client.fetch()
    fake_router.challenges = 1
    with pytest.raises(RE200SessionTakenError):
        client.fetch()
    assert _logins(fake_router) == 1


def test_network_error_starts_no_wait(fake_router, clock):
    client = RE200Client("192.0.2.10", "pw")
    client.fetch()
    fake_router.post_errors = [_conn_err()]
    fake_router.authorize_errors = [_conn_err()]
    with pytest.raises(RE200ConnectionError):
        client.fetch()
    assert client.fetch().device.mac


def test_user_action_ignores_wait(fake_router, clock):
    client = RE200Client("192.0.2.10", "pw")
    client.fetch()
    fake_router.challenges = 1
    with pytest.raises(RE200SessionTakenError):
        client.fetch()
    client.set_led(False)
    assert _logins(fake_router) == 2
    assert client.fetch().led_on is False


async def test_poll_interval(hass, setup_entry, fake_router):
    coordinator = setup_entry.runtime_data.coordinator
    assert coordinator.update_interval == timedelta(minutes=5)
    fake_router.read_text = fake_router.read_text.replace("ip 192.0.2.62", "ip 192.0.2.63", 1)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5, seconds=2))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert coordinator.data.device.ip == "192.0.2.63"


async def test_taken_session_keeps_readings(hass, setup_entry, fake_router, clock):
    logins = _logins(fake_router)
    fake_router.challenges = 1
    await _poll(hass, setup_entry)
    assert hass.states.get(CLIENTS).state == "3"
    assert _logins(fake_router) == logins
    clock.now += 300
    fake_router.authorize_errors = [_conn_err()]
    await _poll(hass, setup_entry)
    assert hass.states.get(CLIENTS).state == STATE_UNAVAILABLE


async def test_switch_and_restart_during_wait(hass, setup_entry, fake_router, clock):
    logins = _logins(fake_router)
    fake_router.challenges = 1
    await _poll(hass, setup_entry)
    await hass.services.async_call("switch", "turn_off", {"entity_id": LED}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(LED).state == STATE_OFF
    assert _logins(fake_router) == logins + 1
    fake_router.challenges = 1
    await _poll(hass, setup_entry)
    await hass.services.async_call("button", "press", {"entity_id": RESTART}, blocking=True)
    assert _logins(fake_router) == logins + 2
    fake_router.reboot.assert_called_once_with()


async def test_firmware_check_waits(hass, setup_entry, fake_router, clock):
    logins = _logins(fake_router)
    commands = fake_router.fw_commands
    fake_router.challenges = 1
    await _poll(hass, setup_entry)
    await setup_entry.runtime_data.firmware_coordinator.async_refresh()
    assert setup_entry.runtime_data.firmware_coordinator.last_result == "check_failed"
    assert fake_router.fw_commands == commands
    assert _logins(fake_router) == logins


async def test_firmware_refusal_does_not_start_reauth(hass, setup_entry, fake_router):
    for _ in range(4):
        fake_router.post_errors = [_conn_err()]
        fake_router.authorize_errors = [_http_401()]
        await setup_entry.runtime_data.firmware_coordinator.async_refresh()
        await hass.async_block_till_done()
    assert not _reauth_flows(hass)


async def _rejected_poll(hass, entry, fake_router):
    """Poll once with the password refused (logging out first so the poll logs in)."""
    entry.runtime_data.client.logout()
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
    setup_entry.runtime_data.client.logout()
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
    setup_entry.runtime_data.client.logout()
    fake_router.authorize_errors = [_reply(*BUSY)]
    with pytest.raises(HomeAssistantError, match="Login refused"):
        await hass.services.async_call("switch", "turn_off", {"entity_id": LED}, blocking=True)
    assert not _reauth_flows(hass)


def test_keep_alive_uses_session_without_logging_in(fake_router, clock):
    client = RE200Client("192.0.2.10", "pw")
    client.keep_alive()
    assert _logins(fake_router) == 0
    client.fetch()
    fake_router.post_errors = [_conn_err()]
    client.keep_alive()
    assert not fake_router.post_errors  # it did make a request
    assert client.fetch().device.mac  # and a network error started no wait
    assert _logins(fake_router) == 1


@pytest.mark.parametrize(
    "error", [_http_401(), ValueError("Padding is incorrect.")], ids=["401", "unreadable"]
)
def test_keep_alive_notices_taken_session(fake_router, clock, error):
    client = RE200Client("192.0.2.10", "pw")
    client.fetch()
    fake_router.post_errors = [error]
    client.keep_alive()
    # Waiting: neither the keep-alive nor a poll makes a request or logs in.
    fake_router.post_errors = [_conn_err()]
    client.keep_alive()
    assert len(fake_router.post_errors) == 1
    fake_router.post_errors = []
    clock.now += 200
    with pytest.raises(RE200SessionTakenError):
        client.fetch()
    assert _logins(fake_router) == 1
    clock.now += 100
    assert client.fetch().device.mac
    assert _logins(fake_router) == 2


async def test_keep_alive_timer(hass, setup_entry, fake_router):
    client = setup_entry.runtime_data.client
    with patch.object(client, "keep_alive") as keep_alive:
        now = dt_util.utcnow()
        async_fire_time_changed(hass, now + timedelta(seconds=61))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert keep_alive.call_count == 1
        assert await hass.config_entries.async_unload(setup_entry.entry_id)
        async_fire_time_changed(hass, now + timedelta(seconds=180))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert keep_alive.call_count == 1
