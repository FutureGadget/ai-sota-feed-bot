"""What a search engine or an AI assistant reads: which story pages are
indexed, the dates in the sitemap, topic page metadata, and llms.txt."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import render_static_pages as render
import home_sections
import llms_txt

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://www.llm-digest.com"


def story(n: int, words: int, **extra) -> dict:
    return {
        "sid": f"{n:016x}", "title": f"Agent runtime {n} released", "url": f"https://example.com/{n}",
        "source": "openai_blog", "type": "news", "published": "2026-12-01T00:00:00+00:00",
        "summary_1line": " ".join(["word"] * words), **extra,
    }


def json_ld(html: str) -> list[dict]:
    return json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))["@graph"]


class StoryIndexTest(unittest.TestCase):
    def render(self, records: list[dict], cited: set[str]) -> tuple[dict[str, bool], set[str]]:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(render, "WEB_DIR", Path(tmp)), \
                mock.patch.object(render, "is_on_topic", lambda rec, storyline_of: not rec.get("off_topic")):
            listed, hidden = render.render_story_pages(BASE, {r["sid"]: r for r in records}, cited=cited)
            pages = {r["sid"]: (Path(tmp) / "story" / f"{r['sid']}.html").read_text(encoding="utf-8") for r in records}
        noindex = {sid: '<meta name="robots" content="noindex,follow"' in html for sid, html in pages.items()}
        self.assertEqual(hidden, sum(noindex.values()))
        return noindex, {sid for sid, _ in listed}

    def test_a_story_is_indexed_when_it_is_cited_or_has_text_of_its_own(self) -> None:
        thin, cited, full, off_topic = story(1, 49), story(2, 5, off_topic=True), story(3, 50), story(4, 80, off_topic=True)
        noindex, listed = self.render([thin, cited, full, off_topic], {cited["sid"]})
        self.assertEqual(noindex, {thin["sid"]: True, cited["sid"]: False, full["sid"]: False, off_topic["sid"]: True})
        self.assertEqual(listed, {cited["sid"], full["sid"]})

    def test_recaps_links_and_active_storylines_cite_a_story(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            daily, weekly = Path(tmp) / "daily", Path(tmp) / "weekly"
            for directory, name, url in ((daily, "2026-12-01.json", "https://a.example/1"), (weekly, "2026-W49.json", "https://a.example/2"),
                                         (daily, "index.json", "https://a.example/3")):
                directory.mkdir(exist_ok=True)
                (directory / name).write_text(json.dumps({"categories": [{"articles": [{"url": url}]}]}), encoding="utf-8")
            with mock.patch.object(render, "DAILY_DIR", daily), mock.patch.object(render, "WEEKLY_DIR", weekly):
                cited = render.cited_stories(render.topic_links.TopicLinks(stories={"topicsid": []}), {"thread": {"threadsid"}})
        self.assertEqual(cited, {"topicsid", "threadsid", *map(render.story_sid, ("https://a.example/1", "https://a.example/2"))})


class SitemapTest(unittest.TestCase):
    def sitemap(self, **kwargs) -> dict[str, str]:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(render, "WEB_DIR", Path(tmp)):
            render.write_sitemap(BASE, [], [], **kwargs)
            xml = (Path(tmp) / "sitemap.xml").read_text(encoding="utf-8")
        rows = re.findall(r"<url><loc>(.*?)</loc>(?:<lastmod>(.*?)</lastmod>)?", xml)
        return {loc.removeprefix(BASE): day for loc, day in rows}

    def test_section_pages_carry_the_date_of_their_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(render, "PLAYBOOK_DIR", Path(tmp)):
            (Path(tmp) / "latest.json").write_text('{"date": "2026-11-05"}', encoding="utf-8")
            dates = render.section_dates(
                [], [], {"nodes": {"a": {"updated": "2026-11-01"}, "b": {"updated": "2026-11-03"}}}, {},
                {"generated_at": "2026-11-06T02:00:00Z", "sources": {"openrouter": {"catalog_checked_at": "2026-11-07T01:00:00Z"}}},
                {"generated_at": "2026-11-08T01:00:00Z"}, {"storylines": [{"last_updated": "2026-11-04"}]},
            )
        pages = self.sitemap(topics=[("a", None)], models=[("m", None)], skills=[("/skills/s", None)], section_dates=dates)
        want = {"/map": "2026-11-03", "/storylines": "2026-11-04", "/playbook": "2026-11-05", "/models": "2026-11-07",
                "/models/compare": "2026-11-07", "/skills": "2026-11-08", "/subscribe": "", "/voices": ""}
        self.assertEqual({path: pages[path] for path in want}, want)

    def test_a_localized_story_is_listed_only_with_its_english_page(self) -> None:
        pages = self.sitemap(stories=[("aaaa", None)], i18n_pages=[("/ko/story/aaaa", None), ("/ko/story/bbbb", None), ("/ko/topic/x", None)])
        self.assertIn("/ko/story/aaaa", pages)
        self.assertNotIn("/ko/story/bbbb", pages)
        self.assertIn("/ko/topic/x", pages)


class TopicMetadataTest(unittest.TestCase):
    def test_article_dates_image_and_title(self) -> None:
        node = {"title": "Untrusted input can hijack an agent", "kind": "obstacle", "area": "", "summary": "One line.",
                "updated": "2026-12-20", "entries": [{"date": "2026-12-20"}, {"date": "2026-06-02"}]}
        with mock.patch.object(render.og_cards, "ensure", return_value="/og/topic-prompt-injection.png"), \
                mock.patch.object(render, "render_topic_body", return_value=""):
            html = render.topic_page_html(BASE, "prompt-injection", node, {"prompt-injection": node}, render.topic_links.TopicLinks())
        article = next(n for n in json_ld(html) if n["@type"] == "Article")
        self.assertTrue(article["datePublished"].startswith("2026-06-02"))
        self.assertTrue(article["dateModified"].startswith("2026-12-20"))
        self.assertEqual(article["image"], f"{BASE}/og/topic-prompt-injection.png")
        self.assertIn(f'<meta property="og:image" content="{BASE}/og/topic-prompt-injection.png"', html)
        self.assertIn("<title>Prompt injection: Untrusted input can hijack an agent | LLM Digest</title>", html)
        self.assertEqual(html.count("<h1"), 1)


class LlmsTxtTest(unittest.TestCase):
    """The files are written with the static pages, so these read the renderer's
    output: the committed copy may be a routine's commit behind."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.text = llms_txt.render(ROOT / "data", BASE, {"models": [{"url_slug": "m"}]})

    def test_every_topic_problem_and_concept_is_listed_once(self) -> None:
        nodes = json.loads((ROOT / "data/wiki/index.json").read_text(encoding="utf-8"))["nodes"]
        concepts = json.loads((ROOT / "data/foundations/index.json").read_text(encoding="utf-8"))["concepts"]
        for path in [f"/topic/{slug}" for slug in nodes] + [f"/foundations/{slug}" for slug in concepts]:
            row = re.findall(rf"^- \[[^\]]+\]\({re.escape(BASE + path)}\): \S.{{20,}}$", self.text["llms.txt"], re.M)
            self.assertEqual(len(row), 1, path)
        problems = self.text["llms.txt"].split("## What are you trying to fix?")[1].split("\n## ")[0]
        self.assertEqual(re.findall(r"/topic/([\w-]+)\)", problems), [p.topic for p in home_sections.PROBLEMS])
        for slug in nodes:
            self.assertIn(slug, self.text["llm-guide.txt"])

    def test_no_placeholder_is_left(self) -> None:
        for name, text in self.text.items():
            self.assertNotIn("{{", text, name)


if __name__ == "__main__":
    unittest.main()
