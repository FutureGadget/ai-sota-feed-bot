"""Reader labels on their way to a Brief card: the pool row, the ledger stamp, and the served order."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import brief_ledger as bl  # noqa: E402
import brief_replay  # noqa: E402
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


class UnchangedTest(LedgerCase):
    """Labels add two fields to a card and move nothing."""

    def rows(self, labelled: bool) -> list[dict]:
        jobs = ("changed", "proven", "new", "noise")
        out = []
        for n in range(1, 9):
            reader = {**READER, "job": jobs[n % 4], "actionable": n / 10} if labelled and n != 5 else None
            out.append(row(n, hour=8 + n % 3, score=0.5 + n / 20, **({"reader": reader} if reader else {})))
        return out

    def build(self, labelled: bool) -> str:
        name = "labelled" if labelled else "plain"
        self.write_pool(self.rows(labelled), name=f"pool-{name}")
        self.record(name=f"pool-{name}", brief=f"brief-{name}")
        return f"brief-{name}"

    def test_without_labels_no_card_gains_a_reader_field(self):
        cards = self.cards(self.build(labelled=False))
        self.assertEqual(len(cards), 8)
        self.assertFalse([c for c in cards.values() if "reader" in c or "reader_score" in c])

    def test_the_ledger_is_the_same_file_once_the_reader_fields_are_taken_out(self):
        plain, labelled = self.build(labelled=False), self.build(labelled=True)
        payload = json.loads(self.ledger_path(labelled).read_text(encoding="utf-8"))
        self.assertEqual(sum(1 for card in payload["items"].values() if "reader" in card), 7)
        for card in payload["items"].values():
            card.pop("reader", None)
            card.pop("reader_score", None)
        self.assertEqual(
            json.dumps(payload, ensure_ascii=False, sort_keys=True),
            json.dumps(json.loads(self.ledger_path(plain).read_text(encoding="utf-8")), ensure_ascii=False, sort_keys=True),
        )

    def test_the_feed_handler_serves_the_same_order_with_and_without_labels(self):
        plain, labelled = self.build(labelled=False), self.build(labelled=True)
        for brief in (plain, labelled):
            # The handler serves a window only when the ledgers cover all of it.
            (self.root / brief / f"{EVE}.json").write_text(json.dumps({"date": EVE, "items": {}}), encoding="utf-8")
        at = datetime(2026, 11, 27, 18, 0, tzinfo=timezone.utc)
        a, b = brief_replay.served_orders([(at, self.root / plain), (at, self.root / labelled)])
        self.assertEqual(len(a), 8)
        self.assertEqual([(c["url"], c["beyond_cap"]) for c in a], [(c["url"], c["beyond_cap"]) for c in b])
        scores = [self.cards(labelled)[c["url"].rsplit("/", 1)[-1]].get("reader_score", 0) for c in b]
        self.assertNotEqual(scores, sorted(scores, reverse=True))


if __name__ == "__main__":
    unittest.main()
