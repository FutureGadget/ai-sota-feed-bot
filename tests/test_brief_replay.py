"""Counterfactual Brief replay: config variants, run-by-run admission, the served order."""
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
import brief_replay as br  # noqa: E402

DAY = "2026-11-27"


def row(url: str, *, hour: int, score: float = 0.8, day: str = DAY, source: str = "hackernews_ai", **extra) -> dict:
    stamp = f"{day}T{hour:02d}:10:00+00:00"
    return {
        "title": f"Headline {url}",
        "url": url,
        "source": source,
        "source_role": "community",
        "type": "news",
        "published": f"{day}T00:30:00+00:00",
        "story_key": f"story:{url}",
        "judge_score": score,
        "judge_verdict": "keep",
        "judge_category": "agent_engineering",
        "judge_evidence_chars": 900,
        "first_seen_run": stamp,
        "last_seen_run": stamp,
        **extra,
    }


def write_pool(pool_dir: Path, day: str, rows: list[dict]) -> None:
    pool_dir.mkdir(parents=True, exist_ok=True)
    (pool_dir / f"{day}.json").write_text(
        json.dumps({"date": day, "items": {r["url"]: r for r in rows}}), encoding="utf-8"
    )


class VariantConfigTest(unittest.TestCase):
    def test_assignments_parse_yaml_values_on_a_dotted_path(self):
        self.assertEqual(br.parse_assignment("weights.coverage=0.5"), (["weights", "coverage"], 0.5))
        self.assertEqual(br.parse_assignment("unjudged.admit_edition_picks=false")[1], False)
        with self.assertRaises(ValueError):
            br.parse_assignment("weights.coverage")

    def test_a_variant_changes_only_the_keys_it_names(self):
        production = bl.load_config()
        with tempfile.TemporaryDirectory() as tmp:
            override = Path(tmp) / "variant.yaml"
            override.write_text("weights:\n  coverage: 0.9\nquotas:\n  roles:\n    community: 3\n", encoding="utf-8")
            overrides = br.variant_overrides(override, ["weights.freshness=0", "quotas.roles.community=7"])
        config = br.variant_config(overrides)
        self.assertEqual(config["weights"]["coverage"], 0.9)
        self.assertEqual(config["weights"]["freshness"], 0)
        self.assertEqual(config["quotas"]["roles"]["community"], 7)
        self.assertEqual(config["weights"]["judge_keep"], production["weights"]["judge_keep"])
        self.assertEqual(config["quotas"]["roles"]["research"], production["quotas"]["roles"]["research"])
        self.assertEqual(br.variant_config({}), production)
        self.assertEqual(bl.load_config(), production)


class ReplayTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.pool = self.tmp / "pool"
        self.empty = self.tmp / "empty"
        self.empty.mkdir()

    def replay(self, config: dict, name: str = "ledger") -> Path:
        out = self.tmp / name
        br.replay_ledgers(config, out, pool_dir=self.pool, processed_dir=self.empty, raw_dir=self.empty)
        return out

    def items(self, out: Path, day: str = DAY) -> dict:
        return json.loads((out / f"{day}.json").read_text(encoding="utf-8"))["items"]

    def test_a_story_that_arrived_first_keeps_its_seat_when_a_quota_is_full(self):
        write_pool(self.pool, DAY, [row("https://a/early", hour=1, score=0.5), row("https://a/late", hour=9, score=0.95)])
        config = br.variant_config({"quotas": {"roles": {"community": 1}}})
        items = self.items(self.replay(config))
        self.assertEqual(list(items), ["story:https://a/early"])
        self.assertEqual(items["story:https://a/early"]["admitted_at"], f"{DAY}T01:10:00+00:00")

    def test_a_story_held_back_by_the_source_guard_is_admitted_on_a_later_run(self):
        rows = [row(f"https://a/{n}", hour=1, score=0.9 - n / 100) for n in range(3)]
        rows.append(row("https://b/other-source", hour=8, source="lobsters"))
        write_pool(self.pool, DAY, rows)
        config = br.variant_config({"quotas": {"per_source_per_6h": 2}})
        items = self.items(self.replay(config))
        self.assertEqual(items["story:https://a/2"]["admitted_at"], f"{DAY}T08:10:00+00:00")
        self.assertEqual(len(items), 4)

    def test_a_weight_changes_the_utility_a_card_is_ordered_by(self):
        write_pool(self.pool, DAY, [row("https://a/1", hour=1, source_count=3)])
        base = self.items(self.replay(br.variant_config({})))["story:https://a/1"]["utility"]
        heavy = self.items(self.replay(br.variant_config({"weights": {"coverage": 1.25}}), "heavy"))
        self.assertGreater(heavy["story:https://a/1"]["utility"], base + 1.0)

    def test_each_day_reads_the_replayed_days_before_it_and_reruns_are_identical(self):
        write_pool(self.pool, DAY, [row("https://a/1", hour=1)])
        write_pool(self.pool, "2026-11-28", [row("https://a/1", hour=2, day="2026-11-28"), row("https://a/2", hour=2, day="2026-11-28")])
        config = br.variant_config({})
        first = self.replay(config)
        self.assertEqual(list(self.items(first, "2026-11-28")), ["story:https://a/2"])
        second = self.replay(config, "again")
        for day in (DAY, "2026-11-28"):
            self.assertEqual((first / f"{day}.json").read_bytes(), (second / f"{day}.json").read_bytes())

    def test_a_replay_never_writes_the_committed_ledgers(self):
        with self.assertRaises(ValueError):
            br.replay_ledgers(br.variant_config({}), bl.BRIEF_DIR, pool_dir=self.pool)

    def test_each_run_leaves_the_ledgers_as_a_reader_saw_them(self):
        write_pool(self.pool, "2026-11-26", [row("https://a/yesterday", hour=23, day="2026-11-26")])
        write_pool(self.pool, DAY, [row("https://a/early", hour=1), row("https://b/late", hour=9, source="lobsters")])
        shots = self.tmp / "shots"
        br.replay_ledgers(
            br.variant_config({}), self.tmp / "ledger", pool_dir=self.pool, processed_dir=self.empty,
            raw_dir=self.empty, snapshot_dir=shots,
        )
        snapshots = br.load_snapshots(shots)
        self.assertEqual([at.isoformat() for at, _ in snapshots][1:], [f"{DAY}T01:10:00+00:00", f"{DAY}T09:10:00+00:00"])

        def at(hour: int, minute: int = 0) -> datetime:
            return datetime(2026, 11, 27, hour, minute, tzinfo=timezone.utc)

        self.assertEqual(list(self.items(br.snapshot_at(snapshots, at(5)))), ["story:https://a/early"])
        self.assertEqual(len(self.items(br.snapshot_at(snapshots, at(9, 10)))), 2)
        self.assertEqual(list(self.items(br.snapshot_at(snapshots, at(5)), "2026-11-26")), ["story:https://a/yesterday"])
        self.assertIsNone(br.snapshot_at(snapshots, datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)))

    def test_importance_is_scored_as_of_each_run_and_the_promotion_shows_in_the_order_from_then_on(self):
        steady, rising = "https://a/steady", "https://b/rising"
        write_pool(self.pool, "2026-11-26", [row("https://a/yesterday", hour=2, day="2026-11-26")])
        write_pool(
            self.pool,
            DAY,
            [
                row(steady, hour=1, score=0.9, source="lobsters"),
                row(rising, hour=1, score=0.5),
                row("https://c/next-run", hour=9, score=0.4, source="simon_willison"),
            ],
        )
        # Two more publishers pick the rising story up at 08:00.
        (self.tmp / "data" / "raw" / DAY).mkdir(parents=True)
        (self.tmp / "data" / "raw" / DAY / "items.json").write_text(
            json.dumps(
                {
                    "items": [
                        {"url": url, "title": f"Headline {rising}", "source": source, "published": f"{DAY}T00:30:00+00:00", "collected_at": f"{DAY}T{hour:02d}:00:00+00:00"}
                        for url, source, hour in (
                            (rising, "hackernews_ai", 1),
                            ("https://x.example/rising", "simon_willison", 8),
                            ("https://y.example/rising", "latent_space", 8),
                        )
                    ]
                }
            ),
            encoding="utf-8",
        )
        shots, out = self.tmp / "shots", self.tmp / "ledger"
        br.replay_ledgers(
            br.variant_config({"weights": {"importance": 1.0}}), out, pool_dir=self.pool, processed_dir=self.empty,
            raw_dir=self.empty, importance_root=self.tmp, snapshot_dir=shots,
        )
        card = self.items(out)[f"story:{rising}"]
        self.assertEqual((card["importance"]["publishers"], card["utility"]), (3, round(card["score_at_first_seen"] + 2.0, 4)))

        snapshots = br.load_snapshots(shots)
        five, noon = (datetime(2026, 11, 27, hour, 0, tzinfo=timezone.utc) for hour in (5, 12))
        seen_at_five, seen_at_noon, finished_at_five = br.served_orders(
            [(five, br.snapshot_at(snapshots, five)), (noon, br.snapshot_at(snapshots, noon)), (five, out)]
        )
        self.assertEqual([c["url"] for c in seen_at_five][:2], [steady, rising])
        self.assertEqual([c["url"] for c in seen_at_noon][:2], [rising, steady])
        # The finished ledger already holds the 09:10 promotion, so it cannot
        # say what a reader saw at 05:00.
        self.assertEqual([c["url"] for c in finished_at_five][:2], [rising, steady])


