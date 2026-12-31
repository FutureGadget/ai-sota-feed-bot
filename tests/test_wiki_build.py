from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from pipeline import build_wiki, topic_links

sys.path.insert(0, str(Path(__file__).resolve().parent))
import committed_index  # noqa: E402


OBSTACLE = """\
---
slug: agent-evaluation
kind: obstacle
title: "Measuring whether an agent worked is hard"
area: evaluation
status: active
solutions: [llm-as-judge]
related_storylines: [agent-evals]
evidence: []
updated: 2026-09-01
themes:
  - key: trajectory
    title: Grading the trajectory
    summary: Judge the steps an agent took, not only its final answer.
  - key: benchmarks
    title: Benchmarks under distribution shift
    summary: Static leaderboards overstate how agents do in new environments.
---

## TL;DR
Agents must be graded on what they did, not only what they said.

## State of the art
Evaluation splits into trajectory judging and outcome judging.

## Why it matters for platform engineers
You cannot ship a model upgrade without a regression signal.
"""

SOLUTION = """\
---
slug: llm-as-judge
kind: solution
title: "LLM-as-judge"
area: evaluation
status: active
obstacles: []
updated: 2026-08-01
themes:
  - key: cost
    title: Cheaper judges
    summary: Small judges cut cost.
---

## TL;DR
Use a model to grade a model.

## Trade-offs
Judges have biases.
"""


def entry(title: str, date: str, theme: str, evidence: list[str], body: str = "A finding.", also=None) -> str:
    lines = ["---", f'title: "{title}"', f"date: {date}", f"theme: {theme}", f"evidence: [{', '.join(evidence)}]"]
    if also:
        lines.append(f"also: [{', '.join(also)}]")
    return "\n".join(lines + ["---", body, ""])


