"""The unlinked page that explains the Brief's order (`/reader-order`).

Run by `python -m unittest discover` in CI, so this file must not import pytest.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "web" / "reader-order.html"


def _worker_target(path: str) -> str | None:
    """The asset the Worker route table rewrites `path` to (first match wins)."""
    worker = (ROOT / "worker" / "src" / "index.js").read_text(encoding="utf-8")
    table = worker.split("const STATIC_REWRITES = [", 1)[1].split("\n];", 1)[0]
    for pattern, target in re.findall(r"\[/(.+?)/, '([^']+)'\]", table):
        if re.match(pattern.replace("\\/", "/"), path):
            return target
    return None


class ReaderOrderPageTest(unittest.TestCase):
    def test_route_exists_in_the_worker_table(self) -> None:
        """An unmatched path has no asset fallback, so a missing route 404s silently."""
        self.assertEqual(_worker_target("/reader-order"), "/web/reader-order.html")
        self.assertEqual(_worker_target("/reader-order/"), "/web/reader-order.html")

    def test_page_is_noindex_and_left_out_of_the_sitemap_and_navigation(self) -> None:
        html = PAGE.read_text(encoding="utf-8")
        self.assertIn('<meta name="robots" content="noindex, nofollow">', html)
        self.assertNotIn('rel="canonical"', html)
        surfaces = [
            ROOT / "web" / "sitemap.xml",
            ROOT / "web" / "llms.txt",
            ROOT / "web" / "site-chrome.js",
            ROOT / "web" / "nav-updates.js",
            ROOT / "pipeline" / "render_static_pages.py",
            ROOT / "pipeline" / "render_home.py",
            ROOT / "ui" / "templates" / "index.html",
        ]
        for surface in surfaces:
            with self.subTest(surface=surface.name):
                text = surface.read_text(encoding="utf-8")
                self.assertNotIn("llm-digest.com/reader-order", text)
                self.assertNotRegex(text, r"""["'(]/reader-order\b""")

    def test_page_explains_the_served_brief_in_one_column(self) -> None:
        html = PAGE.read_text(encoding="utf-8")
        self.assertLess(html.index('href="/ui.css?v='), html.index('href="/site-chrome.css?v='))
        self.assertIn("u.searchParams.set('label', 'brief')", html)
        self.assertIn("u.searchParams.set('window', 'arrival')", html)
        self.assertIn('id="roTop"', html)
        self.assertIn("Just missed the Brief", html)
        for held in ("account:", "new_limit:", "judge:"):
            self.assertIn(held, html)
        self.assertNotIn("paper_limit", html)
        self.assertIn("it.reader_seat === 'ranked'", html, "the page ends the Brief where the home page does")
        for signal in ("hn_points", "github_stars", "hf_upvotes"):
            self.assertIn(f"'{signal}'", html)
        self.assertIn("accepted at a venue", html)

    def test_nothing_of_the_comparison_remains(self) -> None:
        html = PAGE.read_text(encoding="utf-8")
        for gone in (
            "'order'",
            "order=reader",
            "As served",
            "served_rank",
            "brief_order_preference",
            "ai_feed_brief_order_choice_v1",
            "data-choice",
            "localStorage.setItem(CHOICE",
        ):
            with self.subTest(gone=gone):
                self.assertNotIn(gone, html)


if __name__ == "__main__":
    unittest.main()
