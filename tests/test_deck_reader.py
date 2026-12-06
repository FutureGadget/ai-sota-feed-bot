"""The reader order of the recap bundles: the join, the order and must_consider."""
from __future__ import annotations

import inspect
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import deck_reader  # noqa: E402
import reader_rank  # noqa: E402

READER_CFG = reader_rank.load_config()
FLOOR = float(READER_CFG["composition"]["judge_floor"])
CFG = {"reader_order": {"reason_at": 0.5, "must_consider": {"daily": 3, "weekly": 10}}}
START = datetime(2026, 12, 4, tzinfo=timezone.utc)
END = datetime(2026, 12, 4, 23, 59, 59, tzinfo=timezone.utc)
NO_TRACTION = {"version": 1, "items": {}}
NO_HN = {"version": 1, "items": {}}
NO_STORES = {"traction_store": NO_TRACTION, "hn_store": NO_HN}


def labels(job="changed", distance="core", measured=0.2, actionable=0.6):
    return {"job": job, "distance": distance, "measured": measured, "actionable": actionable, "rubric": "reader-v1"}


def article(url, published="2026-12-04T10:00:00Z", **extra):
    return {"url": url, "title": f"Title {url}", "source": "blog", "type": "news", "published": published, **extra}


def labelled(url, score, published="2026-12-04T10:00:00Z", judge_score=0.9, **extra):
    """A stamped article: what ``stamp`` leaves on a labelled one."""
    reader = extra.pop("reader", labels())
    return article(url, published, reader=reader, reader_score=score, judge_score=judge_score, **extra)


def write_pool(pool_dir: Path, day: str, rows: dict) -> None:
    pool_dir.mkdir(parents=True, exist_ok=True)
    (pool_dir / f"{day}.json").write_text(json.dumps({"date": day, "items": rows}))


class StampTest(unittest.TestCase):
    def test_a_labelled_pool_row_gives_the_article_the_ledger_score(self):
        row = {"url": "https://a/1", "reader": labels(), "first_seen_run": "2026-12-04T11:00:00+00:00", "judge_score": 0.7}
        articles = [article("https://a/1/", judge_score=0.7)]
        self.assertEqual(deck_reader.stamp(articles, {"https://a/1": row}, READER_CFG, NO_TRACTION, NO_HN), 1)
        expected = reader_rank.card_fields(reader_rank.clean_labels(labels(), READER_CFG), 0.7, READER_CFG, 1.0)
        self.assertEqual(articles[0]["reader"], expected["reader"])
        self.assertEqual(articles[0]["reader_score"], expected["reader_score"])

    def test_the_lag_to_first_sighting_makes_a_late_change_stale(self):
        row = {"url": "https://a/1", "reader": labels(), "first_seen_run": "2026-12-08T10:00:00+00:00"}
        articles = [article("https://a/1", judge_score=0.7)]
        deck_reader.stamp(articles, {"https://a/1": row}, READER_CFG, NO_TRACTION, NO_HN)
        fresh = reader_rank.reader_score(reader_rank.clean_labels(labels(), READER_CFG), 0.7, READER_CFG, 0.0)
        self.assertIn("stale", articles[0]["reader"])
        self.assertLess(articles[0]["reader_score"], round(fresh, 4))

    def test_an_unjudged_article_takes_the_pool_rows_judge_score(self):
        row = {"url": "https://a/1", "reader": labels(), "judge_score": 0.8}
        articles = [article("https://a/1")]
        deck_reader.stamp(articles, {"https://a/1": row}, READER_CFG, NO_TRACTION, NO_HN)
        self.assertEqual(articles[0]["judge_score"], 0.8)
        expected = reader_rank.card_fields(reader_rank.clean_labels(labels(), READER_CFG), 0.8, READER_CFG)
        self.assertEqual(articles[0]["reader_score"], expected["reader_score"])

    def test_a_labelled_article_takes_the_feed_story_key(self):
        row = {"url": "https://a/1", "reader": labels(), "story_key": "title:launch"}
        articles = [article("https://a/1")]
        deck_reader.stamp(articles, {"https://a/1": row}, READER_CFG, NO_TRACTION, NO_HN)
        self.assertEqual(articles[0]["story_key"], "title:launch")

    def test_missing_or_unusable_labels_leave_the_article_unlabelled(self):
        rows = {"https://a/1": {"url": "https://a/1"}, "https://a/2": {"url": "https://a/2", "reader": {"job": "maybe"}}}
        articles = [article("https://a/1"), article("https://a/2"), article("https://a/3")]
        self.assertEqual(deck_reader.stamp(articles, rows, READER_CFG, NO_TRACTION, NO_HN), 0)
        self.assertFalse(any("reader" in a or "reader_score" in a for a in articles))


