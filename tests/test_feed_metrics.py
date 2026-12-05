"""Served Brief replay metrics: window, coverage, stability, rank scorecard, ship gates."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import feed_metrics as fm  # noqa: E402

AT = datetime(2026, 10, 27, 12, 0, tzinfo=timezone.utc)


def item(url: str, *, source="hn", role="community", utility=1.0, admitted_hours_ago=1, **extra):
    return {
        "story_key": f"story:{url}",
        "url": url,
        "title": url,
        "source": source,
        "source_role": role,
        "type": "news",
        "published": (AT - timedelta(hours=admitted_hours_ago + 2)).isoformat(),
        "admitted_at": (AT - timedelta(hours=admitted_hours_ago)).isoformat(),
        "first_seen": (AT - timedelta(hours=admitted_hours_ago)).isoformat(),
        "utility": utility,
        **extra,
    }


class FeedMetricsTest(unittest.TestCase):
    def test_jaccard_and_rank_displacement(self):
        self.assertEqual(fm.jaccard(["a", "b", "c"], ["b", "c", "d"]), 0.5)
        self.assertEqual(fm.jaccard([], []), 1.0)
        self.assertEqual(fm.jaccard(["a"], []), 0.0)
        self.assertEqual(fm.rank_displacement(["a", "b", "c"], ["c", "b", "a"]), 1.33)
        self.assertIsNone(fm.rank_displacement(["a"], ["b"]))

    def test_active_window_keeps_latest_admission_and_expires(self):
        old = item("https://a/old", admitted_hours_ago=30)
        new = item("https://a/old", admitted_hours_ago=2, utility=2)
        other = item("https://a/other", admitted_hours_ago=1)
        window = fm.active_window([old, new, other], AT)
        self.assertEqual([row["utility"] for row in window], [2, 1])
        self.assertEqual(len(window), 2)
        self.assertEqual(window[0]["admitted_at"], new["admitted_at"])

    def test_day_summary_counts_keep_coverage(self):
        pool = {
            "https://a/1": {"story_key": "story:https://a/1", "first_seen_run": "2026-10-27T09:00:00+00:00", "judge_verdict": "keep"},
            "https://a/2": {"story_key": "story:https://a/2", "first_seen_run": "2026-10-27T09:00:00+00:00", "judge_verdict": "keep"},
            "https://a/3": {"story_key": "story:https://a/3", "first_seen_run": "2026-10-27T09:00:00+00:00", "judge_verdict": "drop"},
            "https://a/old": {"story_key": "story:https://a/old", "first_seen_run": "2026-10-26T09:00:00+00:00", "judge_verdict": "keep"},
        }
        ledger = {
            "date": "2026-10-27",
            "diagnostics": {
                "rejected_gate": {"off_topic": 1},
                "rejected_quota": {"source_quota": 2},
                "prior_story": 1,
            },
            "items": [
                item("https://a/1", admitted_hours_ago=1),
                item("https://a/release", admitted_hours_ago=2, type="release", judge_verdict="drop"),
            ],
        }
        summary = fm.day_summary("2026-10-27", ledger, pool)
        self.assertEqual(summary["admitted"], 2)
        self.assertEqual(summary["keeps_total"], 2)
        self.assertEqual(summary["keeps_admitted"], 1)
        self.assertEqual(summary["keeps_admission_rate"], 0.5)
        self.assertEqual(summary["rejected_quota"], {"source_quota": 2})
        self.assertEqual(summary["prior_story"], 1)
        self.assertEqual((summary["source_quota_exempted"], summary["rejected_quota_jobs"]), (0, {}))
        ledger["diagnostics"].update(source_quota_exempted=3, rejected_quota_jobs={"source_quota:new": 2})
        summary = fm.day_summary("2026-10-27", ledger, pool)
        self.assertEqual((summary["source_quota_exempted"], summary["rejected_quota_jobs"]), (3, {"source_quota:new": 2}))

    def test_stability_reports_no_unexpected_removals(self):
        entries = [
            item("https://a/1", utility=5, admitted_hours_ago=2),
            item("https://a/2", utility=4, admitted_hours_ago=1),
            item("https://a/old", utility=9, admitted_hours_ago=30),
        ]
        times = [AT - timedelta(hours=1), AT]
        block = fm.stability([(at, fm.active_window(entries, at)) for at in times])
        self.assertEqual(block["pairs"], 1)
        self.assertEqual(block["unexpected_removals"], 0)
        self.assertEqual(block["expired_total"], 0)
        self.assertEqual(block["rated_pairs"], 0)  # too few visible items to rate

    def test_stability_counts_a_story_that_leaves_inside_its_window(self):
        kept = item("https://a/kept", admitted_hours_ago=3)
        evicted = item("https://a/evicted", admitted_hours_ago=2)
        aged = item("https://a/aged", admitted_hours_ago=23.5)
        block = fm.stability([(AT, [kept, evicted, aged]), (AT + timedelta(hours=1), [kept])])
        self.assertEqual(block["unexpected_removals"], 1)
        self.assertEqual(block["expired_total"], 1)


def card(key: str, seat: str = "fill") -> dict:
    return {"story_key": key, "reader_seat": seat, "reader_score": 0.5}


def story(key: str, grade: float = 1.0, status: str = "served", **extra) -> dict:
    return {"key": key, "grade": grade, "status": status, **extra}


class RankScorecardTest(unittest.TestCase):
    ORDER = [card(f"s{i}") for i in range(1, 15)]

    def test_recall_counts_labeled_stories_in_the_seats_a_reader_sees(self):
        stories = [story("s2"), story("s9"), story("s13"), story("gone", status="not_admitted")]
        row = fm.rank_day(self.ORDER, stories)
        self.assertEqual((row["hits_at_5"], row["hits_at_12"], row["labeled"]), (1, 2, 4))
        self.assertEqual((row["recall_at_5"], row["recall_at_12"]), (0.25, 0.5))
        self.assertEqual(row["reachable"], 3)
        self.assertEqual(row["ceiling_at_12"], 0.75)
        self.assertEqual(
            row["placement"], {"below_top_12": 1, "not_admitted": 1, "top_12": 1, "top_5": 1}
        )

    def test_the_seats_are_the_first_cards_of_the_order_whatever_their_reader_seat(self):
        order = [card(f"s{i}") for i in range(1, 11)] + [card("ranked", "ranked"), card("late", "unlabelled"), card("s13")]
        row = fm.rank_day(order, [story("late"), story("s13")])
        self.assertEqual(fm.visible_top(order, 12), [f"s{i}" for i in range(1, 11)] + ["ranked", "late"])
        self.assertEqual((row["hits_at_12"], row["reachable"], row["served"]), (1, 2, 13))
        self.assertEqual(row["placement"], {"below_top_12": 1, "top_12": 1})

    def test_ndcg_rewards_labeled_stories_higher_and_charges_for_unserved_ones(self):
        top = fm.rank_day(self.ORDER, [story("s1"), story("s2")])
        low = fm.rank_day(self.ORDER, [story("s13"), story("s14")])
        missing = fm.rank_day(self.ORDER, [story("s1"), story("gone", status="not_admitted")])
        self.assertEqual(top["ndcg"], 1.0)
        self.assertLess(low["ndcg"], top["ndcg"])
        self.assertLess(missing["ndcg"], 1.0)

    def test_gold_grades_split_must_reads_and_ignore_zero_grades(self):
        row = fm.rank_day(self.ORDER, [story("s1", 2.0), story("s14", 2.0), story("s3", 1.0), story("s4", 0.0)])
        self.assertEqual((row["labeled"], row["must"]), (3, 2))
        self.assertEqual(row["must_recall_at_12"], 0.5)
        self.assertEqual(row["drops_in_top"], 1)
        self.assertEqual(row["unlabeled_in_top"], 9)

    def test_pooling_sums_hits_before_dividing(self):
        small = fm.rank_day(self.ORDER, [story("s1"), story("s14")])
        large = fm.rank_day(self.ORDER, [story(f"x{i}", status="not_admitted") for i in range(8)])
        pooled = fm.pool_rank_days([small, large, fm.rank_day(self.ORDER, [])])
        self.assertEqual((pooled["days"], pooled["labeled"], pooled["hits_at_12"]), (2, 10, 1))
        self.assertEqual(pooled["recall_at_12"], 0.1)


class ShipGatesTest(unittest.TestCase):
    STABLE = {"pairs": 20, "unexpected_removals": 0, "top10_jaccard_mean": 0.88}

    @staticmethod
    def days(*hits: int) -> dict:
        return {
            f"2026-11-{25 + index}": {
                "labeled": 10,
                "reachable": 10,
                "hits_at_5": 0,
                "hits_at_12": count,
                "recall_at_5": 0.0,
                "recall_at_12": count / 10,
                "ndcg": 0.5,
                "ceiling_at_12": 1.0,
                "chance_at_12": 0.3,
            }
            for index, count in enumerate(hits)
        }

    def passed(self, baseline, variant, stability=None) -> list[bool]:
        return [gate["pass"] for gate in fm.ship_gates(baseline, variant, self.STABLE if stability is None else stability)]

    def test_a_better_variant_on_most_days_passes_all_four(self):
        self.assertEqual(self.passed(self.days(3, 3, 3), self.days(5, 3, 2)), [True, True, True, True])

    def test_equal_pooled_recall_fails_gate_one(self):
        self.assertEqual(self.passed(self.days(3, 3, 3), self.days(4, 3, 2))[0], False)

    def test_a_gain_from_one_day_fails_gate_two(self):
        self.assertEqual(self.passed(self.days(3, 3, 3), self.days(9, 2, 2))[:2], [True, False])

    def test_a_removal_or_a_restless_top_ten_fails(self):
        unstable = {"pairs": 20, "unexpected_removals": 1, "top10_jaccard_mean": 0.79}
        self.assertEqual(self.passed(self.days(3, 3, 3), self.days(5, 3, 3), unstable)[2:], [False, False])

    def test_nothing_to_compare_fails(self):
        self.assertEqual(self.passed({}, {}, {}), [False, False, False, False])

    def test_only_days_both_runs_scored_are_compared(self):
        variant = {**self.days(4), "2026-12-09": self.days(0)["2026-11-25"]}
        gates = fm.ship_gates(self.days(3, 9), variant, self.STABLE)
        self.assertEqual((gates[0]["baseline"], gates[0]["variant"]), (0.3, 0.4))


class RandomOrderNullTest(unittest.TestCase):
    DAYS = [([f"s{i}" for i in range(30)], {"s1", "s2", "s3", "s4", "x"}, 2)] * 6

    def test_the_same_inputs_give_the_same_band(self):
        self.assertEqual(fm.random_order_null(self.DAYS), fm.random_order_null(self.DAYS))

    def test_a_random_order_scores_the_share_of_seats_it_fills(self):
        null = fm.random_order_null(self.DAYS)
        # 12 of 30 seats, 4 of 5 labeled stories reachable: 12/30 * 4/5 = 0.32.
        self.assertAlmostEqual(null["recall_mean"], 0.32, delta=0.01)
        self.assertLess(null["recall_p05"], null["recall_mean"])
        self.assertGreater(null["false_pass_rate"], 0.0)

    def test_nothing_beats_a_baseline_that_holds_every_reachable_story(self):
        days = [(["a", "b"], {"a", "b"}, 2)]
        self.assertEqual(fm.random_order_null(days)["false_pass_rate"], 0.0)


if __name__ == "__main__":
    unittest.main()
