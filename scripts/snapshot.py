"""Record a scrubbed snapshot of the RE200's read-only responses (run before and after a
firmware upgrade).

Usage: .venv/bin/python scripts/snapshot.py HOST
Disable the integration and close the app first: logging in takes the single admin session.

Values are scrubbed before anything is written. Only keys known to be harmless keep their value;
identifiers become placeholders and every other value, including new keys, becomes REDACTED.
"""

from __future__ import annotations

import getpass
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from custom_components.tplink_re200.api import (  # noqa: E402
    BANDS,
    FIRMWARE_BLOCK,
    ONLINE_TEST_COMMAND,
    READ_REQUEST,
    RE200Client,
)

REDACTED = "REDACTED"

SAFE_KEYS = frozenset(
    """DevType bBcastSsid bBridgeEnabled bConfigured bConnHideSsid bEnable bEnabled bIsLocked
    bIsolationEnabled bPinEnabled bSecCheck bSecurityEnable bShortGI bShortPrmbleDisabled
    bSupportEasymesh bSupportMapIE bSupportMesh bTurboOn bWMEEnabled cloudShouldActive configType
    countryCode countryId enable facturer facturerType fastpath fullName hardVer latestFlag
    linkState logLevel mainVer mask minorVer mode modelName modelVer online previousLink prodId
    progress releaseDate releaseLog setWzd softVer specialId start status title type uApMode
    uAuthType uBand uBeaconInterval uBgnMode uChannel uChannelWidth uDTIMInterval uDefaultKey
    uDetect uFragThreashold uKeyLength uKeyType uNodeId uPSKEncryptType uPSKSecOpt uPower
    uPskGKUpdateIntvl uRTSThreshold uRadiusEncryptType uRadiusGKUpdateIntvl uRadiusPort
    uRadiusSecOpt uRegionIndex uSecurityType uUnit uWEPSecOpt uWepIndex version""".split()  # noqa: SIM905
)
MAC_KEYS = frozenset({"mac", "cBridgedBssid"})
IP_KEYS = frozenset({"ip", "gateway", "dns", "uRadiusIp"})
SSID_KEYS = frozenset({"cSsid", "cBridgedSsid", "cSsidPrefix"})
NAME_KEYS = frozenset({"name"})

_MAC_RE = re.compile(r"^[0-9a-fA-F]{2}([-:][0-9a-fA-F]{2}){5}$")
_IP_RE = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")
_NETS = ("192.0.2", "198.51.100", "203.0.113")


class Scrubber:
    """Replace identifiers consistently across all responses of one snapshot."""

    def __init__(self) -> None:
        self._macs: dict[str, int] = {}
        self._nets: dict[str, str] = {}
        self._ssids: dict[str, str] = {}
        self._names: dict[str, str] = {}

    def mac(self, value: str) -> str:
        if not _MAC_RE.match(value):
            return REDACTED if value else ""
        octets = value.lower().replace(":", "-").split("-")
        if set(octets) == {"00"}:
            return value
        # The last octet is kept: a device's radios differ only there.
        number = self._macs.setdefault("-".join(octets[:5]), len(self._macs) + 1)
        return f"02-00-00-00-{number:02x}-{octets[5]}"

    def ip(self, value: str) -> str:
        if value in ("", "0.0.0.0"):
            return value
        if not _IP_RE.match(value):
            return REDACTED
        net, host = value.rsplit(".", 1)
        if net not in self._nets:
            if len(self._nets) == len(_NETS):
                return REDACTED
            self._nets[net] = _NETS[len(self._nets)]
        return f"{self._nets[net]}.{host}"

    def ssid(self, value: str) -> str:
        if not value:
            return value
        base, suffix = (value[:-4], "_EXT") if value.endswith("_EXT") else (value, "")
        count = len(self._ssids)
        return self._ssids.setdefault(base, f"ExampleNet{count or ''}") + suffix

    def name(self, value: str) -> str:
        if not value:
            return value
        return self._names.setdefault(value, f"Client{len(self._names) + 1}")

    def value(self, key: str, value: str) -> str:
        if key in SAFE_KEYS or not value:
            return value
        plain = unquote(value)
        for keys, replace in (
            (MAC_KEYS, self.mac),
            (IP_KEYS, self.ip),
            (SSID_KEYS, self.ssid),
            (NAME_KEYS, self.name),
        ):
            if key in keys:
                return quote(replace(plain), safe=".:-_")
        return REDACTED

    def blocks(self, text: str) -> str:
        """Scrub a block read, keeping its layout."""
        out = []
        for line in text.replace("\r\n", "\n").split("\n"):
            if not line.strip() or line.strip().isdigit() or line.startswith("id "):
                out.append(line)
                continue
            parts = line.split(" ", 2)
            if len(parts) == 3 and parts[1].isdigit():
                out.append(f"{parts[0]} {parts[1]} {self.value(parts[0], parts[2])}")
            elif len(parts) > 1:
                key, value = line.split(" ", 1)
                out.append(f"{key} {self.value(key, value)}")
            else:
                out.append(line if line in SAFE_KEYS else REDACTED)
        return "\r\n".join(out)

    def command(self, command: str, text: str) -> str:
        """Scrub a command response ("00000", then the value)."""
        status, _, value = text.replace("\r\n", "\n").partition("\n")
        value = value.strip()
        if command.startswith("wlan getWirelessMac"):
            value = self.mac(value)
        elif not re.fullmatch(r"-?\d*", value):
            value = REDACTED
        return f"{status}\r\n{value}"


COMMANDS = (
    *(f"wlan getRootApRssi {band}" for band in BANDS),
    "main lan -gwlinkstatus",
    *(f"wlan wdsstatus {band}" for band in BANDS),
    *(f"wlan channel {band}" for band in BANDS),
    *(f"wlan getWirelessMac {band}" for band in BANDS),
    ONLINE_TEST_COMMAND,
)


def snapshot(client: RE200Client, out_root: Path) -> Path:
    """Read everything with a logged-in client and write the scrubbed files."""
    post = client._router._post_data  # noqa: SLF001
    scrubber = Scrubber()
    status = scrubber.blocks(post(READ_REQUEST, code=2, asyn=0))
    firmware = scrubber.blocks(post(FIRMWARE_BLOCK, code=2, asyn=0))
    commands = {c: scrubber.command(c, post(c, code=0, asyn=0)) for c in COMMANDS}
    match = re.search(r"^softVer (\S+)", status, re.MULTILINE)
    if not match:
        raise SystemExit("The read did not report a firmware version; nothing written.")
    version = re.sub(r"[^0-9A-Za-z.]+", "-", unquote(match.group(1)))
    out = out_root / version
    out.mkdir(parents=True, exist_ok=False)
    (out / "read_status.txt").write_bytes(status.encode())
    (out / "read_firmware.txt").write_bytes(firmware.encode())
    (out / "instr.json").write_text(json.dumps(commands, indent=2) + "\n", encoding="utf-8")
    return out


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    client = RE200Client(sys.argv[1], getpass.getpass("RE200 password: "))
    client.login()
    try:
        out = snapshot(client, ROOT / "tests" / "fixtures")
    finally:
        client.logout()
    print(f"Wrote {out}. Read the files before committing them.")


if __name__ == "__main__":
    main()
