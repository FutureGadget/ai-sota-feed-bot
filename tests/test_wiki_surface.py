from __future__ import annotations

import unittest
from unittest import mock

from pipeline import render_static_pages as render


# A small two-node graph (one obstacle, one solution) with the cross-edge,
# a related storyline, and evidence — enough to exercise every branch.
OBSTACLE = {
    "slug": "agent-memory",
    "kind": "obstacle",
    "title": "Agents forget across steps and sessions",
    "area": "memory",
    "status": "active",
    "summary": "An agent's working memory is its context window, which resets between runs.",
    "sections": [
        {"heading": "TL;DR", "html": "<p>Memory is a first-class architecture problem.</p>"},
        {"heading": "State of the art", "html": "<p>The field uses <strong>tiered memory</strong>.</p>"},
        {"heading": "What's new", "html": "<p>Local-first single-file stores.</p>"},
    ],
    "solutions": [
        {"slug": "context-compaction", "title": "Context compaction: curate the working set"},
    ],
    "obstacles": [],
    "related_storylines": [{"slug": "deep-research", "label": "Deep Research"}],
    "evidence": [
        {"sid": "2c8ff757b828dee7", "title": "Beyond Prompting: Context Engineering"},
        {"sid": "aaaaaaaaaaaaaaaa", "title": "Cognitive memory architectures"},
    ],
    "updated": "2026-06-21T02:07:38+00:00",
}

SOLUTION = {
    "slug": "context-compaction",
    "kind": "solution",
    "title": "Context compaction: curate the working set",
    "area": None,
    "status": "active",
    "summary": "Summarize, compress, and curate the working set between turns.",
    "sections": [
        {"heading": "TL;DR", "html": "<p>Keep the working set small.</p>"},
        {"heading": "Trade-offs", "html": "<p>Summaries can drop detail.</p>"},
    ],
    "solutions": [],
    "obstacles": [
        {"slug": "agent-memory", "title": "Agents forget across steps and sessions"},
    ],
    "related_storylines": [],
    "evidence": [],
    "updated": "2026-06-21T02:07:38+00:00",
}

def _entry(i: int, theme: str, date: str) -> dict:
    return {
        "id": f"{date}-entry-{i}",
        "topic": "agent-memory",
        "date": date,
        "title": f"Development {i}",
        "theme": theme,
        "html": f"<p>Body {i}.</p>",
        "evidence": [{"sid": "2c8ff757b828dee7", "title": "Beyond Prompting: Context Engineering"}],
        "also": [{"slug": "context-compaction", "title": "Context compaction: curate the working set"}]
        if i == 0
        else [],
    }


# The current shape: bounded overview + themes + dated entries.
TOPIC = dict(
    OBSTACLE,
    sections=[s for s in OBSTACLE["sections"] if s["heading"] != "What's new"],
    themes=[
        {"key": "tiered", "title": "Tiered memory stores", "summary": "Hot, warm, cold tiers.", "count": 5},
        {"key": "local", "title": "Local-first memory", "summary": "Single-file stores.", "count": 1},
    ],
    entries=[_entry(i, "tiered", f"2026-09-0{9 - i}") for i in range(5)]
    + [_entry(5, "local", "2026-08-01")],
    entry_count=6,
    cross_entries=[
        {"id": "2026-09-20-compaction", "topic": "context-compaction",
         "topic_title": "Context compaction: curate the working set", "date": "2026-09-20",
         "title": "Compaction cuts tokens"},
    ],
)

NODES = {OBSTACLE["slug"]: OBSTACLE, SOLUTION["slug"]: SOLUTION}

WIKI = {
    "nodes": NODES,
    "areas": [
        {"area": "memory", "label": "Memory & context", "obstacles": ["agent-memory"], "solutions": ["context-compaction"]},
    ],
}


