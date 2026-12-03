"""Every browser-storage key the site writes is moved or left out on purpose.

web/reader-transfer.js owns two tables: TRANSFER_KEYS (what "Move reading data"
carries, with a merge policy) and NOT_TRANSFERRED (what stays, with a reason).
A new key in any script must land in one of them, or a reader's data would
silently stay behind in Safari. See docs/product-specs/reader-data-transfer.md.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = (ROOT / "web" / "reader-transfer.js").read_text(encoding="utf-8")

# Hand-edited shells and scripts, including the ones in web/ subdirectories
# (mascot, universe). web/index.html and web/subscribe.html are generated from
# the templates, so their keys are already counted there.
SOURCES = [
    *sorted((ROOT / "web").glob("*.js")),
    *sorted((ROOT / "web").glob("*.mjs")),
    *sorted((ROOT / "web").glob("*/*.js")),
    *sorted((ROOT / "web").glob("*.html")),
    ROOT / "web" / "ko" / "playbook.html",
    *sorted((ROOT / "ui" / "templates").glob("*.html")),
    ROOT / "pipeline" / "render_static_pages.py",
]
SOURCES = [path for path in SOURCES if path.name != "reader-transfer.js"]

PREFIXED = re.compile(r"ai_feed_[a-z0-9_]+")
STORAGE_CALL = re.compile(r"""(?:local|session)Storage\s*\.\s*(?:get|set|remove)Item\(\s*['"]([A-Za-z0-9_]+)['"]""")
# get('localStorage', 'key') style helpers in nav-updates.js
HELPER_CALL = re.compile(r"""\b(?:get|set)\(\s*['"](?:local|session)Storage['"]\s*,\s*['"]([A-Za-z0-9_]+)['"]""")
# A key held in a constant or an option, such as storageKey: 'bubbleBuddy'.
KEY_CONSTANT = re.compile(r"""\b\w*(?:KEY|Key)\s*[:=]\s*['"]([A-Za-z0-9_]+)['"]""")


def table_keys(name: str) -> set[str]:
    body = MODULE.split(f"export const {name} = {{", 1)[1].split("\n};", 1)[0]
    return set(re.findall(r"^  ([A-Za-z0-9_]+):", body, re.M))


def keys_in_code() -> dict[str, str]:
    found: dict[str, str] = {}
    for path in SOURCES:
        text = path.read_text(encoding="utf-8")
        for pattern in (PREFIXED, STORAGE_CALL, HELPER_CALL, KEY_CONSTANT):
            for match in pattern.finditer(text):
                key = match.group(match.lastindex or 0)
                found.setdefault(key, str(path.relative_to(ROOT)))
    return found


class ReaderTransferRegistryTest(unittest.TestCase):
    def test_the_tables_parse(self) -> None:
        self.assertGreater(len(table_keys("TRANSFER_KEYS")), 15)
        self.assertGreater(len(table_keys("NOT_TRANSFERRED")), 5)

    def test_no_key_is_in_both_tables(self) -> None:
        self.assertEqual(table_keys("TRANSFER_KEYS") & table_keys("NOT_TRANSFERRED"), set())

    def test_every_storage_key_in_the_code_has_a_transfer_decision(self) -> None:
        decided = table_keys("TRANSFER_KEYS") | table_keys("NOT_TRANSFERRED")
        undecided = {key: where for key, where in keys_in_code().items() if key not in decided}
        self.assertEqual(
            undecided,
            {},
            "add each key to TRANSFER_KEYS (with a merge kind) or NOT_TRANSFERRED (with a reason) in web/reader-transfer.js",
        )

    def test_the_scan_finds_the_keys_it_should(self) -> None:
        found = keys_in_code()
        for key in ("ai_feed_saved_items_v1", "ai_feed_watchlist_v1", "theme", "weekly_view_mode", "ai_feed_topic_reads_v1", "bubbleBuddy"):
            self.assertIn(key, found)

    def test_no_registry_key_is_dead(self) -> None:
        """A registry key nothing reads or writes any more is stale."""
        used = set(keys_in_code())
        self.assertEqual(sorted((table_keys("TRANSFER_KEYS") | table_keys("NOT_TRANSFERRED")) - used), [])


if __name__ == "__main__":
    unittest.main()
