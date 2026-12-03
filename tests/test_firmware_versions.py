"""Parsing against scrubbed snapshots from each firmware version (scripts/snapshot.py)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.tplink_re200.api import (
    ONLINE_TEST_COMMAND,
    build_data,
    parse_firmware_block,
    parse_instr,
)

SNAPSHOTS = sorted(path for path in (Path(__file__).parent / "fixtures").iterdir() if path.is_dir())

COMMANDS = {
    **{f"rssi_{b}": f"wlan getRootApRssi {b}" for b in ("2g", "5g")},
    **{f"channel_{b}": f"wlan channel {b}" for b in ("2g", "5g")},
    **{f"wds_{b}": f"wlan wdsstatus {b}" for b in ("2g", "5g")},
    **{f"mac_{b}": f"wlan getWirelessMac {b}" for b in ("2g", "5g")},
    "gwlink": "main lan -gwlinkstatus",
    "online": ONLINE_TEST_COMMAND,
}


def test_every_firmware_version_is_covered():
    assert [path.name.split("-")[0] for path in SNAPSHOTS] == ["1.0.23", "1.0.50", "1.1.0"]


@pytest.mark.parametrize("snapshot", SNAPSHOTS, ids=lambda path: path.name)
def test_snapshot_parses(snapshot):
    commands = json.loads((snapshot / "instr.json").read_text(encoding="utf-8"))
    instr = {key: parse_instr(commands[command]) for key, command in COMMANDS.items()}
    data = build_data((snapshot / "read_status.txt").read_bytes().decode(), instr)

    version = snapshot.name.split("-")[0]
    assert data.device.sw_version.startswith(f"{version} Build ")
    assert data.device.mac.startswith("02:00:00:00:")
    assert data.device.ip.startswith("192.0.2.")
    assert data.network.gateway.startswith("192.0.2.")
    assert data.network.addressing == "dhcp"
    assert data.gateway_link is True
    assert data.internet is True
    assert data.led_on is True
    assert data.uplink_bands == "both"
    assert data.extended_enabled == {"2g": True, "5g": True}
    assert data.extended_ssids == {"2g": "ExampleNet_EXT", "5g": "ExampleNet_EXT"}
    assert {band: uplink.channel for band, uplink in data.uplinks.items()} == {"2g": 1, "5g": 116}
    assert all(uplink.signal > 0 for uplink in data.uplinks.values())
    if version == "1.1.0":
        # Taken just after the upgrade's reboot: every client slot is empty and must be dropped.
        assert data.clients == {}
    else:
        assert data.clients and all(client.online for client in data.clients.values())

    check = parse_firmware_block(
        (snapshot / "read_firmware.txt").read_bytes().decode(), data.device.sw_version
    )
    assert check.update_available is (version == "1.0.23")
