# Proposal

## Why

The owner wants to share the integration soon. The repository is private, and its files and history carry details of the owner's home network that should not be published.

## What Changes

- Replace the home Wi-Fi name, uplink BSSIDs, the RE200's MAC and LAN addresses in fixtures, tests, docs and the screenshot with made-up values.
- Remove those details from what gets published, including git history (history rewrite or a fresh repository; the owner chooses).
- Release metadata: version, `codeowners`, repository topics, README statement of what has been tested.
- Keep scrubbed responses from firmware 1.0.23 and, after the upgrade, from 1.0.50, and test against both.
- Publish as a custom HACS repository. Applying to the HACS default list is out of scope.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. No behaviour changes, so the change sets `skip_specs: true`.

## Impact

- `tests/`, `docs/`, `README.md`, `custom_components/tplink_re200/manifest.json`, CI.
- Git history and the GitHub repository's visibility. Neither is changed without the owner's explicit go-ahead.
- Depends on `fix-spurious-reauth` being finished and archived, and on the firmware upgrade.
