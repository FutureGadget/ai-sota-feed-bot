"""Playbook cards, Foundations concepts and stories stay linked to their Agent
Know-How topics as the routines add to each section."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import build_foundations, build_wiki, render_static_pages as render

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import ops_daily_summary  # noqa: E402
import topic_links  # noqa: E402


def load_script(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


playbook = load_script("playbook_common_topic_links", ".agents/skills/playbook/scripts/playbook_common.py")
wiki_input = load_script("build_wiki_input_topic_links", ".agents/skills/wiki-curator/scripts/build_wiki_input.py")


def card(card_id: str, topic: str | None, sid: str = "", evidence: str = "source-measured", **extra) -> dict:
    return {
        "id": card_id, "kind": "source-backed", "title": f"Title {card_id}", "problem": "P.", "apply": "A.", "result": "R.",
        "effort": "low", "source": "example", "source_url": f"https://example.com/{card_id}", "source_sid": sid,
        "evidence": {"kind": evidence, "note": "N."}, **({"topic_url": f"/topic/{topic}"} if topic else {}), **extra,
    }


def node(slug: str, *sids: str) -> dict:
    return {
        "slug": slug, "kind": "obstacle", "area": "cost", "title": f"Topic {slug}", "sections": [], "entries": [],
        "evidence": [{"sid": sid, "title": sid} for sid in sids],
    }


class LinksTest(unittest.TestCase):
    """The join, over a small site the routines then add to."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.nodes = {"agent-cost": node("agent-cost", "s1"), "mcp": node("mcp")}
        self.concepts = {
            "caching": {
                "slug": "caching", "title": "Why cache?", "status": "active",
                "related_topics": [{"slug": "agent-cost", "title": "x"}], "evidence": [{"id": "e", "sid": "s2"}],
            }
        }
        self.save()
        self.edition("2026-01-01", card("pb-old", "agent-cost", "s1"))

    def write(self, relative: str, value: dict) -> None:
        path = self.data / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def save(self) -> None:
        self.write("wiki/index.json", {"nodes": self.nodes})
        self.write("foundations/index.json", {"concepts": self.concepts})

    def edition(self, day: str, *cards: dict) -> dict:
        edition = {"date": day, "title": day, "cards": list(cards)}
        self.write(f"playbook/{day}.json", edition)
        return edition

    def load(self, locale: str = "en") -> topic_links.TopicLinks:
        return topic_links.load(self.data, self.data, locale)

    def test_a_new_card_shows_on_its_topic_and_its_source_story(self) -> None:
        self.edition("2026-01-08", card("pb-new", "mcp", "s9"))
        links = self.load()
        self.assertEqual([t.id for t in links.techniques["mcp"]], ["pb-new"])
        self.assertEqual([link.href for link in links.stories["s9"]], ["/topic/mcp"])
        body = render.render_topic_body(self.nodes["mcp"], self.nodes, links)
        self.assertIn('id="pb-new"', body)
        self.assertIn('href="/playbook/2026-01-08"', body)

    def test_measured_results_come_first_then_the_newest(self) -> None:
        self.edition("2026-01-08", card("pb-claim", "agent-cost", evidence="source-claimed"), card("pb-new", "agent-cost"))
        self.assertEqual([t.id for t in self.load().techniques["agent-cost"]], ["pb-new", "pb-old", "pb-claim"])

    def test_every_technique_past_the_first_three_is_still_on_the_page(self) -> None:
        self.edition("2026-01-08", *(card(f"pb-{i}", "agent-cost") for i in range(5)))
        body = render.render_topic_body(self.nodes["agent-cost"], self.nodes, self.load())
        self.assertIn("Show 3 more techniques", body)
        for i in range(5):
            self.assertIn(f'id="pb-{i}"', body)

    def test_a_new_concept_shows_on_each_of_its_topics_and_its_cited_story(self) -> None:
        self.concepts["routing"] = {
            "slug": "routing", "title": "When to route?", "status": "active",
            "related_topics": [{"slug": "agent-cost"}, {"slug": "mcp"}], "evidence": [{"id": "e", "sid": "s7"}],
        }
        self.save()
        links = self.load()
        for slug in ("agent-cost", "mcp"):
            self.assertIn('href="/foundations/routing"', render.render_topic_body(self.nodes[slug], self.nodes, links))
        self.assertEqual([link.href for link in links.stories["s7"]], ["/foundations/routing"])

    def test_a_draft_concept_is_not_linked(self) -> None:
        self.concepts["caching"]["status"] = "draft"
        self.save()
        self.assertEqual(self.load().concepts, {})

    def test_a_new_entry_links_its_story_to_the_topic_once(self) -> None:
        self.nodes["mcp"] = node("mcp", "s1", "s5")
        self.save()
        links = self.load()
        self.assertEqual([link.href for link in links.stories["s5"]], ["/topic/mcp"])
        self.assertEqual([link.href for link in links.stories["s1"]], ["/topic/agent-cost", "/topic/mcp"])
        rec = {"sid": "s5", "title": "A story", "url": "https://example.com/s5", "source": "example", "published": "2026-01-01"}
        body = render.render_story_body(rec, render.StoryIndex.build({"s5": rec}), links.stories["s5"])
        self.assertIn('<a href="/topic/mcp">Topic mcp</a>', body)

    def test_a_broken_link_is_counted_and_never_stops_the_render(self) -> None:
        self.edition("2026-01-08", card("pb-none", None), card("pb-gone", "gone"))
        self.concepts["caching"]["related_topics"] = [{"slug": "gone"}]
        self.save()
        self.assertEqual([t.id for t in self.load().techniques["agent-cost"]], ["pb-old"])
        block = topic_links.coverage(self.data)
        self.assertEqual(block["unlinked"], ["caching", "pb-gone", "pb-none"])
        self.assertEqual(block["topics_without_links"], ["mcp"])
        self.assertIn("topic_links_unlinked=caching,pb-gone,pb-none topics_without_links=mcp", ops_daily_summary.topic_links_log_fields(block))

    def test_a_localized_page_shows_current_translations_first_and_marks_english(self) -> None:
        edition = self.edition("2025-12-01", card("pb-ko", "agent-cost"))
        translated = {**edition, "title": "제목", "cards": [{**edition["cards"][0], "title": "번역", "problem": "문", "apply": "적", "result": "결"}]}
        self.write("i18n/ko/playbook/2025-12-01.json", {**translated, "source_hash": render.i18n_source_hash(edition)})
        cards = self.load("ko").techniques["agent-cost"]
        self.assertEqual([(t.id, t.text["title"], t.lang) for t in cards], [("pb-ko", "번역", None), ("pb-old", "Title pb-old", "en")])
        self.assertIn('lang="en"', render.topic_technique_html(cards[1]))


