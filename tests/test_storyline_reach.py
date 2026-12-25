"""A thread the editor rejected or has not written up reaches no reader."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import locales
from pipeline import render_static_pages as render
from publish import publish_email

BASE_URL = "https://www.llm-digest.com"
SIDECARS = {
    "real": {"coherent": True, "tldr": "It shipped.", "whats_new": "Prices fell."},
    "rejected": {"coherent": False, "reason": "Unrelated stories."},
}
SLUGS = ("real", "rejected", "not-written-up")


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class StorylineReachTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.storylines = self.root / "data" / "storylines"
        for slug, sidecar in SIDECARS.items():
            write_json(self.storylines / "narratives" / f"{slug}.json", sidecar)

    def test_the_digests_carry_only_narrated_threads_in_every_language(self) -> None:
        rows = [
            {
                "slug": slug, "label": slug, "last_updated": "2026-12-24T10:00:00+00:00",
                "member_sids": [slug], "latest_title": slug, "item_count": 3, "day_count": 2,
            }
            for slug in SLUGS
        ]
        write_json(self.storylines / "index.json", {"storylines": rows})

        with patch.object(publish_email, "ROOT", self.root):
            daily = publish_email.storyline_deltas({}, None)
            weekly = publish_email.storylines_in_window("2026-12-21", "2026-12-27", None)
            for code in locales.LOCALES:
                self.assertEqual([t["slug"] for t in publish_email.localize_threads(daily, code)], ["real"], code)

        self.assertEqual([t["slug"] for t in weekly], ["real"])

    def test_a_rejected_storylines_address_says_so_in_every_language(self) -> None:
        thread = {
            "slug": "rejected",
            "label": "DeepSeek Flash",
            "days": [{"date": "2026-12-20", "items": [{"sid": "a" * 16, "title": "Some launch", "url": "https://x.test"}]}],
        }
        web = self.root / "web"
        for code in locales.others(locales.DEFAULT):
            (web / code / "storyline").mkdir(parents=True)
            (web / code / "storyline" / "rejected.html").write_text("Some launch", encoding="utf-8")

        with patch.object(render, "WEB_DIR", web), patch.object(render, "STORYLINES_DIR", self.storylines):
            listed = render.render_storyline_pages(BASE_URL, [thread], set(), set(), rejected_slugs={"rejected"})
            withdrawn = render.superseded_storyline_slugs([thread], {})

        self.assertEqual(listed, [])
        self.assertEqual(withdrawn, {"rejected"})
        for code in locales.LOCALES:
            page = (web / locales.path(code, "/storyline/rejected.html").lstrip("/")).read_text(encoding="utf-8")
            self.assertIn(locales.ui(code)["storyline.withdrawnBody"], page)
            self.assertIn(f'<html lang="{code}">', page)
            self.assertIn('content="noindex,follow"', page)
            self.assertNotIn("Some launch", page)
            self.assertNotIn("DeepSeek Flash", page)


if __name__ == "__main__":
    unittest.main()
