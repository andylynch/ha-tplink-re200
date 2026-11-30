"""Integration setup, entity and update tests."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.helpers import entity_registry as er

from .conftest import MAC
from .test_api import _http_401


def _state(hass, entity_id):
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state


async def test_sensors(hass, setup_entry):
    assert setup_entry.state is ConfigEntryState.LOADED
    assert _state(hass, "binary_sensor.tp_link_re200_gateway_link").state == STATE_ON
    assert _state(hass, "binary_sensor.tp_link_re200_uplink_5_ghz").state == STATE_ON
    sig = _state(hass, "sensor.tp_link_re200_uplink_signal_2_4_ghz")
    assert sig.state == "39"
    assert sig.attributes["ssid"] == "Example Net"
    assert _state(hass, "sensor.tp_link_re200_uplink_signal_bars_5_ghz").state == "4"
    assert _state(hass, "sensor.tp_link_re200_connected_clients").state == "3"
    assert (
        _state(hass, "sensor.tp_link_re200_firmware_version").state
        == "1.0.23 Build 230418 Rel.60395n"
    )
    assert _state(hass, "sensor.tp_link_re200_channel_5_ghz").state == "116"
    assert _state(hass, "sensor.tp_link_re200_ip_address").state == "192.0.2.62"


async def test_device_registry(hass, setup_entry):
    from homeassistant.helpers import device_registry as dr

    device = dr.async_get(hass).async_get_device_by_identifier(
        ("tplink_re200", MAC), setup_entry.entry_id
    )
    assert device is not None
    assert device.manufacturer == "TP-Link"
    assert device.hw_version == "RE200 5.0"
    assert device.configuration_url == "http://192.0.2.10"


async def test_trackers_home(hass, setup_entry):
    states = hass.states.async_all("device_tracker")
    assert len(states) == 3
    assert all(s.state == "home" for s in states)
    laptop = _state(hass, "device_tracker.laptop")
    assert laptop.attributes["ip"] == "192.0.2.228"
    assert laptop.attributes["band"] == "5 GHz"
    assert laptop.attributes["via"] == "RE200"
    assert _state(hass, "device_tracker.anonymous").attributes["band"] == "2.4 GHz"
    registry = er.async_get(hass)
    entry = registry.async_get("device_tracker.laptop")
    assert entry is not None
    assert entry.disabled_by is None


async def _poll(hass, entry):
    """Run a coordinator refresh now (deterministic, no timer jitter)."""
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()


async def test_client_goes_offline(hass, setup_entry, fake_router):
    fake_router.read_text = fake_router.read_text.replace("online 0 1\r\n", "online 0 0\r\n", 1)
    await _poll(hass, setup_entry)
    states = {s.entity_id: s.state for s in hass.states.async_all("device_tracker")}
    assert len(states) == 3
    assert list(states.values()).count("not_home") == 1
    assert _state(hass, "sensor.tp_link_re200_connected_clients").state == "2"


async def test_gateway_link_off(hass, setup_entry, fake_router):
    fake_router.instr["main lan -gwlinkstatus"] = "00000\r\n0"
    await _poll(hass, setup_entry)
    assert _state(hass, "binary_sensor.tp_link_re200_gateway_link").state == STATE_OFF


async def test_new_client_added_dynamically(hass, setup_entry, fake_router):
    fake_router.read_text = fake_router.read_text.replace(
        "ip 3 0.0.0.0", "ip 3 192.0.2.77", 1
    ).replace("mac 3 00-00-00-00-00-00", "mac 3 02-00-00-00-00-09", 1)
    await _poll(hass, setup_entry)
    assert len(hass.states.async_all("device_tracker")) == 4


async def test_auth_failure_starts_reauth(hass, setup_entry, fake_router):
    fake_router.post_errors = [_http_401()]
    fake_router.authorize_errors = [_http_401()]
    await _poll(hass, setup_entry)
    flows = hass.config_entries.flow.async_progress_by_handler("tplink_re200")
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_unload(hass, setup_entry, fake_router):
    assert await hass.config_entries.async_unload(setup_entry.entry_id)
    await hass.async_block_till_done()
    assert setup_entry.state is ConfigEntryState.NOT_LOADED
    assert fake_router.instances[0].logout_calls == 1


async def test_setup_retry_on_connection_error(hass, mock_entry, fake_router):
    from .test_api import _conn_err

    fake_router.authorize_errors = [_conn_err()]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.SETUP_RETRY


UPDATE = "update.tp_link_re200_firmware"


async def _fw_poll(hass, entry):
    await entry.runtime_data.firmware_coordinator.async_refresh()
    await hass.async_block_till_done()


async def test_firmware_update_available(hass, setup_entry, hass_ws_client):
    state = _state(hass, UPDATE)
    assert state.state == STATE_ON
    assert state.attributes["installed_version"] == "1.0.23 Build 230418 Rel.60395n"
    assert state.attributes["latest_version"] == "1.0.50 Build 250821 Rel.58303n"
    assert state.attributes["release_summary"].startswith("Hi, a new firmware")
    assert state.attributes["release_url"] == "http://192.0.2.10"
    assert state.attributes["device_class"] == "firmware"
    # Not installable from HA
    assert not state.attributes["supported_features"] & 1

    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "update/release_notes", "entity_id": UPDATE})
    msg = await client.receive_json()
    assert msg["success"]
    assert "Ethernet backhaul" in msg["result"]
    assert "2025-10-15" in msg["result"]


async def test_firmware_entity_ids_distinct(hass, setup_entry):
    assert _state(hass, "sensor.tp_link_re200_firmware_version").state.startswith("1.0.23")
    assert _state(hass, UPDATE)


async def test_firmware_up_to_date(hass, mock_entry, fake_router):
    from .conftest import read_fixture

    fake_router.fw_reads = [
        read_fixture("fw_available.txt").replace("latestFlag 0", "latestFlag 1")
    ]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    state = _state(hass, UPDATE)
    assert state.state == STATE_OFF
    assert state.attributes["latest_version"] == state.attributes["installed_version"]


async def test_firmware_check_failure_keeps_entry_loaded(hass, mock_entry, fake_router):
    from .conftest import read_fixture

    fake_router.fw_reads = [read_fixture("fw_checking.txt").replace("status 4", "status 20002")]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert mock_entry.state is ConfigEntryState.LOADED
    assert _state(hass, "sensor.tp_link_re200_connected_clients").state == "3"
    assert _state(hass, "binary_sensor.tp_link_re200_gateway_link").state == STATE_ON
    # No successful check yet: the update entity is unknown, not unavailable.
    assert _state(hass, UPDATE).state == "unknown"


async def test_firmware_refresh_later_updates_entity(hass, mock_entry, fake_router):
    from .conftest import read_fixture

    fake_router.fw_reads = [read_fixture("fw_idle.txt").replace("status 0", "status 5")]
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert _state(hass, UPDATE).state == STATE_OFF
    fake_router.fw_reads = [read_fixture("fw_available.txt")]
    await _fw_poll(hass, mock_entry)
    assert _state(hass, UPDATE).state == STATE_ON
