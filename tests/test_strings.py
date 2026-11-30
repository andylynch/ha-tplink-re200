"""Translation file consistency."""

from __future__ import annotations

from pathlib import Path

COMPONENT = Path(__file__).parent.parent / "custom_components" / "tplink_re200"


def test_strings_match_english_translation():
    assert (COMPONENT / "strings.json").read_bytes() == (
        COMPONENT / "translations" / "en.json"
    ).read_bytes()
