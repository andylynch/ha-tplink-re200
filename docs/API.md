# TP-Link RE200 v5 local web API

Reference for the local web API of the RE200 v5 (firmware 1.0.23 Build 230418). This API is
unofficial and undocumented; everything here was worked out from the web UI and the
`tplinkrouterc6u` library (`TplinkRE330Router`). Firmware updates may change it.

## Transport

Every call is `POST http://<host>/?code=<op>&asyn=<0|1>[&id=<token>]`.

- The `Referer: http://<host>/` header is required.
- Bodies are CRLF-separated text lines.
- After login, request and response bodies are encrypted.
- The first line of a response is a status; `00000` means OK.

### Op codes

| code | Operation |
|------|-----------|
| 0 | Run command |
| 1 | Write block |
| 2 | Read blocks |
| 6 | Reboot |
| 7 | Login |
| 8 | Return requester's MAC |
| 11 | Logout |
| 16 | Key exchange (get/set) |
| 18 | Cloud (TP-Link ID) login |

## Login

| Step | Request | Result |
|------|---------|--------|
| 1 | `GET /` | Loads the web UI (session start). |
| 2 | `POST ?code=7&asyn=1`, no body | HTTP 401. Body lines 3 and 4 are per-session strings. |
| 3 | Compute the token (below) | Sent as `&id=<token>` on every later call. |
| 4 | `POST ?code=16`, body `get` | RSA exponent, modulus and sequence number. |
| 5 | Client side | Generate an AES key and IV. |
| 6 | `POST ?code=7&asyn=0&id=<token>` | 200 = logged in; 401 = refused (see Refused logins). |
| 7 | `POST ?code=16&id=<token>`, body `set <RSA-encrypted AES key string>` | AES key installed for the session. |

A successful login takes the single admin session from whoever holds it: on 2026-12-03 a login
from a script succeeded and the Tether app showed "network management force stopped".

A session lasts only about 4 to 5 minutes, whatever is done with it. Measured on 2026-12-03
(firmware 1.0.23), with Home Assistant disabled and the app and web UI kept off the device:

| Between login and the end | Last good read | First failed read |
|---------------------------|----------------|-------------------|
| Nothing | at login | 310 s |
| `main lan -gwlinkstatus` every 60 s | 180 s | 240 s |
| Block `112\|1,0,0` read every 60 s | 240 s | 300 s (HTTP 401) |

The exact cutoff is unknown. Because a session cannot be held between polls, the integration logs
in, works and logs out each time.

### Refused logins

The 401 body is plain text: `00007`, a sub-code, for some sub-codes the number of failed attempts,
then per-session strings. Recorded for one wrong password at step 6 (2026-12-03):
`00007`, `00003`, `00001`, two per-session strings, `00000`.

Sub-codes as the web UI JavaScript reads them (only 3 has been seen from the device):

| Sub-code | Web UI behaviour |
|----------|------------------|
| 0 | "Unable to log in. Please try again later." |
| 1 | Locked out after 10 attempts ("try again in 2 hours") |
| 2 | "Timeout. Please log in again." |
| 3, 5 | Wrong password, if the attempt count is above 0 |
| 4 | No message |
| 6 | Wrong password |

The integration treats only 6, and 3 or 5 with a count above 0, as a wrong password, and asks for
the password after 3 such polls in a row. Note that the challenge recorded for a dropped session
(below) carries the same `00003` / `00001`.

### Token

The password is scrambled with the fixed key `RDpbLfCPsJZ7fiv` against a fixed 255-character
table, then scrambled again using the two per-session strings (key = line 3, table = line 4),
and URL-encoded.

Scrambling:

```python
def scramble(a, b, table):
    out = ""
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else chr(187)
        y = b[i] if i < len(b) else chr(187)
        out += table[(ord(x) ^ ord(y)) % len(table)]
    return out
```

The shorter string is padded with `chr(187)`.

### Encrypted bodies

After step 7 a request body is:

```
sign=<RSA("<aeskey>&s=<seq+len(data)>") in 53-char chunks>\r\n
data=<base64 AES-CBC(plaintext)>
```

The response is base64 AES, or a bare `0000N` code.

## Reads (code=2)

Body: `<block>|<unit>,<sub>,0` (an `id ` prefix is optional); several reads are joined with `#`.

Response: an `id <block>` header, then `key value` lines; tables are `key <index> value`.
Values are URL-encoded.

Block 0 (device info, incl. `modelName`) is readable without logging in (`POST /?code=2&asyn=0`,
plain-text body `id 0|1,0,0`, `Referer` set). DHCP discovery uses it to confirm the model.

| Block | Content |
|-------|---------|
| `0\|1,0,0` | Device info (model, hardware/firmware versions, device IDs). Readable without login. |
| `1\|1,0,0` | Mode (3 = range extender); `mac 0` = RE200 MAC. |
| `4\|1,0,0` | LAN ip, mask, gateway, dns (two slots, unused = `0.0.0.0`), mode (0 = DHCP; 1 assumed static). |
| `13\|1,0,0` | Client table: 41 slots, columns `ip`, `mac`, `name`, `type` (0 wired, 1 2.4 GHz, 3 5 GHz), `online`, `DevType`. Unused slots have ip `0.0.0.0`. |
| `23\|1,0,0` | IP status (`upTime` and traffic counters always 0). |
| `25\|1,0,0` | DHCP client (hostname, last lease). |
| `32\|1,0,0`, `32\|2,0,0` | Uplink settings 2.4/5 GHz (`cBridgedSsid`, `cBridgedBssid`). Also contains the uplink Wi-Fi password. |
| `33\|1,1,0`, `33\|2,1,0` | Extended network 2.4/5 GHz (`cSsid`, `bEnable`). Also contains the Wi-Fi password and WPS PIN in plain text. |
| `34\|n,0,0` | Wi-Fi scan results. |
| `50\|1,0,0` | Language. Readable without login. |
| `66\|1,0,0` | Firmware check state (see below). |
| `112\|1,0,0` | LED on/off (writable). |

