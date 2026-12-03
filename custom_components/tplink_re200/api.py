"""Client and parsing for the TP-Link RE200 v5 web UI API."""

from __future__ import annotations

import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from time import monotonic as _monotonic
from time import sleep as _sleep
from typing import Any, TypeVar
from urllib.parse import unquote

import requests
from homeassistant.helpers.device_registry import format_mac
from requests import HTTPError
from tplinkrouterc6u.client.re330 import TplinkRE330Router
from tplinkrouterc6u.common.exception import ClientException

_LOGGER = logging.getLogger(__name__)


class QuietLibraryLogger(logging.LoggerAdapter):
    """Logger for tplinkrouterc6u that reports its handled errors at DEBUG.

    The library logs every HTTP error at ERROR, including the routine 401 when the
    RE200's single admin session was taken (e.g. by a browser). RE200Client recovers
    from those by logging in again, and failures that persist surface through the
    coordinator (UpdateFailed) or a HomeAssistantError, so the library's own ERROR
    lines would only be noise. The library needs *a* logger: with None it crashes.
    """

    def error(self, msg: object, *args: Any, **kwargs: Any) -> None:
        """Downgrade to DEBUG."""
        self.debug(msg, *args, **kwargs)

    def exception(self, msg: object, *args: Any, **kwargs: Any) -> None:  # type: ignore[override]
        """Downgrade to DEBUG (keeping the traceback)."""
        kwargs.setdefault("exc_info", True)
        self.debug(msg, *args, **kwargs)


def library_logger() -> logging.LoggerAdapter:
    """Return the logger handed to the library (named as in manifest `loggers`)."""
    return QuietLibraryLogger(logging.getLogger("tplinkrouterc6u"), {})


_T = TypeVar("_T")

READ_REQUEST = (
    "0|1,0,0#1|1,0,0#4|1,0,0#13|1,0,0#32|1,0,0#32|2,0,0#33|1,1,0#33|2,1,0#112|1,0,0#122|1,0,0"
)
LED_BLOCK = "112|1,0,0"
HIGH_SPEED_BLOCK = "122|1,0,0"
EXTENDED_BLOCKS = {"2g": "33|1,1,0", "5g": "33|2,1,0"}
# linkState of block 122 -> uplink bands in use
UPLINK_BANDS = {0: "none", 1: "2.4 GHz", 2: "5 GHz", 3: "both"}
FIRMWARE_BLOCK = "66|1,0,0"
FIRMWARE_CHECK_COMMAND = "main cloud -fw_checkFwVersion"
FW_STATUS_CHECK_DONE = 5
FW_STATUS_FAILED_MIN = 20000
FW_STATUS_NO_INTERNET = 20002
ONLINE_TEST_COMMAND = "main onlineTest"
# Block 4 `mode`: 0 = address from the router's DHCP, 1 = static (1 not seen on a device).
ADDRESSING_MODES = {0: "dhcp", 1: "static"}
STATUS_OK = "00000"
# First line of a login challenge: the session is gone, or (on a 401) a login was refused.
STATUS_UNAUTHORISED = "00007"
# Second line of a refused login, as the web UI reads it. Only these mean a wrong password:
# 6 always, 3 and 5 when the third line (failed attempts) is above zero.
REFUSAL_WRONG_PASSWORD = 6
REFUSAL_COUNTED_PASSWORD = frozenset({3, 5})
REFUSAL_LOCKED = 1
# No login attempts for this long after a lockout reply.
LOCKOUT_PAUSE = 600.0
# A harmless command that needs a session, run between polls so the session does not expire.
KEEP_ALIVE_COMMAND = "main lan -gwlinkstatus"
# Polls leave a taken session alone for this long, so the app or web UI stays usable.
SESSION_WAIT = 300.0
# A poll scheduled one wait later may run marginally early; do not make it wait another round.
SESSION_WAIT_TOLERANCE = 10.0
EMPTY_MAC = "00-00-00-00-00-00"
BANDS = ("2g", "5g")

# Keys that must never be kept, exposed or logged.
SECRET_KEYS = frozenset({"cPassWD", "cPskSecret", "cUsrPIN", "cKeyVal", "authKey", "cRadiusSecret"})

CLIENT_TYPE_BAND = {
    "0": "wired",
    "1": "2.4 GHz",
    "2": "2.4 GHz",
    "3": "5 GHz",
    "4": "5 GHz",
    "13": "2.4 GHz",
    "14": "5 GHz",
}

