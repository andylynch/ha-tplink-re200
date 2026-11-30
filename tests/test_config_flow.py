"""Config flow tests."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tplink_re200.const import DOMAIN

from .conftest import HOST, MAC
from .test_api import _conn_err, _http_401

USER = {CONF_HOST: HOST, CONF_PASSWORD: "pw"}


async def _start(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return result


async def test_user_success(hass, fake_router):
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"RE200 ({HOST})"
    assert result["data"] == USER
    assert result["result"].unique_id == MAC


async def test_invalid_auth_then_recover(hass, fake_router):
    result = await _start(hass)
    fake_router.authorize_errors = [_http_401()]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_cannot_connect(hass, fake_router):
    result = await _start(hass)
    fake_router.authorize_errors = [_conn_err()]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["errors"] == {"base": "cannot_connect"}


async def test_unknown_error(hass, fake_router):
    result = await _start(hass)
    fake_router.authorize_errors = [ValueError("weird")]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["errors"] == {"base": "unknown"}


async def test_already_configured_updates_host(hass, fake_router):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=MAC, data={CONF_HOST: "192.0.2.99", CONF_PASSWORD: "pw"}
    )
    entry.add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == HOST


async def test_reauth(hass, fake_router, mock_entry):
    mock_entry.add_to_hass(hass)
    result = await mock_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    fake_router.authorize_errors = [_http_401()]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "bad"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_entry.data[CONF_PASSWORD] == "new"
    assert mock_entry.data[CONF_HOST] == HOST
    await hass.async_block_till_done()


DHCP = DhcpServiceInfo(ip="192.0.2.62", hostname="re200", macaddress="0200000001d8")
PROBE = "custom_components.tplink_re200.config_flow.probe_model"


async def _discover(hass):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_DHCP}, data=DHCP
    )


async def test_dhcp_success(hass, fake_router):
    with patch(PROBE, return_value="RE200"):
        result = await _discover(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert result["description_placeholders"] == {"host": DHCP.ip}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "pw"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"RE200 ({DHCP.ip})"
    assert result["data"] == {CONF_HOST: DHCP.ip, CONF_PASSWORD: "pw"}
    assert result["result"].unique_id == MAC


async def test_dhcp_other_model(hass, fake_router):
    with patch(PROBE, return_value="Archer C6"):
        result = await _discover(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_re200"


async def test_dhcp_probe_fails(hass, fake_router):
    with patch(PROBE, return_value=None):
        result = await _discover(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_re200"


async def test_dhcp_already_configured_updates_host(hass, fake_router):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=MAC, data={CONF_HOST: "192.0.2.99", CONF_PASSWORD: "pw"}
    )
    entry.add_to_hass(hass)
    with patch(PROBE, return_value="RE200") as probe:
        result = await _discover(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == DHCP.ip
    probe.assert_not_called()


async def test_dhcp_confirm_invalid_auth(hass, fake_router):
    with patch(PROBE, return_value="RE200"):
        result = await _discover(hass)
    fake_router.authorize_errors = [_http_401()]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "bad"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "pw"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_dhcp_mac_mismatch_uses_device_mac(hass, fake_router):
    """If the DHCP MAC differs from the device MAC, the device MAC wins."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=MAC, data={CONF_HOST: "192.0.2.99", CONF_PASSWORD: "pw"}
    )
    entry.add_to_hass(hass)
    other = DhcpServiceInfo(ip="192.0.2.62", hostname="re200", macaddress="0200000001d9")
    with patch(PROBE, return_value="RE200"):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_DHCP}, data=other
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_PASSWORD: "pw"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == DHCP.ip


async def test_reconfigure_host(hass, fake_router, mock_entry):
    mock_entry.add_to_hass(hass)
    result = await mock_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: " 192.0.2.77 "}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_entry.data[CONF_HOST] == "192.0.2.77"
    assert mock_entry.data[CONF_PASSWORD] == "secret"
    assert mock_entry.title == "RE200 (192.0.2.77)"
    assert fake_router.instances[-1].host == "http://192.0.2.77"
    assert fake_router.instances[-1].password == "secret"
    await hass.async_block_till_done()


async def test_reconfigure_keeps_custom_title(hass, fake_router, mock_entry):
    mock_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(mock_entry, title="Landing extender")
    result = await mock_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.77"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert mock_entry.title == "Landing extender"
    await hass.async_block_till_done()


async def test_reconfigure_errors_then_success(hass, fake_router, mock_entry):
    mock_entry.add_to_hass(hass)
    result = await mock_entry.start_reconfigure_flow(hass)
    for err, key in ((_conn_err(), "cannot_connect"), (_http_401(), "invalid_auth")):
        fake_router.authorize_errors = [err]
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_HOST: "192.0.2.77"}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["errors"] == {"base": key}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.77"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()


async def test_reconfigure_different_device_aborts(hass, fake_router, mock_entry):
    other = MockConfigEntry(
        domain=DOMAIN,
        unique_id="aa:bb:cc:dd:ee:ff",
        data={CONF_HOST: "192.0.2.10", CONF_PASSWORD: "secret"},
    )
    other.add_to_hass(hass)
    result = await other.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.77"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unique_id_mismatch"
    assert other.data[CONF_HOST] == "192.0.2.10"
