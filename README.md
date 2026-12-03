# TP-Link RE200 for Home Assistant

A Home Assistant custom integration (`tplink_re200`) for the TP-Link RE200 v5 range extender.
It polls the extender's local web API (no cloud) and exposes uplink and client state.

Tested on one RE200 v5.0, with firmware 1.0.23 Build 230418 Rel.60395n, 1.0.50 Build 250821
Rel.58303n and 1.1.0 Build 250829 Rel.52371n. Readings and the LED switch work on the device with
all three. The extended Wi-Fi switches
have not been tested on the device.

## Support

Questions and reports from other owners: the
[community forum thread](https://community.home-assistant.io/t/new-custom-integration-tp-link-re200-wifi-range-extender/1037813).
Bugs: [GitHub issues](https://github.com/andylynch/ha-tplink-re200/issues).

## Install

### Marketplace (formerly HACS)

1. Marketplace → three-dot menu → Custom repositories.
2. Add `https://github.com/andylynch/ha-tplink-re200`, category Integration.
3. Download "TP-Link RE200", then restart Home Assistant.

### Manual

Copy `custom_components/tplink_re200` to `/config/custom_components/` and restart Home Assistant.

## Configure

Settings → Devices & services → Add integration → "TP-Link RE200".

- Host: the extender's IP address.
- Password: the extender's web UI password. **If the RE200 is bound to a TP-Link ID (for example
  set up via the Tether app), this is your TP-Link ID password.**
  Like every UI-configured integration, Home Assistant keeps it in its config-entry storage
  (`/config/.storage/core.config_entries`), not in `secrets.yaml`, which only applies to YAML config.
  It is never logged, and diagnostics redact it. Because that password unlocks your TP-Link
  account, keep Home Assistant backups private.

The integration polls every 5 minutes: it is meant for passive network monitoring, so client
presence and uplink readings can be a few minutes old. Each poll logs in, reads and logs out (the
RE200 ends a session after about 4 to 5 minutes anyway).

If the password later changes, Home Assistant starts a reauth flow after 3 polls in a row are
refused as a wrong password (about 15 minutes). Other refused logins are retried at the next poll;
after a lockout (too many failed attempts) the integration waits 10 minutes before logging in.

### Discovery

Home Assistant discovers the RE200 by DHCP (hostname `re200*` or MAC prefix `24:2F:D0`). It checks
the model without logging in, then shows a "Discovered" card that asks only for the password.

![Discovered card in Settings → Devices & services](docs/images/discovery-card.png)

- The card appears once Home Assistant sees the RE200's DHCP traffic, or its periodic network scan
  resolves the hostname. Rebooting the extender forces it.
- Home Assistant must be on the same LAN segment as the RE200.
- Adding it manually via "Add integration" still works.
- If the extender's address changes, use *Reconfigure* on the integration to change the host (the
  device must be the same RE200).
- If an already configured RE200 gets a new IP address, discovery updates the stored host.

## Entities

| Platform | Entity | Notes |
|----------|--------|-------|
| binary_sensor | Gateway link | Connectivity; the "online" entity |
| binary_sensor | Uplink 2.4 GHz / 5 GHz | Connected |
| sensor | Uplink signal 2.4 GHz / 5 GHz | Raw web UI scale, 0 to ~60. **Not dBm.** Attributes: `ssid`, `bssid` |
| sensor | Uplink signal bars 2.4 GHz / 5 GHz | 0 to 5, using the web UI thresholds (>0 / 15 / 25 / 35 / 45) |
| sensor | Connected clients | Count of online clients. Attribute `clients`: list of `mac`, `name`, `ip`, `band` (not stored by the recorder) |
| sensor | Firmware version | Diagnostic; the installed version |
| sensor | Channel 2.4 GHz / 5 GHz | |
| sensor | IP address | Diagnostic. The device card's Visit link uses this IP and follows IP changes |
| sensor | Gateway / Subnet mask / DNS servers | Diagnostic; the RE200's own LAN settings (block 4). Unused DNS slots are left out |
| sensor | Addressing | Diagnostic; enum `dhcp` / `static` (block 4 `mode`; 0 = DHCP seen on a device, 1 = static assumed) |
| sensor | Radio MAC 2.4 GHz / 5 GHz | Diagnostic; read once per start (`wlan getWirelessMac`) |
| sensor | Uplink access point 2.4 GHz / 5 GHz | Diagnostic; BSSID of the access point the RE200 is bridged to |
| sensor | Firmware check / Last firmware check | Diagnostic; result (`up_to_date`, `update_available`, `no_internet`, `check_failed`) and time of the latest weekly check |
| binary_sensor | Internet | Diagnostic, connectivity; the RE200's own online test (`main onlineTest`). 2 = connected, other numbers = disconnected; unknown while connecting (1) or if the test fails |
| sensor | Uplink bands | Enum: none / 2.4 GHz / 5 GHz / both (block 122 `linkState`). Attribute: `high_speed_mode` |
| switch | LED | Config; the status LED. Write verified on a real RE200 |
| switch | Extended Wi-Fi 2.4 GHz / 5 GHz | Config; turns the extended network of that band on or off. See the note below |
| button | Restart | Config; reboots the RE200 |
| update | Firmware | Config; notification only (no install). Shows the latest version, summary and release notes, which start with a link to the RE200's web UI for installing |
| device_tracker | One per client behind the extender | **Disabled by default**, see below. MAC, name, IP, band; source type router |

