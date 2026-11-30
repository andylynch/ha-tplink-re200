"""Tests for the pure API layer."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from requests import HTTPError, Response
from requests.exceptions import ConnectionError as RequestsConnectionError
from tplinkrouterc6u.common.exception import ClientException

from custom_components.tplink_re200.api import (
    RE200AuthError,
    RE200Client,
    RE200ConnectionError,
    RE200ResponseError,
    build_data,
    parse_blocks,
    parse_firmware_block,
    parse_instr,
    probe_model,
    signal_to_bars,
)

from .conftest import read_fixture  # noqa: E402,I001

SECRET_WORDS = ("cPassWD", "cPskSecret", "cUsrPIN", "cKeyVal", "authKey", "cRadiusSecret")


def _http_401() -> ClientException:
    resp = Response()
    resp.status_code = 401
    err = ClientException("Network error")
    err.__cause__ = HTTPError("401", response=resp)
    return err


def _conn_err() -> ClientException:
    err = ClientException("Network error")
    err.__cause__ = RequestsConnectionError("boom")
    return err


def test_parse_blocks(read_text):
    blocks = parse_blocks(read_text)
    assert blocks["0|1,0,0"]["modelName"] == "RE200"
    assert blocks["0|1,0,0"]["softVer"] == "1.0.23 Build 230418 Rel.60395n"
    assert blocks["1|1,0,0"]["mac"][0] == "02-00-00-00-01-d8"
    assert blocks["4|1,0,0"]["gateway"] == "192.0.2.1"
    assert blocks["32|1,0,0"]["cBridgedSsid"] == "Example Net"
    assert blocks["33|1,1,0"]["cSsid"] == "Example Net_EXT"


def test_secrets_dropped(read_text):
    blocks = parse_blocks(read_text)
    for block in blocks.values():
        for word in SECRET_WORDS:
            assert word not in block


def test_secrets_dropped_synthetic():
    text = "00000\r\nid 32|1,0,0\r\ncPassWD hunter2\r\ncPskSecret abc\r\ncSsid x\r\n"
    assert parse_blocks(text)["32|1,0,0"] == {"cSsid": "x"}


def test_build_data(read_text, instr):
    values = {
        "rssi_2g": "39",
        "rssi_5g": "43",
        "gwlink": "1",
        "channel_2g": "1",
        "channel_5g": "116",
        "wds_2g": "5",
        "wds_5g": "5",
    }
    data = build_data(read_text, values)
    assert data.device.mac == "02:00:00:00:01:d8"
    assert data.device.model == "RE200"
    assert data.device.hw_version == "RE200 5.0"
    assert data.device.ip == "192.0.2.62"
    assert data.gateway_link is True
    assert data.uplinks["2g"].signal == 39
    assert data.uplinks["2g"].signal_bars == 4
    assert data.uplinks["5g"].signal_bars == 4
    assert data.uplinks["5g"].channel == 116
    assert data.uplinks["2g"].ssid == "Example Net"
    assert data.extended_ssids["2g"] == "Example Net_EXT"
    assert len(data.clients) == 3
    assert all(c.online for c in data.clients.values())
    clients = list(data.clients.values())
    assert [c.band for c in clients] == ["5 GHz", "2.4 GHz", "5 GHz"]
    assert clients[0].name == "Laptop"
    assert clients[1].name == "ANONYMOUS"
    assert clients[0].mac == "02:00:00:00:00:01"
    assert clients[0].ip == "192.0.2.228"


@pytest.mark.parametrize(
    ("signal", "bars"),
    [
        (0, 0),
        (1, 1),
        (15, 1),
        (16, 2),
        (25, 2),
        (26, 3),
        (35, 3),
        (36, 4),
        (45, 4),
        (46, 5),
        (60, 5),
    ],
)
def test_signal_bars(signal, bars):
    assert signal_to_bars(signal) == bars


def test_parse_instr():
    assert parse_instr("00000\r\n39") == "39"
    assert parse_instr("00000\r\n02-00-00-00-01-d8\n") == "02-00-00-00-01-d8"


def test_non_ok_raises():
    with pytest.raises(RE200ResponseError):
        parse_instr("00006")
    with pytest.raises(RE200ResponseError):
        parse_blocks("00001\r\nid 0|1,0,0")


def test_fetch(fake_router):
    client = RE200Client("192.0.2.10", "pw")
    client.login()
    data = client.fetch()
    assert data.uplinks["5g"].signal == 43
    assert data.gateway_link is True
    assert fake_router.instances[0].authorize_calls == 1


def test_fetch_logs_in_if_needed(fake_router):
    client = RE200Client("192.0.2.10", "pw")
    client.fetch()
    assert fake_router.instances[0].authorize_calls == 1


def test_reauth_once_then_success(fake_router):
    client = RE200Client("192.0.2.10", "pw")
    client.login()
    fake_router.post_errors = [ClientException("session gone")]
    data = client.fetch()
    assert data.device.mac == "02:00:00:00:01:d8"
    assert fake_router.instances[0].authorize_calls == 2


def test_reauth_once_then_raises(fake_router):
    client = RE200Client("192.0.2.10", "pw")
    client.login()
    fake_router.post_errors = [ClientException("a"), ClientException("b")]
    with pytest.raises(RE200ConnectionError):
        client.fetch()
    assert fake_router.instances[0].authorize_calls == 2


def test_login_401_is_auth_error(fake_router):
    fake_router.authorize_errors = [_http_401()]
    with pytest.raises(RE200AuthError):
        RE200Client("192.0.2.10", "bad").login()


def test_login_network_error(fake_router):
    fake_router.authorize_errors = [_conn_err()]
    with pytest.raises(RE200ConnectionError):
        RE200Client("192.0.2.10", "pw").login()


def test_fetch_reauths_on_undecryptable_response(read_text, instr) -> None:
    """A garbage (undecryptable) body after login triggers one re-login."""
    from unittest.mock import MagicMock, patch

    from custom_components.tplink_re200.api import RE200Client

    router = MagicMock()
    calls = {"n": 0}

    def post(text, code=2, asyn=1):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("Padding is incorrect.")
        return read_text if code == 2 else instr[text]

    router._post_data.side_effect = post
    with patch("custom_components.tplink_re200.api.TplinkRE330Router", return_value=router):
        client = RE200Client("192.0.2.62", "pw")
        client.login()
        data = client.fetch()
    assert router.authorize.call_count == 2
    assert data.uplinks["5g"].signal == 43


def _probe_response(text: str, status: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.text = text
    return resp


def test_probe_model_ok():
    from .conftest import FIXTURES

    text = (FIXTURES / "probe_device_info.txt").read_text(encoding="utf-8")
    with patch("requests.post", return_value=_probe_response(text)) as post:
        assert probe_model("192.0.2.10") == "RE200"
    args, kwargs = post.call_args
    assert args[0] == "http://192.0.2.10/?code=2&asyn=0"
    assert kwargs["data"] == "0|1,0,0"
    assert kwargs["headers"]["Referer"] == "http://192.0.2.10/"


def test_probe_model_error_status():
    with patch("requests.post", return_value=_probe_response("00001\r\n")):
        assert probe_model("192.0.2.10") is None


def test_probe_model_http_error():
    with patch("requests.post", return_value=_probe_response("", status=403)):
        assert probe_model("192.0.2.10") is None


def test_probe_model_no_model_name():
    with patch("requests.post", return_value=_probe_response("00000\r\nid 0|1,0,0\r\n")):
        assert probe_model("192.0.2.10") is None


def test_probe_model_connection_error():
    with patch("requests.post", side_effect=RequestsConnectionError("boom")):
        assert probe_model("192.0.2.10") is None


def test_probe_model_login_challenge_returns_none() -> None:
    """Recorded reply to an `id `-prefixed unauthenticated read: a login challenge."""
    challenge = "00007\r\n00004\r\n00000\r\nREDACTED-SALT\r\n"
    with patch("requests.post", return_value=_probe_response(challenge)):
        assert probe_model("192.0.2.62") is None


INSTALLED = "1.0.23 Build 230418 Rel.60395n"


def test_parse_firmware_idle():
    check = parse_firmware_block(read_fixture("fw_idle.txt"), INSTALLED)
    assert check.update_available is False
    assert check.latest == INSTALLED
    assert check.installed == INSTALLED
    assert check.release_notes is None
    assert check.title is None
    assert check.release_date is None


def test_parse_firmware_checking():
    check = parse_firmware_block(read_fixture("fw_checking.txt"), INSTALLED)
    assert check.update_available is False
    assert check.latest == INSTALLED


def test_parse_firmware_available():
    check = parse_firmware_block(read_fixture("fw_available.txt"), INSTALLED)
    assert check.update_available is True
    assert check.latest == "1.0.50 Build 250821 Rel.58303n"
    assert check.release_date == "2025-10-15"
    assert check.title is not None
    assert "<br" not in (check.release_notes or "")
    assert check.release_notes.startswith("New Features/Enhancement:\n1. Added the Ethernet")
    assert "Ethernet backhaul" in check.release_notes


def test_parse_firmware_flag_one_with_version_is_not_an_update():
    text = read_fixture("fw_available.txt").replace("latestFlag 0", "latestFlag 1")
    check = parse_firmware_block(text, INSTALLED)
    assert check.update_available is False
    assert check.latest == INSTALLED


def test_parse_firmware_missing_block():
    with pytest.raises(RE200ResponseError):
        parse_firmware_block("00000\r\nid 0|1,0,0\r\nmodelName RE200\r\n", INSTALLED)


def test_check_firmware_polls_until_done(fake_router):
    fake_router.fw_reads = [
        read_fixture("fw_idle.txt"),
        read_fixture("fw_checking.txt"),
        read_fixture("fw_checking.txt"),
        read_fixture("fw_available.txt"),
    ]
    client = RE200Client("192.0.2.10", "pw")
    with patch("custom_components.tplink_re200.api._sleep") as sleep:
        check = client.check_firmware(INSTALLED)
    # idle is not a terminal status either, so we keep polling
    assert fake_router.fw_commands == 1
    assert fake_router.fw_reads == [read_fixture("fw_available.txt")]
    assert sleep.call_count == 4
    assert check.update_available is True
    assert check.installed == INSTALLED


def test_check_firmware_failure_status_raises(fake_router):
    fake_router.fw_reads = [read_fixture("fw_checking.txt").replace("status 4", "status 20002")]
    with pytest.raises(RE200ResponseError, match="20002"):
        RE200Client("192.0.2.10", "pw").check_firmware(INSTALLED)


def test_check_firmware_timeout_raises(fake_router):
    fake_router.fw_reads = [read_fixture("fw_checking.txt")]
    with pytest.raises(RE200ResponseError, match="timed out"):
        RE200Client("192.0.2.10", "pw").check_firmware(INSTALLED, poll_interval=1.5, timeout=6)


def test_check_firmware_reauths_once(fake_router):
    client = RE200Client("192.0.2.10", "pw")
    client.login()
    fake_router.post_errors = [ClientException("session gone")]
    check = client.check_firmware(INSTALLED)
    assert check.update_available is True
    assert fake_router.instances[0].authorize_calls == 2


def test_new_fields_parsed(read_text, instr):
    text = (
        read_text.rstrip()
        + "\r\n"
        + read_fixture("read_led.txt")
        + read_fixture("read_high_speed.txt")
    )
    data = build_data(text, instr)
    assert data.led_on is True
    assert data.extended_enabled == {"2g": True, "5g": True}
    assert data.uplink_bands == "both"
    assert data.high_speed_mode is False


def test_new_fields_tolerate_missing_blocks(read_text, instr):
    data = build_data(read_text, instr)
    assert data.led_on is None
    assert data.uplink_bands is None
    assert data.high_speed_mode is None


def test_uplink_band_states(read_text, instr):
    base = read_text.rstrip() + "\r\n"
    for state, expected in ((0, "none"), (1, "2.4 GHz"), (2, "5 GHz"), (9, None)):
        block = f"id 122|1,0,0\r\nenable 1\r\nlinkState {state}\r\n"
        data = build_data(base + block, instr)
        assert data.uplink_bands == expected
        assert data.high_speed_mode is True


def test_client_passes_logger_to_library() -> None:
    """Without a logger the library crashes on HTTP errors instead of raising."""
    from custom_components.tplink_re200.api import RE200Client

    client = RE200Client("192.0.2.62", "pw")
    assert client._router._logger is not None  # noqa: SLF001


def test_library_401_on_read_is_client_exception() -> None:
    """A 401 on a data request surfaces as ClientException (so we re-login), not AttributeError."""
    from unittest.mock import MagicMock

    from custom_components.tplink_re200.api import RE200Client

    client = RE200Client("192.0.2.62", "pw")
    router = client._router  # noqa: SLF001
    resp = Response()
    resp.status_code = 401
    resp.url = "http://192.0.2.62/?code=2&asyn=0"
    router._session = MagicMock()  # noqa: SLF001
    router._session.post.return_value = resp  # noqa: SLF001
    with pytest.raises(ClientException):
        router.request(2, 0, True, data="x")


def test_library_logger_downgrades_errors(fake_router, caplog):
    import logging

    RE200Client("192.0.2.10", "pw")
    logger = fake_router.instances[0].logger
    assert logger is not None
    with caplog.at_level(logging.DEBUG, logger="tplinkrouterc6u"):
        logger.error("Network error: boom")
        logger.warning("kept")
    records = [r for r in caplog.records if r.name == "tplinkrouterc6u"]
    assert [(r.levelno, r.getMessage()) for r in records] == [
        (logging.DEBUG, "Network error: boom"),
        (logging.WARNING, "kept"),
    ]


def test_real_library_http_error_not_logged_at_error(caplog):
    """The library's handled "Network error" must not produce an ERROR line."""
    import logging
    from unittest.mock import patch

    client = RE200Client("192.0.2.10", "pw")
    with (
        caplog.at_level(logging.DEBUG),
        patch("requests.adapters.HTTPAdapter.send", side_effect=RequestsConnectionError("boom")),
        pytest.raises(ClientException),
    ):
        client._router.request(7, 1)
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert any(
        r.levelno == logging.DEBUG and "Network error" in r.getMessage() for r in caplog.records
    )


def test_login_raw_requests_error_is_connection_error(fake_router):
    from requests import ConnectionError as ReqConnErr

    client = RE200Client("192.0.2.10", "pw")
    fake_router.authorize_errors = [ReqConnErr("no route")]
    with pytest.raises(RE200ConnectionError):
        client.login()