class GateTest(unittest.TestCase):
    """The validators each routine already runs refuse a missing link."""

    def test_the_playbook_build_refuses_a_card_without_a_topic(self) -> None:
        edition = {"date": "2026-01-08", "title": "T", "cards": [card("pb-x", None, playbook.source_sid("https://example.com/pb-x"))]}
        self.assertEqual(playbook.validate_edition({**edition, "cards": [{**edition["cards"][0], "topic_url": "/topic/mcp"}]}, {"mcp"}), [])
        [error] = playbook.validate_edition(edition, {"mcp"})
        self.assertIn("needs a 'topic_url' of an existing wiki topic", error)
        self.assertIn("mcp", error, "the message names the topics to pick from")

    def test_the_playbook_bundle_offers_every_topic(self) -> None:
        self.assertEqual({t["topic_url"].removeprefix("/topic/") for t in playbook.topic_choices()}, playbook.wiki_topics())

    def test_the_foundations_build_refuses_a_concept_without_a_topic(self) -> None:
        errors: list[tuple[str, str]] = []
        build_foundations.resolve_references({"slug": "x", "related_topics": []}, {}, {}, {"nodes": {}}, errors)
        self.assertIn("needs at least one wiki topic", errors[0][1])

    def test_the_wiki_build_refuses_to_lose_a_topic_others_link_to(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wiki = Path(tmp) / "wiki"
            shutil.copytree(build_wiki.WIKI_DIR, wiki)
            (wiki / "solutions" / "mcp.md").unlink()
            shutil.rmtree(wiki / "entries" / "mcp")
            with patch.object(build_wiki, "WIKI_DIR", wiki), patch.object(build_wiki, "ENTRIES_DIR", wiki / "entries"):
                _, errors = build_wiki.compile_wiki()
        self.assertRegex("\n".join(errors.for_slug("mcp")), r"mcp: no topic page, but \d+ published item\(s\) link to it")

    def test_the_wiki_build_refuses_to_lose_a_topic_a_recap_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            (data / "daily").mkdir()
            recap = {"categories": [{"articles": [{"title": "T", "topic": "retired"}, {"title": "U"}]}]}
            (data / "daily" / "2026-12-24.json").write_text(json.dumps(recap), encoding="utf-8")
            with patch.object(build_wiki, "DATA_DIR", data):
                _, errors = build_wiki.compile_wiki()
        self.assertRegex("\n".join(errors.for_slug("retired")), r"link to it \(2026-12-24\)")

    def test_the_wiki_build_refuses_a_topic_without_an_area(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wiki = Path(tmp) / "wiki"
            shutil.copytree(build_wiki.WIKI_DIR, wiki)
            page = wiki / "solutions" / "mcp.md"
            page.write_text(page.read_text(encoding="utf-8").replace("area: tool-use\n", ""), encoding="utf-8")
            with patch.object(build_wiki, "WIKI_DIR", wiki), patch.object(build_wiki, "ENTRIES_DIR", wiki / "entries"):
                _, errors = build_wiki.compile_wiki()
        self.assertIn("`area:` None is not one of", "\n".join(errors.for_slug("mcp")))

    def test_the_wiki_bundle_gives_each_topic_its_cards_as_a_guide_cites_them(self) -> None:
        topics = {t["slug"]: t for t in wiki_input.collect_topics()}
        cost = topics["agent-cost"]
        self.assertTrue(cost["has_guide"])
        guide = json.dumps(json.loads((ROOT / "data/wiki/index.json").read_text(encoding="utf-8"))["nodes"]["agent-cost"]["guide"])
        cited = {f"/topic/{slug}#{card}" for slug, card in re.findall(r"/topic/([a-z0-9-]+)#(pb-[a-z0-9-]+)", guide)}
        self.assertGreaterEqual(len(cited), 3)
        self.assertLessEqual(cited, {t["link"] for topic in topics.values() for t in topic["techniques"]})

    def test_the_curators_cues_cover_the_areas(self) -> None:
        self.assertEqual(list(wiki_input.AREA_CUES), list(build_wiki.AREA_LABELS))


class PublishedTest(unittest.TestCase):
    """What is on main is fully linked. Red when a routine published a gap."""

    def test_every_card_and_concept_is_linked(self) -> None:
        self.assertEqual(topic_links.coverage(ROOT / "data")["unlinked"], [])

    def test_the_committed_topic_pages_show_every_link(self) -> None:
        links = topic_links.load(ROOT / "data", ROOT / "web", "en")
        for slug in topic_links.linked_topics(ROOT / "data"):
            page = (ROOT / "web" / "topic" / f"{slug}.html").read_text(encoding="utf-8")
            for technique in links.techniques.get(slug, []):
                self.assertIn(f'id="{technique.id}"', page, f"web/topic/{slug}.html lacks a card; run pipeline/render_static_pages.py")
            for concept in links.concepts.get(slug, []):
                self.assertIn(f'href="{concept.href}"', page, f"web/topic/{slug}.html lacks a concept; run pipeline/render_static_pages.py")

    def test_every_topic_is_on_the_map_under_an_area(self) -> None:
        index = json.loads((ROOT / "data" / "wiki" / "index.json").read_text(encoding="utf-8"))
        grouped = [slug for area in index["areas"] for slug in area["obstacles"] + area["solutions"]]
        self.assertEqual(sorted(grouped), sorted(index["nodes"]))


if __name__ == "__main__":
    unittest.main()
