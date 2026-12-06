"""The Editor's Desk on a localized page links an item to its page in that language only while that page is current."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import build_localized_updates as updates  # noqa: E402
import render_static_pages as render  # noqa: E402

PAGE = '<!doctype html>\n<html lang="ko"><head></head><body></body></html>'


class LocalizedLinksTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def page(self, href: str, *, current: bool) -> None:
        # The renderer marks a page it rendered from a current translation and
        # takes the mark off a page whose English has changed since.
        path = self.root / "web" / "ko" / f"{href.strip('/')}.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render.with_editorial_opened(PAGE, href if current else None), encoding="utf-8")

    def links(self, *hrefs: str) -> dict[str, str]:
        catalog = [{"id": f"id:{href}", "href": href} for href in hrefs]
        return updates.localized_links(catalog, "ko", self.root)

    def test_a_current_page_is_linked_in_the_readers_language(self) -> None:
        self.page("/topic/agent-cost", current=True)
        self.assertEqual(self.links("/topic/agent-cost"), {"id:/topic/agent-cost": "/ko/topic/agent-cost"})

    def test_a_page_whose_english_changed_is_not_linked(self) -> None:
        # The reader who follows an "updated" item must reach the updated text.
        self.page("/topic/agent-cost", current=False)
        self.assertEqual(self.links("/topic/agent-cost"), {})

    def test_an_item_with_no_page_in_the_language_is_not_linked(self) -> None:
        self.assertEqual(self.links("/topic/agent-cost"), {})


if __name__ == "__main__":
    unittest.main()