class WikiFixture(unittest.TestCase):
    """A two-topic wiki on disk that the builder compiles."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.wiki = root / "wiki"
        (self.wiki / "obstacles").mkdir(parents=True)
        (self.wiki / "solutions").mkdir(parents=True)
        (self.wiki / "obstacles" / "agent-evaluation.md").write_text(OBSTACLE)
        (self.wiki / "solutions" / "llm-as-judge.md").write_text(SOLUTION)
        stories = root / "stories.json"
        stories.write_text(json.dumps({sid: {"title": f"Story {sid}", "month": "2026-09"} for sid in ("aaaa", "bbbb", "cccc")}))
        storylines = root / "storylines.json"
        storylines.write_text(json.dumps({"storylines": [{"slug": "agent-evals", "label": "Agent evals"}]}))
        self.write_entry("agent-evaluation", "2026-09-20-trajectory-judging", entry(
            "Strands Evals returns causal failure chains", "2026-09-20", "trajectory", ["aaaa"], also=["llm-as-judge"]))
        self.write_entry("agent-evaluation", "2026-09-28-shift", entry(
            "Agents degrade beyond familiar environments", "2026-09-28", "benchmarks", ["bbbb", "aaaa"]))
        self.write_entry("llm-as-judge", "2026-07-01-cheap-judge", entry(
            "A 100x cheaper trace judge", "2026-07-01", "cost", ["cccc"]))
        self.patches = [
            patch.object(build_wiki, "DATA_DIR", root),
            patch.object(build_wiki, "WIKI_DIR", self.wiki),
            patch.object(build_wiki, "ENTRIES_DIR", self.wiki / "entries"),
            patch.object(build_wiki, "STORIES_INDEX", stories),
            patch.object(build_wiki, "STORIES_DIR", root),
            patch.object(build_wiki, "STORYLINES_INDEX", storylines),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self) -> None:
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def write_entry(self, topic: str, stem: str, text: str) -> Path:
        d = self.wiki / "entries" / topic
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{stem}.md"
        path.write_text(text)
        return path

    def compile_ok(self) -> dict:
        index, errors = build_wiki.compile_wiki()
        self.assertEqual(errors.for_slug(None), [])
        return index

    def compile_errors(self) -> list[str]:
        _, errors = build_wiki.compile_wiki()
        return errors.for_slug(None)


class WikiBuildTest(WikiFixture):
    def test_compiles_entries_newest_first_grouped_by_theme(self) -> None:
        node = self.compile_ok()["nodes"]["agent-evaluation"]
        self.assertEqual([e["id"] for e in node["entries"]], ["2026-09-28-shift", "2026-09-20-trajectory-judging"])
        self.assertEqual([(t["key"], t["count"]) for t in node["themes"]], [("trajectory", 1), ("benchmarks", 1)])
        self.assertEqual(node["entries"][0]["evidence"][0], {"sid": "bbbb", "title": "Story bbbb"})
        self.assertIn("<p>A finding.</p>", node["entries"][0]["html"])
        self.assertEqual(node["entry_count"], 2)

    def test_the_summary_is_plain_text_and_the_section_keeps_its_markup(self) -> None:
        # Every reader of `summary` prints it as text: the /map row, the page
        # description, the weekly email.
        marked = OBSTACLE.replace(
            "Agents must be graded on what they did, not only what they said.",
            "Agents must be graded on what they\n*did*, with a **cheap** `judge` ([how](https://example.com/how)).",
        )
        (self.wiki / "obstacles" / "agent-evaluation.md").write_text(marked, encoding="utf-8")
        node = self.compile_ok()["nodes"]["agent-evaluation"]
        self.assertEqual(node["summary"], "Agents must be graded on what they\ndid, with a cheap judge (how).")
        tldr = next(section["html"] for section in node["sections"] if section["heading"] == "TL;DR")
        self.assertIn("<em>did</em>", tldr)
        self.assertIn('<a href="https://example.com/how">how</a>', tldr)

    def test_updated_is_newest_of_page_and_entries(self) -> None:
        nodes = self.compile_ok()["nodes"]
        self.assertEqual(nodes["agent-evaluation"]["updated"], "2026-09-28")
        self.assertEqual(nodes["llm-as-judge"]["updated"], "2026-08-01")

    def test_evidence_ledger_is_deduplicated_union(self) -> None:
        node = self.compile_ok()["nodes"]["agent-evaluation"]
        self.assertEqual([e["sid"] for e in node["evidence"]], ["bbbb", "aaaa"])

    def test_also_cross_lists_and_edges_symmetrize(self) -> None:
        nodes = self.compile_ok()["nodes"]
        judge = nodes["llm-as-judge"]
        self.assertEqual([c["id"] for c in judge["cross_entries"]], ["2026-09-20-trajectory-judging"])
        self.assertEqual(judge["cross_entries"][0]["topic"], "agent-evaluation")
        self.assertEqual(judge["obstacles"], [{"slug": "agent-evaluation", "title": "Measuring whether an agent worked is hard"}])

    def test_latest_entries_span_the_wiki(self) -> None:
        latest = self.compile_ok()["latest_entries"]
        self.assertEqual([e["id"] for e in latest][:2], ["2026-09-28-shift", "2026-09-20-trajectory-judging"])
        self.assertEqual(latest[-1]["topic"], "llm-as-judge")

    def test_catalog_is_generated(self) -> None:
        md = build_wiki.render_catalog(self.compile_ok())
        self.assertIn("do not hand-edit", md)
        self.assertIn("theme `trajectory` — Grading the trajectory (1)", md)

    def test_whats_new_section_is_rejected(self) -> None:
        path = self.wiki / "obstacles" / "agent-evaluation.md"
        path.write_text(path.read_text() + "\n## What's new\nSomething.\n")
        self.assertTrue(any("What's new" in e and "entries" in e for e in self.compile_errors()))

    def test_overlong_state_of_the_art_is_rejected(self) -> None:
        path = self.wiki / "obstacles" / "agent-evaluation.md"
        path.write_text(path.read_text().replace(
            "Evaluation splits into trajectory judging and outcome judging.", "word " * 351))
        self.assertTrue(any("'## State of the art' is 351 words (max 350)" in e for e in self.compile_errors()))

    def test_entry_validation(self) -> None:
        self.write_entry("agent-evaluation", "2026-09-29-bad", entry(
            "x" * 111, "2026-09-30", "nope", ["zzzz"], body="word " * 131, also=["agent-evaluation"]))
        errors = "\n".join(self.compile_errors())
        self.assertIn("filename date 2026-09-29 != date 2026-09-30", errors)
        self.assertIn("title is 111 chars", errors)
        self.assertIn("theme 'nope' is not declared", errors)
        self.assertIn("body is 131 words", errors)
        self.assertIn("evidence sid zzzz not in stories index", errors)
        self.assertIn("`also` names unknown or own topic 'agent-evaluation'", errors)

    def test_bad_entry_filename_and_orphan_dir(self) -> None:
        self.write_entry("agent-evaluation", "notes", entry("T", "2026-09-01", "trajectory", ["aaaa"]))
        self.write_entry("ghost-topic", "2026-09-01-x", entry("T", "2026-09-01", "trajectory", ["aaaa"]))
        errors = "\n".join(self.compile_errors())
        self.assertIn("filename must be <YYYY-MM-DD>-<name>.md", errors)
        self.assertIn("entries/ghost-topic/ has no matching topic page", errors)

    def test_unused_theme_is_rejected(self) -> None:
        (self.wiki / "entries" / "agent-evaluation" / "2026-09-28-shift.md").unlink()
        self.assertIn(
            "agent-evaluation: theme 'benchmarks' has no entries; remove it or file one",
            self.compile_errors(),
        )

    def test_page_without_themes_is_rejected(self) -> None:
        path = self.wiki / "solutions" / "llm-as-judge.md"
        text = path.read_text()
        path.write_text(text[: text.index("themes:")] + text[text.index("---\n\n## TL;DR"):])
        self.assertIn(
            "llm-as-judge: front matter needs at least one theme under `themes:`",
            self.compile_errors(),
        )

    def test_slug_filter_scopes_errors(self) -> None:
        self.write_entry("llm-as-judge", "2026-07-02-bad", entry("T", "2026-07-02", "missing", ["cccc"]))
        _, errors = build_wiki.compile_wiki()
        self.assertEqual(errors.for_slug("agent-evaluation"), [])
        self.assertTrue(errors.for_slug("llm-as-judge"))

    def test_md_to_html_joins_wrapped_bullets(self) -> None:
        html = build_wiki.md_to_html("- first line\n  continues here\n- second *point*")
        self.assertEqual(html, "<ul><li>first line continues here</li><li>second <em>point</em></li></ul>")


GUIDE = """## What to do
### 1. Measure
**Do:** Log every run.