_HEADER_RE = re.compile(r"^id (\d+\|\d+,\d+,\d+)$")


class RE200Error(Exception):
    """Base error for the RE200 client."""


class RE200AuthError(RE200Error):
    """The RE200 rejected the password."""


class RE200LoginRefusedError(RE200Error):
    """The RE200 refused a login for a reason other than a wrong password."""


class RE200SessionTakenError(RE200Error):
    """The session was taken; polls are leaving it alone for a while."""


class RE200ConnectionError(RE200Error):
    """The device could not be reached."""


class RE200ResponseError(RE200Error):
    """The device returned an error status or unparsable data."""


class RE200SessionError(RE200ResponseError):
    """The logged-in session is no longer valid."""


def _status_error(status: str) -> RE200ResponseError:
    """Return the error for a response whose status line is not OK."""
    kind = RE200SessionError if status.strip() == STATUS_UNAUTHORISED else RE200ResponseError
    return kind(f"Device returned error status: {status!r}")


class RE200FirmwareCheckError(RE200ResponseError):
    """The RE200's firmware check reported a failure status (or timed out)."""

    def __init__(self, message: str, status: int | None) -> None:
        """Keep the RE200's status code."""
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """Static device information."""

    mac: str
    model: str
    hw_version: str | None
    sw_version: str | None
    ip: str | None


@dataclass(frozen=True, slots=True)
class Uplink:
    """Uplink (root AP connection) for one band."""

    band: str
    ssid: str | None
    bssid: str | None
    signal: int
    signal_bars: int
    channel: int | None
    wds_status: int | None


@dataclass(frozen=True, slots=True)
class Client:
    """A client connected (or last seen) via the extender."""

    mac: str
    ip: str | None
    name: str | None
    band: str
    online: bool


@dataclass(frozen=True, slots=True)
class Network:
    """The RE200's own LAN settings (block 4)."""

    gateway: str | None = None
    netmask: str | None = None
    dns: tuple[str, ...] = ()
    addressing: str | None = None


@dataclass(frozen=True, slots=True)
class RE200Data:
    """Everything polled from the device."""

    device: DeviceInfo
    gateway_link: bool
    uplinks: dict[str, Uplink] = field(default_factory=dict)
    extended_ssids: dict[str, str | None] = field(default_factory=dict)
    clients: dict[str, Client] = field(default_factory=dict)
    led_on: bool | None = None
    extended_enabled: dict[str, bool] = field(default_factory=dict)
    uplink_bands: str | None = None
    high_speed_mode: bool | None = None
    network: Network = field(default_factory=Network)
    radio_macs: dict[str, str] = field(default_factory=dict)
    internet: bool | None = None


@dataclass(frozen=True, slots=True)
class FirmwareCheck:
    """Result of a firmware check against TP-Link's cloud."""

    installed: str | None
    latest: str | None
    release_date: str | None
    release_notes: str | None
    title: str | None
    update_available: bool


def signal_to_bars(signal: int) -> int:
    """Map the raw uplink signal to the web UI bars (0-5)."""
    if signal > 45:
        return 5
    if signal > 35:
        return 4
    if signal > 25:
        return 3
    if signal > 15:
        return 2
    if signal > 0:
        return 1
    return 0


def parse_instr(text: str) -> str:
    """Parse a command response and return the stripped value."""
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != STATUS_OK:
        raise _status_error(lines[0] if lines else "")
    return "\n".join(lines[1:]).strip()


def parse_blocks(text: str) -> dict[str, dict[str, Any]]:
    """Parse a read response into {block_id: {key: value | {index: value}}}.

    Plain lines are `key value`; table rows are `key index value`. Values are
    URL-decoded. Secret keys are dropped.
    """
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != STATUS_OK:
        raise _status_error(lines[0] if lines else "")

    blocks: dict[str, dict[str, Any]] = {}
    current: dict[str, Any] | None = None
    for line in lines[1:]:
        if not line.strip():
            continue
        if match := _HEADER_RE.match(line):
            current = blocks.setdefault(match.group(1), {})
            continue
        if current is None:
            continue
        parts = line.split(" ", 2)
        key = parts[0]
        if key in SECRET_KEYS:
            continue
        if len(parts) == 3 and parts[1].isdigit():
            table = current.setdefault(key, {})
            if isinstance(table, dict):
                table[int(parts[1])] = unquote(parts[2])
        else:
            current[key] = unquote(line.split(" ", 1)[1]) if len(parts) > 1 else ""
    return blocks


