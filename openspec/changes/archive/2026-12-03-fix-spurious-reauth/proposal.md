# Proposal

## Why

Home Assistant asks for the RE200 password again although it has not changed, and stops polling until it is re-entered (seen 2026-11-30 22:42). Every HTTP 401 is treated as a wrong password, but the RE200 also refuses logins for other reasons; the likely trigger is another session, since it allows only one admin session.

## What Changes

- Classify a refused login by the sub-code in the RE200's reply instead of by HTTP status alone.
- Treat anything that is not a recognised wrong-password reply as a temporary failure that is retried.
- Ask for the password only after 3 consecutive wrong-password polls.
- Pause login attempts for a while when the RE200 reports a lockout.
- Writes and firmware checks no longer start reauthentication themselves.
- Poll every 5 minutes instead of every 60 seconds: this is passive network monitoring.
- Hold the single admin session only for the moment of each poll, firmware check, switch change or Restart: log in, do the work, log out. Sessions end after about 4 to 5 minutes whatever is read, so one cannot be held between polls.
- A session lost in the middle of a poll is not taken back until the next poll.

## Capabilities

### New Capabilities
- `device-authentication`: how the integration reacts when the RE200 refuses a login, and when it asks the user for the password.
- `device-polling`: how often the RE200 is read, and how the integration shares its single admin session.

### Modified Capabilities

None (no specs exist yet).

## Impact

- `custom_components/tplink_re200/`: `api.py`, `coordinator.py`, `switch.py`, `strings.json`, `translations/en.json`.
- Tests, `README.md`, `docs/API.md`.
- No new dependencies and no config entry migration.
- A genuinely changed password is now reported after about 15 minutes instead of 1.
- Readings, including client presence, can be about 5 minutes old.
- Each poll logs in, so a user in the app or web UI when a poll runs is signed out.