class WikiCssTest(unittest.TestCase):
    def test_shared_broadsheet_tokens(self) -> None:
        css = render.WIKI_PAGE_CSS
        # Palette and display face come from site-chrome.css.
        self.assertNotIn("--bg:", css)
        self.assertNotIn("--accent:", css)
        self.assertIn("var(--font-display)", css)
        self.assertIn("var(--font-mono)", css)
        # Quality floor + no Oat gray hover fill.
        self.assertIn("outline:3px solid color-mix(in srgb,var(--accent) 50%,transparent)", css)
        self.assertIn("@media (prefers-reduced-motion:reduce)", css)
        self.assertIn('menu a[role="button"]:hover', css)
        self.assertIn("background:transparent", css)

    def test_map_row_resets_oat_article_box(self) -> None:
        # PAGE_CSS styles <article> as a rounded card; the adjacency rows must
        # reset that to a borderless hairline row.
        css = render.WIKI_PAGE_CSS
        self.assertIn(
            ".map-row { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:0;\n"
            "      border:0; border-bottom:1px solid var(--border); border-radius:0; padding:0; background:transparent; }",
            css,
        )


class MapBodyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.body = render.wiki_map_body(WIKI)

    def test_returns_none_without_nodes(self) -> None:
        self.assertIsNone(render.wiki_map_body({"nodes": {}, "areas": []}))

    def test_is_an_adjacency_map_not_a_card_grid(self) -> None:
        # Obstacle -> solution structure, grouped by area, with a jump legend.
        self.assertIn('class="map"', self.body)
        self.assertIn('class="map-legend"', self.body)
        self.assertIn('class="map-area"', self.body)
        self.assertIn('id="area-memory"', self.body)
        self.assertIn('class="map-row"', self.body)
        self.assertIn(">Obstacle<", self.body)
        self.assertIn(">Solved by<", self.body)
        # No generic recap card / pill classes.
        self.assertNotIn('class="articles"', self.body)
        self.assertNotIn('class="toc"', self.body)

    def test_obstacle_links_to_its_solution(self) -> None:
        self.assertIn('href="/topic/agent-memory"', self.body)
        self.assertIn('href="/topic/context-compaction"', self.body)

    def test_a_solution_sits_in_its_area_beside_the_obstacles_it_addresses(self) -> None:
        area = self.body[self.body.index('id="area-memory"'):]
        self.assertLess(area.index('<h3><a href="/topic/agent-memory">'), area.index('<h3><a href="/topic/context-compaction">'))
        self.assertIn(">Solution<", area)
        self.assertIn(">Addresses<", area)

    def test_hero_readout_counts(self) -> None:
        self.assertIn("The essential know-how for production-grade agents", self.body)
        self.assertIn("2 topics", self.body)
        self.assertIn("1 problem<", self.body)


class TopicBodyTest(unittest.TestCase):
    def test_obstacle_readout_hero(self) -> None:
        hero = render.wiki_topic_hero(OBSTACLE)
        self.assertIn('class="wiki-headline"', hero)
        self.assertIn(f'<h1 class="wiki-headline">{OBSTACLE["title"]}</h1>', hero)
        self.assertIn('<a href="/map">Agent Know-How</a>', hero)
        self.assertIn('<span class="on">Obstacle</span>', hero)
        self.assertIn("memory", hero)
        self.assertIn("active", hero)
        self.assertIn("2 sources", hero)
        self.assertIn("updated 2026-06-21", hero)

    def test_obstacle_body_is_a_problem_readout(self) -> None:
        body = render.render_topic_body(OBSTACLE, NODES)
        # TL;DR becomes the lead, not a dossier section.
        self.assertIn('class="topic-lead"', body)
        self.assertIn("first-class architecture problem", body)
        # Graph neighborhood panel, high, with the obstacle -> solution edge.
        self.assertIn('class="topic-xlinks"', body)
        self.assertIn("→ Solved by", body)
        self.assertIn('href="/topic/context-compaction"', body)
        self.assertIn("Tracked in storylines", body)
        self.assertIn('href="/storyline/deep-research"', body)
        # Remaining sections render as left-rail dossier entries.
        self.assertIn('class="topic-section"', body)
        self.assertIn("State of the art", body)
        self.assertIn("What&#x27;s new", body)
        # Evidence ledger resolves sids to durable /story permalinks.
        self.assertIn("Evidence · 2 sources", body)
        self.assertIn('href="/story/2c8ff757b828dee7"', body)

    def test_lead_precedes_xlinks_precedes_sections(self) -> None:
        body = render.render_topic_body(OBSTACLE, NODES)
        self.assertLess(body.index("topic-lead"), body.index("topic-xlinks"))
        self.assertLess(body.index("topic-xlinks"), body.index("topic-section"))

    def test_solution_uses_addresses_edge(self) -> None:
        body = render.render_topic_body(SOLUTION, NODES)
        self.assertIn("→ Addresses", body)
        self.assertIn('href="/topic/agent-memory"', body)
        self.assertIn("Trade-offs", body)
        # A solution with no evidence/storylines still renders cleanly.
        self.assertNotIn("Tracked in storylines", body)
        self.assertNotIn("Evidence ·", body)

    def test_unknown_cross_links_are_dropped(self) -> None:
        # An edge to a node not in the graph must not produce a dead link.
        node = dict(OBSTACLE, solutions=[{"slug": "missing-node", "title": "Ghost"}])
        body = render.render_topic_body(node, NODES)
        self.assertNotIn("missing-node", body)
        self.assertNotIn("Ghost", body)


class TopicEntriesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.nodes = {"agent-memory": TOPIC, "context-compaction": SOLUTION}
        self.body = render.render_topic_body(TOPIC, self.nodes)

    def test_hero_counts_entries(self) -> None:
        self.assertIn("6 entries", render.wiki_topic_hero(TOPIC))

    def test_the_newest_findings_link_to_entry_anchors(self) -> None:
        self.assertIn('href="/topic/agent-memory#2026-09-09-entry-0"', self.body)
        self.assertIn("Sep 9, 2026", self.body)
        # Only the newest five are listed up top.
        latest = self.body[self.body.index("topic-findings"):self.body.index('id="developments"')]
        self.assertNotIn("Development 5", latest)

    def test_order_lead_findings_overview_evidence(self) -> None:
        b = self.body
        self.assertLess(b.index("topic-lead"), b.index("topic-findings"))
        self.assertLess(b.index("topic-findings"), b.index('id="developments"'))
        self.assertLess(b.index('id="developments"'), b.index("State of the art"))
        self.assertLess(b.index("State of the art"), b.index("topic-evidence"))

    def test_every_finding_in_full_is_folded_and_the_newest_titles_are_not(self) -> None:
        fold = self.body.index('<details class="topic-more topic-developments"')
        self.assertLess(self.body.index("Development 4"), fold)
        self.assertGreater(self.body.index('class="wiki-entry"'), fold)
        self.assertIn("Read all 6 in full, by theme", self.body)

    def test_entries_grouped_by_theme_with_older_ones_collapsed(self) -> None:
        self.assertIn('href="#theme-tiered">Tiered memory stores<span class="count">5</span>', self.body)
        self.assertIn('id="theme-local"', self.body)
        self.assertIn('id="2026-09-09-entry-0"', self.body)
        tiered = self.body[self.body.index('id="theme-tiered"'):self.body.index('id="theme-local"')]
        self.assertIn("Show 2 earlier entries", tiered)
        self.assertLess(tiered.index("<details"), tiered.index("Development 3"))
        self.assertNotIn("<details", self.body[self.body.index('id="theme-local"'):self.body.index("topic-cross")])

    def test_entry_card_has_sources_and_also_links(self) -> None:
        self.assertIn('class="wiki-entry"', self.body)
        self.assertIn('<ul class="entry-sources"><li><a href="/story/2c8ff757b828dee7">', self.body)
        self.assertIn('Also relevant to <a href="/topic/context-compaction">', self.body)

    def test_cross_entries_and_collapsed_ledger(self) -> None:
        self.assertIn("From related topics", self.body)
        self.assertIn('href="/topic/context-compaction#2026-09-20-compaction"', self.body)
        self.assertIn("<details><summary>All sources behind this page</summary>", self.body)
        self.assertIn("d.open = true", self.body)  # anchor opener script

    def test_entry_card_resets_oat_article_box(self) -> None:
        self.assertIn(".wiki-entry { margin:0; padding:1.05rem 0 1.1rem; border:0;", render.WIKI_PAGE_CSS)


