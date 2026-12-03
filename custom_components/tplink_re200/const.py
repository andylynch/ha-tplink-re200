"""Constants for the TP-Link RE200 integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "tplink_re200"
DEFAULT_HOST = ""
SCAN_INTERVAL = timedelta(minutes=5)
FIRMWARE_SCAN_INTERVAL = timedelta(days=7)
# Consecutive wrong-password polls before the user is asked for the password.
AUTH_FAILURE_LIMIT = 3
