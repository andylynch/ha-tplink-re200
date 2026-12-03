# Proposal

## Why

The Internet sensor misreads the RE200. The device answers `main onlineTest` with `2` while connected, which the sensor shows as unknown, and it shows on for `1`, which means still connecting. The meanings come from the RE200's own web UI script (network map, fetched 2026-12-03), and its page showed "Connected" while the integration was receiving `2`.

## What Changes

- Read `2` as connected, `1` as unknown (still connecting) and any other number as disconnected.
- Correct the description in `README.md` and `docs/API.md`.

## Capabilities

### New Capabilities
- `internet-status`: what the Internet sensor reports for the RE200's online test.

### Modified Capabilities

None.

## Impact

`custom_components/tplink_re200/api.py`, tests, one fixture value, `README.md`, `docs/API.md`. No new entities or migration. No design document: it is a one-function correction.
