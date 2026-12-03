"""Shared fixtures."""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.tplink_re200.api import build_data
from custom_components.tplink_re200.const import DOMAIN

LOGIN_CHALLENGE = "00007\r\n00003\r\n00001\r\nsalt\r\ntable\r\n00000"
# Reply to a login with a wrong password, as recorded from the device.
WRONG_PASSWORD = LOGIN_CHALLENGE
FIXTURES = Path(__file__).parent / "fixtures"
MAC = "02:00:00:00:01:d8"
HOST = "192.0.2.10"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading custom integrations in all tests."""


@pytest.fixture
def read_text() -> str:
    """Return the raw read response fixture (CRLF preserved)."""
    with (FIXTURES / "read_status.txt").open(encoding="utf-8", newline="") as f:
        return f.read()


@pytest.fixture
def instr() -> dict[str, str]:
    """Return recorded command responses."""
    return json.loads((FIXTURES / "instr.json").read_text(encoding="utf-8"))


class FakeRouter:
    """Stand-in for TplinkRE330Router serving fixture data."""

    instances: list[FakeRouter] = []
    read_text = ""
    instr: dict[str, str] = {}
    authorize_errors: list[Exception] = []
    post_errors: list[Exception] = []
    fw_reads: list[str] = []
    fw_commands = 0
    writes: list[tuple[str, int]] = []
    challenges = 0
    reboot = MagicMock()

    def __init__(self, host, password, username="admin", **kwargs):
        self.host = host
        self.password = password
        self.logger = kwargs.get("logger")
        self.authorize_calls = 0
        self.logout_calls = 0
        FakeRouter.instances.append(self)

    def authorize(self):
        self.authorize_calls += 1
        if FakeRouter.authorize_errors:
            raise FakeRouter.authorize_errors.pop(0)

    def logout(self):
        self.logout_calls += 1

    def _post_data(self, text, code=2, asyn=1):
        if FakeRouter.post_errors:
            raise FakeRouter.post_errors.pop(0)
        if FakeRouter.challenges:
            FakeRouter.challenges -= 1
            return LOGIN_CHALLENGE
        if code == 1:
            FakeRouter.writes.append((text, code))
            FakeRouter.apply_write(text)
            return "00000\r\n"
        if code == 2 and text == "66|1,0,0":
            reads = FakeRouter.fw_reads
            return reads.pop(0) if len(reads) > 1 else reads[0]
        if code == 0 and text == "main cloud -fw_checkFwVersion":
            FakeRouter.fw_commands += 1
            return "00000\r\n"
        if code == 2:
            return FakeRouter.read_text
        return FakeRouter.instr[text]

    @classmethod
    def apply_write(cls, body):
        """Make later reads reflect a write."""
        lines = body.replace("\r\n", "\n").split("\n")
        block = lines[0].removeprefix("id ")
        key, value = lines[1].split(" ", 1)
        pattern = re.compile(
            rf"(^id {re.escape(block)}\r\n(?:(?!id ).*\r\n)*?{key} )[^\r\n]*", re.MULTILINE
        )
        cls.read_text, count = pattern.subn(rf"\g<1>{value}", cls.read_text, count=1)
        assert count == 1, body


def read_fixture(name: str) -> str:
    """Return a raw fixture file with CRLF line endings."""
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


@pytest.fixture
def fake_router(read_text, instr):
    """Patch the router class used by the api module."""
    FakeRouter.instances = []
    FakeRouter.read_text = (
        read_text.rstrip()
        + "\r\n"
        + read_fixture("read_led.txt")
        + read_fixture("read_high_speed.txt")
    )
    FakeRouter.writes = []
    FakeRouter.challenges = 0
    FakeRouter.reboot = MagicMock()
    FakeRouter.instr = dict(instr)
    FakeRouter.authorize_errors = []
    FakeRouter.post_errors = []
    FakeRouter.fw_reads = [read_fixture("fw_available.txt")]
    FakeRouter.fw_commands = 0
    with (
        patch("custom_components.tplink_re200.api.TplinkRE330Router", FakeRouter),
        patch("custom_components.tplink_re200.api._sleep"),
    ):
        yield FakeRouter


@pytest.fixture
def mock_entry() -> MockConfigEntry:
    """Return a config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        data={CONF_HOST: HOST, CONF_PASSWORD: "secret"},
        unique_id=MAC,
        title=f"RE200 ({HOST})",
    )


def enable_trackers(hass, entry, fake_router) -> None:
    """Pre-register the client trackers as enabled.

    Trackers are disabled by default; an existing registry entry keeps the user's choice,
    which is how a user enables the clients they want to track.
    """
    registry = er.async_get(hass)
    for mac, client in build_data(fake_router.read_text, fake_router.instr).clients.items():
        registry.async_get_or_create(
            "device_tracker",
            DOMAIN,
            mac,
            config_entry=entry,
            disabled_by=None,
            suggested_object_id=client.name or mac,
        )


@pytest.fixture
async def setup_entry(hass, mock_entry, fake_router):
    """Set up the integration with the fake router (client trackers enabled)."""
    mock_entry.add_to_hass(hass)
    enable_trackers(hass, mock_entry, fake_router)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return mock_entry
