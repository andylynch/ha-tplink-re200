"""Integration setup, entity and update tests."""

from __future__ import annotations

import pytest
from awesomeversion import AwesomeVersion
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, __version__
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .conftest import MAC, enable_trackers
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
    device = dr.async_get(hass).async_get_device_by_identifier(
        ("tplink_re200", MAC), setup_entry.entry_id
    )
    assert device is not None
    assert device.manufacturer == "TP-Link"
    assert device.hw_version == "RE200 5.0"
    # The Visit link uses the IP the RE200 reports, not the configured host.
    assert device.model_id is None
    assert device.configuration_url == "http://192.0.2.62"


async def test_device_registry_follows_ip_change(hass, setup_entry, fake_router):
    fake_router.read_text = fake_router.read_text.replace("ip 192.0.2.62", "ip 192.0.2.63", 1)
    await setup_entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    device = dr.async_get(hass).async_get_device_by_identifier(
        ("tplink_re200", MAC), setup_entry.entry_id
    )
    assert device.configuration_url == "http://192.0.2.63"
    assert _state(hass, UPDATE).attributes["release_url"] == "http://192.0.2.63"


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


async def test_trackers_disabled_by_default(hass, mock_entry, fake_router):
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.async_all("device_tracker") == []
    entries = [
        e
        for e in er.async_entries_for_config_entry(er.async_get(hass), mock_entry.entry_id)
        if e.domain == "device_tracker"
    ]
    assert len(entries) == 3
    assert all(e.disabled_by is er.RegistryEntryDisabler.INTEGRATION for e in entries)
    # The other entities are unaffected.
    assert _state(hass, "sensor.tp_link_re200_connected_clients").state == "3"


needs_scanner_devices = pytest.mark.skipif(
    AwesomeVersion(__version__) < "2026.11.0",
    reason="ScannerEntity only creates its device from device_info since HA 2026.11",
)


@needs_scanner_devices
async def test_tracker_devices_named_after_client(hass, setup_entry):
    devices = dr.async_get(hass)
    registry = er.async_get(hass)
    for entity_id, name in (
        ("device_tracker.laptop", "Laptop"),
        ("device_tracker.phone", "Phone"),
        ("device_tracker.anonymous", "ANONYMOUS"),
    ):
        entity = registry.async_get(entity_id)
        assert entity is not None and entity.device_id is not None, entity_id
        assert devices.async_get(entity.device_id).name == name


@needs_scanner_devices
async def test_tracker_device_for_nameless_client_uses_mac(hass, mock_entry, fake_router):
    fake_router.read_text = fake_router.read_text.replace(
        "ip 3 0.0.0.0", "ip 3 192.0.2.77", 1
    ).replace("mac 3 00-00-00-00-00-00", "mac 3 02-00-00-00-00-09", 1)
    mock_entry.add_to_hass(hass)
    enable_trackers(hass, mock_entry, fake_router)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    devices = dr.async_get(hass).async_get_devices(
        connections={(dr.CONNECTION_NETWORK_MAC, "02:00:00:00:00:09")}
    )
    assert [d.name for d in devices] == ["02:00:00:00:00:09"]


async def test_connected_clients_attribute(hass, setup_entry):
    state = _state(hass, "sensor.tp_link_re200_connected_clients")
    clients = state.attributes["clients"]
    assert len(clients) == 3
    assert set(clients[0]) == {"mac", "name", "ip", "band"}
    keys = [((c["name"] or "").lower(), c["mac"]) for c in clients]
    assert keys == sorted(keys)
    assert {c["name"] for c in clients} == {"Laptop", "Phone", "ANONYMOUS"}
    laptop = next(c for c in clients if c["name"] == "Laptop")
    assert laptop["ip"] == "192.0.2.228"
    assert laptop["band"] == "5 GHz"


async def test_connected_clients_excludes_offline(hass, setup_entry, fake_router):
    fake_router.read_text = fake_router.read_text.replace("online 0 1\r\n", "online 0 0\r\n", 1)
    await _poll(hass, setup_entry)
    state = _state(hass, "sensor.tp_link_re200_connected_clients")
    assert state.state == "2"
    assert len(state.attributes["clients"]) == 2


def test_clients_attribute_not_recorded():
    from custom_components.tplink_re200.sensor import RE200Sensor

    assert "clients" in RE200Sensor._unrecorded_attributes
    assert "clients" in RE200Sensor._Entity__combined_unrecorded_attributes


