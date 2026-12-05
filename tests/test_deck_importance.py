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
        return index, index.of(LAUNCH, "daily"), index.of(LAUNCH, "weekly")

    def test_daily_deck_ignores_recap_days_and_weekly_does_not(self):
        _, daily, weekly = self.packets()
        self.assertEqual((daily.recap_days, weekly.recap_days), (1, 1))
        self.assertGreater(weekly.score, daily.score)
        self.assertIn("in 1 daily recap", weekly.reasons)
        self.assertNotIn("in 1 daily recap", daily.reasons)

    def test_recap_naming_any_article_of_the_event_counts_for_all(self):
        index, _, _ = self.packets()
        self.assertEqual(index.of(PRESS, "weekly").recap_days, 1)


class BriefIndexTest(unittest.TestCase):
    """The index a Brief ledger run reads, and the same index rebuilt for a past run."""

    NOON = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)

    def fixture(self) -> Fixture:
        fx = Fixture(self)
        hn = hn_post("https://news.ycombinator.com/item?id=111", "OpenAI GPT-6.2 Astra is out", 111)
        fx.raw(
            [
                {**LAUNCH, "collected_at": "2026-11-17T09:05:00+00:00"},
                {**hn, "collected_at": "2026-11-17T09:30:00+00:00"},
                {**PRESS, "collected_at": "2026-11-17T10:05:00+00:00"},
                {**BLOG, "collected_at": "2026-11-17T13:05:00+00:00"},
            ]
        )
        fx.write(
            "data/processed/hn_signal.json",
            {"version": 1, "items": {"111": {"url": hn["url"], "points": 240, "checked_at": "2026-11-18T08:00:00+00:00"}}},
        )
        fx.daily_recap(DAY, [LAUNCH["url"]])
        return fx

    def test_the_brief_packet_never_counts_a_recap(self):
        fx = self.fixture()
        index = di.brief_index(END, root=fx.root)
        packet = di.brief_packet(index, LAUNCH)
        self.assertEqual(
            set(packet), {"score", "publishers", "first_party", "launch", "hn_points", "event_id", "reasons"}
        )
        self.assertEqual(packet["score"], di.ImportanceIndex.build(START, END, root=fx.root).of(LAUNCH, "daily").score)
        self.assertNotIn("in 1 daily recap", packet["reasons"])
        self.assertIs(di.load_config()["brief"]["recap_days"], False)

    def test_as_of_counts_only_what_had_been_collected_by_then(self):
        fx = self.fixture()
        at_noon = di.brief_packet(di.brief_index(self.NOON, root=fx.root, as_of=self.NOON), LAUNCH)
        end_of_day = di.brief_packet(di.brief_index(END, root=fx.root), LAUNCH)
        self.assertEqual((at_noon["publishers"], end_of_day["publishers"]), (3, 4))

    def test_as_of_drops_a_hacker_news_read_taken_later_unless_asked_to_keep_it(self):
        fx = self.fixture()
        honest = di.brief_packet(di.brief_index(self.NOON, root=fx.root, as_of=self.NOON), LAUNCH)
        hindsight = di.brief_packet(di.brief_index(self.NOON, root=fx.root, as_of=self.NOON, hn_latest=True), LAUNCH)
        self.assertEqual((honest["hn_points"], hindsight["hn_points"]), (None, 240))
        self.assertGreater(hindsight["score"], honest["score"])

    def test_the_window_reaches_back_the_configured_days(self):
        fx = self.fixture()
        cfg = {**di.load_config(), "brief": {"recap_days": False, "window_days": 0.25}}
        late = datetime(2026, 11, 17, 18, 0, tzinfo=timezone.utc)
        self.assertEqual(di.brief_packet(di.brief_index(late, root=fx.root, cfg=cfg), BLOG)["publishers"], 1)
        self.assertEqual(di.brief_packet(di.brief_index(late, root=fx.root), BLOG)["publishers"], 4)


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
        di.annotate(articles, index, "weekly")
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
        picks = di.must_consider(self.bundle(), "weekly")
        self.assertEqual([p["url"] for p in picks], [LAUNCH["url"]])
        self.assertEqual(set(picks[0]), {"url", "title", "source", "score", "reasons"})
        self.assertIn("3 publishers", picks[0]["reasons"])

    def test_must_consider_respects_max_items(self):
        cfg = {"decks": {"weekly": {"must_consider": {"min_score": 1, "max_items": 1}}}}
        articles = [
            {"url": f"u{i}", "title": "t", "source": "s", "published": "2026-11-17T09:00:00+00:00",
             "importance": {"score": 3 + i, "event_id": f"e{i}", "reasons": ["r"]}}
            for i in range(3)
        ]
        self.assertEqual([p["url"] for p in di.must_consider(articles, "weekly", cfg)], ["u2"])

    def test_unknown_deck_is_an_error(self):
        with self.assertRaises(ValueError):
            di.must_consider([], "nope")


if __name__ == "__main__":
    unittest.main()
