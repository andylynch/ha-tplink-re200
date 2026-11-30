# TP-Link RE200 for Home Assistant

A Home Assistant custom integration (`tplink_re200`) for the TP-Link RE200 v5 range extender.
It polls the extender's local web API (no cloud) and exposes uplink and client state.

Tested on: RE200 v5.0, firmware 1.0.23 Build 230418 Rel.60395n.

## Install

### HACS

1. HACS → three-dot menu → Custom repositories.
2. Add `https://github.com/andylynch/ha-tplink-re200`, category Integration.
3. Download "TP-Link RE200", then restart Home Assistant.

### Manual

Copy `custom_components/tplink_re200` to `/config/custom_components/` and restart Home Assistant.

## Configure
ª
Settings → Devices & services → Add integration → "TP-Link RE200".

- Host: the extender's IP address.
- Password: the extender's web UI password. **If the RE200 is bound to a TP-Link ID (for example
  set up via the Tether app), this is your TP-Link ID password.**
  Like every UI-configured integration, Home Assistant keeps it in its config-entry storage
  (`/config/.storage/core.config_entries`), not in `secrets.yaml`, which only applies to YAML config.
  It is never logged, and diagnostics redact it. Because that password unlocks your TP-Link
  account, keep Home Assistant backups private.

If the password later changes, Home Assistant starts a reauth flow. The integration polls every 60 s.

### Discovery

Home Assistant discovers the RE200 by DHCP (hostname `re200*` or MAC prefix `24:2F:D0`). It checks
the model without logging in, then shows a "Discovered" card that asks only for the password.

![Discovered card in Settings → Devices & services](docs/images/discovery-card.png)

- The card appears once Home Assistant sees the RE200's DHCP traffic, or its periodic network scan
  resolves the hostname. Rebooting the extender forces it.
- Home Assistant must be on the same LAN segment as the RE200.
- Adding it manually via "Add integration" still works.
- If an already configured RE200 gets a new IP address, discovery updates the stored host.

## Entities

| Platform | Entity | Notes |
|----------|--------|-------|
| binary_sensor | Gateway link | Connectivity; the "online" entity |
| binary_sensor | Uplink 2.4 GHz / 5 GHz | Connected |
| sensor | Uplink signal 2.4 GHz / 5 GHz | Raw web UI scale, 0 to ~60. **Not dBm.** Attributes: `ssid`, `bssid` |
| sensor | Uplink signal bars 2.4 GHz / 5 GHz | 0 to 5, using the web UI thresholds (>0 / 15 / 25 / 35 / 45) |
| sensor | Connected clients | Count |
| sensor | Firmware version | Diagnostic; the installed version |
| sensor | Channel 2.4 GHz / 5 GHz | |
| sensor | IP address | Diagnostic |
| sensor | Uplink bands | Enum: none / 2.4 GHz / 5 GHz / both (block 122 `linkState`). Attribute: `high_speed_mode` |
| switch | LED | Config; the status LED. Write verified on a real RE200 |
| switch | Extended Wi-Fi 2.4 GHz / 5 GHz | Config; turns the extended network of that band on or off. See the note below |
| button | Restart | Config; reboots the RE200 |
| update | Firmware | Config; notification only (no install). Shows the latest version, summary and release notes |
| device_tracker | One per client behind the extender | MAC, name, IP, band; source type router |

## Controls

- **LED**: the write was verified on a real RE200 (v5, firmware 1.0.23).
- **Extended Wi-Fi 2.4 GHz / 5 GHz**: use the same write format as the LED (and as the
  `tplinkrouterc6u` library's `set_wifi`), but have **not been tested on the device yet**. Turning
  off an extended band disconnects the clients on it. Home Assistant reaches the RE200 over the main
  network (its uplink), so you do not lose control of the extender.
- **Restart**: the RE200 is offline for about a minute, so its entities show as unavailable until it
  is back.
- If a write finds the session dropped (the RE200 allows one admin web session), the integration
  logs in again and retries once. A failed write raises an error in Home Assistant.
- The switches are only created if the RE200 reports the matching setting at startup.

## Firmware updates

The Firmware update entity asks the RE200 to check TP-Link's cloud for new firmware once a week
(and once when Home Assistant starts), then shows the result and the release notes. To force a
check, call the `homeassistant.update_entity` action on it. Installing is not supported from Home
Assistant: upgrade from the RE200 web UI or the Tether app. A firmware upgrade could change the
unofficial API, so re-test the integration after upgrading.

## Limitations

- No uplink link rate / PHY rate.
- No per-client signal or speed.
- Uptime and traffic counters are always 0 on this firmware, so they are not exposed.
- The RE200 allows one admin web session. Logging into the web UI in a browser may log Home
  Assistant out (it logs in again on the next poll), or the reverse.
- The API is unofficial and undocumented; firmware updates may break it.
- Other RE200 hardware versions are not supported (v1 to v4 use an older plain-cookie web UI).
- The API returns the extended network Wi-Fi password and WPS PIN in plain text to any logged-in
  session. This integration never stores or exposes them.

See [docs/API.md](docs/API.md) for the protocol reference.

## Credits

Built on [tplinkrouterc6u](https://github.com/AlexandrErohin/TP-Link-Archer-C6U) by AlexandrErohin
(`TplinkRE330Router`).

## Development

```sh
python3.14 -m venv .venv && .venv/bin/pip install -r requirements_test.txt && .venv/bin/pytest
```

Fixtures in `tests/fixtures` are recorded from a real RE200 with secrets redacted and client
MACs and names anonymised.

## License

MIT
