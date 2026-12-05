"""scripts/feed_replay.py: which days are scored, the rank scorecard end to end, the grading packet."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "pipeline"))

import brief_labels  # noqa: E402
import brief_ledger  # noqa: E402
import brief_replay  # noqa: E402
import deck_replay  # noqa: E402
import feed_replay as fr  # noqa: E402

DAY = "2026-11-27"


def write(path: Path, payload) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def ledger_card(n: int, *, day: str = DAY, hour: int = 9) -> dict:
    stamp = f"{day}T{hour:02d}:00:00+00:00"
    return {
        "story_key": f"story:{n}",
        "url": f"https://a/{n}",
        "title": f"Headline number {n} about agents",
        "source": f"source_{n}",
        "type": "news",
        "published": stamp,
        "admitted_at": stamp,
        "first_seen": stamp,
        "utility": 20.0 - n,
        "judge_score": 0.8,
        "judge_category": "agent_engineering",
        "summary_1line": f"Summary {n}",
    }


def fake_served_orders(jobs):
    """The order script's output shape over the jobs' ledgers: the window's non-release cards
    by utility, each with its reader seat and score. None when no ledger holds the window's start."""
    orders = []
    for at, brief_dir in jobs:
        start = at - timedelta(hours=24)
        if not (Path(brief_dir) / f"{start.date().isoformat()}.json").exists():
            orders.append(None)
            continue
        cards = [
            card
            for path in sorted(Path(brief_dir).glob("*.json"))
            for card in json.loads(path.read_text())["items"].values()
            if card.get("type") != "release" and start < brief_ledger.parse_ts(card["admitted_at"]) <= at
        ]
        cards.sort(key=lambda card: (-card["utility"], card["admitted_at"]))
        orders.append([{**card, "reader_seat": "unlabelled", "reader_score": None} for card in cards])
    return orders


class Fixture(unittest.TestCase):
    def setUp(self):
        served = patch.object(brief_replay, "served_orders", fake_served_orders)
        served.start()
        self.addCleanup(served.stop)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.brief, self.daily, self.labels = self.tmp / "brief", self.tmp / "daily", self.tmp / "labels"
        self.pool, self.processed = self.tmp / "pool", self.tmp / "processed"
        yesterday = ledger_card(99, day="2026-11-26", hour=8)
        write(self.brief / "2026-11-26.json", {"date": "2026-11-26", "items": {yesterday["story_key"]: yesterday}})
        cards = [ledger_card(n) for n in range(1, 15)]
        write(self.brief / f"{DAY}.json", {"date": DAY, "items": {c["story_key"]: c for c in cards}})
        write(self.daily / "input" / f"{DAY}.json", {"generated_at": f"{DAY}T22:15:00+00:00"})
        write(
            self.daily / f"{DAY}.json",
            {
                "categories": [
                    {
                        "articles": [
                            {"url": "https://a/1", "title": "Recap of one", "source": "source_1"},
                            {"url": "https://a/13", "title": "Recap of thirteen", "source": "source_13"},
                            {"url": "https://q/held-back", "title": "Recap of a story with no card", "source": "hn"},
                        ]
                    }
                ]
            },
        )
        write(
            self.pool / f"{DAY}.json",
            {
                "items": {
                    "https://q/held-back": {
                        "url": "https://q/held-back",
                        "story_key": "story:held-back",
                        "judge_score": 0.9,
                        "judge_verdict": "keep",
                        "judge_evidence_chars": 900,
                    }
                }
            },
        )
        write(
            self.processed / "runs_index.json",
            [{"run_at": f"{DAY}T{hour}:00:00+00:00"} for hour in (20, 21, 22)],
        )

    def scorecard(self) -> dict:
        return fr.rank_scorecard(
            self.brief,
            brief_ledger.load_config(),
            warmup=0,
            pool_dir=self.pool,
            daily_dir=self.daily,
            labels_dir=self.labels,
            processed_dir=self.processed,
        )