async def test_icons_translations(hass, setup_entry):
    from homeassistant.helpers.icon import async_get_icons

    icons = (await async_get_icons(hass, "entity", ["tplink_re200"]))["tplink_re200"]
    assert icons["switch"]["led"]["state"] == {"on": "mdi:led-on", "off": "mdi:led-off"}
    assert icons["switch"]["extended_wifi_5g"]["state"]["off"] == "mdi:wifi-off"
    assert icons["sensor"]["uplink_signal_2g"]["default"] == "mdi:wifi"
    assert icons["sensor"]["uplink_bars_5g"]["range"]["0"]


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
    # The new client gets a tracker too, disabled by default like any other new one.
    entries = [
        e
        for e in er.async_entries_for_config_entry(er.async_get(hass), setup_entry.entry_id)
        if e.domain == "device_tracker"
    ]
    assert len(entries) == 4
    assert len(hass.states.async_all("device_tracker")) == 3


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
    assert state.attributes["release_url"] == "http://192.0.2.62"
    assert state.attributes["device_class"] == "firmware"
    # Not installable from HA
    assert not state.attributes["supported_features"] & 1

    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "update/release_notes", "entity_id": UPDATE})
    msg = await client.receive_json()
    assert msg["success"]
    assert "Ethernet backhaul" in msg["result"]
    assert "2025-10-15" in msg["result"]
    assert msg["result"].startswith("**[Install on the RE200](http://192.0.2.62)**")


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
    assert _state(hass, "sensor.tp_link_re200_firmware_check").state == "no_internet"
    assert _state(hass, "sensor.tp_link_re200_last_firmware_check").state != "unknown"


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


async def test_update_failure_is_translated(hass, setup_entry, fake_router):
    from homeassistant.helpers.update_coordinator import UpdateFailed

    from .test_api import _conn_err

    coordinator = setup_entry.runtime_data.coordinator
    fake_router.post_errors = [_conn_err(), _conn_err()]
    fake_router.authorize_errors = [_conn_err()]
    await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    err = coordinator.last_exception
    assert isinstance(err, UpdateFailed)
    assert err.translation_key == "update_failed"
    assert err.translation_domain == "tplink_re200"


async def test_diagnostic_sensors(hass, setup_entry):
    assert _state(hass, "sensor.tp_link_re200_gateway").state == "192.0.2.1"
    assert _state(hass, "sensor.tp_link_re200_subnet_mask").state == "255.255.255.0"
    # The unused second DNS slot (0.0.0.0) is left out.
    assert _state(hass, "sensor.tp_link_re200_dns_servers").state == "192.0.2.1"
    assert _state(hass, "sensor.tp_link_re200_addressing").state == "dhcp"
    assert _state(hass, "sensor.tp_link_re200_radio_mac_2_4_ghz").state == "02:00:00:00:01:d8"
    assert _state(hass, "sensor.tp_link_re200_radio_mac_5_ghz").state == "02:00:00:00:01:d9"
    bssid = _state(hass, "sensor.tp_link_re200_uplink_access_point_5_ghz").state
    assert bssid == setup_entry.runtime_data.coordinator.data.uplinks["5g"].bssid
    assert _state(hass, "binary_sensor.tp_link_re200_internet").state == STATE_ON
    assert _state(hass, "sensor.tp_link_re200_firmware_check").state == "update_available"
    assert _state(hass, "sensor.tp_link_re200_last_firmware_check").state != "unknown"
    registry = er.async_get(hass)
    for entity_id in (
        "sensor.tp_link_re200_gateway",
        "sensor.tp_link_re200_firmware_check",
        "binary_sensor.tp_link_re200_internet",
    ):
        assert registry.async_get(entity_id).entity_category == "diagnostic"


async def test_radio_macs_read_once(hass, setup_entry, fake_router):
    calls = []
    original = fake_router._post_data

    def spy(self, text, code=2, asyn=1):
        calls.append(text)
        return original(self, text, code, asyn)

    fake_router._post_data = spy
    try:
        await setup_entry.runtime_data.coordinator.async_refresh()
    finally:
        fake_router._post_data = original
    assert "main onlineTest" in calls
    assert not any(c.startswith("wlan getWirelessMac") for c in calls)


@pytest.mark.parametrize(
    ("online", "expected"),
    [("00000\r\n0", STATE_OFF), ("00000\r\nweird", "unknown"), ("00001\r\n", "unknown")],
)
async def test_internet_sensor_tolerates_odd_answers(
    hass, mock_entry, fake_router, online, expected
):
    fake_router.instr = {**fake_router.instr, "main onlineTest": online}
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.LOADED
    assert _state(hass, "binary_sensor.tp_link_re200_internet").state == expected
    assert _state(hass, "binary_sensor.tp_link_re200_gateway_link").state == STATE_ON
