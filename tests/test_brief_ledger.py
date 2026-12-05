"""Admission ledger: gates, quotas, story collapse, and append-only updates."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import brief_ledger as bl  # noqa: E402
import ops_daily_summary  # noqa: E402
import story_store  # noqa: E402

DAY = "2026-10-27"
RUN_AT = f"{DAY}T12:00:00+00:00"


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _row(
    url: str,
    *,
    source: str,
    role: str,
    title: str,
    score: float | None = 0.9,
    verdict: str = "keep",
    category: str = "agent_engineering",
    story_key: str | None = None,
    first_seen: str = f"{DAY}T09:00:00+00:00",
    published: str = f"{DAY}T08:00:00+00:00",
    type: str = "news",
    release_tier: str | None = None,
    evidence: int | None = 900,
    also_covered=None,
    **extra,
):
    return {
        "title": title,
        "url": url,
        "source": source,
        "source_role": role,
        "type": type,
        "published": published,
        "story_key": story_key or f"story:{url}",
        "judge_score": score,
        "judge_verdict": verdict,
        "judge_category": category,
        "judge_evidence_chars": evidence,
        "judge_signals": {"platform_relevant": 0.8},
        "release_tier": release_tier,
        "first_seen_run": first_seen,
        "last_seen_run": first_seen,
        "runs_seen": 1,
        "edition_runs": 0,
        "summary": f"{title} summary",
        "also_covered": also_covered or [],
        "source_count": 1,
        **extra,
    }


class BriefLedgerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.brief = root / "brief"
        self.pool = root / "pool"
        self.processed = root / "processed"
        self.stories = root / "stories"
        self.config = root / "brief.yaml"
        _write(
            self.config,
            {
                "enabled": True,
                "exclude_categories": ["off_topic"],
                "min_admit_score": 0.35,
                "min_evidence_chars": 300,
                "release": {"major": 0.55, "minor": 0.2, "unknown": 0.3},
                "unjudged": {
                    "scale": 0.9,
                    "fallback": 0.35,
                    "platform_relevant": 0.5,
                    "corporate_marketing": 0.2,
                },
                "weights": {
                    "judge_keep": 1.0,
                    "platform_relevant": 0.3,
                    "coverage": 0.25,
                    "source_tune": 0.5,
                    "in_edition": 0.05,
                    "corporate_marketing": 0.3,
                    "freshness": 0.2,
                    "must_cover": 1.0,
                },
                "freshness": {"half_life_hours": 36, "floor": 0.25},
                "quotas": {
                    "global_per_day": 10,
                    "per_source_per_6h": 2,
                    "roles": {
                        "first_party": 5,
                        "practitioner": 5,
                        "community": 5,
                        "research": 5,
                        "release": 5,
                        "search": 5,
                        "aggregator": 5,
                        "default": 5,
                    },
                },
            },
        )

    def tearDown(self):
        self._tmp.cleanup()

    def write_pool(self, rows: list[dict], day: str = DAY):
        _write(
            self.pool / f"{day}.json",
            {
                "date": day,
                "updated_at": f"{day}T12:00:00+00:00",
                "items": {row["url"]: row for row in rows},
            },
        )

    def run_record(self, run_at: str = RUN_AT, rebuild: bool = False):
        return bl.record_run(
            None,
            None,
            run_at=run_at,
            brief_dir=self.brief,
            pool_dir=self.pool,
            config_path=self.config,
            rebuild=rebuild,
        )

    def ledger(self, day: str = DAY) -> dict:
        return json.loads((self.brief / f"{day}.json").read_text(encoding="utf-8"))

    def test_gate_admits_keeps_reviews_unjudged_with_evidence_and_releases(self):
        self.write_pool(
            [
                _row("https://a.com/keep", source="simon_willison", role="practitioner", title="Keep", score=0.9),
                _row("https://a.com/review", source="latent_space", role="practitioner", title="Keep band", score=0.4, verdict="keep"),
                _row("https://a.com/review-low", source="latent_space", role="practitioner", title="Review band", score=0.2, verdict="review"),
                _row("https://a.com/drop", source="openai_blog", role="first_party", title="Drop", score=0.05, verdict="drop"),
                _row("https://a.com/drop-high", source="openai_blog", role="first_party", title="High-score drop", score=0.9, verdict="drop"),
                _row("https://a.com/offtopic", source="openai_blog", role="first_party", title="Off topic", score=0.9, category="off_topic"),
                _row("https://a.com/thin", source="arxiv_cs_ai", role="research", title="Thin evidence", score=None, verdict="unjudged", evidence=100),
                _row("https://a.com/unjudged", source="arxiv_cs_ai", role="research", title="Enough evidence", score=None, verdict="unjudged", evidence=900),
                _row(
                    "https://a.com/release",
                    source="vllm_releases",
                    role="release",
                    title="vLLM 1.0",
                    score=0.02,
                    verdict="drop",
                    category="release_note",
                    type="release",
                    release_tier="major",
                ),
            ]
        )
        diag = self.run_record()
        self.assertTrue(diag["written"])
        items = self.ledger()["items"]
        urls = {item["url"] for item in items.values()}
        self.assertEqual(
            urls,
            {
                "https://a.com/keep",
                "https://a.com/review",
                "https://a.com/unjudged",
                "https://a.com/release",
            },
        )
        self.assertEqual(diag["rejected_gate"].get("judge_drop"), 2)
        self.assertEqual(diag["rejected_gate"].get("score_low"), 1)
        self.assertEqual(diag["rejected_gate"].get("off_topic"), 1)
        self.assertEqual(diag["rejected_gate"].get("insufficient_evidence"), 1)

    def test_story_collapse_keeps_one_card_and_records_the_other(self):
        self.write_pool(
            [
                _row(
                    "https://a.com/kimi-a",
                    source="openai_blog",
                    role="first_party",
                    title="Kimi K3.1 Pro launches",
                    story_key="story:kimi",
                ),
                _row(
                    "https://a.com/kimi-b",
                    source="simon_willison",
                    role="practitioner",
                    title="Moonshot releases Kimi K3.1 Pro",
                    story_key="story:kimi",
                    also_covered=[
                        {
                            "source": "latent_space",
                            "url": "https://a.com/kimi-c",
                            "title": "Kimi K3.1 Pro analysis",
                        }
                    ],
                ),
            ]
        )
        self.run_record()
        items = self.ledger()["items"]
        self.assertEqual(len(items), 1)
        item = next(iter(items.values()))
        self.assertIn(item["url"], {"https://a.com/kimi-a", "https://a.com/kimi-b"})
        self.assertEqual(len(item["also_covered"]), 2)
        self.assertEqual(
            {entry["source"] for entry in item["also_covered"]},
            {"simon_willison", "latent_space"},
        )

    def test_late_judgment_clears_the_stale_judge_error(self):
        self.write_pool(
            [
                _row(
                    "https://a.com/late",
                    source="simon_willison",
                    role="practitioner",
                    title="Late judgment",
                    score=None,
                    verdict="unjudged",
                    evidence=None,
                    judge_error="judge_timeout",
                )
            ]
        )
        self.run_record()
        item = next(iter(self.ledger()["items"].values()))
        self.assertEqual(item["judge_error"], "judge_timeout")

        self.write_pool(
            [
                _row(
                    "https://a.com/late",
                    source="simon_willison",
                    role="practitioner",
                    title="Late judgment",
                    score=0.8,
                    verdict="keep",
                    evidence=900,
                )
            ]
        )
        self.run_record(run_at=f"{DAY}T13:00:00+00:00")
        item = next(iter(self.ledger()["items"].values()))
        self.assertEqual(item["judge_score"], 0.8)
        self.assertEqual(item["judge_verdict"], "keep")
        self.assertNotIn("judge_error", item)

    def test_papers_and_releases_take_their_feed_text_as_the_excerpt(self):
        abstract = "<p>We study tool-calling agents that ask for clarification. " + "Agents ask, then act. " * 30 + "</p>"
        notes = "<ul><li>Adds speculative decoding for MoE models.</li><li>" + "Fixes a scheduler race. " * 20 + "</li></ul>"
        teaser = "A one-line teaser from a news feed."
        self.write_pool(
            [
                _row("https://arxiv.org/abs/1", source="arxiv_cs_ai", role="research", title="Paper", type="paper"),
                _row(
                    "https://github.com/v/r/releases/tag/v1",
                    source="vllm_releases",
                    role="release",
                    title="vLLM 1.0",
                    type="release",
                    release_tier="major",
                    category="release_note",
                ),
                _row("https://a.com/news", source="simon_willison", role="practitioner", title="News"),
            ]
        )
        candidates = [
            {"url": "https://arxiv.org/abs/1", "source": "arxiv_cs_ai", "type": "paper", "title": "Paper", "summary": abstract},
            {
                "url": "https://github.com/v/r/releases/tag/v1",
                "source": "vllm_releases",
                "type": "release",
                "title": "vLLM 1.0",
                "summary": notes,
            },
            {"url": "https://a.com/news", "source": "simon_willison", "type": "news", "title": "News", "summary": teaser},
        ]
        bl.record_run(candidates, None, run_at=RUN_AT, brief_dir=self.brief, pool_dir=self.pool, config_path=self.config)
        items = {item["url"]: item for item in self.ledger()["items"].values()}
        paper = items["https://arxiv.org/abs/1"]["content_excerpt"]
        self.assertTrue(paper.startswith("We study tool-calling agents"), paper[:80])
        self.assertNotIn("<p>", paper)
        self.assertLessEqual(len(paper), bl.OWN_TEXT_CHARS)
        self.assertTrue(items["https://github.com/v/r/releases/tag/v1"]["content_excerpt"].startswith("Adds speculative decoding"))
        self.assertEqual(items["https://a.com/news"]["content_excerpt"], "")

    def test_a_paper_admitted_without_an_excerpt_gets_its_abstract_on_the_next_run(self):
        self.write_pool([_row("https://arxiv.org/abs/2", source="arxiv_cs_ai", role="research", title="Paper", type="paper")])
        self.run_record()
        (item,) = self.ledger()["items"].values()
        self.assertEqual(item["content_excerpt"], "")
        abstract = "Long-context generation is a sampling problem. " * 12
        bl.record_run(
            [{"url": "https://arxiv.org/abs/2", "source": "arxiv_cs_ai", "type": "paper", "title": "Paper", "summary": abstract}],
            None,
            run_at=f"{DAY}T14:00:00+00:00",
            brief_dir=self.brief,
            pool_dir=self.pool,
            config_path=self.config,
        )
        (item,) = self.ledger()["items"].values()
        self.assertTrue(item["content_excerpt"].startswith("Long-context generation is a sampling problem."))

    def test_append_only_and_last_seen_update(self):
        self.write_pool([_row("https://a.com/first", source="simon_willison", role="practitioner", title="First")])
        self.run_record()
        first = self.ledger()
        admitted_at = first["items"]["story:https://a.com/first"]["admitted_at"]
        # Normal builds anchor the 24h window at the moment of admission, not
        # the earlier pool sighting.
        self.assertEqual(admitted_at, RUN_AT)

        self.write_pool(
            [
                _row(
                    "https://a.com/first",
                    source="simon_willison",
                    role="practitioner",
                    title="First",
                    first_seen=f"{DAY}T09:00:00+00:00",
                ),
                _row("https://a.com/second", source="latent_space", role="practitioner", title="Second"),
            ]
        )
        # Move the first story's last sighting forward.
        pool = json.loads((self.pool / f"{DAY}.json").read_text())
        pool["items"]["https://a.com/first"]["last_seen_run"] = f"{DAY}T11:00:00+00:00"
        _write(self.pool / f"{DAY}.json", pool)
        diag = self.run_record(run_at=f"{DAY}T12:30:00+00:00")
        self.assertTrue(diag["written"])
        items = self.ledger()["items"]
        self.assertEqual(len(items), 2)
        self.assertEqual(items["story:https://a.com/first"]["admitted_at"], admitted_at)
        self.assertEqual(items["story:https://a.com/first"]["last_seen"], f"{DAY}T11:00:00+00:00")

        # A no-change run must not rewrite the ledger.
        diag = self.run_record(run_at=f"{DAY}T13:00:00+00:00")
        self.assertFalse(diag["written"])
        self.assertEqual(diag["reason"], "no_change")

    def test_per_source_quota_is_a_flood_guard(self):
        rows = [
            _row(f"https://news.ycombinator.com/item?id={i}", source="hackernews_ai", role="community", title=f"HN {i}")
            for i in range(4)
        ]
        self.write_pool(rows)
        diag = self.run_record()
        self.assertEqual(diag["admitted"], 2)
        self.assertGreaterEqual(diag["rejected_quota"].get("source_quota", 0), 2)

    def _set_config(self, **changes):
        cfg = json.loads(self.config.read_text(encoding="utf-8"))
        cfg.update(changes)
        _write(self.config, cfg)

    def _opinion(self, n: int, **kw):
        kw.setdefault("score", 0.2)
        kw.setdefault("verdict", "review")
        kw.setdefault("evidence", 80)
        kw.setdefault("type", "opinion")
        kw.setdefault("publisher_name", f"A {n} (@a{n})")
        return _row(f"https://x.com/a{n}/status/{n}", source=f"x_a{n}", role="practitioner", title=f"Post {n}", **kw)

    def test_an_opinion_is_admitted_unless_the_judge_dropped_it(self):
        self._set_config(opinion={"min_admit_score": 0.10, "per_day": 40})
        self.write_pool([
            self._opinion(1),
            self._opinion(2, score=0.9, verdict="keep"),
            self._opinion(3, score=None, verdict="unjudged"),
            self._opinion(4, score=0.05),
            self._opinion(5, score=0.5, verdict="drop"),
            self._opinion(6, category="off_topic"),
            _row("https://a.com/review", source="latent_space", role="practitioner", title="Story", score=0.2, verdict="review"),
        ])
        diag = self.run_record()
        items = self.ledger()["items"]
        self.assertEqual({i["url"].split("/")[3] for i in items.values()}, {"a1", "a2", "a3"})
        self.assertEqual({i["type"] for i in items.values()}, {"opinion"})
        self.assertEqual(items["story:https://x.com/a1/status/1"]["publisher_name"], "A 1 (@a1)")
        self.assertEqual(diag["rejected_gate"], {"score_low": 2, "judge_drop": 1, "off_topic": 1})

    def test_opinions_never_take_a_story_quota_seat_and_have_their_own(self):
        self._set_config(
            opinion={"min_admit_score": 0.10, "per_day": 2},
            quotas={"global_per_day": 2, "per_source_per_6h": 5, "roles": {"practitioner": 1, "default": 5}},
        )
        self.write_pool([
            *(self._opinion(n, score=0.95, verdict="keep") for n in range(3)),
            _row("https://a.com/blog", source="simon_willison", role="practitioner", title="Blog", score=0.4),
            _row("https://a.com/blog2", source="latent_space", role="practitioner", title="Blog 2", score=0.39),
            _row("https://b.com/lab", source="openai_blog", role="first_party", title="Lab", score=0.38),
            _row("https://b.com/lab2", source="anthropic_blog", role="first_party", title="Lab 2", score=0.37),
        ])
        diag = self.run_record()
        urls = {i["url"] for i in self.ledger()["items"].values()}
        self.assertEqual(len([u for u in urls if "x.com" in u]), 2)
        self.assertIn("https://a.com/blog", urls)
        self.assertIn("https://b.com/lab", urls)
        self.assertNotIn("https://b.com/lab2", urls)
        self.assertEqual(diag["rejected_quota"], {"opinion_quota": 1, "role_quota": 1, "global_quota": 1})

    def test_a_card_admitted_as_news_becomes_an_opinion_with_its_author(self):
        self.write_pool([self._opinion(1, score=0.9, verdict="keep", type="news", publisher_name=None)])
        self.run_record()
        self.assertEqual(self.ledger()["items"]["story:https://x.com/a1/status/1"]["type"], "news")

        self.write_pool([self._opinion(1, score=0.9, verdict="keep")])
        self.assertTrue(self.run_record(run_at=f"{DAY}T14:00:00+00:00")["written"])
        card = self.ledger()["items"]["story:https://x.com/a1/status/1"]
        self.assertEqual(card["type"], "opinion")
        self.assertEqual(card["publisher_name"], "A 1 (@a1)")

    def test_ops_summary_reads_latest_ledger(self):
        self.write_pool([_row("https://a.com/keep", source="simon_willison", role="practitioner", title="Keep")])
        self.run_record()
        summary = ops_daily_summary.brief_ledger_summary(self.brief)
        self.assertIsNotNone(summary)
        self.assertEqual(summary["date"], DAY)
        self.assertEqual(summary["items"], 1)
        self.assertEqual(summary["role_counts"], {"practitioner": 1})
        self.assertEqual(summary["top_sources"], {"simon_willison": 1})

    def test_source_quota_counts_previous_day_items_crossing_midnight(self):
        prior = {
            "date": "2026-10-26",
            "updated_at": "2026-10-26T23:30:00+00:00",
            "items": {
                "story:https://hn/1": {
                    "story_key": "story:https://hn/1",
                    "url": "https://hn/1",
                    "source": "hackernews_ai",
                    "source_role": "community",
                    "type": "news",
                    "title": "HN 1",
                    "admitted_at": "2026-10-26T23:00:00+00:00",
                    "first_seen": "2026-10-26T23:00:00+00:00",
                    "last_seen": "2026-10-26T23:00:00+00:00",
                },
                "story:https://hn/2": {
                    "story_key": "story:https://hn/2",
                    "url": "https://hn/2",
                    "source": "hackernews_ai",
                    "source_role": "community",
                    "type": "news",
                    "title": "HN 2",
                    "admitted_at": "2026-10-26T23:30:00+00:00",
                    "first_seen": "2026-10-26T23:30:00+00:00",
                    "last_seen": "2026-10-26T23:30:00+00:00",
                },
            },
        }
        _write(self.brief / "2026-10-26.json", prior)
        self.write_pool(
            [
                _row(
                    "https://hn/3",
                    source="hackernews_ai",
                    role="community",
                    title="HN 3",
                    first_seen=f"{DAY}T01:00:00+00:00",
                )
            ]
        )
        diag = self.run_record(run_at=f"{DAY}T01:10:00+00:00")
        self.assertEqual(diag["rejected_quota"].get("source_quota"), 1)
        # The first build of the day writes the empty ledger with diagnostics,
        # so the API serves the admitted-empty day rather than falling back.
        self.assertTrue(diag["written"])
        self.assertEqual(diag["items"], 0)

    def test_backfill_uses_first_seen_for_admission_time(self):
        self.write_pool([_row("https://a.com/first", source="simon_willison", role="practitioner", title="First")])
        diag = bl.record_run(
            None,
            None,
            run_at=f"{DAY}T23:59:00+00:00",
            brief_dir=self.brief,
            pool_dir=self.pool,
            config_path=self.config,
            rebuild=True,
            admission_time_mode="first_seen",
        )
        self.assertTrue(diag["written"])
        item = self.ledger()["items"]["story:https://a.com/first"]
        self.assertEqual(item["admitted_at"], f"{DAY}T09:00:00+00:00")

    def test_story_store_captures_ledger_only_stories(self):
        self.write_pool([_row("https://a.com/ledger-only", source="simon_willison", role="practitioner", title="Ledger only")])
        self.run_record()
        saved = (story_store.BRIEF_DIR, story_store.PROCESSED_DIR, story_store.STORE_DIR)
        story_store.BRIEF_DIR = self.brief
        story_store.PROCESSED_DIR = self.processed
        story_store.STORE_DIR = self.stories
        try:
            new, total = story_store.sync()
        finally:
            story_store.BRIEF_DIR, story_store.PROCESSED_DIR, story_store.STORE_DIR = saved
        self.assertEqual(new, 1)
        self.assertEqual(total, 1)
        index = json.loads((self.stories / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(len(index), 1)
        self.assertEqual(next(iter(index.values()))["title"], "Ledger only")

    def test_prior_day_story_within_24h_is_not_readmitted(self):
        prior = {
            "date": "2026-10-26",
            "updated_at": "2026-10-26T23:00:00+00:00",
            "items": {
                "story:https://a.com/kimi": {
                    "story_key": "story:https://a.com/kimi",
                    "url": "https://a.com/kimi",
                    "source": "openai_blog",
                    "source_role": "first_party",
                    "type": "news",
                    "title": "Kimi",
                    "admitted_at": "2026-10-26T23:00:00+00:00",
                    "first_seen": "2026-10-26T23:00:00+00:00",
                    "last_seen": "2026-10-26T23:00:00+00:00",
                }
            },
        }
        _write(self.brief / "2026-10-26.json", prior)
        self.write_pool(
            [
                _row(
                    "https://a.com/kimi",
                    source="openai_blog",
                    role="first_party",
                    title="Kimi",
                    story_key="story:https://a.com/kimi",
                    first_seen=f"{DAY}T01:00:00+00:00",
                )
            ]
        )
        diag = self.run_record(run_at=f"{DAY}T02:00:00+00:00")
        self.assertEqual(diag["prior_story"], 1)
        # The first run of the day writes an empty ledger with diagnostics so
        # the API can serve the admitted-empty day instead of falling back to
        # the run pool.
        self.assertTrue(diag["written"])
        self.assertEqual(diag["items"], 0)

    def _prior_ledger(self, day: str, url: str, admitted_at: str, story_key: str | None = None):
        key = story_key or f"story:{url}"
        _write(
            self.brief / f"{day}.json",
            {
                "date": day,
                "updated_at": admitted_at,
                "items": {
                    key: {
                        "story_key": key,
                        "url": url,
                        "source": "openai_blog",
                        "source_role": "first_party",
                        "type": "news",
                        "title": "Kimi",
                        "admitted_at": admitted_at,
                        "first_seen": admitted_at,
                        "last_seen": admitted_at,
                    }
                },
            },
        )

    def test_story_is_not_readmitted_once_its_24h_window_ends(self):
        # The production pattern that produced a repeat card every day: the
        # first build after midnight is a minute later than the day before,
        # so a plain "within 24h" check lets the story back in.
        self._prior_ledger("2026-10-26", "https://a.com/kimi", "2026-10-26T00:07:00+00:00")
        self.write_pool(
            [
                _row(
                    "https://a.com/kimi",
                    source="openai_blog",
                    role="first_party",
                    title="Kimi",
                    first_seen=f"{DAY}T00:09:00+00:00",
                )
            ]
        )
        diag = self.run_record(run_at=f"{DAY}T00:09:00+00:00")
        self.assertEqual(diag["prior_story"], 1)
        self.assertEqual(diag["items"], 0)

    def test_story_the_pool_has_carried_for_days_is_stale_not_new(self):
        # No ledger remembers it (retention is three days), but the pool does:
        # a row's first_seen_run restarts each UTC day, so the bound reads the
        # earliest sighting across the retained pool files.
        config = json.loads(self.config.read_text(encoding="utf-8"))
        config["admission"] = {"max_hours_since_first_sighting": 48, "history_days": 14}
        _write(self.config, config)
        old = _row(
            "https://a.com/week-old",
            source="openai_blog",
            role="first_party",
            title="Week old",
            first_seen="2026-10-21T09:00:00+00:00",
            published="2026-10-21T08:00:00+00:00",
        )
        self.write_pool([old], day="2026-10-21")
        self.write_pool(
            [
                {**old, "first_seen_run": f"{DAY}T00:09:00+00:00"},
                # Held back by a flood guard yesterday: still inside the bound.
                _row(
                    "https://a.com/yesterday",
                    source="langchain_blog",
                    role="first_party",
                    title="Yesterday",
                    first_seen=f"{DAY}T00:09:00+00:00",
                ),
            ]
        )
        self.write_pool(
            [
                _row(
                    "https://a.com/yesterday",
                    source="langchain_blog",
                    role="first_party",
                    title="Yesterday",
                    first_seen="2026-10-26T10:00:00+00:00",
                )
            ],
            day="2026-10-26",
        )
        diag = self.run_record(run_at=f"{DAY}T00:09:00+00:00")
        self.assertEqual(diag["stale_story"], 1)
        ledger = json.loads((self.brief / f"{DAY}.json").read_text(encoding="utf-8"))
        self.assertEqual([item["title"] for item in ledger["items"].values()], ["Yesterday"])

    def test_retitled_article_is_bounded_by_its_url_sighting(self):
        config = json.loads(self.config.read_text(encoding="utf-8"))
        config["admission"] = {"max_hours_since_first_sighting": 48, "history_days": 14}
        _write(self.config, config)
        self.write_pool(
            [
                _row(
                    "https://a.com/plugin",
                    source="openai_blog",
                    role="first_party",
                    title="Old title",
                    story_key="story|title:old title",
                    first_seen="2026-10-21T09:00:00+00:00",
                )
            ],
            day="2026-10-21",
        )
        self.write_pool(
            [
                _row(
                    "https://a.com/plugin",
                    source="openai_blog",
                    role="first_party",
                    title="New title",
                    story_key="story|title:new title",
                    first_seen=f"{DAY}T00:09:00+00:00",
                )
            ]
        )
        diag = self.run_record(run_at=f"{DAY}T00:09:00+00:00")
        self.assertEqual(diag["stale_story"], 1)
        self.assertEqual(diag["items"], 0)

    def test_admitted_article_gets_no_second_card_under_a_new_story_key(self):
        # A cluster's story_key changes when a later outlet joins it.
        self._prior_ledger(
            "2026-10-26",
            "https://a.com/launch",
            "2026-10-26T21:00:00+00:00",
            story_key="model:x|title:launch on aws",
        )
        self.write_pool(
            [
                _row(
                    "https://a.com/launch",
                    source="openai_blog",
                    role="first_party",
                    title="Launch",
                    story_key="model:x|title:launch announcement",
                    first_seen=f"{DAY}T00:09:00+00:00",
                )
            ]
        )
        diag = self.run_record(run_at=f"{DAY}T00:09:00+00:00")
        self.assertEqual(diag["duplicate_url"], 1)
        self.assertEqual(diag["items"], 0)

    def test_unjudged_thin_row_is_admitted_only_with_an_edition_seat(self):
        config = json.loads(self.config.read_text(encoding="utf-8"))
        config["unjudged"]["admit_edition_picks"] = True
        _write(self.config, config)

        def thin(url, title, **extra):
            return _row(
                url,
                source="openai_blog",
                role="first_party",
                title=title,
                score=None,
                verdict="unjudged",
                evidence=150,
                **extra,
            )

        self.write_pool(
            [
                thin("https://a.com/launch", "Edition pick", edition_runs=3),
                thin("https://a.com/skipped", "Never in an edition"),
            ]
        )
        diag = self.run_record()
        self.assertEqual(diag["rejected_gate"], {"insufficient_evidence": 1})
        self.assertEqual([item["title"] for item in self.ledger()["items"].values()], ["Edition pick"])

    def test_edition_seat_does_not_admit_a_thin_row_when_the_switch_is_off(self):
        self.write_pool(
            [
                _row(
                    "https://a.com/launch",
                    source="openai_blog",
                    role="first_party",
                    title="Edition pick",
                    score=None,
                    verdict="unjudged",
                    evidence=150,
                    edition_runs=3,
                )
            ]
        )
        diag = self.run_record()
        self.assertEqual(diag["rejected_gate"], {"insufficient_evidence": 1})

    def test_edition_seat_never_overrides_a_judge_verdict(self):
        config = json.loads(self.config.read_text(encoding="utf-8"))
        config["unjudged"]["admit_edition_picks"] = True
        _write(self.config, config)
        self.write_pool(
            [
                _row(
                    "https://a.com/dropped",
                    source="openai_blog",
                    role="first_party",
                    title="Judged drop",
                    score=0.05,
                    verdict="drop",
                    evidence=150,
                    edition_runs=3,
                )
            ]
        )
        diag = self.run_record()
        self.assertEqual(diag["rejected_gate"], {"judge_drop": 1})

    def test_production_config_admits_a_story_once(self):
        admission = bl.load_config().get("admission") or {}
        wait = float(admission.get("max_hours_since_first_sighting", 0) or 0)
        self.assertGreater(wait, 0)
        # The prior_story guard reads `retention_days` of ledgers; a story
        # admitted at the edge of the bound must still be inside them.
        retention = int(bl.load_config().get("retention_days", 3) or 3)
        self.assertLessEqual(wait, retention * 24 - 24)


def _packet(score: float) -> dict:
    return {
        "score": score,
        "publishers": 1,
        "first_party": False,
        "launch": False,
        "hn_points": None,
        "event_id": "ev-test",
        "reasons": [],
    }


class BriefImportanceTest(unittest.TestCase):
    """The importance term moves a live card up and never down."""

    URL = "https://a.com/first"
    KEY = f"story:{URL}"

    def config(self, weight: float) -> dict:
        config = bl.load_config()
        return {**config, "weights": {**config["weights"], "importance": weight}}

    def step(self, items: dict, hour: int, *, weight: float, score: float | None, prior: list[dict] | None = None):
        """One ledger run at ``hour``; ``score`` None runs it without importance."""
        rows = {self.URL: _row(self.URL, source="simon_willison", role="practitioner", title="First")}
        return bl.admit_run(
            rows,
            items,
            prior or [],
            f"{DAY}T{hour:02d}:00:00+00:00",
            self.config(weight),
            {},
            {},
            {},
            importance_of=None if score is None else (lambda card: _packet(score)),
        )[0]

    def test_a_live_card_moves_up_with_its_event_and_never_down(self):
        plain = self.step({}, 9, weight=0.2, score=None)[self.KEY]["utility"]
        items: dict = {}
        seen = []
        for hour, score in ((9, 1.0), (10, 3.0), (11, 0.0)):
            items = self.step(items, hour, weight=0.2, score=score)
            card = items[self.KEY]
            seen.append((card["utility"], card["importance"]["score"]))
        self.assertEqual(
            seen,
            [(round(plain + 0.2, 4), 1.0), (round(plain + 0.6, 4), 3.0), (round(plain + 0.6, 4), 0.0)],
        )
        self.assertEqual(card["score_at_first_seen"], plain)
        self.assertEqual(card["utility_basis"], "judge+importance:0.6")

    def test_weight_zero_keeps_the_utility_and_still_writes_the_packet(self):
        plain = self.step({}, 9, weight=0.0, score=None)[self.KEY]
        items = self.step({}, 9, weight=0.0, score=4.0)
        items = self.step(items, 10, weight=0.0, score=6.0)
        card = dict(items[self.KEY])
        self.assertEqual(card.pop("importance"), _packet(6.0))
        self.assertEqual(
            {field: card[field] for field in ("utility", "utility_basis", "score_at_first_seen", "admitted_at")},
            {field: plain[field] for field in ("utility", "utility_basis", "score_at_first_seen", "admitted_at")},
        )

    def test_yesterdays_card_is_promoted_only_inside_its_24_hours(self):
        yesterday = "2026-10-26"
        prior = {
            key: {"story_key": key, "url": f"https://b.com/{key}", "admitted_at": admitted, "utility": 1.0, "score_at_first_seen": 1.0, "utility_basis": "judge"}
            for key, admitted in (("live", f"{yesterday}T13:00:00+00:00"), ("expired", f"{yesterday}T11:00:00+00:00"))
        }
        self.step({}, 12, weight=0.5, score=2.0, prior=[prior])
        self.assertEqual(prior["live"]["utility"], 2.0)
        self.assertEqual(prior["live"]["importance"]["score"], 2.0)
        self.assertEqual(prior["expired"]["utility"], 1.0)
        self.assertNotIn("importance", prior["expired"])


class BriefImportanceRunTest(unittest.TestCase):
    """record_run with the real index over a fixture root."""

    LAUNCH = "https://openai.com/index/gpt-6-2"
    YESTERDAY = "2026-10-26"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.pool = self.root / "pool"
        published = f"{DAY}T08:00:00+00:00"
        _write(
            self.root / "data" / "raw" / DAY / "items.json",
            {
                "items": [
                    {"url": self.LAUNCH, "title": "Introducing GPT-6.2 Astra and Sol", "source": "openai_blog", "published": published},
                    {
                        "url": "https://news.google.com/rss/articles/abc",
                        "title": "OpenAI ships GPT-6.2 Astra with a faster tier",
                        "source": "search_agent_engineering_news",
                        "publisher_domain": "theverge.com",
                        "published": published,
                    },
                    {
                        "url": "https://simonwillison.net/2026/gpt-6-2",
                        "title": "Notes on GPT-6.2 Astra after a day of use",
                        "source": "simon_willison",
                        "published": published,
                    },
                ]
            },
        )
        _write(
            self.pool / f"{DAY}.json",
            {
                "date": DAY,
                "items": {
                    self.LAUNCH: _row(self.LAUNCH, source="openai_blog", role="first_party", title="Introducing GPT-6.2 Astra and Sol")
                },
            },
        )

    def run_record(self, name: str, *, weight: float = 0.1, enabled: bool = True, run_at: str = RUN_AT) -> tuple[dict, Path]:
        brief = self.root / name
        if not (brief / f"{self.YESTERDAY}.json").exists():
            _write(
                brief / f"{self.YESTERDAY}.json",
                {
                    "date": self.YESTERDAY,
                    "items": {
                        key: {
                            "story_key": key,
                            "url": "https://simonwillison.net/2026/gpt-6-2" if key == "live" else "https://example.com/old",
                            "title": "Notes on GPT-6.2 Astra after a day of use",
                            "source": "simon_willison",
                            "admitted_at": admitted,
                            "utility": 1.0,
                            "score_at_first_seen": 1.0,
                            "utility_basis": "judge",
                        }
                        for key, admitted in (
                            ("live", f"{self.YESTERDAY}T13:00:00+00:00"),
                            ("expired", f"{self.YESTERDAY}T11:00:00+00:00"),
                        )
                    },
                },
            )
        production = bl.load_config()
        config = self.root / f"{name}.yaml"
        _write(
            config,
            {
                **production,
                "weights": {**production["weights"], "importance": weight},
                "importance": {"enabled": enabled},
            },
        )
        diag = bl.record_run(
            None, None, run_at=run_at, brief_dir=brief, pool_dir=self.pool, config_path=config, importance_root=self.root
        )
        return diag, brief

    def items(self, brief: Path, day: str = DAY) -> dict:
        return json.loads((brief / f"{day}.json").read_text(encoding="utf-8"))["items"]

    def test_a_run_scores_the_event_and_raises_yesterdays_live_card_in_its_own_file(self):
        diag, brief = self.run_record("brief")
        card = self.items(brief)[f"story:{self.LAUNCH}"]
        self.assertEqual(card["importance"]["publishers"], 3)
        self.assertEqual(card["importance"]["reasons"], ["first-party launch", "3 publishers"])
        self.assertEqual(card["importance"]["score"], 5.0)
        self.assertEqual(card["utility"], round(card["score_at_first_seen"] + 0.5, 4))
        yesterday = self.items(brief, self.YESTERDAY)
        self.assertEqual((yesterday["live"]["utility"], yesterday["live"]["utility_basis"]), (1.2, "judge+importance:0.2"))
        self.assertEqual(yesterday["expired"], {**yesterday["expired"], "utility": 1.0, "utility_basis": "judge"})
        self.assertNotIn("importance", yesterday["expired"])
        self.assertEqual((diag["importance"]["status"], diag["importance"]["cards"], diag["importance"]["raised"]), ("ok", 2, 2))

        before = {path.name: path.read_bytes() for path in brief.iterdir()}
        again, _ = self.run_record("brief")
        self.assertFalse(again["written"])
        self.assertEqual({path.name: path.read_bytes() for path in brief.iterdir()}, before)

    def test_weight_zero_writes_the_packet_and_the_same_utilities_as_no_importance(self):
        _, with_term = self.run_record("with", weight=0.0)
        _, without = self.run_record("without", weight=0.0, enabled=False)
        self.assertEqual(self.items(with_term)[f"story:{self.LAUNCH}"]["importance"]["score"], 5.0)
        for day in (DAY, self.YESTERDAY):
            scored = self.items(with_term, day)
            for card in scored.values():
                card.pop("importance", None)
            self.assertEqual(scored, self.items(without, day))

    def test_a_failed_index_leaves_the_ledger_as_it_is_without_importance(self):
        _, without = self.run_record("without", enabled=False)
        failures = {
            "no-index": patch.object(bl.deck_importance, "brief_index", side_effect=RuntimeError("index down")),
            "half-index": patch.object(
                bl.deck_importance.ImportanceIndex, "_form_events", side_effect=RuntimeError("index down")
            ),
        }
        for name, failure in failures.items():
            with failure:
                diag, broken = self.run_record(name)
            self.assertEqual(diag["importance"]["status"], "error")
            self.assertIn("index down", diag["importance"]["error"])
            self.assertTrue(diag["written"])
            for day in (DAY, self.YESTERDAY):
                self.assertEqual((broken / f"{day}.json").read_bytes(), (without / f"{day}.json").read_bytes())

    def test_a_card_whose_packet_fails_keeps_the_runs_admissions(self):
        with patch.object(bl.deck_importance, "brief_packet", side_effect=RuntimeError("odd card")):
            diag, brief = self.run_record("odd")
        card = self.items(brief)[f"story:{self.LAUNCH}"]
        self.assertNotIn("importance", card)
        self.assertEqual(card["utility"], card["score_at_first_seen"])
        self.assertEqual((diag["importance"]["status"], diag["importance"]["card_errors"]), ("ok", 2))

    def test_a_rebuild_of_one_day_leaves_yesterdays_file_alone(self):
        _, brief = self.run_record("rebuilt", enabled=False)
        before = (brief / f"{self.YESTERDAY}.json").read_bytes()
        config = self.root / "rebuilt.yaml"
        _write(config, {**bl.load_config(), "importance": {"enabled": True}})
        bl.record_run(
            None, None, run_at=RUN_AT, brief_dir=brief, pool_dir=self.pool, config_path=config,
            importance_root=self.root, rebuild=True,
        )
        self.assertEqual(self.items(brief)[f"story:{self.LAUNCH}"]["importance"]["publishers"], 3)
        self.assertEqual((brief / f"{self.YESTERDAY}.json").read_bytes(), before)

    def test_production_ships_the_term_switched_on_at_weight_zero(self):
        config = bl.load_config()
        self.assertEqual(config["weights"]["importance"], 0)
        self.assertIs(config["importance"]["enabled"], True)


class BriefLedgerEditTest(unittest.TestCase):
    def test_edit_items_rewrites_only_when_the_edit_reports_a_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            path = d / "2026-11-20.json"
            path.write_text(json.dumps({"date": "2026-11-20", "items": {"a": {"n": 1}, "b": {"n": 2}}}))
            self.assertEqual(bl.edit_items("2026-11-20", lambda items: 0, brief_dir=d), 0)
            self.assertEqual(json.loads(path.read_text())["items"]["a"], {"n": 1})

            def bump(items):
                for it in items:
                    it["n"] += 10
                return len(items)

            self.assertEqual(bl.edit_items("2026-11-20", bump, brief_dir=d), 2)
            self.assertEqual(json.loads(path.read_text())["items"], {"a": {"n": 11}, "b": {"n": 12}})
            self.assertEqual(bl.edit_items("2026-11-19", bump, brief_dir=d), 0)  # no such day


if __name__ == "__main__":
    unittest.main()
