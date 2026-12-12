"""Leaf pages are staged at their own URLs so the asset layer serves them.

`scripts/build_site.py` moves `web/<dir>/<name>.html` for each LEAF_PAGE_DIRS
entry to `public/<dir>/<name>.html`. With `html_handling: auto-trailing-slash`
the request `/<dir>/<name>` is then answered before the Worker runs, so it does
not count toward the Workers Free plan's daily request limit.

Run by `python -m unittest discover` in CI, so this file must not import pytest.
"""
from __future__ import annotations

import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_build_site():
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def worker_rewrites() -> list[tuple[re.Pattern[str], str]]:
    """STATIC_REWRITES from worker/src/index.js as (compiled pattern, target)."""
    worker = (ROOT / "worker" / "src" / "index.js").read_text(encoding="utf-8")
    table = worker.split("const STATIC_REWRITES = [", 1)[1].split("\n];", 1)[0]
    rows = []
    for line in table.splitlines():
        match = re.match(r"\s*\[/(.+?)/,\s*(?:'([^']+)'|\(m\) => `([^`]+)`)\],?\s*$", line)
        if match:
            rows.append((re.compile(match.group(1)), match.group(2) or match.group(3)))
    return rows


def worker_file_for(path: str, rows) -> str | None:
    """The file the Worker table would serve for `path` (first match wins)."""
    for pattern, target in rows:
        match = pattern.search(path)
        if match:
            return re.sub(r"\$\{m\[(\d)\]\}", lambda g: match.group(int(g.group(1))), target)
    return None


class LeafPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.build_site = load_build_site()
        cls.rows = worker_rewrites()

    def test_each_leaf_page_is_the_page_the_worker_table_gives_its_url(self) -> None:
        # Moving a page must not change which file answers its URL: the asset
        # layer now answers /<dir>/<name> with <dir>/<name>.html, and the
        # Worker table answered it with /web/<dir>/<name>.html.
        checked = 0
        for name in self.build_site.LEAF_PAGE_DIRS:
            for page in sorted((ROOT / "web" / name).glob("*.html")):
                if page.name == "index.html":
                    continue
                url = f"/{name}/{page.stem}"
                with self.subTest(url=url):
                    self.assertEqual(worker_file_for(url, self.rows), f"/web/{name}/{page.name}")
                checked += 1
        self.assertGreater(checked, 1000)

    def test_shells_and_indexes_stay_with_the_worker(self) -> None:
        # Every route that is not a leaf page keeps a file under /web, which is
        # never moved, so the Worker can still serve it.
        leaf_dirs = set(self.build_site.LEAF_PAGE_DIRS)
        for _, target in self.rows:
            if "${" in target:
                continue
            with self.subTest(target=target):
                self.assertTrue(target.startswith("/web/"))
                rel = target[len("/web/"):]
                parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
                self.assertFalse(
                    parent in leaf_dirs and not rel.endswith("/index.html"),
                    "a fixed route points at a file that build_site.py moves",
                )

    def test_staging_moves_leaf_pages_and_keeps_index_shells(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            public = Path(tmp)
            web = public / "web"
            (web / "story").mkdir(parents=True)
            (web / "story" / "0001057cafdd5edc.html").write_text("story")
            (web / "daily").mkdir()
            (web / "daily" / "2026-12-11.html").write_text("day")
            (web / "daily" / "index.html").write_text("hub")
            (web / "ko" / "story").mkdir(parents=True)
            (web / "ko" / "story" / "0001057cafdd5edc.html").write_text("ko story")
            stale = public / "story" / "gone.html"
            stale.parent.mkdir(parents=True)
            stale.write_text("from an earlier build")

            moved = self.build_site.stage_leaf_pages(public)

            self.assertEqual(moved, 3)
            self.assertEqual((public / "story" / "0001057cafdd5edc.html").read_text(), "story")
            self.assertEqual((public / "ko" / "story" / "0001057cafdd5edc.html").read_text(), "ko story")
            self.assertEqual((public / "daily" / "2026-12-11.html").read_text(), "day")
            self.assertFalse(stale.exists())
            self.assertEqual((web / "daily" / "index.html").read_text(), "hub")
            self.assertFalse((public / "daily" / "index.html").exists())
            self.assertFalse((web / "story").exists())
            self.assertFalse((web / "daily" / "2026-12-11.html").exists())

    def test_html_handling_serves_pages_at_extensionless_urls(self) -> None:
        text = (ROOT / "worker" / "wrangler.jsonc").read_text(encoding="utf-8")
        config = json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.M))
        self.assertEqual(config["assets"]["html_handling"], "auto-trailing-slash")


if __name__ == "__main__":
    unittest.main()
