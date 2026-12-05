"""The durable brief archive and the recap pages that read it."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import brief_archive  # noqa: E402
import render_static_pages  # noqa: E402
from story_store import story_sid  # noqa: E402

URL = "https://example.com/a"


def entry(brief: str, source: str = "s1") -> brief_archive.BriefEntry:
    return {"brief": brief, "brief_source": source, "written_at": "2026-12-01T00:00:00+00:00"}


class BriefArchiveTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_briefs_are_kept_by_story_id_and_read_back(self) -> None:
        self.assertEqual(brief_archive.record(self.root, "ko", {URL: entry("요약"), "https://e.com/b": entry("")}), 1)
        self.assertEqual(brief_archive.load(self.root, "ko"), {story_sid(URL): "요약"})
        self.assertEqual(brief_archive.load(self.root, "ru"), {})

    def test_an_unchanged_brief_rewrites_nothing_and_a_new_one_replaces_it(self) -> None:
        brief_archive.record(self.root, "ko", {URL: entry("요약")})
        shard = next(brief_archive.archive_dir(self.root, "ko").iterdir())
        before = shard.stat().st_mtime_ns
        self.assertEqual(brief_archive.record(self.root, "ko", {URL: entry("요약")}), 0)
        self.assertEqual(shard.stat().st_mtime_ns, before)

        self.assertEqual(brief_archive.record(self.root, "ko", {URL: entry("새 요약", "s2")}), 1)
        self.assertEqual(brief_archive.load(self.root, "ko"), {story_sid(URL): "새 요약"})

    def test_recap_articles_show_the_archived_brief_in_the_page_language(self):
        brief_archive.record(self.root, "ko", {URL: entry("기사 요약입니다.")})
        brief_archive.record(self.root, "en", {URL: entry("The article in brief.")})
        recap = {"categories": [{"name": "Agents", "articles": [
            {"title": "T", "url": URL, "source": "x"},
            {"title": "U", "url": "https://example.com/none", "source": "x"},
        ]}]}
        with patch.object(render_static_pages, "ROOT", self.root), patch.dict(render_static_pages._BRIEFS, clear=True):
            ko = render_static_pages.render_categories(recap, "daily-link", locale="ko")
            en = render_static_pages.render_categories(recap, "daily-link")
        self.assertEqual(ko.count('class="art-brief"'), 1)
        self.assertIn("<summary>요약 읽기</summary><p>기사 요약입니다.</p>", ko)
        self.assertNotIn("The article in brief.", ko)
        self.assertEqual(en.count('class="art-brief"'), 1, "the article with no brief gets no toggle")
        self.assertIn("<summary>Read the brief</summary><p>The article in brief.</p>", en)
        self.assertNotIn("기사 요약입니다.", en)

if __name__ == "__main__":
    unittest.main()