class ServedOrderTest(unittest.TestCase):
    """The order comes from api/feed.js, so these run the real handler through Node."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.brief = Path(self._tmp.name)

    def card(self, url: str, utility: float, *, hour: int = 9, day: str = DAY, **extra) -> dict:
        stamp = f"{day}T{hour:02d}:00:00+00:00"
        return {
            "story_key": f"story:{url}",
            "url": url,
            "title": f"Headline {url}",
            "source": extra.pop("source", "source_" + url.rsplit("/", 1)[-1]),
            "type": "news",
            "published": stamp,
            "admitted_at": stamp,
            "first_seen": stamp,
            "utility": utility,
            **extra,
        }

    def write(self, day: str, cards: list[dict]) -> None:
        (self.brief / f"{day}.json").write_text(
            json.dumps({"date": day, "updated_at": f"{day}T23:00:00+00:00", "items": {c["story_key"]: c for c in cards}}),
            encoding="utf-8",
        )

    def test_the_order_is_the_handlers_brief_at_that_time(self):
        self.write("2026-11-26", [self.card("https://a/yesterday", 9.0, day="2026-11-26", hour=8)])
        self.write(
            DAY,
            [
                self.card("https://a/low", 1.0),
                self.card("https://a/high", 2.0),
                self.card("https://a/release", 5.0, type="release"),
                self.card("https://a/tonight", 3.0, hour=22),
            ],
        )
        noon = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
        before_ledgers = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
        orders = br.served_orders([(noon, self.brief), (before_ledgers, self.brief)])
        # Yesterday's 08:00 card aged out, the release is not in the Brief, and
        # the 22:00 card has not arrived at noon.
        self.assertEqual([c["url"] for c in orders[0]], ["https://a/high", "https://a/low"])
        self.assertEqual(orders[0][0]["beyond_cap"], False)
        self.assertIsNone(orders[1])

    def test_cards_over_the_source_cap_come_last_and_are_marked(self):
        self.write("2026-11-26", [self.card("https://a/yesterday", 9.0, day="2026-11-26", hour=8)])
        self.write(DAY, [self.card(f"https://a/{n}", 9.0 - n, source="hackernews_ai") for n in range(7)])
        order = br.served_orders([(datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc), self.brief)])[0]
        folded = [c["beyond_cap"] for c in order]
        self.assertEqual(len(order), 7)
        self.assertIn(True, folded)
        self.assertEqual(folded, sorted(folded))
        self.assertEqual(sorted(p.name for p in self.brief.iterdir()), ["2026-11-26.json", f"{DAY}.json"])


if __name__ == "__main__":
    unittest.main()