**Saves:** One test found [a 100x gap](/topic/agent-evaluation#2026-09-28-shift).

**Risk:** None.

### 2. Judge
**Do:** Use [the card](/topic/llm-as-judge#pb-judge), then [this one](/topic/agent-evaluation#pb-own).

**Saves:** Cost fell [40%](https://example.com/study) on GPT-6.3 runs.

**Risk:** See [judges](/topic/llm-as-judge).

### 3. Gate
**Do:** Block the release.

**Saves:** [12% fewer rollbacks](/topic/llm-as-judge#pb-judge).

**Risk:** Slow.

### When to stop
When scores hold.

"""


class GuideTest(WikiFixture):
    def setUp(self) -> None:
        super().setUp()
        self.page = self.wiki / "obstacles" / "agent-evaluation.md"
        self.write_entry("agent-evaluation", "2026-09-28-shift", entry(
            "Agents degrade 100x", "2026-09-28", "benchmarks", ["bbbb", "aaaa"]))
        self.save_cards("pb-judge", "pb-own")
        self.guide(GUIDE)

    def save_cards(self, *ids: str) -> None:
        playbook = self.wiki.parent / "playbook"
        playbook.mkdir(exist_ok=True)
        topics = {"pb-judge": "/topic/llm-as-judge", "pb-own": "/topic/agent-evaluation"}
        cards = [{"id": i, "topic_url": topics[i], "title": "T", "result": "12% fewer rollbacks"} for i in ids]
        (playbook / "2026-09-01.json").write_text(json.dumps({"date": "2026-09-01", "cards": cards}))

    def guide(self, text: str, question: str = 'question: "How do I evaluate my agent?"\n') -> None:
        page = OBSTACLE.replace("area: evaluation\n", "area: evaluation\n" + question)
        self.page.write_text(page.replace("## State of the art", text + "## State of the art"), encoding="utf-8")

    def errors_after(self, old: str, new: str) -> str:
        self.assertIn(old, GUIDE)
        self.guide(GUIDE.replace(old, new))
        return "\n".join(self.compile_errors())

    def test_a_guide_compiles_to_ordered_steps_outside_the_overview(self) -> None:
        nodes = self.compile_ok()["nodes"]
        node = nodes["agent-evaluation"]
        self.assertEqual([(s["n"], s["title"]) for s in node["guide"]["steps"]],
                         [(1, "Measure"), (2, "Judge"), (3, "Gate"), (None, "When to stop")])
        self.assertNotIn("week", node["guide"], "the This week block is optional")
        self.assertEqual(node["question"], "How do I evaluate my agent?")
        self.assertNotIn("What to do", [s["heading"] for s in node["sections"]])
        self.assertNotIn("guide", nodes["llm-as-judge"], "a page without the section stays valid")

    def test_a_removed_entry_or_card_fails_the_build(self) -> None:
        self.save_cards("pb-own")
        (self.wiki / "entries" / "agent-evaluation" / "2026-09-28-shift.md").rename(
            self.wiki / "entries" / "agent-evaluation" / "2026-09-28-renamed.md")
        errors = "\n".join(self.compile_errors())
        self.assertIn("step 1: /topic/agent-evaluation#2026-09-28-shift is not a wiki entry", errors)
        self.assertIn("step 3: /topic/llm-as-judge#pb-judge is not a wiki entry", errors)

    def test_a_number_needs_a_source_in_its_sentence_that_states_it(self) -> None:
        self.assertIn('step 1: a number has no source link in its sentence: "**Do:** Log 30 runs."',
                      self.errors_after("Log every run.", "Log 30 runs."))
        self.assertIn("step 2: a number has no source link", self.errors_after("See [judges](/topic/llm-as-judge).", "See 3 [judges](/topic/llm-as-judge)."))
        self.assertIn("step 1: 90 is in none of /topic/agent-evaluation#2026-09-28-shift", self.errors_after("a 100x gap", "a 90x gap"))
        self.assertIn("step 3: a title holds no numbers", self.errors_after("### 3. Gate", "### 3. Gate 2 releases"))
        self.assertEqual(self.errors_after("Log every run.", "Log every run with `n=30`."), "")

    def test_the_week_block_is_four_labelled_lines_before_the_steps(self) -> None:
        def with_week(text: str) -> None:
            self.guide(GUIDE.replace("### 1. Measure", f"### This week\n{text}\n\n### 1. Measure"))

        week = "- **Day one:** Log runs.\n- **Midweek:** [Judge](#step-2)\n  them.\n- **End of week:** Gate.\n- **Later:** Tune."
        with_week(week)
        guide = self.compile_ok()["nodes"]["agent-evaluation"]["guide"]
        self.assertIn('<li><strong>Midweek:</strong> <a href="#step-2">Judge</a> them.</li>', guide["week"]["html"])
        self.assertEqual([s["n"] for s in guide["steps"]], [1, 2, 3, None])
        for bad, message in (
            (week.replace("Midweek", "Tuesday"), "'### This week' must be the bullets **Day one:**"),
            (week + "\nAnd more.", "'### This week' must be the bullets"),
            (week.replace("Tune.", "word " * 70), "'### This week' is 86 words (max 70)"),
            (week.replace("Log runs.", "Log 30 runs."), "'This week': a number has no source link"),
            (week.replace("#step-2", "#step-9"), "'This week': #step-9 is not a wiki entry"),
        ):
            with self.subTest(message=message):
                with_week(bad)
                self.assertIn(message, "\n".join(self.compile_errors()))

    def test_the_format_is_checked(self) -> None:
        self.assertIn("numbered 1, 2, 3 in order, got [1, 3, 3]", self.errors_after("### 2. Judge", "### 3. Judge"))
        self.assertIn("step 3 needs a line for **Risk:**", self.errors_after("**Risk:** Slow.", "It is slow."))
        self.assertIn("must end with '### When to stop'", self.errors_after("### When to stop\nWhen scores hold.\n", ""))
        self.assertIn("is 703 words (max 650)", self.errors_after("Log every run.", "word " * 650))
        self.assertIn("http(s) source", self.errors_after("https://example.com/study", "javascript:alert(1)"))
        self.guide(GUIDE, question="")
        self.assertIn("needs `question:`", "\n".join(self.compile_errors()))


TODAY = datetime.now(timezone.utc).date()
PATTERNS = """## Patterns
Start with [one agent](#pattern-one-agent).

### One agent decides
The model picks.

#### One agent
**Flow:** Task → Agent → Answer
**Repeat:** until done
**Checked:** 2026-09-30

**How:** One loop.

**Use when:** Always.

**Evidence:** It degrades [100x](/topic/agent-evaluation#2026-09-28-shift).

**Avoid when:** Never.

### Your code decides
A script holds the plan.

#### Fan out & merge
**Flow:** Script → Worker + Worker → Merge
**Checked:** 2026-09-29

**How:** A loop.

**Use when:** Many items.

**Evidence:** Anthropic [uses it](https://www.anthropic.com/engineering/x).

**Avoid when:** Items depend on each other.

"""


class PatternsTest(WikiFixture):
    def setUp(self) -> None:
        super().setUp()
        self.write_entry("agent-evaluation", "2026-09-28-shift", entry(
            "Agents degrade 100x", "2026-09-28", "benchmarks", ["bbbb", "aaaa"]))
        self.story_urls("https://arxiv.org/abs/1")
        self.patterns(PATTERNS)

    def patterns(self, text: str) -> None:
        (self.wiki / "solutions" / "llm-as-judge.md").write_text(
            SOLUTION.replace("## TL;DR", text + "## TL;DR"), encoding="utf-8")

    def story_urls(self, url: str) -> None:
        (self.wiki.parent / "2026-09.json").write_text(json.dumps({sid: {"url": url} for sid in ("aaaa", "bbbb")}))

    def errors_after(self, old: str, new: str) -> str:
        self.assertIn(old, PATTERNS)
        self.patterns(PATTERNS.replace(old, new))
        return "\n".join(self.compile_errors())

    def test_a_catalog_compiles_to_groups_of_drawn_patterns(self) -> None:
        nodes = self.compile_ok()["nodes"]
        catalog = nodes["llm-as-judge"]["patterns"]
        one, fan = (group["items"][0] for group in catalog["groups"])
        self.assertEqual([g["title"] for g in catalog["groups"]], ["One agent decides", "Your code decides"])
        self.assertEqual((one["id"], one["repeat"]), ("pattern-one-agent", "until done"))
        self.assertEqual((fan["id"], fan["flow"]), ("pattern-fan-out-merge", [
            {"agents": ["Script"]}, {"agents": ["Worker", "Worker"]}, {"agents": ["Merge"]}]))
        self.assertNotIn("Flow:", fan["html"])
        self.assertNotIn("Patterns", [s["heading"] for s in nodes["llm-as-judge"]["sections"]])
        self.assertNotIn("patterns", nodes["agent-evaluation"])

    def test_a_broken_catalog_fails_the_build(self) -> None:
        for old, new, message in (
            ("**Flow:** Script → Worker + Worker → Merge\n", "", "'Fan out & merge' needs '**Flow:**"),
            ("**Avoid when:** Never.", "", "needs a line for **Avoid when:**"),
            ("Many items.", "Over 30 items.", "a number has no source link"),
            ("[100x]", "[90x]", "90 is in none of /topic/agent-evaluation#2026-09-28-shift"),
            ("#2026-09-28-shift", "#2026-09-28-gone", "is not a wiki entry"),
            ("#pattern-one-agent", "#pattern-gone", "#pattern-gone is not a wiki entry"),
            ("#### Fan out & merge", "#### One agent", "is there twice"),
            ("One loop.", "word " * 111, "(max 110)"),
            ("**Checked:** 2026-09-30\n", "", "'One agent' needs '**Checked:** YYYY-MM-DD'"),
            ("**Checked:** 2026-09-30", f"**Checked:** {TODAY + timedelta(days=3)}", "not a future day"),
            ("Anthropic [uses it](https://www.anthropic.com/engineering/x).", "None.", "'Fan out & merge': **Evidence:** needs a link"),
            ("https://www.anthropic.com/engineering/x", "https://someone.medium.com/x", "rests on someone.medium.com, which is not a paper"),
            ("Start with [one agent](#pattern-one-agent).", "", "must open with which pattern"),
        ):
            with self.subTest(message=message):
                self.assertIn(message, self.errors_after(old, new))


    def test_a_pattern_names_the_sites_behind_its_links(self) -> None:
        catalog = self.compile_ok()["nodes"]["llm-as-judge"]["patterns"]
        self.assertEqual([i["sites"] for g in catalog["groups"] for i in g["items"]], [["arxiv.org"], ["anthropic.com"]])

    def test_an_entry_is_as_credible_as_the_story_behind_it(self) -> None:
        self.story_urls("https://someone.example/post")
        self.assertIn("#2026-09-28-shift rests on someone.example", "\n".join(self.compile_errors()))

    def test_a_pattern_is_due_for_a_recheck_after_30_days_oldest_first(self) -> None:
        (self.wiki / "index.json").write_text(json.dumps(self.compile_ok()))

        def due(day: date) -> list[str]:
            return [i["id"] for i in topic_links.patterns_to_recheck(self.wiki.parent, day).get("llm-as-judge", [])]

        self.assertEqual(due(date(2026, 10, 28)), [])
        self.assertEqual(due(date(2026, 10, 29)), ["pattern-fan-out-merge"])
        self.assertEqual(due(date(2026, 11, 29)), ["pattern-fan-out-merge", "pattern-one-agent"])


class CommittedIndexTest(unittest.TestCase):
    def test_the_committed_index_is_what_the_builder_compiles_from_the_committed_pages(self) -> None:
        # The deploy publishes the committed index, so a page or builder change
        # reaches readers only with its rebuilt index. Story titles and
        # storyline labels come from stores the hourly feed and the storyline
        # routine change, so the build reads the ones the index cites.
        committed = json.loads((build_wiki.WIKI_DIR / "index.json").read_text(encoding="utf-8"))
        compiled, errors = committed_index.recompiled(build_wiki, build_wiki.compile_wiki, committed)
        self.assertEqual(errors.items, [])
        committed.pop("generated_at")
        self.assertEqual(compiled, committed, "run `python pipeline/build_wiki.py` and commit data/wiki/index.json")

    def test_the_deploy_publishes_the_committed_index(self) -> None:
        build_site = (build_wiki.ROOT / "scripts/build_site.py").read_text(encoding="utf-8")
        self.assertNotIn("build_wiki.py", build_site)
        self.assertNotIn("build_foundations.py", build_site)


if __name__ == "__main__":
    unittest.main()