class OrderTest(unittest.TestCase):
    def test_labelled_by_score_ties_newest_first_then_unlabelled_newest_first(self):
        articles = [
            article("u-old", "2026-12-04T01:00:00Z"),
            labelled("low", 0.2, "2026-12-04T23:00:00Z"),
            labelled("tie-old", 0.5, "2026-12-04T08:00:00Z"),
            article("u-new", "2026-12-04T22:00:00Z"),
            labelled("tie-new", 0.5, "2026-12-04T09:00:00Z"),
            labelled("high", 0.9, "2026-12-04T02:00:00Z"),
        ]
        self.assertEqual(
            [a["url"] for a in deck_reader.order(articles)],
            ["high", "tie-new", "tie-old", "low", "u-new", "u-old"],
        )


class VouchTest(unittest.TestCase):
    """An open-route article nothing outside picked up counts at the unvouched factor, as on the Brief."""

    def stamp(self, url: str, source_role: str, store=NO_TRACTION, hn=NO_HN) -> dict:
        row = {"url": url, "reader": labels(job="new", measured=0.9, actionable=0.5), "judge_score": 0.85}
        articles = [article(url, source="hackernews_ai", source_role=source_role, judge_score=0.85)]
        deck_reader.stamp(articles, {url: row}, READER_CFG, store, hn)
        return articles[0]

    def test_an_unvouched_open_route_article_is_discounted_and_drops_off_the_must_consider_list(self):
        cfg = {"reader_order": {**CFG["reader_order"], "must_consider_min_score": 0.35}}
        curated = self.stamp("https://a/blog", "practitioner")
        unvouched = self.stamp("https://github.com/me/tool", "community")
        self.assertNotIn("vouch", curated["reader"])
        self.assertEqual(unvouched["reader"]["vouch"], reader_rank.vouch_factor({"source_role": "community"}, READER_CFG))
        self.assertGreaterEqual(curated["reader_score"], 0.35)
        self.assertLess(unvouched["reader_score"], 0.35)
        picks = deck_reader.must_consider(deck_reader.order([unvouched, curated]), "daily", cfg, READER_CFG)
        self.assertEqual([p["url"] for p in picks], ["https://a/blog"])

    def test_an_article_with_stars_or_hacker_news_points_is_vouched_and_carries_them(self):
        url = "https://github.com/me/tool"
        stars = {"version": 1, "items": {url: {"github_stars": 894, "checked_at": "2026-12-04T10:00:00+00:00"}}}
        points = {"version": 1, "items": {"4601": {"url": url, "points": 152, "comments": 50}}}
        curated = self.stamp("https://a/blog", "practitioner")
        for store, hn, known in (
            (stars, NO_HN, {"github_stars": 894}),
            (NO_TRACTION, points, {"hn_comments": 50, "hn_points": 152}),
        ):
            with self.subTest(known=known):
                vouched = self.stamp(url, "community", store, hn)
                self.assertEqual(vouched["traction"], known)
                self.assertNotIn("vouch", vouched["reader"])
                self.assertEqual(vouched["reader_score"], curated["reader_score"])


