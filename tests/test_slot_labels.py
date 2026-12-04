"""Every ranking slot has a reader-facing name in every language.

The "Ranked:" line under a card names the item's slot. The feed's
``SLOT_LABELS`` and the crawler seed's ``_ranked_because`` both read it from
``config/ui/<code>.json`` (``slot.<name>``); a slot with no name there used to
show its internal id in English on every edition. tests/test_ranked_because.mjs
runs the feed's own function on every generated page.
"""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import locales  # noqa: E402
import ranking  # noqa: E402
import render_home  # noqa: E402
import render_static_pages as render  # noqa: E402

SLOTS = set(ranking.load_ranking_config()["slots"])


class SlotLabelTest(unittest.TestCase):
    def test_feed_has_a_label_for_every_ranking_slot(self) -> None:
        template = render_home.template_path().read_text(encoding="utf-8")
        block = re.search(r"const SLOT_LABELS = \{(.*?)\n    \};", template, re.S)
        self.assertIsNotNone(block)
        entries = dict(re.findall(r"^\s*(\w+): t\('slot\.(\w+)'\),$", block.group(1), re.M))
        self.assertEqual(set(entries), SLOTS)
        self.assertTrue(all(key == value for key, value in entries.items()), entries)

    def test_every_language_names_every_slot(self) -> None:
        for code in locales.LOCALES:
            ui = locales.ui(code)
            with self.subTest(locale=code):
                self.assertEqual({k[len("slot."):] for k in ui if k.startswith("slot.")}, SLOTS)
                for slot in SLOTS:
                    self.assertEqual(
                        render._ranked_because({"slot": slot}, code),
                        ui["ranked.prefix"].format(parts=ui[f"slot.{slot}"]),
                    )

    def test_an_unknown_slot_is_left_out(self) -> None:
        self.assertEqual(render._ranked_because({"slot": "emerging_bet", "final_score": 1}), "Ranked: score 1.00")


if __name__ == "__main__":
    unittest.main()
