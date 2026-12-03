# Design

## Context

- Home network identifiers are in the fixtures, tests and screenshot, and in history from commit `ed426a9` (the first fixtures).
- Responses from reads of blocks 32 and 33 contain the Wi-Fi password and WPS PIN in plain text.
- After a firmware upgrade the 1.0.23 responses cannot be recorded again.

## Goals / Non-Goals

**Goals:** nothing that identifies or unlocks the owner's network is published; tests cover both firmware versions.

**Non-Goals:** the HACS default list; installing firmware from Home Assistant; behaviour changes.

## Decisions

- **Rewrite history (chosen by the owner 2026-12-03, to keep the development record).** Replace the old values in every commit with `git filter-repo`, then delete and recreate the GitHub repository under the same name and push, so no old commit stays reachable there and documented URLs still hold. Alternative: publish a fresh repository from a scrubbed tree; rejected, since it loses the history.
- **Fixed placeholders:** addresses from `192.0.2.0/24`, locally administered MACs (`02-00-00-...`), network name `ExampleNet`. Keep the relationships the parser and tests rely on (gateway in the same subnet, the two radio MACs differing in the last octet).
- **Scrub at capture:** the snapshot helper replaces identifiers and drops secret keys before writing anything to disk. Alternative: scrub saved raw responses; rejected, since it leaves passwords in files.
- **Snapshots per firmware** under `tests/fixtures/<version>/`, with parsing tests run against each.
- **Commit email:** the owner's Gmail address, as already used on the commits (chosen 2026-12-03). A domain address can replace it later.
- **`openspec/` is published** after the same audit.

## Risks / Trade-offs

- [An identifier is missed] → search the final tree and all published commits for every old value; keep that list outside the repository.
- [The new firmware changes login or data formats] → compare the snapshots; fix in a separate change before releasing.
- [The rewrite misses a value, or the old history is lost] → search every rewritten commit for each old value before pushing; keep a bundle of the original history outside the repository.
- [The screenshot `docs/images/discovery-card.png` still shows the RE200's real LAN address] → accepted by the owner (task 2.2 skipped); text replacement cannot change it.

## Migration Plan

Home Assistant is installed by file copy, so publishing does not affect it. Until the repository is made public, every step can be undone.
