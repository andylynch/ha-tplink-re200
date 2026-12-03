# Design

## Context

- `_map_exception` in `api.py` turns every 401 into `RE200AuthError`; the main coordinator, firmware coordinator and `async_write` each start reauth from it.
- A refused login's body starts `00007`, then a sub-code, then (for 3/5) an attempt count. Meanings come from the RE200 v5 web UI scripts: 0 "try again later", 1 locked (10 attempts, 2 h), 2 timeout, 3/5 wrong password with count, 6 wrong password.
- Observed by the owner on 2026-12-03: a single correct-password login from a probe script succeeded, and the app showed "network management force stopped" (taken to be the effect of that login). So a new login takes the session rather than being refused as busy.
- The cause of the 401 on 2026-11-30 is therefore unexplained. Untested hypothesis: another login overlapping Home Assistant's multi-step handshake invalidates it.
- `_with_session` makes at most one login per poll once logged out, and today logs in again at once when a request fails.
- A dropped session answers any request with a login challenge (`00007`) at HTTP 200.

- Measured 2026-12-03: a session left idle for 310 s no longer reads. With a 5-minute poll and nothing in between, the stand-aside below would treat every expiry as a taken session. Hence the keep-alive below. The exact timeout is unknown; 60 s polling held a session in earlier use.

## Goals / Non-Goals

**Goals:** no reauth prompt for a correct password; stay well under the 10-attempt lockout.

**Non-Goals:**
- Retrying a login within one poll with the fresh challenge, as the web UI does (needs changes inside `tplinkrouterc6u`'s login).
- Detecting whether the app is still in use; the wait is a fixed time.
- A user-configurable interval or wait.

## Decisions

- **Classify in `api.py`** from `err.__cause__.response.text`. `RE200AuthError` means wrong password only; other refusals raise a new `RE200LoginRefusedError` (not an auth error) carrying the codes. Only status codes are kept, never the per-session strings. Alternative: patch the library; rejected, we already hold the response.
- **Allow-list wrong-password codes.** Alternative: deny-list the busy codes; rejected because an unobserved code would still cause the bug.
- **Threshold in the main coordinator, count in `hass.data` keyed by entry id**, so `ConfigEntryNotReady` retries (new coordinator) keep it. Below the threshold raise `UpdateFailed`.
- **Config flow stays immediate:** a user typing a password gets "Invalid password" at once; other refusals show "cannot connect".
- **Lockout pause lives in `RE200Client`** (monotonic deadline), so polls, writes and firmware checks all respect it.
- **Poll interval 5 minutes** (`SCAN_INTERVAL`). Owner's choice for passive monitoring.
- **Stand aside in `RE200Client`:** when a poll or firmware check on an established session gets a login challenge or an unreadable body, drop the session, set a 5-minute monotonic deadline and do not log in. The main coordinator returns its previous data for that poll. The first poll at or after the deadline logs in. A first login (setup) is not delayed. Writes and Restart ignore the deadline and clear it on a successful login. Network errors are not a taken session. Alternative: log out after every poll; rejected, since the next login would take the app's session with no way to notice it.

- **Keep-alive:** a 60-second timer set up with the entry (and cancelled on unload) calls `RE200Client`, which does nothing unless logged in and otherwise runs one harmless command (`main lan -gwlinkstatus`) under the client lock. A session error starts the same stand-aside as a poll; other errors are ignored. It never logs in. Alternatives: log out after each poll (cannot notice the app) and 60-second full polls (more traffic than wanted); both rejected by the owner.

## Risks / Trade-offs

- [The idle timeout is shorter than 60 s, or missed keep-alives let the session expire] → it would look taken; check on the device that readings keep refreshing every 5 minutes.
- [A reboot or expiry looks like a taken session] → readings are late by one interval; accepted.
- [Timer jitter makes the next poll land just before the deadline, doubling the wait] → allow a small tolerance when comparing.
- [A real wrong password uses a reply we do not recognise, so reauth never starts] → the update error and log show the codes; confirm with a wrong-password attempt during verification.
- [An overlapping login produces a wrong-password code] → the 3-poll threshold covers it, since an overlap is unlikely to repeat on 3 polls in a row.
- [The 401 body is encrypted and so unreadable] → falls into the previous first risk; verify on the device.

## Migration Plan

Update the integration and restart Home Assistant. Rollback is installing the previous version.
