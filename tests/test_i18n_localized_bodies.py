"""Localized storyline, topic and foundations pages show their translated fields."""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import i18n_fields  # noqa: E402
import render_static_pages as render  # noqa: E402

MARK = "번역됨"
BASE = "https://example.test"


def translated(source: dict, surface: str) -> dict:
    """An artifact for ``source``: every translatable string marked, markup kept."""
    artifact = copy.deepcopy(source)
    for address, english in i18n_fields.entries(source, i18n_fields.SURFACE_CONTRACTS[surface]["translated_fields"]):
        if address[-1] == "html":
            cut = english.rfind("</")
            text = english[:cut] + f" {MARK}" + english[cut:] if cut >= 0 else f"{english} {MARK}"
        else:
            text = f"{MARK} {english}"
        i18n_fields.set_at(artifact, address, text)
    return artifact


def page(surface: str, slug: str, source: dict, artifact: dict) -> dict:
    return {
        "locale": "ko", "language_label": "Korean", "source_path": f"/{surface}/{slug}",
        "canonical_path": f"/ko/{surface}/{slug}", "translated_at": "", "artifact": artifact, "source": source,
    }


class MarkupGuardTests(unittest.TestCase):
    ENGLISH = '<p>Use <code>cache</code> with <a href="/topic/x">this page</a>.</p>'

    def test_inline_tags_may_move_with_the_word_order(self):
        moved = '<p><a href="/topic/x">이 페이지</a>와 함께 <code>cache</code>를 쓴다.</p>'
        self.assertTrue(i18n_fields.same_markup(self.ENGLISH, moved))

    def test_a_new_changed_or_open_tag_is_refused(self):
        for bad in (
            self.ENGLISH + "<script>alert(1)</script>",
            self.ENGLISH.replace('href="/topic/x"', 'href="https://evil.example"'),
            self.ENGLISH.replace("<code>", '<code onclick="x()">'),
            self.ENGLISH + "<img src=x onerror=alert(1) ",
            self.ENGLISH.replace("<code>cache</code>", "cache"),
        ):
            self.assertFalse(i18n_fields.same_markup(self.ENGLISH, bad), bad)

    def test_the_log_names_what_a_refused_translation_changed(self):
        swapped = self.ENGLISH.replace("<code>cache</code>", "<kbd>cache</kbd>")
        self.assertEqual(i18n_fields.markup_change(self.ENGLISH, swapped), "lost </code> <code>; added </kbd> <kbd>")
        self.assertEqual(i18n_fields.markup_change(self.ENGLISH, self.ENGLISH + " a < b"), "a < outside a tag")
        self.assertEqual(i18n_fields.markup_change(self.ENGLISH, self.ENGLISH), "")

    BOLD = "<p>vLLM now runs <strong>end-to-end on pre-release hardware</strong>, <em>today</em>.</p>"

    def test_a_bold_phrase_may_become_two_or_none(self):
        for fine in (
            "<p>vLLM은 <strong>출시 전 하드웨어</strong>에서 <strong>엔드투엔드로</strong> <em>오늘</em> 실행된다.</p>",
            "<p>vLLM은 <strong>출시 전 하드웨어에서 엔드투엔드로</strong> 오늘 실행된다.</p>",  # the <em> is gone
            "<p>vLLM은 <strong>출시 전 <em>하드웨어</em></strong>에서 실행된다.</p>",
        ):
            self.assertTrue(i18n_fields.same_markup(self.BOLD, fine), fine)

    def test_emphasis_must_be_bare_closed_in_order_and_used_by_the_english(self):
        plain = "<p>No emphasis here.</p>"
        for bad, why in (
            ("<p><strong>열림</p>", "<strong> left open"),
            ("<p>닫힘</strong></p>", "</strong> closes nothing"),
            ("<p><strong>가</strong><em>나<strong>다</em></strong></p>", "</em> closes nothing"),
            ('<p><strong onclick="x()">속성</strong></p>', 'added <strong onclick="x()">'),
            ("<p><strong>굵게</strong></p><script>x</script>", "added </script> <script>"),
        ):
            self.assertEqual(i18n_fields.markup_change(self.BOLD, bad), why, bad)
        self.assertEqual(i18n_fields.markup_change(plain, "<p><em>강조 없음.</em></p>"), "added <em>, which the English does not use")
        # The English tags in another order were shown before this rule and still are.
        self.assertTrue(i18n_fields.same_markup("<p><strong>open</p>", "<p><strong>열림</p>"))


class OverlayTests(unittest.TestCase):
    SOURCE = {
        "slug": "a", "title": "Title", "sections": [{"heading": "Why", "html": "<p>English</p>"}],
        "editorial": {"tldr": "Short", "open_questions": ["One?", "Two?"]},
    }
    FIELDS = ["title", "sections[].html", "editorial.tldr", "editorial.open_questions[]"]

    def test_only_the_named_fields_come_from_the_artifact(self):
        artifact = {
            "slug": "changed", "title": "제목", "sections": [{"heading": "왜", "html": "<p>한국어</p>"}],
            "editorial": {"tldr": "요약", "open_questions": ["하나?"]},
        }
        self.assertEqual(i18n_fields.overlay(self.SOURCE, artifact, self.FIELDS), {
            "slug": "a", "title": "제목", "sections": [{"heading": "Why", "html": "<p>한국어</p>"}],
            "editorial": {"tldr": "요약", "open_questions": ["하나?", "Two?"]},
        })

    def test_html_with_changed_markup_stays_english(self):
        artifact = {"title": "제목", "sections": [{"html": "<p>한국어</p><script>x()</script>"}]}
        localized = i18n_fields.overlay(self.SOURCE, artifact, self.FIELDS)
        self.assertEqual(localized["sections"][0]["html"], "<p>English</p>")
        self.assertEqual(localized["title"], "제목")

    def test_the_source_is_not_changed(self):
        before = copy.deepcopy(self.SOURCE)
        i18n_fields.overlay(self.SOURCE, {"title": "제목"}, self.FIELDS)
        self.assertEqual(self.SOURCE, before)


