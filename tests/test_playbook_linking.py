from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import render_static_pages as render


ROOT = Path(__file__).resolve().parents[1]
PLAYBOOK_SCRIPTS = ROOT / ".agents" / "skills" / "playbook" / "scripts"
WEEKLY_SCRIPTS = ROOT / ".agents" / "skills" / "weekly-summary" / "scripts"


def load_playbook_common():
    path = PLAYBOOK_SCRIPTS / "playbook_common.py"
    spec = importlib.util.spec_from_file_location("playbook_common_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


pb = load_playbook_common()


def load_index_builder():
    path = PLAYBOOK_SCRIPTS / "build_playbook_index.py"
    spec = importlib.util.spec_from_file_location("build_playbook_index_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"playbook_common": pb}):
        spec.loader.exec_module(module)
    return module


def load_weekly_common():
    path = WEEKLY_SCRIPTS / "weekly_common.py"
    spec = importlib.util.spec_from_file_location("weekly_common_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


weekly = load_weekly_common()


def source_card(
    url: str = "https://example.com/paper",
    *,
    card_id: str = "pb-example",
    result: str = "Restore latency fell by 70% in the reported setup.",
    evidence_kind: str = "source-measured",
) -> dict:
    return {
        "id": card_id,
        "kind": "source-backed",
        "title": "Restore execution state on demand",
        "area": "Memory",
        "problem": "Reloading agent state creates high cold-start latency.",
        "apply": "Serialize execution state and memory-map it on restore.",
        "result": result,
        "effort": "medium",
        "source": "example",
        "source_url": url,
        "source_sid": pb.source_sid(url),
        "topic_url": "/topic/agent-memory",
        "evidence": {
            "kind": evidence_kind,
            "note": "Measured by the source in its benchmark setup.",
        },
    }


TOPICS = frozenset({"agent-memory", "context-compaction"})


def edition(cards: list[dict]) -> dict:
    return {
        "date": "2026-06-22",
        "title": "Agent Builder's Playbook — Jun 22, 2026",
        "cards": cards,
    }


class SourceQuoteTest(unittest.TestCase):
    """From 2026-12-26 a card says only what its quoted source says."""

    def errors(self, result: str, quote: str | None, *, title: str = "Route by task", day: str = "2026-12-26", **card) -> list[str]:
        row = {**source_card(result=result), "title": title, **card}
        if quote is not None:
            row["evidence"] = {**row["evidence"], "quote": quote}
        return pb.validate_edition({**edition([row]), "date": day}, TOPICS)

    def test_the_quote_is_required_from_the_first_edition_after_the_change(self) -> None:
        [error] = self.errors("Costs fall.", None)
        self.assertIn("cards[0] (pb-example) needs 'evidence.quote'", error)
        self.assertEqual(self.errors("Costs fell 76x.", None, day="2026-12-25"), [])

    def test_a_number_the_quote_states_passes_in_any_honest_format(self) -> None:
        for result, quote in (
            ("The agent ran 76x cheaper and 5x faster.", "76x cheaper and 5x faster than the original setup."),
            ("The agent ran 76x cheaper.", "It costs 76 times less."),
            ("The agent ran 76× cheaper.", "A 76-fold reduction in cost."),
            ("Cost fell 64%.", "a 64 percent lower median cost"),
            ("Cost fell 64-74%.", "Costs dropped by 64% to 74%."),
            ("Cost fell from 64% to 74%.", "a 64–74% reduction"),
            ("It served 2.5 million requests.", "We served 2,500,000 requests."),
            ("It read 2.5M tokens.", "2.5 million tokens"),
            ("It used 6,000 tokens.", "a ~6K-token prompt"),
            ("Shipping went from 6 months to 4 days.", "It took 6 months and 6 engineers. … Today it takes 4 days."),
            ("Latency fell to 800 ms.", "now 0.8 seconds"),
            ("A 6-point accuracy loss.", "for about six points of accuracy"),
            ("It cut cost 50%.", "We halved our costs."),
            ("It runs 2x faster.", "twice as fast"),
            ("About 40% fewer tokens.", "39.7% fewer tokens"),
            ("$4.48 per run, 30 of 105 times.", "It costs $4.48 a run … passed in 30 of 105 runs"),
        ):
            with self.subTest(result=result, quote=quote):
                self.assertEqual(self.errors(result, quote), [])

    def test_a_number_in_a_name_or_a_date_needs_no_quote(self) -> None:
        for title in (
            "Route to GPT-6.1 Sol or Opus 4.8", "Serve Qwen2.5-7B-Instruct on vLLM 0.34", "Cut P95 latency on Granite 4.1 8B",
            "Move to the 2026-07-28 MCP spec", "Plan for 2027", "Report recall@10 on Terminal-Bench 2.1",
        ):
            with self.subTest(title=title):
                self.assertEqual(self.errors("Costs fall.", "The change lowers cost.", title=title), [])

    def test_a_number_the_quote_does_not_state_fails_and_says_which(self) -> None:
        for result, quote, named in (
            ("Costs fell 65x.", "A 65% reduction in estimated daily costs", "65x"),
            ("Costs fell 65-76x.", "76x cheaper … a 65% reduction", "65"),
            ("Costs fell 74%.", "Routing cut cost.", "74%"),
            ("Shipping takes 4 hours.", "Today it takes 4 days.", "4 hours"),
            ("Only 7% of calls failed, over 2 million runs.", "Only 7% failed.", "2 million"),
            ("Costs fell 6x with GPT-6.", "Costs fell with GPT-6.", "6x"),
        ):
            with self.subTest(result=result):
                [error] = self.errors(result, quote)
                self.assertIn(f"'result' states {named}, which evidence.quote does not", error)
                self.assertIn("remove the number from 'result'", error)

    def test_the_title_is_checked_too(self) -> None:
        [error] = self.errors("Costs fall.", "Costs fall.", title="Cut cost 40%")
        self.assertIn("'title' states 40%", error)

    def test_an_inferred_card_quotes_its_source_and_its_problem_numbers(self) -> None:
        inferred = {"kind": "editorial-inference", "note": "Inferred."}
        [error] = self.errors("Costs fall.", None, evidence=inferred)
        self.assertIn("needs 'evidence.quote'", error)
        [error] = self.errors("Costs fall.", "Stale context is common.", evidence=inferred, problem="40% of tokens are stale.")
        self.assertIn("'problem' states 40%", error)


class PlaybookIndexBuildTest(unittest.TestCase):
    def build(self, *editions: dict) -> tuple[int, str, Path]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for row in editions:
            (Path(tmp.name) / f"{row['date']}.json").write_text(json.dumps(row), encoding="utf-8")
        builder, err, code = load_index_builder(), io.StringIO(), 0
        with (
            patch.object(builder, "PLAYBOOK_DIR", Path(tmp.name)),
            patch.object(builder, "wiki_topics", lambda: TOPICS),
            patch.object(sys, "argv", ["build_playbook_index.py"]),
            contextlib.redirect_stderr(err),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            try:
                builder.main()
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, err.getvalue(), Path(tmp.name)

    def quoted(self, url: str, card_id: str, day: str) -> dict:
        row = source_card(url, card_id=card_id)
        row["evidence"]["quote"] = "Restore latency fell by 70%."
        return {**edition([row]), "date": day}

    def test_a_card_id_an_earlier_edition_used_is_refused(self) -> None:
        old = self.quoted("https://example.com/a", "pb-same", "2026-12-18")
        code, err, folder = self.build(old, self.quoted("https://example.com/b", "pb-same", "2027-01-01"))
        self.assertEqual(code, 1)
        self.assertIn("card id 'pb-same' is already published in 2026-12-18", err)
        self.assertFalse((folder / "index.json").exists())
        code, err, folder = self.build(old, self.quoted("https://example.com/b", "pb-new", "2027-01-01"))
        self.assertEqual((code, err), (0, ""))
        self.assertTrue((folder / "index.json").exists())

    def test_the_bundle_lists_each_topics_published_cards(self) -> None:
        listed = [line.split(" | ")[0] for topic in pb.topic_choices() for line in topic["published_cards"]]
        cards = [c["id"] for p in pb.PLAYBOOK_DIR.glob("2*.json") for c in pb.load_json(p, {})["cards"]]
        self.assertEqual(sorted(listed), sorted(cards))


class PlaybookContractTest(unittest.TestCase):
    def test_input_article_carries_source_sid(self) -> None:
        url = "https://example.com/paper"
        article = pb.clean_article({"title": "Paper", "url": url})
        self.assertEqual(article["source_sid"], pb.source_sid(url))

    def test_source_backed_card_validates_with_matching_sid(self) -> None:
        self.assertEqual(pb.validate_edition(edition([source_card()]), TOPICS), [])

    def test_source_backed_card_rejects_mismatched_sid(self) -> None:
        card = source_card()
        card["source_sid"] = "0" * 16
        errors = pb.validate_edition(edition([card]), TOPICS)
        self.assertTrue(any("source_sid" in error for error in errors))

    def test_evergreen_card_needs_topic_url_but_not_source_provenance(self) -> None:
        card = {
            "id": "pb-evergreen",
            "kind": "evergreen",
            "title": "Compact long-running agent context",
            "problem": "Unbounded history degrades reasoning.",
            "apply": "Compact the working set on a token budget.",
            "result": "Context stays bounded across long tasks.",
            "topic_url": "/topic/context-compaction",
        }
        self.assertEqual(pb.validate_edition(edition([card]), TOPICS), [])

    def test_topic_url_must_name_an_existing_wiki_topic(self) -> None:
        source = source_card()
        source["topic_url"] = "/topic/memory"
        evergreen = {
            "id": "pb-evergreen",
            "kind": "evergreen",
            "title": "Compact long-running agent context",
            "problem": "Unbounded history degrades reasoning.",
            "apply": "Compact the working set on a token budget.",
            "result": "Context stays bounded across long tasks.",
            "topic_url": "/topic/compaction",
        }
        errors = pb.validate_edition(edition([source, evergreen]), TOPICS)
        self.assertEqual(len([error for error in errors if "wiki topic" in error]), 2, errors)

    def test_every_published_card_links_to_a_topic_that_has_a_page(self) -> None:
        topics = pb.wiki_topics()
        self.assertTrue(topics)
        for path in sorted(pb.PLAYBOOK_DIR.glob("2*.json")):
            with self.subTest(edition=path.name):
                self.assertEqual(pb.validate_edition(pb.load_json(path, None), topics), [])

    def test_numeric_inference_is_rejected(self) -> None:
        card = source_card(evidence_kind="editorial-inference")
        errors = pb.validate_edition(edition([card]), TOPICS)
        self.assertTrue(any("numeric" in error for error in errors))

    def test_qualitative_inference_is_allowed(self) -> None:
        card = source_card(
            result="Restore latency should fall when less state is eagerly loaded.",
            evidence_kind="editorial-inference",
        )
        self.assertEqual(pb.validate_edition(edition([card]), TOPICS), [])

    def test_source_claim_must_be_worded_as_a_claim(self) -> None:
        card = source_card(
            result="Restore latency fell by 70%.",
            evidence_kind="source-claimed",
        )
        errors = pb.validate_edition(edition([card]), TOPICS)
        self.assertTrue(any("worded as a claim" in error for error in errors))

    def test_explicit_source_claim_is_allowed(self) -> None:
        card = source_card(
            result="The source reports a 70% latency reduction in its benchmark.",
            evidence_kind="source-claimed",
        )
        self.assertEqual(pb.validate_edition(edition([card]), TOPICS), [])

    def test_source_index_excludes_evergreen_cards(self) -> None:
        evergreen = {
            "id": "pb-evergreen",
            "kind": "evergreen",
            "title": "Compact context",
            "problem": "History grows.",
            "apply": "Compact it.",
            "result": "Bounded context.",
            "topic_url": "/topic/context-compaction",
        }
        index, errors = pb.build_source_index([edition([source_card(), evergreen])])
        self.assertEqual(errors, [])
        self.assertEqual(list(index), [pb.source_sid("https://example.com/paper")])

    def test_duplicate_source_cards_fail_index_build(self) -> None:
        first = source_card(card_id="pb-first")
        second = source_card(card_id="pb-second")
        index, errors = pb.build_source_index([edition([first, second])])
        self.assertEqual(index, {})
        self.assertTrue(any("duplicate" in error for error in errors))


class RecapPlaybookRenderingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.urls = [f"https://example.com/article-{n}" for n in range(1, 7)]
        self.recap = {
            "categories": [
                {
                    "name": "Research",
                    "slug": "research",
                    "articles": [
                        {"title": f"Article {n}", "url": url, "summary": "Summary"}
                        for n, url in enumerate(self.urls, 1)
                    ],
                }
            ]
        }
        self.index = {
            pb.source_sid(url): {
                **source_card(url, card_id=f"pb-{n}"),
                "edition_date": "2026-06-22",
            }
            for n, url in enumerate(self.urls, 1)
        }

    def test_exact_source_matches_render_with_weekly_cap(self) -> None:
        html = render.render_categories(
            self.recap,
            "weekly-link",
            playbook_index=self.index,
            playbook_cap=5,
        )
        self.assertEqual(html.count('class="playbook-takeaway"'), 5)
        self.assertIn("Playbook takeaway", html)
        self.assertIn("Serialize execution state", html)
        self.assertNotIn("pb-6", html)

    def test_similar_title_without_matching_url_does_not_render(self) -> None:
        recap = {
            "categories": [
                {
                    "name": "Research",
                    "articles": [
                        {
                            "title": "Restore execution state on demand",
                            "url": "https://different.example/paper",
                        }
                    ],
                }
            ]
        }
        html = render.render_categories(
            recap,
            "weekly-link",
            playbook_index=self.index,
            playbook_cap=5,
        )
        self.assertNotIn("playbook-takeaway", html)

    def test_missing_index_preserves_existing_recap_rendering(self) -> None:
        html = render.render_categories(
            self.recap,
            "daily-link",
            playbook_index=None,
            playbook_cap=3,
        )
        self.assertNotIn("playbook-takeaway", html)
        self.assertIn("Article 1", html)

    def test_takeaway_text_is_escaped(self) -> None:
        url = self.urls[0]
        index = {
            pb.source_sid(url): {
                **source_card(url),
                "apply": "<script>alert(1)</script>",
                "edition_date": "2026-06-22",
            }
        }
        html = render.render_categories(
            self.recap,
            "weekly-link",
            playbook_index=index,
            playbook_cap=5,
        )
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_same_source_renders_only_once_per_recap(self) -> None:
        url = self.urls[0]
        recap = {
            "categories": [
                {
                    "name": "One",
                    "articles": [
                        {"title": "First mention", "url": url},
                        {"title": "Duplicate mention", "url": url},
                    ],
                }
            ]
        }
        html = render.render_categories(
            recap,
            "weekly-link",
            playbook_index=self.index,
            playbook_cap=5,
        )
        self.assertEqual(html.count('class="playbook-takeaway"'), 1)


class WeeklyInputContractTest(unittest.TestCase):
    def test_clean_article_carries_story_sid(self) -> None:
        url = "https://example.com/release"
        article = weekly.clean_article({"title": "Release", "url": url, "type": "release"})
        self.assertEqual(article["source_sid"], pb.source_sid(url))

    def test_weekly_default_includes_engineering_content_types(self) -> None:
        script = (WEEKLY_SCRIPTS / "build_weekly_input.py").read_text(encoding="utf-8")
        self.assertIn('default="news,release,research,paper"', script)
        self.assertIn('"playbook_card_id"', script)


if __name__ == "__main__":
    unittest.main()