def _scalar(block: dict[str, Any], key: str) -> str | None:
    value = block.get(key)
    return value if isinstance(value, str) else None


def _to_int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _parse_clients(block: dict[str, Any]) -> dict[str, Client]:
    macs: dict[int, str] = block.get("mac", {})
    clients: dict[str, Client] = {}
    for idx, raw_mac in macs.items():
        raw_mac = raw_mac.strip()
        if not raw_mac or raw_mac.lower() == EMPTY_MAC:
            continue
        mac = format_mac(raw_mac)
        ip = block.get("ip", {}).get(idx)
        name = (block.get("name", {}).get(idx) or "").strip() or None
        band = CLIENT_TYPE_BAND.get(block.get("type", {}).get(idx, ""), "unknown")
        online = block.get("online", {}).get(idx) == "1"
        clients[mac] = Client(
            mac=mac,
            ip=None if ip in (None, "", "0.0.0.0") else ip,
            name=name,
            band=band,
            online=online,
        )
    return clients


def build_data(text: str, instr: dict[str, str]) -> RE200Data:
    """Build RE200Data from the read response and parsed command values."""
    blocks = parse_blocks(text)
    dev = blocks.get("0|1,0,0", {})
    mac_block = blocks.get("1|1,0,0", {})
    lan = blocks.get("4|1,0,0", {})

    mac_raw = (mac_block.get("mac") or {}).get(0)
    if not mac_raw:
        raise RE200ResponseError("Device did not report its MAC address")
    hw = _scalar(dev, "hardVer")
    device = DeviceInfo(
        mac=format_mac(mac_raw),
        model=_scalar(dev, "modelName") or "RE200",
        hw_version=hw.strip() if hw else None,
        sw_version=_scalar(dev, "softVer"),
        ip=_scalar(lan, "ip"),
    )

    uplinks: dict[str, Uplink] = {}
    extended: dict[str, str | None] = {}
    extended_enabled: dict[str, bool] = {}
    for idx, band in enumerate(BANDS, start=1):
        up = blocks.get(f"32|{idx},0,0", {})
        ext = blocks.get(f"33|{idx},1,0", {})
        signal = _to_int(instr.get(f"rssi_{band}")) or 0
        uplinks[band] = Uplink(
            band=band,
            ssid=_scalar(up, "cBridgedSsid") or None,
            bssid=_scalar(up, "cBridgedBssid") or None,
            signal=signal,
            signal_bars=signal_to_bars(signal),
            channel=_to_int(instr.get(f"channel_{band}")),
            wds_status=_to_int(instr.get(f"wds_{band}")),
        )
        extended[band] = _scalar(ext, "cSsid") or None
        if (enabled := _scalar(ext, "bEnable")) is not None:
            extended_enabled[band] = enabled == "1"

    led = _scalar(blocks.get(LED_BLOCK, {}), "enable")
    high_speed = blocks.get(HIGH_SPEED_BLOCK, {})
    speed_enable = _scalar(high_speed, "enable")

    return RE200Data(
        device=device,
        gateway_link=instr.get("gwlink") == "1",
        uplinks=uplinks,
        extended_ssids=extended,
        clients=_parse_clients(blocks.get("13|1,0,0", {})),
        led_on=None if led is None else led == "1",
        extended_enabled=extended_enabled,
        uplink_bands=UPLINK_BANDS.get(_to_int(_scalar(high_speed, "linkState"))),
        high_speed_mode=None if speed_enable is None else speed_enable == "1",
        network=_parse_network(lan),
        radio_macs=_parse_radio_macs(instr),
        internet=_parse_online(instr.get("online")),
    )


def _ip_or_none(value: str | None) -> str | None:
    value = (value or "").strip()
    return None if value in ("", "0.0.0.0") else value


def _parse_network(lan: dict[str, Any]) -> Network:
    dns_block = lan.get("dns", {})
    dns = tuple(ip for _, raw in sorted(dns_block.items()) if (ip := _ip_or_none(raw)) is not None)
    return Network(
        gateway=_ip_or_none(_scalar(lan, "gateway")),
        netmask=_ip_or_none(_scalar(lan, "mask")),
        dns=dns,
        addressing=ADDRESSING_MODES.get(_to_int(_scalar(lan, "mode"))),
    )


