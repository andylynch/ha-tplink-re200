# Tasks

## 1. Observe the device

- [x] 1.1 Record in `docs/API.md` that a correct-password login takes the session from the app (observed 2026-12-03), and the refusal codes for one deliberate wrong password; verify the codes are recorded and agree with the spec's sub-codes (update the spec and design first if not)

## 2. Classify refusals

- [x] 2.1 Parse the 401 body in `api.py` and add `RE200LoginRefusedError`; verify tests cover sub-codes 0, 1, 2, 3 and 5 (with and without a count), 4, 6, unknown and unreadable bodies
- [x] 2.2 Add the 10-minute lockout pause to `RE200Client`; verify a test shows no login call during the pause and one after it

## 3. Reauth policy

- [x] 3.1 Require 3 consecutive wrong-password polls in the main coordinator, with the count in `hass.data`; verify tests for one rejection, three rejections, reset on success, and rejection at startup
- [x] 3.2 Stop writes (`switch.py` `async_write`) and the firmware coordinator starting reauth; update `test_write_auth_error_starts_reauth` and verify a firmware-check refusal creates no reauth flow
- [x] 3.3 Update `strings.json` and `translations/en.json` for any new messages, and the reauth behaviour in `README.md`; verify `tests/test_strings.py` passes

## 4. Polling and session sharing

- [x] 4.1 Set the poll interval to 5 minutes and update `README.md` (interval, app sharing, limitations); verify a test of the interval and that no "60 s" claim remains
- [x] 4.2 Add the 5-minute stand-aside to `RE200Client` and the coordinators, and document it in `docs/API.md`; verify tests for: taken session makes no login and keeps data, login after the wait, switch and Restart log in at once, firmware check waits, network error does not trigger it; update the existing re-login tests
- [x] 4.3 On the device, confirm an untouched session still reads after 5 minutes idle; verify the result is recorded in `docs/API.md` (if it expires, update the design first)
- [x] 4.4 Add the 60-second keep-alive (client method and timer in `__init__.py`) and describe it in `README.md` and `docs/API.md`; verify tests for: runs while logged in, never logs in, does nothing during a wait, taken session starts the wait, network error starts none, timer stops on unload

## 5. Integration check

- [x] 5.1 Run `.venv/bin/pytest` and `ruff check`; verify both pass
- [ ] 5.2 On the device, first leave Home Assistant alone for 15 minutes and verify readings refresh every 5 minutes; then log in with the app; verify the app stays logged in for at least 5 minutes, no reauth prompt appears and entities recover
