"""Brief rank labels: recap and owner labels, their join to Brief cards, the grading sample."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import brief_labels as lab  # noqa: E402

AT = datetime(2026, 11, 27, 22, 15, tzinfo=timezone.utc)
CONFIG = {"min_admit_score": 0.35, "min_evidence_chars": 300, "exclude_categories": ["off_topic"]}


def card(url: str, *, hours_ago: float = 2, beyond_cap: bool = False, **extra) -> dict:
    return {
        "story_key": f"story:{url}",
        "url": url,
        "title": f"A plain headline for {url}",
        "type": "news",
        "admitted_at": (AT - timedelta(hours=hours_ago)).isoformat(),
        "beyond_cap": beyond_cap,
        **extra,
    }


def label(url: str, title: str = "", grade: float = 1.0, **extra) -> dict:
    return {"id": f"url:{url}", "url": url, "title": title or f"Recap line about {url}", "grade": grade, **extra}


def pool_row(url: str, **extra) -> dict:
    return {
        "url": url,
        "story_key": f"story:{url}",
        "judge_score": 0.8,
        "judge_verdict": "keep",
        "judge_evidence_chars": 900,
        **extra,
    }


def join(labels, order, cards=None, pool=None):
    return lab.join_labels(labels, order, cards if cards is not None else order, pool or {}, CONFIG, AT)


class JoinTest(unittest.TestCase):
    def test_a_recap_article_joins_its_card_by_url_and_reports_the_rank(self):
        order = [card("https://a/1"), card("https://a/2"), card("https://a/3", beyond_cap=True)]
        rows = {row["url"]: row for row in join([label("https://a/2/"), label("https://a/3")], order)}
        self.assertEqual(
            (rows["https://a/2/"]["via"], rows["https://a/2/"]["status"], rows["https://a/2/"]["rank"]),
            ("url", lab.SERVED, 2),
        )
        self.assertEqual(rows["https://a/3"]["status"], lab.BEYOND_CAP)
        self.assertEqual(rows["https://a/2/"]["key"], "story:https://a/2")

    def test_another_outlet_joins_through_coverage_then_story_key_then_title(self):
        covered = card("https://a/rep", also_covered=[{"source": "x", "url": "https://b/echo"}])
        clustered = card("https://a/cluster")
        titled = card("https://a/titled", title="Show HN: Durable queues for agent tool calls")
        order = [covered, clustered, titled]
        pool = {"https://c/same-story": pool_row("https://c/same-story", story_key="story:https://a/cluster")}
        rows = join(
            [
                label("https://b/echo"),
                label("https://c/same-story"),
                label("https://d/elsewhere", title="Durable queues for agent tool calls"),
            ],
            order,
            pool=pool,
        )
        self.assertEqual([row["via"] for row in rows], ["also_covered", "story_key", "title"])
        self.assertEqual([row["rank"] for row in rows], [1, 2, 3])

    def test_one_model_launch_joins_across_headlines_only_among_served_cards(self):
        served = card("https://a/launch", title="DeepSeek V4.1 arrives with a 1M context window")
        last_week = card("https://a/old", title="DeepSeek V4.1 rumors", hours_ago=200)
        recap = label("https://z/other", title="Hands-on with DeepSeek V4.1")
        self.assertEqual(join([recap], [served], cards=[served, last_week])[0]["key"], "story:https://a/launch")
        self.assertEqual(join([recap], [], cards=[last_week])[0]["status"], lab.NOT_IN_POOL)

    def test_a_story_without_a_seat_says_why(self):
        earlier = card("https://a/earlier", hours_ago=30)
        later = card("https://a/later", hours_ago=-3)
        release = card("https://a/release", type="release")
        pool = {
            "https://p/dropped": pool_row("https://p/dropped", judge_verdict="drop", judge_score=0.1),
            "https://p/quota": pool_row("https://p/quota"),
        }
        rows = join(
            [
                label("https://a/earlier"),
                label("https://a/later"),
                label("https://a/release"),
                label("https://p/dropped"),
                label("https://p/quota"),
                label("https://nowhere/x"),
            ],
            [],
            cards=[earlier, later, release],
            pool=pool,
        )
        self.assertEqual(
            [(row["status"], row["detail"]) for row in rows],
            [
                (lab.OUTSIDE_WINDOW, "earlier"),
                (lab.OUTSIDE_WINDOW, "later"),
                (lab.NOT_IN_LENS, ""),
                (lab.BELOW_GATE, "judge_drop"),
                (lab.NOT_ADMITTED, ""),
                (lab.NOT_IN_POOL, ""),
            ],
        )
        self.assertEqual([row["rank"] for row in rows], [None] * 6)
        # An unserved story keeps a key of its own, so it stays in the recall denominator.
        self.assertEqual(len({row["key"] for row in rows}), 6)

    def test_two_labels_on_one_card_are_one_story_with_the_higher_grade(self):
        order = [card("https://a/1", also_covered=[{"source": "x", "url": "https://b/1"}])]
        rows = join([label("https://a/1", grade=1.0), label("https://b/1", grade=2.0)], order)
        self.assertEqual([(row["key"], row["grade"], row["labels"]) for row in rows], [("story:https://a/1", 2.0, 2)])

    def test_a_readmitted_story_joins_the_card_being_served(self):
        old = card("https://a/1", hours_ago=80)
        new = card("https://a/1", hours_ago=3)
        rows = join([label("https://a/1")], [new], cards=[old, new])
        self.assertEqual((rows[0]["status"], rows[0]["rank"]), (lab.SERVED, 1))

    def test_same_as_links_survive_the_join_as_one_group(self):
        order = [card("https://a/1"), card("https://a/2")]
        labels = [
            {"id": "story:https://a/1", "url": "https://a/1", "title": "", "grade": 2.0, "same_as": None},
            {"id": "story:https://a/2", "url": "https://a/2", "title": "", "grade": 1.0, "same_as": "story:https://a/1"},
        ]
        rows = join(labels, order)
        self.assertEqual({row["group"] for row in rows}, {"story:https://a/1"})
        self.assertEqual([row["via"] for row in rows], ["story_id", "story_id"])

    def test_join_summary_separates_lost_labels_from_stories_without_a_card(self):
        rows = join(
            [label("https://a/1"), label("https://p/quota"), label("https://nowhere/x")],
            [card("https://a/1")],
            pool={"https://p/quota": pool_row("https://p/quota")},
        )
        summary = lab.join_summary(rows)
        self.assertEqual((summary["stories"], summary["resolved"], summary["with_card"]), (3, 2, 1))
        self.assertEqual(summary["via"], {"none": 2, "url": 1})


class LabelFilesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        (self.dir / "input").mkdir()

    def write(self, rel: str, payload) -> Path:
        path = self.dir / rel
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def test_silver_labels_are_the_recap_articles_once_each(self):
        self.write(
            "2026-11-27.json",
            {
                "categories": [
                    {"articles": [{"url": "https://a/1", "title": "One", "source": "s"}, {"url": "https://a/2"}]},
                    {"articles": [{"url": "https://a/1/", "title": "One again"}, {"title": "No link"}]},
                ]
            },
        )
        labels = lab.silver_labels("2026-11-27", self.dir)
        self.assertEqual([(row["id"], row["grade"]) for row in labels], [("url:https://a/1", 1.0), ("url:https://a/2", 1.0)])
        self.assertEqual(lab.silver_labels("2026-11-28", self.dir), [])

    def test_a_day_is_scored_when_its_bundle_was_built(self):
        self.write("input/2026-11-27.json", {"generated_at": "2026-11-27T22:16:08+00:00"})
        self.write("2026-11-27.json", {"generated_at": "2026-11-27T22:40:00Z"})
        self.write("2026-11-28.json", {"generated_at": "2026-11-28T22:17:00Z"})
        self.assertEqual(lab.eval_time("2026-11-27", self.dir), datetime(2026, 11, 27, 22, 16, 8, tzinfo=timezone.utc))
        self.assertEqual(lab.eval_time("2026-11-28", self.dir), datetime(2026, 11, 28, 22, 17, tzinfo=timezone.utc))
        self.assertIsNone(lab.eval_time("2026-11-29", self.dir))

    def test_only_graded_entries_are_gold_labels(self):
        path = self.write(
            "daily-2026-11-27.json",
            {
                "stories": {
                    "story:a": {"grade": 2, "url": "https://a/1", "title": "A", "same_as": None},
                    "story:b": {"grade": 0, "url": "https://a/2", "title": "B"},
                    "story:c": {"grade": None, "url": "https://a/3", "title": "C"},
                }
            },
        )
        self.assertEqual([(row["id"], row["grade"]) for row in lab.gold_labels(path)], [("story:a", 2.0), ("story:b", 0.0)])
        self.assertEqual(lab.gold_labels(self.dir / "missing.json"), [])


class PacketSampleTest(unittest.TestCase):
    ORDER = [{"story_key": f"s{i}"} for i in range(1, 21)]

    @staticmethod
    def story(key: str, status: str) -> dict:
        return {"key": key, "grade": 1.0, "status": status}

    def test_the_sample_starts_at_the_top_twelve_boundary_and_outside_the_brief(self):
        stories = [self.story("s15", lab.SERVED), self.story("never", lab.NOT_ADMITTED)]
        picks = lab.packet_sample(self.ORDER, stories, per_day=6)
        self.assertEqual(
            picks,
            [
                ("s12", "boundary"),
                ("never", "recap_outside"),
                ("s1", "front"),
                ("s13", "boundary"),
                ("s15", "recap_outside"),
                ("s2", "front"),
            ],
        )

    def test_stories_two_rankings_seat_differently_come_first(self):
        other = [{"story_key": "s20"}] + self.ORDER[:11] + self.ORDER[12:19]
        picks = lab.packet_sample(self.ORDER, [], per_day=3, other_order=other)
        self.assertEqual(picks[0], ("s12", "variant"))
        self.assertEqual([stratum for _, stratum in picks], ["variant", "boundary", "front"])
        self.assertIn(("s20", "variant"), lab.packet_sample(self.ORDER, [], per_day=6, other_order=other))

    def test_a_variant_only_sample_is_every_story_the_two_rankings_seat_differently(self):
        other = [{"story_key": "s20"}, {"story_key": "s21"}] + self.ORDER[:10] + self.ORDER[12:19]
        picks = lab.packet_sample(self.ORDER, [], per_day=10, other_order=other, only=["variant"])
        self.assertEqual({stratum for _, stratum in picks}, {"variant"})
        self.assertEqual({key for key, _ in picks}, {"s11", "s12", "s20", "s21"})

    def test_stories_already_in_the_label_file_are_not_asked_again(self):
        picks = lab.packet_sample(self.ORDER, [], per_day=2, skip={"s12", "s1"})
        self.assertEqual(picks, [("s13", "boundary"), ("s2", "front")])

    def test_the_front_page_seat_rotates_and_the_cap_holds(self):
        first = lab.packet_sample(self.ORDER, [], per_day=4, rotate=0)
        third = lab.packet_sample(self.ORDER, [], per_day=4, rotate=2)
        self.assertEqual(len(first), 4)
        self.assertIn(("s1", "front"), first)
        self.assertIn(("s3", "front"), third)

    def test_an_over_cap_card_is_below_the_boundary_not_inside_it(self):
        order = [{"story_key": f"s{i}"} for i in range(1, 6)] + [{"story_key": "folded", "beyond_cap": True}]
        picks = lab.packet_sample(order, [], per_day=2)
        self.assertEqual(picks[0], ("s5", "boundary"))
        self.assertEqual(lab.packet_sample(order, [], per_day=4)[2], ("folded", "boundary"))


if __name__ == "__main__":
    unittest.main()