def _parse_radio_macs(instr: dict[str, str]) -> dict[str, str]:
    macs = {}
    for band in BANDS:
        raw = (instr.get(f"mac_{band}") or "").strip()
        if raw and raw.upper() != EMPTY_MAC:
            macs[band] = format_mac(raw)
    return macs


def _parse_online(value: str | None) -> bool | None:
    """Return the online test result: 1 = internet reachable, 0 = not, else unknown."""
    value = (value or "").strip()
    if value == "1":
        return True
    if value == "0":
        return False
    if value:
        _LOGGER.debug("Unrecognised online test result %r", value)
    return None


def _firmware_block(text: str) -> dict[str, Any]:
    block = parse_blocks(text).get(FIRMWARE_BLOCK)
    if block is None:
        raise RE200ResponseError("Device did not return the firmware block")
    return block


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def parse_firmware_block(text: str, installed: str | None) -> FirmwareCheck:
    """Parse a block 66 read into a FirmwareCheck."""
    block = _firmware_block(text)
    version = _clean(_scalar(block, "version"))
    update_available = _scalar(block, "latestFlag") == "0" and version is not None
    notes = _scalar(block, "releaseLog") or ""
    notes = re.sub(r"<br\s*/?>", "\n", notes, flags=re.IGNORECASE)
    return FirmwareCheck(
        installed=installed,
        latest=version if update_available else installed,
        release_date=_clean(_scalar(block, "releaseDate")),
        release_notes=_clean(notes),
        title=_clean(_scalar(block, "title")),
        update_available=update_available,
    )


def _map_exception(err: ClientException) -> RE200Error:
    """Map a library exception from a logged-in request to our own error types."""
    cause = err.__cause__
    response = getattr(cause, "response", None)
    if isinstance(cause, HTTPError) and response is not None:
        if response.status_code == 401:
            return RE200SessionError("HTTP 401")
        return RE200ConnectionError(f"HTTP {response.status_code}")
    if cause is not None:
        return RE200ConnectionError(str(cause))
    return RE200ConnectionError(str(err))


def _refusal_codes(text: str) -> list[str]:
    """Return the status codes heading a refused login.

    Later lines are per-session strings and are never kept.
    """
    codes: list[str] = []
    for line in text.splitlines()[:3]:
        if len(line) != 5 or not line.isdigit():
            break
        codes.append(line)
    return codes


def _is_wrong_password(codes: list[str]) -> bool:
    if len(codes) < 2 or codes[0] != STATUS_UNAUTHORISED:
        return False
    reason = int(codes[1])
    if reason == REFUSAL_WRONG_PASSWORD:
        return True
    return reason in REFUSAL_COUNTED_PASSWORD and len(codes) > 2 and int(codes[2]) > 0


def _is_lockout(codes: list[str]) -> bool:
    return len(codes) > 1 and codes[0] == STATUS_UNAUTHORISED and int(codes[1]) == REFUSAL_LOCKED


def probe_model(host: str, timeout: float = 5) -> str | None:
    """Return the device model without logging in, or None on any failure.

    The RE200 answers the device-info block (id 0) unauthenticated. Blocking:
    run it in an executor.
    """
    try:
        response = requests.post(
            f"http://{host}/?code=2&asyn=0",
            # No "id " prefix: with it, an unauthenticated read gets a login challenge.
            data="0|1,0,0",
            headers={"Referer": f"http://{host}/", "Content-Type": "text/plain"},
            timeout=timeout,
        )
        if response.status_code != 200:
            return None
        model = parse_blocks(response.text).get("0|1,0,0", {}).get("modelName")
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Model probe of %s failed", host, exc_info=True)
        return None
    return model if isinstance(model, str) else None


