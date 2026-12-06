"""Reader labels on their way to a Brief card: the pool row, the stamp, the utility and the source guard."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import yaml  # noqa: E402

import brief_ledger as bl  # noqa: E402
import judged_pool  # noqa: E402
import reader_rank  # noqa: E402

DAY = "2026-11-27"
EVE = "2026-11-26"
CFG = reader_rank.load_config()
LABELS = {"job": "proven", "distance": "core", "measured": 0.9, "actionable": 0.4}
READER = {**LABELS, "rubric": "reader-v1"}


def row(n: int, *, hour: int = 9, score: float | None = 0.8, published: str = f"{DAY}T06:00:00+00:00", **extra) -> dict:
    stamp = f"{DAY}T{hour:02d}:10:00+00:00"
    judged = {} if score is None else {"judge_score": score, "judge_verdict": "keep", "judge_category": "agent_engineering"}
    return {
        "title": f"Headline {n}",
        "url": f"https://example.com/{n}",
        "source": f"blog_{n}",
        "source_role": "practitioner",
        "type": "news",
        "published": published,
        "story_key": f"story:{n}",
        "judge_evidence_chars": 900,
        "first_seen_run": stamp,
        "last_seen_run": stamp,
        "runs_seen": 1,
        **judged,
        **extra,
    }


class LedgerCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write_pool(self, rows: list[dict], day: str = DAY, name: str = "pool") -> None:
        path = self.root / name / f"{day}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"date": day, "items": {r["url"]: r for r in rows}}), encoding="utf-8")

    def record(self, hour: int = 12, name: str = "pool", brief: str = "brief") -> dict:
        return bl.record_run(
            None, None, run_at=f"{DAY}T{hour:02d}:00:00+00:00", brief_dir=self.root / brief, pool_dir=self.root / name
        )

    def ledger_path(self, brief: str = "brief") -> Path:
        return self.root / brief / f"{DAY}.json"

    def cards(self, brief: str = "brief") -> dict[str, dict]:
        items = json.loads(self.ledger_path(brief).read_text(encoding="utf-8"))["items"]
        return {card["url"].rsplit("/", 1)[-1]: card for card in items.values()}


class PoolRowTest(unittest.TestCase):
    def test_the_pool_row_carries_the_labels_and_a_later_unlabelled_run_keeps_them(self):
        item = {"title": "Headline", "url": "https://example.com/1", "source": "blog", "judge_score": 0.8, "reader": READER}
        pool = judged_pool.merge_run({}, [item], [], f"{DAY}T09:10:00+00:00")
        self.assertEqual(pool["items"]["https://example.com/1"]["reader"], READER)
        again = {k: v for k, v in item.items() if k != "reader"}
        judged_pool.merge_run(pool, [again], [], f"{DAY}T10:10:00+00:00")
        self.assertEqual(pool["items"]["https://example.com/1"]["reader"], READER)


class StampTest(LedgerCase):
    def test_a_card_admitted_from_a_labelled_row_carries_the_labels_and_the_score(self):
        self.write_pool([row(1, reader=READER), row(2)])
        self.record()
        cards = self.cards()
        self.assertEqual(cards["1"]["reader"], READER)
        self.assertEqual(cards["1"]["reader_score"], reader_rank.card_fields(LABELS, 0.8, CFG)["reader_score"])
        self.assertNotIn("reader", cards["2"])
        self.assertNotIn("reader_score", cards["2"])

    def test_labels_that_arrive_after_admission_reach_the_card_on_the_next_run(self):
        self.write_pool([row(1)])
        self.record(hour=10)
        self.assertNotIn("reader", self.cards()["1"])
        self.write_pool([row(1, reader=READER)])
        diag = self.record(hour=11)
        self.assertTrue(diag["written"])
        self.assertEqual(self.cards()["1"]["reader"], READER)
        self.assertEqual(self.cards()["1"]["admitted_at"], f"{DAY}T10:00:00+00:00")

    def test_a_card_is_scored_once(self):
        self.write_pool([row(1, reader=READER)])
        self.record(hour=10)
        first = self.cards()["1"]
        self.write_pool([row(1, reader={**READER, "job": "noise"}, score=0.4)])
        self.record(hour=11)
        self.assertEqual(self.cards()["1"]["reader"], first["reader"])
        self.assertEqual(self.cards()["1"]["reader_score"], first["reader_score"])

    def test_a_card_judged_and_labelled_late_is_scored_with_its_judge_score(self):
        self.write_pool([row(1, score=None, judge_verdict="unjudged", edition_runs=1)])
        self.record(hour=10)
        self.assertIsNone(self.cards()["1"].get("judge_score"))
        self.write_pool([row(1, reader=READER, score=0.9)])
        self.record(hour=11)
        card = self.cards()["1"]
        self.assertEqual(card["judge_score"], 0.9)
        self.assertEqual(card["reader_score"], reader_rank.card_fields(LABELS, 0.9, CFG)["reader_score"])

    def test_labels_outside_the_rubric_leave_the_card_unlabelled(self):
        self.write_pool([row(1, reader={**READER, "job": "launched"}), row(2, reader={"job": "new"})])
        self.record()
        for card in self.cards().values():
            self.assertNotIn("reader", card)
            self.assertNotIn("reader_score", card)

    def test_a_story_that_reached_the_feed_long_after_publication_is_marked_stale(self):
        changed = {**READER, "job": "changed"}
        self.write_pool([row(1, reader=changed, published="2026-11-24T09:10:00+00:00"), row(2, reader=changed)])
        self.record()
        cards = self.cards()
        self.assertEqual(cards["1"]["reader"]["stale"], 0.5)
        self.assertNotIn("stale", cards["2"]["reader"])
        self.assertAlmostEqual(cards["1"]["reader_score"], cards["2"]["reader_score"] / 2, places=3)

    def test_the_lag_runs_to_the_first_sighting_not_to_the_admission(self):
        changed = {**READER, "job": "changed"}
        published = "2026-11-25T08:10:00+00:00"
        seen_yesterday = {**row(1, reader=changed, published=published), "first_seen_run": f"{EVE}T20:10:00+00:00"}
        self.write_pool([seen_yesterday], day=EVE)
        self.write_pool([row(1, hour=9, reader=changed, published=published)])
        self.record(hour=12)
        card = self.cards()["1"]
        self.assertEqual(card["admitted_at"], f"{DAY}T12:00:00+00:00")
        self.assertNotIn("stale", card["reader"])


class UtilityTest(LedgerCase):
    """A card's utility is its reader score; a release's is its tier."""

    def test_a_labelled_cards_utility_is_its_reader_score(self):
        self.write_pool([row(1, reader=READER)])
        self.record()
        card = self.cards()["1"]
        self.assertEqual(card["utility_basis"], "reader")
        self.assertEqual(card["utility"], reader_rank.card_fields(LABELS, 0.8, CFG)["reader_score"])
        self.assertEqual(card["utility"], card["reader_score"])
        self.assertEqual(card["score_at_first_seen"], card["reader_score"])
        self.assertNotIn("freshness_at_admission", card)

    def test_unlabelled_rows_are_admitted_after_labelled_ones_at_zero_in_first_sighting_order(self):
        self.write_pool([row(1, hour=9), row(2, hour=8), row(3, hour=10, reader=READER)])
        self.record()
        cards = self.cards()
        self.assertEqual([cards[n]["utility"] for n in ("1", "2")], [0.0, 0.0])
        self.assertEqual({cards[n]["utility_basis"] for n in ("1", "2")}, {"unlabelled"})
        self.assertEqual([cards[n]["admission_rank"] for n in ("3", "2", "1")], [1, 2, 3])

    def test_a_card_labelled_after_admission_takes_its_reader_score_as_utility(self):
        self.write_pool([row(1)])
        self.record(hour=10)
        self.assertEqual((self.cards()["1"]["utility"], self.cards()["1"]["utility_basis"]), (0.0, "unlabelled"))
        self.write_pool([row(1, reader=READER)])
        self.record(hour=11)
        card = self.cards()["1"]
        self.assertEqual(card["utility_basis"], "reader")
        self.assertEqual(card["utility"], card["reader_score"])
        self.assertEqual(card["score_at_first_seen"], card["reader_score"])
        self.assertGreater(card["utility"], 0)

    def test_a_scored_card_keeps_its_utility_when_its_labels_change(self):
        self.write_pool([row(1, reader=READER)])
        self.record(hour=10)
        first = self.cards()["1"]["utility"]
        self.write_pool([row(1, reader={**READER, "job": "noise"})])
        self.record(hour=11)
        self.assertEqual(self.cards()["1"]["utility"], first)

    def test_a_release_is_scored_by_its_tier_and_labels_never_move_it(self):
        def release(n: int, tier: str | None, **extra) -> dict:
            return row(n, type="release", source_role="release", release_tier=tier, **extra)

        self.write_pool([release(1, "major"), release(2, "minor"), release(3, None)])
        self.record(hour=10)
        cards = self.cards()
        self.assertEqual(
            [(cards[n]["utility"], cards[n]["utility_basis"]) for n in ("1", "2", "3")],
            [(1.55, "release:major"), (0.02, "release:minor"), (0.03, "release:unknown")],
        )
        self.write_pool([release(1, "major", reader=READER), release(2, "minor"), release(3, None)])
        self.record(hour=11)
        card = self.cards()["1"]
        self.assertEqual(card["reader"], READER)
        self.assertEqual((card["utility"], card["utility_basis"]), (1.55, "release:major"))

    def test_admission_does_not_fail_when_the_reader_config_cannot_be_read(self):
        self.write_pool([row(1, reader=READER), row(2)])
        with patch.object(reader_rank, "load_config", side_effect=ValueError("broken rubric")):
            diag = self.record()
        self.assertTrue(diag["written"])
        cards = self.cards()
        self.assertEqual({card["utility_basis"] for card in cards.values()}, {"unlabelled"})
        self.assertEqual({card["utility"] for card in cards.values()}, {0.0})
        self.assertNotIn("reader", cards["1"])


class VouchTest(LedgerCase):
    """A story from an open route counts at the unvouched factor until something outside picks it up."""

    def hn(self, n: int, **extra) -> dict:
        return row(n, source="hackernews_ai", source_role="community", **extra)

    def test_a_new_community_card_is_admitted_at_the_unvouched_score(self):
        self.write_pool([self.hn(1, reader=READER), row(2, reader=READER)])
        self.record()
        cards = self.cards()
        unvouched = reader_rank.vouch_factor({"source_role": "community"}, CFG)
        self.assertLess(unvouched, 1.0)
        self.assertEqual(cards["1"]["reader"]["vouch"], unvouched)
        self.assertEqual(cards["1"]["reader_score"], reader_rank.card_fields(LABELS, 0.8, CFG, vouch=unvouched)["reader_score"])
        self.assertEqual(cards["1"]["utility"], cards["1"]["reader_score"])
        self.assertNotIn("vouch", cards["2"]["reader"])
        self.assertEqual(cards["2"]["reader_score"], reader_rank.card_fields(LABELS, 0.8, CFG)["reader_score"])

    def test_a_community_card_on_a_known_publishers_site_is_admitted_at_full_score(self):
        publisher = CFG["score"]["vouch"]["publishers"][0]
        self.write_pool([self.hn(1, reader=READER, url=f"https://www.{publisher}/news/report")])
        self.record()
        card = next(iter(self.cards().values()))
        self.assertNotIn("vouch", card["reader"])
        self.assertEqual(card["reader_score"], reader_rank.card_fields(LABELS, 0.8, CFG)["reader_score"])

    def test_the_role_comes_from_the_source_when_the_row_has_none(self):
        self.write_pool([{**self.hn(1, reader=READER), "source_role": ""}])
        self.record()
        card = self.cards()["1"]
        self.assertEqual(card["source_role"], "community")
        self.assertIn("vouch", card["reader"])

    def test_a_card_whose_traction_reached_a_threshold_before_its_labels_is_not_discounted(self):
        self.write_pool([self.hn(1), self.hn(2)])
        self.record(hour=10)
        payload = json.loads(self.ledger_path().read_text(encoding="utf-8"))
        threshold = CFG["score"]["vouch"]["signals"]["hn_points"]
        for card in payload["items"].values():
            card["traction"] = {"hn_points": threshold if card["url"].endswith("/1") else threshold - 1}
        self.ledger_path().write_text(json.dumps(payload), encoding="utf-8")
        self.write_pool([self.hn(1, reader=READER), self.hn(2, reader=READER)])
        self.record(hour=11)
        cards = self.cards()
        self.assertNotIn("vouch", cards["1"]["reader"])
        self.assertEqual(cards["1"]["utility"], reader_rank.card_fields(LABELS, 0.8, CFG)["reader_score"])
        self.assertIn("vouch", cards["2"]["reader"])
        self.assertLess(cards["2"]["utility"], cards["1"]["utility"])

    def test_a_release_from_an_open_route_keeps_its_tier_utility(self):
        self.write_pool([row(1, type="release", source_role="research", release_tier="major", reader=READER)])
        self.record()
        card = self.cards()["1"]
        self.assertEqual((card["utility"], card["utility_basis"]), (1.55, "release:major"))
        self.assertNotIn("reader_score", card)


class SourceQuotaTest(LedgerCase):
    """The six-hour source guard holds unproven stories only."""

    def hn(self, n: int, job: str | None, hour: int) -> dict:
        reader = {"reader": {**READER, "job": job}} if job else {}
        return row(n, hour=hour, source="hackernews_ai", source_role="community", **reader)

    def test_a_proven_story_past_the_fifth_is_admitted_while_a_new_one_is_held(self):
        first = [self.hn(n, "new", 8) for n in range(1, 6)]
        self.write_pool(first)
        self.record(hour=9)
        self.assertEqual(len(self.cards()), 5)
        self.write_pool(first + [self.hn(6, "proven", 10), self.hn(7, "new", 10), self.hn(8, None, 10)])
        diag = self.record(hour=11)
        cards = self.cards()
        self.assertIn("6", cards)
        self.assertNotIn("7", cards)
        self.assertNotIn("8", cards)
        self.assertEqual(diag["source_quota_exempted"], 1)
        self.assertEqual(diag["rejected_quota_jobs"], {"source_quota:new": 1, "source_quota:unlabelled": 1})

    def test_changed_and_proven_cards_do_not_count_toward_a_sources_six_hours(self):
        first = [self.hn(n, ("changed", "proven")[n % 2], 8) for n in range(1, 7)]
        self.write_pool(first)
        self.record(hour=9)
        self.write_pool(first + [self.hn(7, "new", 10)])
        diag = self.record(hour=11)
        self.assertEqual(len(self.cards()), 7)
        self.assertEqual(diag["rejected_quota_jobs"], {})

    def test_the_days_exempted_count_sums_every_run(self):
        self.write_pool([self.hn(n, "new", 8) for n in range(1, 6)] + [self.hn(6, "proven", 8)])
        self.record(hour=9)
        rows = [self.hn(n, "new", 8) for n in range(1, 6)] + [self.hn(6, "proven", 8), self.hn(7, "changed", 10)]
        self.write_pool(rows)
        diag = self.record(hour=11)
        # The proven story was admitted first on the first run, so only the
        # changed one met five same-source cards.
        self.assertEqual(diag["source_quota_exempted"], 1)
        self.write_pool(rows + [self.hn(8, "proven", 11)])
        self.assertEqual(self.record(hour=12)["source_quota_exempted"], 2)


class RoleCapTest(LedgerCase):
    """The role caps hold unproven stories only, like the source guard."""

    def config(self, cap: int) -> Path:
        cfg = bl.load_config()
        cfg["quotas"]["roles"]["practitioner"] = cap
        path = self.root / "brief.yaml"
        path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
        return path

    def record_capped(self, cap: int, hour: int = 12) -> dict:
        return bl.record_run(
            None, None, run_at=f"{DAY}T{hour:02d}:00:00+00:00", brief_dir=self.root / "brief",
            pool_dir=self.root / "pool", config_path=self.config(cap),
        )

    def story(self, n: int, job: str | None) -> dict:
        return row(n, **({"reader": {**READER, "job": job}} if job else {}))

    def test_a_proven_story_passes_a_full_role_cap_and_a_new_one_is_held(self):
        self.write_pool([self.story(1, "new"), self.story(2, "new"), self.story(3, "proven"), self.story(4, "new"), self.story(5, None)])
        diag = self.record_capped(2)
        self.assertEqual(sorted(self.cards()), ["1", "2", "3"])
        self.assertEqual(diag["rejected_quota_jobs"], {"role_quota:new": 1, "role_quota:unlabelled": 1})

    def test_changed_and_proven_cards_do_not_fill_a_role_cap(self):
        self.write_pool([self.story(1, "changed"), self.story(2, "proven"), self.story(3, "proven"), self.story(4, "new"), self.story(5, "new")])
        diag = self.record_capped(2)
        self.assertEqual(len(self.cards()), 5)
        self.assertEqual(diag["rejected_quota_jobs"], {})
        # The third changed or proven story met a cap that counting every card would have closed.
        self.assertEqual(diag["role_quota_exempted"], 1)


class LateLabelTest(LedgerCase):
    def hn(self, n: int, job: str | None, hour: int) -> dict:
        reader = {"reader": {**READER, "job": job}} if job else {}
        return row(n, hour=hour, source="hackernews_ai", source_role="community", **reader)

    def test_cards_that_just_became_proven_free_their_source_in_the_same_run(self):
        first = [self.hn(n, None, 8) for n in range(1, 6)]
        self.write_pool(first)
        self.record(hour=9)
        self.write_pool([self.hn(n, "proven", 8) for n in range(1, 6)] + [self.hn(6, None, 10)])
        self.record(hour=11)
        self.assertIn("6", self.cards())

    def test_a_card_labelled_under_the_old_utility_takes_its_reader_score(self):
        self.write_pool([row(1, reader=READER)])
        self.record(hour=9)
        path = self.ledger_path()
        payload = json.loads(path.read_text(encoding="utf-8"))
        card = next(iter(payload["items"].values()))
        score = card["reader_score"]
        card.update(utility=1.42, score_at_first_seen=1.42, utility_basis="judge")
        path.write_text(json.dumps(payload), encoding="utf-8")
        self.record(hour=10)
        card = self.cards()["1"]
        self.assertEqual((card["utility"], card["score_at_first_seen"], card["utility_basis"]), (score, score, "reader"))

    def test_a_card_admitted_before_midnight_takes_labels_that_arrive_after_it(self):
        self.write_pool([row(1)])
        self.record(hour=23)
        self.assertEqual(self.cards()["1"]["utility_basis"], "unlabelled")
        next_day = (date.fromisoformat(DAY) + timedelta(days=1)).isoformat()
        late = {**row(1, reader=READER), "first_seen_run": f"{next_day}T00:10:00+00:00", "last_seen_run": f"{next_day}T00:10:00+00:00"}
        self.write_pool([late], day=next_day)
        diag = bl.record_run(None, None, run_at=f"{next_day}T00:20:00+00:00", brief_dir=self.root / "brief", pool_dir=self.root / "pool")
        self.assertEqual(diag["stamped_previous_day"], 1)
        card = self.cards()["1"]
        self.assertEqual(card["reader"]["job"], READER["job"])
        self.assertEqual((card["utility"], card["utility_basis"]), (card["reader_score"], "reader"))

    def test_a_card_admitted_unjudged_before_midnight_takes_the_judgment_that_arrives_after_it(self):
        # A judge outage that spans midnight: the same card judged the same day
        # is scored with its judge score (test_a_card_judged_and_labelled_late...).
        self.write_pool([row(1, score=None, judge_verdict="unjudged", edition_runs=1)])
        self.record(hour=23)
        self.assertIsNone(self.cards()["1"].get("judge_score"))
        next_day = (date.fromisoformat(DAY) + timedelta(days=1)).isoformat()
        late = {
            **row(1, reader=READER, score=0.2), "judge_verdict": "drop",
            "first_seen_run": f"{next_day}T00:10:00+00:00", "last_seen_run": f"{next_day}T00:10:00+00:00",
        }
        self.write_pool([late], day=next_day)
        bl.record_run(None, None, run_at=f"{next_day}T00:20:00+00:00", brief_dir=self.root / "brief", pool_dir=self.root / "pool")
        card = self.cards()["1"]
        self.assertEqual((card["judge_score"], card["judge_verdict"]), (0.2, "drop"))
        self.assertEqual(card["reader_score"], reader_rank.card_fields(LABELS, 0.2, CFG)["reader_score"])


if __name__ == "__main__":
    unittest.main()
