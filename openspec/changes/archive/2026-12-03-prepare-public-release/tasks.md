# Tasks

## 1. Prerequisites

- [x] 1.1 Finish, commit and archive `fix-spurious-reauth`; verify `openspec list` no longer shows it
- [x] 1.2 Before upgrading the firmware, keep a scrubbed snapshot of the 1.0.23 responses; verify it contains no passwords, PINs, Wi-Fi names or real MAC/IP addresses
- [x] 1.3 Upgrade the RE200 through the app or web UI (owner) and keep a scrubbed 1.0.50 snapshot; verify tests pass against both sets and entities read on the device

## 2. Remove home network details

- [x] 2.1 Replace Wi-Fi name, BSSIDs, device MACs, LAN addresses and client names in fixtures, tests and docs; verify `.venv/bin/pytest` passes and a search for the old values finds nothing
- [x] 2.2 ~~Retake `docs/images/discovery-card.png` with a made-up address and the icon showing; verify by viewing it~~ Skipped by the owner on 2026-12-03; the existing screenshot is kept
- [x] 2.3 Audit all tracked files, including `openspec/`, and the full history for secrets and personal details; verify the findings are listed for the owner

## 3. Release metadata

- [x] 3.1 Set the version, add `codeowners`, and state in `README.md` what is tested (including that extended Wi-Fi switching is untested on the device); verify tests and `ruff check` pass
- [x] 3.2 Add repository topics; verify with `gh repo view`
- [x] 3.3 Replace the deprecated `async_get_device` call in `__init__.py` (stops working in Home Assistant 2027.8); verify tests pass and the warning is gone from the log

## 4. Publish (each needs the owner's go-ahead)

- [x] 4.1 Owner chooses history rewrite or fresh repository, and the commit email; carry it out and verify the old values are absent from every published commit
- [x] 4.2 Make the repository public; verify CI including HACS validation passes
- [x] 4.3 Tag and publish a release; verify HACS (now Marketplace) can install it as a custom repository