class LocalizedPageTests(unittest.TestCase):
    """Real committed sources, with a marked translation of every field."""

    def setUp(self):
        for stack in (
            patch.object(render.og_cards, "ensure", return_value=""),
            patch.object(render, "localized_og_rel", return_value=""),
        ):
            stack.start()
            self.addCleanup(stack.stop)
        self.wiki = render.load_wiki()

    def render(self, surface: str, slug: str, source: dict, artifact: dict) -> str:
        item = page(surface, slug, source, artifact)
        built = render.localized_page_html(BASE, item, set(), self.wiki, {})
        return render.localize_static_html_page(BASE, item, built)

    def expect_every_translation(self, html: str, source: dict, surface: str) -> None:
        fields = i18n_fields.SURFACE_CONTRACTS[surface]["translated_fields"]
        self.assertGreater(len(i18n_fields.entries(source, fields)), 2)
        self.assertGreaterEqual(html.count(MARK), len(i18n_fields.entries(source, fields)))
        self.assertIn('<html lang="ko">', html)
        self.assertIn(f'<link rel="canonical" href="{BASE}/ko/{surface}/', html)

    def test_a_topic_page_shows_every_translated_field(self):
        slug, node = next(
            (slug, node) for slug, node in sorted(self.wiki["nodes"].items())
            if node.get("entries") and node.get("themes") and node.get("sections")
        )
        html = self.render("topic", slug, node, translated(node, "topic"))
        self.expect_every_translation(html, node, "topic")
        self.assertIn(f'<meta name="description" content="{MARK} ', html)

    def test_an_untranslated_guide_is_shown_in_english_and_marked(self):
        slug, node = next((slug, node) for slug, node in sorted(self.wiki["nodes"].items()) if node.get("guide"))
        whole = self.render("topic", slug, node, translated(node, "topic"))
        self.assertIn('id="what-to-do">', whole)
        self.assertIn(f"<title>{MARK} {node['question']} | LLM Digest</title>", whole)
        missing, partial = translated(node, "topic"), translated(node, "topic")
        del missing["guide"], missing["question"]
        partial["guide"]["steps"][1]["html"] = "<p>번역</p>"  # lost its links
        for artifact in (missing, partial):
            html = self.render("topic", slug, node, artifact)
            guide = html[html.index('id="what-to-do"'):html.index('id="techniques"')]
            self.assertIn('id="what-to-do" lang="en">', html)
            self.assertNotIn(MARK, guide)
            self.assertIn(node["guide"]["steps"][1]["html"], guide)
            self.assertIn(f"{MARK} {render.escape(render.squeeze(node['title']))}", html)

    def test_a_half_translated_pattern_catalog_is_shown_in_english_and_marked(self):
        slug, node = next((slug, node) for slug, node in sorted(self.wiki["nodes"].items()) if node.get("patterns"))
        self.assertIn('id="patterns">', self.render("topic", slug, node, translated(node, "topic")))
        partial = translated(node, "topic")
        del partial["patterns"]["groups"][1]["items"][0]["html"]
        html = self.render("topic", slug, node, partial)
        self.assertIn('id="patterns" lang="en">', html)
        catalog = html[html.index('id="patterns"'):html.index('id="techniques"')]
        self.assertNotIn(MARK, catalog[catalog.index("</h2>"):])

    def test_a_foundations_page_shows_every_translated_field(self):
        slug, concept = sorted(render.load_foundations()["concepts"].items())[0]
        html = self.render("foundations", slug, concept, translated(concept, "foundations"))
        self.expect_every_translation(html, concept, "foundations")

    def test_a_storyline_page_shows_its_translated_narrative_and_notes(self):
        storyline = next(
            sl for sl in render.load_storyline_details()
            if (sl.get("editorial") or {}).get("whats_new") and (sl.get("editorial") or {}).get("tldr")
            and any(item.get("editor_note") for day in sl.get("days") or [] for item in day.get("items") or [])
        )
        html = self.render("storyline", storyline["slug"], storyline, translated(storyline, "storyline"))
        shown = [storyline["editorial"]["whats_new"], storyline["editorial"]["tldr"]] + [
            item["editor_note"] for day in storyline["days"] for item in day["items"] if item.get("editor_note")
        ]
        for text in shown:
            self.assertIn(render.escape(f"{MARK} {render.squeeze(text)}"), html)

    def test_a_translation_that_adds_a_script_leaves_that_field_in_english(self):
        slug, node = next(
            (slug, node) for slug, node in sorted(self.wiki["nodes"].items()) if node.get("sections")
        )
        artifact = translated(node, "topic")
        artifact["sections"][0]["html"] += "<script>alert(1)</script>"
        html = self.render("topic", slug, node, artifact)
        self.assertNotIn("alert(1)", html)
        self.assertIn(node["sections"][0]["html"], html)
        self.assertIn(f"{MARK} {render.escape(render.squeeze(node['title']))}", html)

    def test_a_story_page_still_reuses_the_english_page(self):
        item = page("story", "0123456789abcdef", {"title": "T"}, {"title": "제목"})
        self.assertIsNone(render.localized_page_html(BASE, item, set(), self.wiki, {}))


if __name__ == "__main__":
    unittest.main()