class MustConsiderTest(unittest.TestCase):
    def picks(self, articles, deck="weekly"):
        return deck_reader.must_consider(deck_reader.order(articles), deck, CFG, READER_CFG)

    def test_noise_low_judge_scores_and_unlabelled_articles_are_not_listed(self):
        articles = [
            labelled("noise", 0.9, reader=labels(job="noise")),
            labelled("low-judge", 0.8, judge_score=FLOOR - 0.01),
            labelled("at-floor", 0.7, judge_score=FLOOR),
            labelled("unjudged", 0.6, judge_score=None),
            article("unlabelled"),
        ]
        self.assertEqual([p["url"] for p in self.picks(articles)], ["at-floor", "unjudged"])

    def test_one_entry_per_event_group_and_per_x_account(self):
        articles = [
            labelled("kimi-a", 0.9, event_group="kimi|3.1"),
            labelled("kimi-b", 0.8, event_group="kimi|3.1"),
            labelled("x-1", 0.7, type="opinion", source="x_karpathy"),
            labelled("x-2", 0.6, type="opinion", source="x_karpathy"),
            labelled("x-other", 0.5, type="opinion", source="x_simonw"),
            labelled("blog-a", 0.4, source="same_blog"),
            labelled("blog-b", 0.3, source="same_blog"),
        ]
        self.assertEqual(
            [p["url"] for p in self.picks(articles)],
            ["kimi-a", "x-1", "x-other", "blog-a", "blog-b"],
        )

    def test_one_entry_per_feed_story_across_urls(self):
        articles = [
            labelled("blog/a", 0.9, story_key="model:gemini|title:mid conversation"),
            labelled("blog/b", 0.9, story_key="model:gemini|title:mid conversation"),
            labelled("kimi", 0.8, event_group="kimi|3.1", story_key="title:kimi"),
            labelled("kimi-story", 0.7, story_key="title:kimi"),
            labelled("other", 0.6, story_key="title:other"),
        ]
        self.assertEqual([p["url"] for p in self.picks(articles)], ["blog/a", "kimi", "other"])

    def test_a_quiet_day_lists_only_stories_over_the_minimum_score(self):
        cfg = {"reader_order": {**CFG["reader_order"], "must_consider_min_score": 0.35}}
        ordered = [labelled("https://a/1", 0.44), labelled("https://a/2", 0.25), labelled("https://a/3", 0.22)]
        picks = deck_reader.must_consider(ordered, "daily", cfg, READER_CFG)
        self.assertEqual([p["url"] for p in picks], ["https://a/1"])
        self.assertEqual(deck_reader.must_consider(ordered[1:], "daily", cfg, READER_CFG), [])

    def test_the_list_size_comes_from_the_deck(self):
        articles = [labelled(f"u{i}", 0.9 - i / 10) for i in range(5)]
        self.assertEqual([p["url"] for p in self.picks(articles, "daily")], ["u0", "u1", "u2"])

    def test_each_entry_says_why_in_words_from_the_labels(self):
        articles = [
            labelled("changed", 0.9, reader=labels(job="changed", distance="core", measured=0.1, actionable=0.7)),
            labelled("proven", 0.8, reader=labels(job="proven", distance="adjacent", measured=0.9, actionable=0.2)),
        ]
        picks = self.picks(articles)
        self.assertEqual(set(picks[0]), {"url", "title", "source", "reader_score", "reasons"})
        self.assertEqual(picks[0]["reasons"], ["changed", "close to agent work", "actionable this week"])
        self.assertEqual(picks[1]["reasons"], ["proven", "adjacent to agent work", "with measured results"])
        self.assertEqual(picks[0]["reader_score"], 0.9)


class RankBundleTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pool = Path(tmp.name) / "pool"

    def test_joins_orders_and_lists_from_the_pool_files_of_the_window(self):
        write_pool(self.pool, "2026-12-04", {
            "https://a/changed": {"url": "https://a/changed", "reader": labels(), "first_seen_run": "2026-12-04T11:00:00+00:00", "judge_score": 0.7},
            "https://a/new": {"url": "https://a/new", "reader": labels(job="new"), "first_seen_run": "2026-12-04T13:00:00+00:00", "judge_score": 0.9},
        })
        articles = [
            article("https://a/unlabelled", "2026-12-04T20:00:00Z"),
            article("https://a/new", "2026-12-04T12:00:00Z", judge_score=0.9),
            article("https://a/changed", "2026-12-04T10:00:00Z", judge_score=0.7),
        ]
        ranked, picks, diag = deck_reader.rank_bundle("daily", articles, START, END, pool_dir=self.pool, cfg=CFG, **NO_STORES)
        self.assertEqual([a["url"] for a in ranked], ["https://a/changed", "https://a/new", "https://a/unlabelled"])
        self.assertEqual([p["url"] for p in picks], ["https://a/changed", "https://a/new"])
        self.assertEqual((diag["labelled"], diag["unlabelled"], diag["errors"]), (2, 1, []))
        self.assertEqual(diag["rubric"], READER_CFG["version"])

    def test_tags_event_groups_without_pool_additions(self):
        articles = [
            article("https://a/1", title="Introducing Kimi K3.1 Pro"),
            article("https://b/2", title="Kimi K3.1 Pro after a week"),
        ]
        ranked, _, diag = deck_reader.rank_bundle("daily", articles, START, END, pool_dir=self.pool, cfg=CFG, **NO_STORES)
        self.assertEqual({a.get("event_group") for a in ranked}, {"kimi|3.1"})
        self.assertEqual(diag["event_groups"], 1)

    def test_a_failure_returns_the_articles_newest_first_with_no_list(self):
        articles = [article("https://a/old", "2026-12-04T01:00:00Z"), article("https://a/new", "2026-12-04T20:00:00Z")]
        with patch.object(deck_reader.judged_pool, "load_pool_days", side_effect=RuntimeError("pool down")):
            ranked, picks, diag = deck_reader.rank_bundle("daily", articles, START, END, pool_dir=self.pool, cfg=CFG, **NO_STORES)
        self.assertEqual([a["url"] for a in ranked], ["https://a/new", "https://a/old"])
        self.assertEqual(picks, [])
        self.assertIn("pool down", " ".join(diag["errors"]))
        self.assertFalse(any("reader" in a for a in ranked))

    def test_an_article_the_brief_never_held_is_vouched_from_the_store_without_the_network(self):
        paper, blog = "http://arxiv.org/abs/2612.05071v1", "https://a/blog"
        row = {"reader": labels(job="new", measured=0.9, actionable=0.5), "first_seen_run": "2026-12-04T11:00:00+00:00", "judge_score": 0.85}
        write_pool(self.pool, "2026-12-04", {paper: {"url": paper, **row}, blog: {"url": blog, **row}})
        threshold = READER_CFG["score"]["vouch"]["signals"]["hf_upvotes"]
        store = {"version": 1, "items": {paper: {"hf_upvotes": threshold, "checked_at": {"hf_upvotes": "2026-12-04T12:00:00+00:00"}}}}
        articles = [
            article(paper, source="arxiv_cs_ai", source_role="research", judge_score=0.85),
            article(blog, source_role="practitioner", judge_score=0.85),
        ]
        with patch.object(deck_reader.traction, "_get", side_effect=AssertionError("a recap build went to the network")):
            ranked, _, diag = deck_reader.rank_bundle("daily", articles, START, END, pool_dir=self.pool, cfg=CFG, traction_store=store, hn_store=NO_HN)
        by_url = {a["url"]: a for a in ranked}
        self.assertEqual(by_url[paper]["traction"], {"hf_upvotes": threshold})
        self.assertNotIn("vouch", by_url[paper]["reader"])
        self.assertEqual(by_url[paper]["reader_score"], by_url[blog]["reader_score"])
        self.assertEqual(diag["errors"], [])
        # No switch that sends a recap build to the network: the store is its only input for traction.
        keywords = [p.name for p in inspect.signature(deck_reader.rank_bundle).parameters.values() if p.kind is p.KEYWORD_ONLY]
        self.assertEqual(keywords, ["pool_dir", "cfg", "reader_cfg", "traction_store", "hn_store"])

    def test_the_pool_days_cover_late_arrivals_and_the_collection_lag(self):
        _, _, diag = deck_reader.rank_bundle("daily", [], START, END, pool_dir=self.pool, cfg=CFG, **NO_STORES)
        self.assertEqual(diag["pool_days"], ["2026-12-01", "2026-12-06"])


if __name__ == "__main__":
    unittest.main()