class RankScorecardTest(Fixture):
    def test_a_day_is_scored_against_its_recap_at_the_bundle_time(self):
        report = self.scorecard()
        self.assertEqual([row["date"] for row in report["days"]], [DAY])
        row = report["days"][0]
        self.assertEqual(row["at"], f"{DAY}T22:15:00+00:00")
        self.assertEqual(row["top"], [f"story:{n}" for n in range(1, 13)])
        self.assertEqual(row["top_seats"], {"unlabelled": 12})
        self.assertEqual(row["order"][0], {"key": "story:1", "seat": "unlabelled"})
        silver = row["silver"]
        self.assertEqual((silver["labeled"], silver["hits_at_5"], silver["hits_at_12"]), (3, 1, 1))
        self.assertEqual(silver["placement"], {"below_top_12": 1, "not_admitted": 1, "top_5": 1})
        self.assertEqual((silver["join"]["join_rate"], silver["join"]["with_card"]), (1.0, 2))
        self.assertEqual(report["pooled"]["silver"]["before_split"]["recall_at_12"], 0.3333)
        self.assertEqual(report["pooled"]["silver"]["from_split"]["days"], 0)
        self.assertEqual(row["gold"]["labeled"], 0)

    def test_owner_grades_are_scored_once_a_label_file_covers_the_day(self):
        write(
            self.labels / f"daily-{DAY}.json",
            {
                "stories": {
                    "story:2": {"grade": 2, "url": "https://a/2", "title": "Two"},
                    "story:14": {"grade": 1, "url": "https://a/14", "title": "Fourteen"},
                    "story:1": {"grade": 0, "url": "https://a/1", "title": "One"},
                    "story:3": {"grade": None, "url": "https://a/3", "title": "Three"},
                }
            },
        )
        gold = self.scorecard()["days"][0]["gold"]
        self.assertEqual((gold["labeled"], gold["must"], gold["hits_at_12"]), (2, 1, 1))
        self.assertEqual((gold["must_recall_at_5"], gold["drops_in_top"]), (1.0, 1))

    def test_stability_covers_the_runs_of_the_scored_window(self):
        stability = self.scorecard()["stability"]
        self.assertEqual((stability["pairs"], stability["unexpected_removals"]), (2, 0))
        self.assertEqual(stability["top10_jaccard_mean"], 1.0)

    def test_the_first_days_of_a_replay_are_warm_up(self):
        days = ["2026-11-24", "2026-11-25", "2026-11-26", DAY]
        for day in days:
            write(self.daily / "input" / f"{day}.json", {"generated_at": f"{day}T22:15:00+00:00"})
        # With three warm-up days the window may start on the fourth day's
        # midnight at the earliest, and the 27th's starts at 22:15 on the 26th.
        self.assertEqual(list(fr.scorable_days(days, warmup=3, daily_dir=self.daily)), [])
        self.assertEqual(list(fr.scorable_days(days, warmup=2, daily_dir=self.daily)), [DAY])
        self.assertEqual(list(fr.scorable_days(days + ["2026-11-28"], warmup=0, daily_dir=self.daily)), days[1:])

    def test_the_report_says_per_day_how_many_cards_the_source_guard_let_through(self):
        summary = {
            "date": DAY,
            "items": 41,
            "admitted": 3,
            "source_quota_exempted": 6,
            "role_quota_exempted": 4,
            "rejected_quota_jobs": {"source_quota:new": 7, "role_quota:new": 2},
        }
        report = {"name": "baseline", "overrides": {}, "admission": [fr.admission_row(summary)], **self.scorecard()}
        self.assertEqual(
            report["admission"],
            [{
                "date": DAY,
                "admitted": 41,
                "source_quota_exempted": 6,
                "role_quota_exempted": 4,
                "rejected_quota_jobs": summary["rejected_quota_jobs"],
            }],
        )
        self.assertIn(
            f'feed_rank_admission date={DAY} admitted=41 source_quota_exempted=6 role_quota_exempted=4 '
            'rejected_quota_jobs={"role_quota:new": 2, "source_quota:new": 7}',
            fr.rank_lines(report),
        )
        self.assertIn(f"| {DAY} | 41 | 6 | 4 | source_quota:new:7, role_quota:new:2 |", fr.rank_markdown(report))

    def test_periods_split_on_the_day_recaps_stopped_being_independent(self):
        self.assertTrue(fr.in_period("2026-12-02", "before_split", "2026-12-03"))
        self.assertFalse(fr.in_period("2026-12-03", "before_split", "2026-12-03"))
        self.assertTrue(fr.in_period("2026-12-03", "from_split", "2026-12-03"))
        self.assertTrue(fr.in_period("2026-12-03", "all", "2026-12-03"))


class PacketTest(Fixture):
    def packet(self, **kwargs) -> dict:
        report = {"days": self.scorecard()["days"]}
        cards = {f"story:{n}": ledger_card(n) for n in range(1, 15)}
        rows = fr.write_packet(report, cards, days=7, per_day=4, labels_dir=self.labels, **kwargs)
        return rows[0]

    def stories(self) -> dict:
        return json.loads((self.labels / f"daily-{DAY}.json").read_text())["stories"]

    def test_the_packet_is_a_deck_replay_label_file_with_nothing_graded(self):
        row = self.packet()
        self.assertEqual((row["added"], row["pending"]), (4, 4))
        data = json.loads((self.labels / f"daily-{DAY}.json").read_text())
        self.assertEqual((data["deck"], data["window"], data["guide"]), ("daily", DAY, deck_replay.GUIDE))
        stories = data["stories"]
        self.assertEqual(
            {key: entry["picked_by"] for key, entry in stories.items()},
            {
                "story:12": "boundary",
                "story:held-back": "recap_outside",
                "story:13": "boundary",
                f"story:{date.fromisoformat(DAY).toordinal() % 5 + 1}": "front",
            },
        )
        self.assertEqual({entry["grade"] for entry in stories.values()}, {None})
        self.assertEqual(stories["story:12"]["title"], "Headline number 12 about agents")
        self.assertEqual(stories["story:held-back"]["url"], "https://q/held-back")
        with tempfile.TemporaryDirectory() as tmp, patch.object(deck_replay, "LABELS_DIR", Path(tmp)):
            result = {
                "label": DAY,
                "published_ids": ["x"],
                "selected_ids": [],
                "_stories": {"x": {"title": "X", "url": "https://x"}},
            }
            path, _, _ = deck_replay.write_packet("daily", result, set())
            deck_entry = json.loads(path.read_text())["stories"]["x"]
        self.assertEqual(set(stories["story:12"]), set(deck_entry))

    def test_a_second_packet_adds_new_stories_and_keeps_the_owners_grades(self):
        self.packet()
        path = self.labels / f"daily-{DAY}.json"
        data = json.loads(path.read_text())
        data["stories"]["story:12"]["grade"] = 2
        data["stories"]["story:12"]["note"] = "the one"
        path.write_text(json.dumps(data))
        row = self.packet()
        stories = self.stories()
        self.assertEqual((stories["story:12"]["grade"], stories["story:12"]["note"]), (2, "the one"))
        self.assertEqual((row["added"], len(stories), row["pending"]), (4, 8, 7))
        graded = brief_labels.gold_labels(path)
        self.assertEqual([(g["id"], g["grade"]) for g in graded], [("story:12", 2.0)])


if __name__ == "__main__":
    unittest.main()
