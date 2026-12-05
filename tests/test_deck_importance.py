"""Importance packets: events, publishers, launch, HN, recap days, ranking."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import deck_importance as di  # noqa: E402

START = datetime(2026, 11, 17, tzinfo=timezone.utc)
END = datetime(2026, 11, 17, 23, 59, 59, tzinfo=timezone.utc)
DAY = "2026-11-17"


def item(url, title, source, hour=9, **extra):
    return {
        "url": url,
        "title": title,
        "source": source,
        "published": f"2026-11-17T{hour:02d}:00:00+00:00",
        **extra,
    }


def hn_post(url, title, hn_id):
    return item(
        url,
        title,
        "hackernews_ai",
        summary=f'<p>Comments URL: <a href="https://news.ycombinator.com/item?id={hn_id}">c</a></p><p>Points: 1</p>',
    )


LAUNCH = item("https://openai.com/index/gpt-6-2", "Introducing GPT-6.2 Astra and Sol", "openai_blog")
PRESS = item(
    "https://news.google.com/rss/articles/abc",
    "OpenAI ships GPT-6.2 Astra with a faster tier",
    "search_agent_engineering_news",
    hour=10,
    publisher_domain="theverge.com",
)
BLOG = item("https://simonwillison.net/2026/gpt-6-2", "Notes on GPT-6.2 Astra after a day of use", "simon_willison", hour=11)


class Fixture:
    def __init__(self, test: unittest.TestCase) -> None:
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, rel: str, data) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def raw(self, items) -> None:
        self.write(f"data/raw/{DAY}/items.json", {"items": items})

    def hn(self, points: dict[str, int]) -> None:
        self.write(
            "data/processed/hn_signal.json",
            {"version": 1, "items": {k: {"url": f"https://x/{k}", "points": v, "comments": 0} for k, v in points.items()}},
        )

    def daily_recap(self, day: str, urls) -> None:
        self.write(f"data/daily/{day}.json", {"date": day, "categories": [{"articles": [{"url": u} for u in urls]}]})

    def build(self, start=START, end=END) -> di.ImportanceIndex:
        return di.ImportanceIndex.build(start, end, root=self.root)


class EventsAndPublishersTest(unittest.TestCase):
    def test_one_launch_under_three_headlines_is_one_event_with_three_publishers(self):
        fx = Fixture(self)
        fx.raw([LAUNCH, PRESS, BLOG])
        index = fx.build()
        packets = [index.of(a) for a in (LAUNCH, PRESS, BLOG)]
        self.assertEqual({p.event_id for p in packets}, {packets[0].event_id})
        self.assertEqual([p.publishers for p in packets], [3, 3, 3])

    def test_two_hn_posts_of_one_story_count_as_one_publisher(self):
        fx = Fixture(self)
        a = hn_post("https://a.example/kimi", "Kimi K3.1 Pro tops the agent benchmark", 111)
        b = hn_post("https://b.example/kimi", "Kimi K3.1 Pro results, reproduced", 222)
        fx.raw([a, b])
        index = fx.build()
        self.assertEqual(index.of(a).event_id, index.of(b).event_id)
        self.assertEqual(index.of(a).publishers, 1)

    def test_search_items_count_by_publisher_and_syndicated_copies_once(self):
        fx = Fixture(self)
        copy = {**PRESS, "url": "https://news.google.com/rss/articles/def", "title": "GPT-6.2 Astra ships, OpenAI says"}
        fx.raw([LAUNCH, PRESS, copy])
        self.assertEqual(fx.build().of(LAUNCH).publishers, 2)

    def test_article_outside_the_index_gets_one_publisher(self):
        fx = Fixture(self)
        fx.raw([LAUNCH, PRESS])
        stranger = item("https://elsewhere.example/post", "Unrelated post", "simon_willison")
        packet = fx.build().of(stranger)
        self.assertEqual((packet.publishers, packet.hn_points, packet.recap_days), (1, None, 0))

    def test_items_published_outside_the_window_are_not_counted(self):
        fx = Fixture(self)
        old = {**PRESS, "published": "2026-11-01T10:00:00+00:00"}
        fx.raw([LAUNCH, old])
        self.assertEqual(fx.build().of(LAUNCH).publishers, 1)


class LaunchTest(unittest.TestCase):
    def test_first_party_post_naming_a_model_version_is_a_launch_and_a_third_party_blog_is_not(self):
        fx = Fixture(self)
        fx.raw([LAUNCH, BLOG])
        index = fx.build()
        self.assertTrue(index.of(LAUNCH).launch)
        self.assertTrue(index.of(LAUNCH).first_party)
        self.assertFalse(index.of(BLOG).launch)
        self.assertFalse(index.of(BLOG).first_party)
        self.assertIn("first-party launch", index.of(LAUNCH).reasons)


class HackerNewsTest(unittest.TestCase):
    def test_hn_points_come_from_the_signal_store(self):
        fx = Fixture(self)
        a = hn_post("https://a.example/kimi", "Kimi K3.1 Pro tops the agent benchmark", 111)
        fx.raw([a])
        fx.hn({"111": 214})
        packet = fx.build().of(a)
        self.assertEqual(packet.hn_points, 214)
        self.assertIn("HN 214 points", packet.reasons)

    def test_missing_hn_signal_file_degrades_without_raising(self):
        fx = Fixture(self)
        a = hn_post("https://a.example/kimi", "Kimi K3.1 Pro tops the agent benchmark", 111)
        fx.raw([a])
        packet = fx.build().of(a)
        self.assertIsNone(packet.hn_points)

    def test_empty_root_still_builds(self):
        index = Fixture(self).build()
        packet = index.of(LAUNCH)
        self.assertEqual((packet.publishers, packet.hn_points, packet.recap_days), (1, None, 0))


class RecapDaysTest(unittest.TestCase):
    def packets(self):
        fx = Fixture(self)
        fx.raw([LAUNCH, PRESS])
        fx.daily_recap(DAY, [LAUNCH["url"]])
        index = fx.build()
        return index, index.of(LAUNCH)

    def test_a_daily_recap_that_carried_the_event_adds_its_tier_and_reason(self):
        _, packet = self.packets()
        self.assertEqual(packet.recap_days, 1)
        self.assertIn("in 1 daily recap", packet.reasons)

    def test_recap_naming_any_article_of_the_event_counts_for_all(self):
        index, _ = self.packets()
        self.assertEqual(index.of(PRESS).recap_days, 1)


class RankAndMustConsiderTest(unittest.TestCase):
    def bundle(self):
        fx = Fixture(self)
        hn = hn_post("https://a.example/show", "Show HN: a tiny agent harness", 333)
        fx.raw([LAUNCH, PRESS, BLOG, hn])
        fx.hn({"333": 12})
        index = fx.build()
        articles = [
            {**hn, "judge_score": 0.99},
            {**BLOG, "judge_score": 0.5},
            {**LAUNCH, "judge_score": 0.5},
            {**PRESS, "judge_score": 0.5},
        ]
        di.annotate(articles, index, "playbook")
        return articles

    def test_rank_puts_the_three_publisher_launch_above_a_higher_judge_score_hn_post(self):
        ranked = di.rank(self.bundle())
        self.assertEqual(ranked[0]["url"], LAUNCH["url"])
        self.assertEqual(ranked[-1]["source"], "hackernews_ai")

    def test_rank_breaks_ties_newest_first_and_is_stable(self):
        a = {"url": "a", "published": "2026-11-17T08:00:00+00:00", "importance": {"score": 1}}
        b = {"url": "b", "published": "2026-11-17T09:00:00+00:00", "importance": {"score": 1}}
        c = {"url": "c", "published": "2026-11-17T09:00:00+00:00", "importance": {"score": 1}}
        self.assertEqual([x["url"] for x in di.rank([a, b, c])], ["b", "c", "a"])

    def test_must_consider_lists_one_entry_per_event_above_the_deck_minimum(self):
        picks = di.must_consider(self.bundle(), "playbook")
        self.assertEqual([p["url"] for p in picks], [LAUNCH["url"]])
        self.assertEqual(set(picks[0]), {"url", "title", "source", "score", "reasons"})
        self.assertIn("3 publishers", picks[0]["reasons"])

    def test_must_consider_respects_max_items(self):
        cfg = {"decks": {"playbook": {"must_consider": {"min_score": 1, "max_items": 1}}}}
        articles = [
            {"url": f"u{i}", "title": "t", "source": "s", "published": "2026-11-17T09:00:00+00:00",
             "importance": {"score": 3 + i, "event_id": f"e{i}", "reasons": ["r"]}}
            for i in range(3)
        ]
        self.assertEqual([p["url"] for p in di.must_consider(articles, "playbook", cfg)], ["u2"])

    def test_unknown_deck_is_an_error(self):
        with self.assertRaises(ValueError):
            di.must_consider([], "nope")

    def test_the_recap_decks_have_no_importance_config(self):
        for deck in ("daily", "weekly"):
            with self.assertRaises(ValueError):
                di.must_consider([], deck)
        self.assertEqual(sorted(di.load_config()["decks"]), ["foundations", "playbook", "wiki"])


if __name__ == "__main__":
    unittest.main()
