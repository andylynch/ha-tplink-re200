"""Switch, button and uplink-bands tests."""

from __future__ import annotations

import pytest
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.exceptions import HomeAssistantError

from .conftest import LOGIN_CHALLENGE
from .test_api import _conn_err, _http_401

LED = "switch.tp_link_re200_led"
EXT_2G = "switch.tp_link_re200_extended_wi_fi_2_4_ghz"
EXT_5G = "switch.tp_link_re200_extended_wi_fi_5_ghz"
RESTART = "button.tp_link_re200_restart"


async def _call(hass, domain, service, entity_id):
    await hass.services.async_call(domain, service, {"entity_id": entity_id}, blocking=True)
    await hass.async_block_till_done()


async def test_switch_states(hass, setup_entry):
    assert hass.states.get(LED).state == STATE_ON
    assert hass.states.get(EXT_2G).state == STATE_ON
    assert hass.states.get(EXT_5G).state == STATE_ON
    assert hass.states.get(LED).attributes["icon"] == "mdi:led-on"


async def test_led_off(hass, setup_entry, fake_router):
    await _call(hass, "switch", "turn_off", LED)
    assert fake_router.writes == [("id 112|1,0,0\r\nenable 0\r\n", 1)]
    assert hass.states.get(LED).state == STATE_OFF
    assert hass.states.get(LED).attributes["icon"] == "mdi:led-off"
    await _call(hass, "switch", "turn_on", LED)
    assert fake_router.writes[-1] == ("id 112|1,0,0\r\nenable 1\r\n", 1)
    assert hass.states.get(LED).state == STATE_ON


async def test_extended_5g_off(hass, setup_entry, fake_router):
    await _call(hass, "switch", "turn_off", EXT_5G)
    assert fake_router.writes == [("id 33|2,1,0\r\nbEnable 0\r\n", 1)]
    assert hass.states.get(EXT_5G).state == STATE_OFF
    assert hass.states.get(EXT_2G).state == STATE_ON
    # bEnabled (a different flag in the same block) is left alone
    assert "bEnabled 1" in fake_router.read_text


async def test_extended_2g_off(hass, setup_entry, fake_router):
    await _call(hass, "switch", "turn_off", EXT_2G)
    assert fake_router.writes == [("id 33|1,1,0\r\nbEnable 0\r\n", 1)]
    assert hass.states.get(EXT_2G).state == STATE_OFF


async def test_restart_button(hass, setup_entry, fake_router):
    await _call(hass, "button", "press", RESTART)
    fake_router.reboot.assert_called_once_with()


async def test_write_relogs_in_on_challenge(hass, setup_entry, fake_router):
    router = fake_router.instances[0]
    logins = router.authorize_calls
    fake_router.challenges = 1
    await _call(hass, "switch", "turn_off", LED)
    assert router.authorize_calls == logins + 1
    assert fake_router.writes == [("id 112|1,0,0\r\nenable 0\r\n", 1)]
    assert hass.states.get(LED).state == STATE_OFF


async def test_write_failing_twice_raises(hass, setup_entry, fake_router):
    fake_router.challenges = 2
    with pytest.raises(HomeAssistantError, match="Could not change the setting"):
        await hass.services.async_call("switch", "turn_off", {"entity_id": LED}, blocking=True)
    assert fake_router.writes == []
    assert hass.states.get(LED).state == STATE_ON


async def test_write_connection_error(hass, setup_entry, fake_router):
    fake_router.post_errors = [_conn_err(), _conn_err()]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("switch", "turn_off", {"entity_id": LED}, blocking=True)


async def test_write_auth_error_starts_reauth(hass, setup_entry, fake_router):
    fake_router.post_errors = [_http_401()]
    fake_router.authorize_errors = [_http_401()]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("switch", "turn_off", {"entity_id": LED}, blocking=True)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler("tplink_re200")
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_restart_failure_raises(hass, setup_entry, fake_router):
    fake_router.reboot.side_effect = [_conn_err(), _conn_err()]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("button", "press", {"entity_id": RESTART}, blocking=True)


async def test_uplink_bands_sensor(hass, setup_entry):
    state = hass.states.get("sensor.tp_link_re200_uplink_bands")
    assert state.state == "both"
    assert state.attributes["high_speed_mode"] is False
    assert state.attributes["device_class"] == "enum"
    assert state.attributes["options"] == ["none", "band_2g", "band_5g", "both"]


async def test_no_new_blocks_no_switches(hass, mock_entry, fake_router):
    fake_router.read_text = fake_router.read_text.split("id 112|1,0,0")[0]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(LED) is None
    assert hass.states.get(EXT_5G).state == STATE_ON
    assert hass.states.get("sensor.tp_link_re200_uplink_bands").state == "unknown"
    assert hass.states.get(RESTART) is not None


def test_challenge_constant_is_a_challenge():
    assert LOGIN_CHALLENGE.startswith("00007\r\n")