## Device trackers

One tracker is created per client the extender has seen, but they are **disabled by default**
(Home Assistant's default for scanner trackers: most network clients are not worth tracking).
Enable the clients you want in *Settings > Devices & services > Entities* (show disabled entities,
select the tracker, then enable it in its settings).

- Each tracker is attached to a device for the client, found by its MAC address and named after
  the client (or its MAC if the RE200 reports no name). If another integration already knows the
  device, the tracker joins it.
- Duplicates: a phone or laptop may already have a tracker from the companion app or from your main
  router's integration. Pick one source per device, or use a person entity with several trackers.
- An RE200 tracker is `not_home` whenever the client is not connected to *this* extender, including
  when it roams to another access point. Do not use it alone for presence detection.
- Home Assistant 2026.11 or newer is required for the device link; the minimum in `hacs.json` is
  2026.11.0.

## Controls

- **LED**: the write was verified on a real RE200 (v5, firmware 1.0.23).
- **Extended Wi-Fi 2.4 GHz / 5 GHz**: use the same write format as the LED (and as the
  `tplinkrouterc6u` library's `set_wifi`), but have **not been tested on the device yet**. Turning
  off an extended band disconnects the clients on it. Home Assistant reaches the RE200 over the main
  network (its uplink), so you do not lose control of the extender.
- **Restart**: the RE200 is offline for about a minute, so its entities show as unavailable until it
  is back.
- Switches and Restart act at once: they log in, which ends an app or web UI session. If a write
  fails, the integration logs in again and retries once. A failed write raises an error in Home
  Assistant.
- The switches are only created if the RE200 reports the matching setting at startup.

## Firmware updates

The Firmware update entity asks the RE200 to check TP-Link's cloud for new firmware once a week
(and once when Home Assistant starts), then shows the result and the release notes. To force a
check, call the `homeassistant.update_entity` action on it. Installing is not supported from Home
Assistant: when an update exists, the release notes start with an **Install on the RE200** link to
the web UI (Firmware Upgrade, under System Tools); the Tether app works too. A firmware upgrade could change the
unofficial API, so re-test the integration after upgrading.

## Limitations

- No uplink link rate / PHY rate.
- Per-client signal and speed are not exposed (firmware 1.0.50 reports them; 1.0.23 does not).
- Uptime and traffic counters are always 0 on firmware 1.0.23, so they are not exposed.
- The RE200 allows one admin web session, and a new login takes it from whoever holds it. **If you
  are in the Tether app or web UI when Home Assistant polls (every 5 minutes), you are signed
  out.** Home Assistant holds the session only for the moment of each poll. For longer work on the
  RE200, disable the integration meanwhile. If you log in during a poll, Home Assistant keeps its
  last readings and tries again at the next one.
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

The library's handled HTTP errors (for example the 401 when a browser takes the RE200's single
admin session during a poll) are logged at debug level (logger `tplinkrouterc6u`); failures that persist surface
through the normal Home Assistant update-failed messages.

Fixtures in `tests/fixtures` are recorded from a real RE200 with secrets redacted and client
MACs and names anonymised.

## License

MIT, see [LICENSE](LICENSE).

The integration depends on [tplinkrouterc6u](https://github.com/AlexandrErohin/TP-Link-Archer-C6U),
which is licensed GPLv3 or later. Home Assistant installs it separately; none of its code is
included in this repository.

## Trademarks

TP-Link and the TP-Link logo are trademarks of TP-Link Systems Inc. The logo in
`custom_components/tplink_re200/brand/` comes from the
[Home Assistant brands](https://github.com/home-assistant/brands) repository and is used only to
identify the device. This project is not affiliated with or endorsed by TP-Link.