class TopicGuideTest(unittest.TestCase):
    GUIDED = dict(
        TOPIC,
        question="How do I give my agent memory?",
        guide={
            "week": {"html": "<ul><li><strong>Day one:</strong> Log recall.</li></ul>"},
            "steps": [
                {"n": 1, "title": "Measure recall", "html": "<p><strong>Do:</strong> Ask.</p>"},
                {"n": None, "title": "When to stop", "html": "<p>When recall holds.</p>"},
            ],
        },
    )

    def technique(self, cid: str) -> render.topic_links.Technique:
        text = {"title": cid, "problem": "P", "apply": "A", "result": "R"}
        return render.topic_links.Technique(cid, "2026-09-01", text, None, "low", "source-measured", "x", "https://example.com/x")

    def test_guide_then_techniques_then_findings_then_essay(self) -> None:
        links = render.topic_links.TopicLinks(techniques={"agent-memory": [self.technique(f"pb-{c}") for c in "abcd"]})
        body = render.render_topic_body(self.GUIDED, NODES, links)
        order = [body.index(mark) for mark in (
            'id="what-to-do"', "Log recall.", 'id="step-1"', "Measure recall", "When to stop",
            'id="techniques"', "Browse all 4 techniques", 'id="pb-a"', 'id="pb-d"',
            "topic-findings", "first-class architecture problem", "State of the art",
        )]
        self.assertEqual(order, sorted(order))
        self.assertIn('<details class="topic-more topic-techniques" id="techniques">', body)
        self.assertNotIn("topic-lead", body)

    def test_the_browser_title_is_the_question_and_the_page_has_one_h1(self) -> None:
        for node, title in ((self.GUIDED, "How do I give my agent memory?"), (TOPIC, f'Agent memory: {TOPIC["title"]}')):
            with mock.patch.object(render.og_cards, "ensure", return_value=None):
                html = render.topic_page_html("https://example.test", "agent-memory", node, NODES, render.topic_links.TopicLinks())
            self.assertIn(f"<title>{title} | LLM Digest</title>", html)
            self.assertEqual(html.count("<h1"), 1)
            self.assertIn(f'<h1 class="wiki-headline">{TOPIC["title"]}</h1>', html)


class TopicPatternsTest(unittest.TestCase):
    def test_the_catalog_follows_the_lead_and_draws_each_pattern(self) -> None:
        item = {"id": "pattern-fan-out", "title": "Fan out", "repeat": "until <done>", "html": "<p>How</p>",
                "checked": "2026-12-31", "sites": ["arxiv.org", "anthropic.com"],
                "flow": [{"agents": ["Script"]}, {"agents": ["Worker", "Checker"]}]}
        node = dict(TOPIC, question="Which pattern?", patterns={
            "html": "<p>Start here.</p>", "groups": [{"title": "Your code decides", "html": "<p>A script.</p>", "items": [item]}]})
        body = render.render_topic_body(node, NODES, render.topic_links.TopicLinks())
        order = [body.index(mark) for mark in (
            "topic-lead", 'id="patterns"', "Which pattern?", "Start here.", 'href="#pattern-fan-out"',
            'id="pattern-fan-out"', "topic-findings")]
        self.assertEqual(order, sorted(order))
        self.assertIn('<li class="flow-step"><span>Script</span></li>'
                      '<li class="flow-step"><span>Worker</span><span>Checker</span></li>', body)
        self.assertIn("until &lt;done&gt;", body)
        self.assertIn('Sources: arxiv.org, anthropic.com · last checked <time datetime="2026-12-31">', body)


class MapRecentTest(unittest.TestCase):
    def test_recently_filed_and_row_meta(self) -> None:
        wiki = dict(
            WIKI,
            nodes={"agent-memory": TOPIC, "context-compaction": SOLUTION},
            latest_entries=[
                {"id": "2026-09-09-entry-0", "topic": "agent-memory",
                 "topic_title": TOPIC["title"], "date": "2026-09-09", "title": "Development 0"},
                {"id": "x", "topic": "deleted-topic", "topic_title": "Gone", "date": "2026-09-01", "title": "Ghost"},
            ],
        )
        body = render.wiki_map_body(wiki)
        self.assertIn('id="recently-filed"', body)
        self.assertIn('href="/topic/agent-memory#2026-09-09-entry-0"', body)
        self.assertNotIn("Ghost", body)
        self.assertIn('<p class="map-row-meta">6 entries · updated Jun 21, 2026</p>', body)
        self.assertLess(body.index("map-row"), body.index("recently-filed"))
        self.assertNotIn("universe", body)


if __name__ == "__main__":
    unittest.main()
