"""The snapshot helper must not write secrets or identifiers."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from custom_components.tplink_re200.api import RE200Client, build_data, parse_instr

_SPEC = importlib.util.spec_from_file_location(
    "snapshot", Path(__file__).parent.parent / "scripts" / "snapshot.py"
)
snapshot_script = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(snapshot_script)

PRIVATE = (
    "hunter2",
    "12345670",
    "brand-new-value",
    "Example%20Net",
    "Example Net",
    "02-00-00-00-01",
    "02-00-00-00-05",
    "192.0.2.",
    "Laptop",
)


def test_snapshot_is_scrubbed_and_still_parses(fake_router, tmp_path):
    fake_router.read_text = (
        fake_router.read_text.rstrip()
        + "\r\nid 33|9,1,0\r\ncPskSecret hunter2\r\ncUsrPIN 12345670\r\n"
        + "someFutureKey brand-new-value\r\ntableKey 0 brand-new-value\r\n"
    )
    original = build_data(
        fake_router.read_text, {k: parse_instr(v) for k, v in _commands(fake_router).items()}
    )
    client = RE200Client("192.0.2.10", "pw")
    client.login()
    out = snapshot_script.snapshot(client, tmp_path)

    written = "".join(path.read_text(encoding="utf-8") for path in out.iterdir())
    for value in PRIVATE:
        assert value not in written, value
    assert out.name.startswith("1.0.23")

    import json

    commands = json.loads((out / "instr.json").read_text(encoding="utf-8"))
    instr = {
        "rssi_5g": parse_instr(commands["wlan getRootApRssi 5g"]),
        "mac_2g": parse_instr(commands["wlan getWirelessMac 2g"]),
    }
    data = build_data((out / "read_status.txt").read_bytes().decode(), instr)
    assert data.device.sw_version == original.device.sw_version
    assert data.device.mac.startswith("02:00:00:00:")
    assert data.radio_macs["2g"] == data.device.mac
    assert data.network.gateway.rsplit(".", 1)[0] == data.device.ip.rsplit(".", 1)[0]
    assert data.uplinks["5g"].signal == 43
    assert len(data.clients) == len(original.clients)
    assert data.extended_ssids["2g"] == "ExampleNet_EXT"

    with pytest.raises(FileExistsError):
        snapshot_script.snapshot(client, tmp_path)


def _commands(fake_router) -> dict[str, str]:
    return {
        "rssi_5g": fake_router.instr["wlan getRootApRssi 5g"],
        "mac_2g": fake_router.instr["wlan getWirelessMac 2g"],
    }