### Block 66: firmware check

Fields: `type`, `version` (latest, empty until a check finishes), `releaseDate`, `releaseLog`
(`<br/>` line breaks, URL-encoded), `url`, `start`, `status`, `progress`, `title`, `latestFlag`
(`0` = an update exists, `1` = up to date). Before any check: `status 0`, `latestFlag 1`, empty
version. Observed during a check: `status` 4, 4, 5 at 1.5 s intervals.

| `status` | Meaning |
|----------|---------|
| 0 | Default |
| 1 | Downloading |
| 2 | Download success |
| 3 | Verify success |
| 4 | Checking |
| 5 | Check-update success |
| 11 | Preparing |
| 20000 | Download failed |
| 20001 | Verify failed |
| 20002 | No internet |
| 20003 | Check failed |
| 20004 | Alloc failed |
| 20005 | Upgrading |
| 20006 | Fail |
| 20007 | Success |

## Writes (code=1)

Body (plaintext as sent by the integration, CRLF-separated): `id <block>\r\n<key> <value>\r\n`.
Response: `00000\r\n`. A following read of the block shows the new value.

Verified on the device: `id 112|1,0,0\r\nenable 0\r\n` (LED off). Not yet verified on the device:
`id 33|1,1,0\r\nbEnable 0\r\n` (extended 2.4 GHz off) and `id 33|2,1,0\r\nbEnable 0\r\n` (5 GHz).
Note `bEnable` (on/off) is not `bEnabled`, which is a different flag in the same block.

Reboot is code=6, asyn=1, with the token and no body (`TplinkRE330Router.reboot()`).

### Session dropped

The RE200 allows one admin web session. After it is dropped (for example by a browser login), ANY
request returns HTTP 200 with a login challenge instead of the data:

```
00007\r\n00003\r\n00001\r\n<salt>\r\n<table>\r\n00000
```

A held session has also been answered with HTTP 403, seen once just after another login and
logout. A poll or firmware check that gets the challenge, a 401, a 403 or a body that cannot be
decrypted after logging in does not log in again; the next poll does. A write logs in again at once
and retries once.

### Other blocks

| Block | Meaning |
|-------|---------|
| `112\|1,0,0` | LED: `enable` (1 on, 0 off) |
| `113\|1,0,0` | Night mode: `enable`, `timeStart`, `timeEnd` |
| `114\|1,0,0` | Scheduled reboot |
| `115\|1,0,0` | Power schedule |
| `122\|1,0,0` | High Speed Mode: `enable`, `configType`, `mode`, `linkState`, `previousLink` |

Block 122 example: `enable 0`, `configType 0`, `mode 0`, `linkState 3`, `previousLink 51`.
`linkState` (from the web UI JavaScript): 0 no uplink, 1 2.4 GHz only, 2 5 GHz only, 3 both bands.
`enable` is High Speed Mode (one band dedicated to backhaul). `mode` is not fully understood.
Blocks 113 to 115 are listed from the web UI; the integration does not use them.

## Commands (code=0)

Response: `00000\r\n<value>`.

| Command | Meaning |
|---------|---------|
| `wlan getRootApRssi 2g\|5g` | Uplink signal on the web UI 0 to ~60 scale (not dBm); 0 = not connected. Bars at >0 / 15 / 25 / 35 / 45. |
| `main lan -gwlinkstatus` | 1 = gateway link up. |
| `wlan wdsstatus 2g\|5g` | Uplink state (5 while connected). |
| `wlan channel 2g\|5g` | Current channel. |
| `wlan getWirelessMac 2g\|5g` | Radio MAC. |
| `wlan scan ...` / `wlan scanStatus ...` | Site survey. |
| `main onlineTest` | Internet check. As the web UI's network map reads it: 2 = connected (seen on the device), 1 = connecting, anything else = disconnected. |
| `main cloud -fw_checkFwVersion` | Starts a firmware check against TP-Link's cloud (returns `00000` at once); poll block 66 until `status` is 5 (or >= 20000 on failure). |
| `main cloud -fw_downloadFw` | Starts the firmware download and install. Not used by the integration. |
| `main device -get` | Device info: `SoftVer`, `hardVer`, `ModelName`, `sid`, `cid` (region), `sidSuffix`. |
| `main staMgt -add` | Rename/block client (write). |

## Not available

- Uplink link rate / PHY rate
- Per-client signal or speed on 1.0.23. 1.0.50 adds `aveRssi`, `phyMode`, `rxRate` and `txRate`
  to block 13; their values have not been examined and the integration does not read them
- Uptime and traffic counters (always 0 on 1.0.23)
- Any official, documented API

## Example real values (2026-11-30)

| Item | Value |
|------|-------|
| Signal 2.4 GHz / 5 GHz | 39 / 43 |
| Channels 2.4 GHz / 5 GHz | 1 / 116 |
| `gwlinkstatus` | 1 |
| `wdsstatus` 2.4 GHz / 5 GHz | 5 / 5 |

## Security note

Reads of blocks 32 and 33 return the Wi-Fi password(s) and WPS PIN in plain text to any
logged-in session. Do not log or store those responses.
