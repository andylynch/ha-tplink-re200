# Design

## Context

- `_map_exception` in `api.py` turns every 401 into `RE200AuthError`; the main coordinator, firmware coordinator and `async_write` each start reauth from it.
- A refused login's body starts `00007`, then a sub-code, then (for 3/5) an attempt count. Meanings come from the RE200 v5 web UI scripts: 0 "try again later", 1 locked (10 attempts, 2 h), 2 timeout, 3/5 wrong password with count, 6 wrong password.
- Observed by the owner on 2026-12-03: a single correct-password login from a probe script succeeded, and the app showed "network management force stopped" (taken to be the effect of that login). So a new login takes the session rather than being refused as busy.
- The cause of the 401 on 2026-11-30 is therefore unexplained. Untested hypothesis: another login overlapping Home Assistant's multi-step handshake invalidates it.
- Before this change, `_with_session` kept the session between polls and logged in again at once when a request failed.
- A dropped session answers any request with a login challenge (`00007`) at HTTP 200.

- Measured 2026-12-03: sessions end after about 4 to 5 minutes whatever is done with them. A session left idle for 310 s no longer read. With the keep-alive command every 60 s it read at 180 s and not at 240 s. With a block read every 60 s it read at 240 s and not at 300 s (HTTP 401). Home Assistant's own keep-alive lost its session twice in the same way. The exact cutoff, and why the two runs differ at 240 s, are unknown.
- One HTTP 403 was seen from a held session just after another login and logout.

## Goals / Non-Goals

**Goals:** no reauth prompt for a correct password; stay well under the 10-attempt lockout.

**Non-Goals:**
- Retrying a login within one poll with the fresh challenge, as the web UI does (needs changes inside `tplinkrouterc6u`'s login).
- Detecting whether the app or web UI is in use; no way is known without logging in.
- A user-configurable interval.

## Decisions

- **Classify in `api.py`** from `err.__cause__.response.text`. `RE200AuthError` means wrong password only; other refusals raise a new `RE200LoginRefusedError` (not an auth error) carrying the codes. Only status codes are kept, never the per-session strings. Alternative: patch the library; rejected, we already hold the response.
- **Allow-list wrong-password codes.** Alternative: deny-list the busy codes; rejected because an unobserved code would still cause the bug.
- **Threshold in the main coordinator, count in `hass.data` keyed by entry id**, so `ConfigEntryNotReady` retries (new coordinator) keep it. Below the threshold raise `UpdateFailed`.
- **Config flow stays immediate:** a user typing a password gets "Invalid password" at once; other refusals show "cannot connect".
- **Lockout pause lives in `RE200Client`** (monotonic deadline), so polls, writes and firmware checks all respect it.
- **Poll interval 5 minutes** (`SCAN_INTERVAL`). Owner's choice for passive monitoring.
- **Short sessions in `RE200Client`:** each poll, firmware check, write and Restart logs in, runs and logs out (also after a failure) under the client lock. Logout errors are ignored; Restart needs no logout. This replaces the keep-alive and the 5-minute stand-aside built first: holding a session is impossible with the lifetime above, so every expiry looked like a takeover and readings refreshed about every 10 minutes.
- **Lost mid-poll:** a login challenge, 401, 403 or unreadable body after a successful login is not retried in a poll or firmware check; the main coordinator returns its previous data. Other failures in a poll or check are not retried either: each already starts from a fresh login. Writes and Restart retry once, as the user asked for them.

## Risks / Trade-offs

- [A user in the app or web UI when a poll runs is signed out] → accepted; at most once per 5 minutes, and the integration can be disabled for longer work.
- [Logout does not release the session] → check on the device that the app is left alone between polls.
- [A login per poll adds attempts] → only refused logins count towards the lockout, and the reauth threshold and lockout pause still apply.
- [A real wrong password uses a reply we do not recognise, so reauth never starts] → the update error and log show the codes; confirm with a wrong-password attempt during verification.
- [An overlapping login produces a wrong-password code] → the 3-poll threshold covers it, since an overlap is unlikely to repeat on 3 polls in a row.
- [The 401 body is encrypted and so unreadable] → it is treated as a temporary failure and logged; verify on the device.

## Migration Plan

Update the integration and restart Home Assistant. Rollback is installing the previous version.