class RE200Client:
    """Synchronous client for the RE200. Run it in an executor."""

    def __init__(self, host: str, password: str) -> None:
        """Initialise the client."""
        self._host = host
        # Pass a logger: without one the library crashes (AttributeError on None)
        # while reporting HTTP errors, which hides 401s from the re-login logic.
        self._router = TplinkRE330Router(
            f"http://{host}", password, logger=library_logger(), timeout=10
        )
        self._logged_in = False
        # Monotonic deadlines: no logins after a lockout; no polling logins after a taken session.
        self._locked_until: float | None = None
        self._wait_until: float | None = None
        # Called after every successful login.
        self.on_login: Callable[[], None] | None = None
        # The radio MACs never change: read them once per client.
        self._radio_macs: dict[str, str] = {}
        # One session, several coordinators: never interleave requests.
        self._lock = threading.Lock()

    def login(self) -> None:
        """Log in to the device."""
        with self._lock:
            self._login()

    def _login(self) -> None:
        if self._locked_until is not None and _monotonic() < self._locked_until:
            self._logged_in = False
            raise RE200LoginRefusedError("Login is locked out; waiting before trying again")
        try:
            self._router.authorize()
        except ClientException as err:
            self._logged_in = False
            raise self._map_login_exception(err) from err
        except requests.RequestException as err:
            # The library does not wrap its first request (session init).
            self._logged_in = False
            raise RE200ConnectionError(str(err)) from err
        self._logged_in = True
        self._locked_until = self._wait_until = None
        if self.on_login:
            self.on_login()

    def _map_login_exception(self, err: ClientException) -> RE200Error:
        """Classify a failed login by the RE200's reply, not by the HTTP status alone."""
        response = getattr(err.__cause__, "response", None)
        if response is None or response.status_code != 401:
            return _map_exception(err)
        codes = _refusal_codes(response.text)
        if _is_wrong_password(codes):
            return RE200AuthError("The RE200 rejected the password")
        if _is_lockout(codes):
            self._locked_until = _monotonic() + LOCKOUT_PAUSE
        return RE200LoginRefusedError(f"Login refused (codes: {' '.join(codes) or 'none'})")

    def logout(self) -> None:
        """Log out of the device, if logged in."""
        with self._lock:
            if self._logged_in:
                self._logged_in = False
                self._router.logout()

    def _read(self) -> RE200Data:
        try:
            text = self._router._post_data(READ_REQUEST, code=2, asyn=0)  # noqa: SLF001
            instr = {
                "rssi_2g": self._cmd("wlan getRootApRssi 2g"),
                "rssi_5g": self._cmd("wlan getRootApRssi 5g"),
                "gwlink": self._cmd("main lan -gwlinkstatus"),
                "channel_2g": self._cmd("wlan channel 2g"),
                "channel_5g": self._cmd("wlan channel 5g"),
                "wds_2g": self._cmd("wlan wdsstatus 2g"),
                "wds_5g": self._cmd("wlan wdsstatus 5g"),
            }
            if not self._radio_macs:
                self._radio_macs = {
                    f"mac_{band}": self._cmd(f"wlan getWirelessMac {band}") for band in BANDS
                }
            instr.update(self._radio_macs)
            instr["online"] = self._optional_cmd(ONLINE_TEST_COMMAND)
        except ClientException as err:
            raise _map_exception(err) from err
        except (ValueError, TypeError, UnicodeDecodeError) as err:
            # An undecryptable body usually means the session was replaced.
            raise RE200SessionError(f"Unreadable response: {err}") from err
        return build_data(text, instr)

    def _cmd(self, command: str) -> str:
        return parse_instr(self._router._post_data(command, code=0, asyn=0))  # noqa: SLF001

    def _optional_cmd(self, command: str) -> str | None:
        """Run a command whose failure must not fail the whole poll."""
        try:
            return self._cmd(command)
        except (RE200ResponseError, ValueError, TypeError, UnicodeDecodeError) as err:
            _LOGGER.debug("%s failed: %s", command, err)
            return None

    def _with_session(self, func: Callable[[], _T]) -> _T:
        """Run func, re-authenticating once if the session is stale."""
        if not self._logged_in:
            self._login()
            return func()
        try:
            return func()
        except RE200Error as err:
            _LOGGER.debug("Request failed (%s); re-authenticating once", err)
            self._login()
            return func()

    def _stand_aside(self, err: RE200SessionError) -> None:
        """Give up a session someone else has taken, and leave it with them for a while."""
        _LOGGER.debug("Session no longer valid (%s); leaving it alone for a while", err)
        self._logged_in = False
        self._wait_until = _monotonic() + SESSION_WAIT

    def keep_alive(self) -> None:
        """Make one small read so an idle session does not expire. Never logs in."""
        with self._lock:
            if not self._logged_in:
                return
            try:
                try:
                    self._cmd(KEEP_ALIVE_COMMAND)
                except ClientException as err:
                    raise _map_exception(err) from err
                except (ValueError, TypeError, UnicodeDecodeError) as err:
                    raise RE200SessionError(f"Unreadable response: {err}") from err
            except RE200SessionError as err:
                self._stand_aside(err)
            except RE200Error as err:
                # The next poll reports a device that stays unreachable.
                _LOGGER.debug("Keep-alive failed: %s", err)

    def _in_background(self, func: Callable[[], _T]) -> _T:
        """Run func for a poll, standing aside if someone else has taken the session."""
        if self._wait_until is not None:
            if _monotonic() < self._wait_until - SESSION_WAIT_TOLERANCE:
                raise RE200SessionTakenError("The session was taken; waiting before logging in")
            self._wait_until = None
        if not self._logged_in:
            self._login()
            return func()
        try:
            return func()
        except RE200SessionError as err:
            self._stand_aside(err)
            message = "The session was taken; waiting before logging in"
            raise RE200SessionTakenError(message) from err
        except RE200Error as err:
            _LOGGER.debug("Request failed (%s); re-authenticating once", err)
            self._login()
            return func()

    def fetch(self) -> RE200Data:
        """Poll all data. A taken session is not taken back until the wait is over."""
        with self._lock:
            return self._in_background(self._read)

    def _write_block(self, block: str, key: str, value: int) -> None:
        body = f"id {block}\r\n{key} {value}\r\n"
        try:
            text = self._router._post_data(body, code=1, asyn=0)  # noqa: SLF001
        except ClientException as err:
            raise _map_exception(err) from err
        except (ValueError, TypeError, UnicodeDecodeError) as err:
            raise RE200SessionError(f"Unreadable response: {err}") from err
        # A dropped session answers with a login challenge: not "00000", so it raises here.
        parse_instr(text)

    def _write(self, block: str, key: str, value: int) -> None:
        """Write one key of a block, re-authenticating once if the session is stale."""
        with self._lock:
            self._with_session(lambda: self._write_block(block, key, value))

    def set_led(self, on: bool) -> None:
        """Turn the LED on or off."""
        self._write(LED_BLOCK, "enable", int(on))

    def set_extended_wifi(self, band: str, on: bool) -> None:
        """Turn the extended network of one band ("2g" or "5g") on or off."""
        self._write(EXTENDED_BLOCKS[band], "bEnable", int(on))

    def _reboot(self) -> None:
        try:
            self._router.reboot()
        except ClientException as err:
            raise _map_exception(err) from err

    def reboot(self) -> None:
        """Restart the RE200. It is offline for about a minute."""
        with self._lock:
            self._with_session(self._reboot)
            # The session dies with the reboot.
            self._logged_in = False

    def _firmware_status(self) -> tuple[int | None, str]:
        try:
            text = self._router._post_data(FIRMWARE_BLOCK, code=2, asyn=0)  # noqa: SLF001
        except ClientException as err:
            raise _map_exception(err) from err
        except (ValueError, TypeError, UnicodeDecodeError) as err:
            raise RE200SessionError(f"Unreadable response: {err}") from err
        return _to_int(_scalar(_firmware_block(text), "status")), text

    def _check_firmware(
        self, installed: str | None, poll_interval: float, timeout: float
    ) -> FirmwareCheck:
        try:
            self._cmd(FIRMWARE_CHECK_COMMAND)
        except ClientException as err:
            raise _map_exception(err) from err
        except (ValueError, TypeError, UnicodeDecodeError) as err:
            raise RE200SessionError(f"Unreadable response: {err}") from err
        waited = 0.0
        while True:
            _sleep(poll_interval)
            waited += poll_interval
            status, text = self._firmware_status()
            if status == FW_STATUS_CHECK_DONE:
                return parse_firmware_block(text, installed)
            if status is not None and status >= FW_STATUS_FAILED_MIN:
                raise RE200FirmwareCheckError(f"Firmware check failed (status {status})", status)
            if waited >= timeout:
                raise RE200FirmwareCheckError(f"Firmware check timed out (status {status})", status)

    def check_firmware(
        self,
        installed: str | None = None,
        poll_interval: float = 1.5,
        timeout: float = 30,
    ) -> FirmwareCheck:
        """Ask the RE200 to check TP-Link's cloud for new firmware and wait for the result."""
        with self._lock:
            return self._in_background(
                lambda: self._check_firmware(installed, poll_interval, timeout)
            )
