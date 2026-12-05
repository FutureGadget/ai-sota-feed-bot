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
        self.assertEqual(br.parse_assignment("quotas.per_source_per_6h=8"), (["quotas", "per_source_per_6h"], 8))
        self.assertEqual(br.parse_assignment("unjudged.admit_edition_picks=false")[1], False)
        with self.assertRaises(ValueError):
            br.parse_assignment("quotas.per_source_per_6h")

    def test_a_variant_changes_only_the_keys_it_names(self):
        production = bl.load_config()
        with tempfile.TemporaryDirectory() as tmp:
            override = Path(tmp) / "variant.yaml"
            override.write_text("release:\n  minor: 0.9\nquotas:\n  roles:\n    community: 3\n", encoding="utf-8")
            overrides = br.variant_overrides(override, ["release.unknown=0", "quotas.roles.community=7"])
        config = br.variant_config(overrides)
        self.assertEqual(config["release"]["minor"], 0.9)
        self.assertEqual(config["release"]["unknown"], 0)
        self.assertEqual(config["quotas"]["roles"]["community"], 7)
        self.assertEqual(config["release"]["major"], production["release"]["major"])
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

    def test_a_release_tier_variant_changes_the_utility_a_release_is_admitted_by(self):
        write_pool(self.pool, DAY, [row("https://a/1", hour=1, type="release", release_tier="minor")])
        base = self.items(self.replay(br.variant_config({})))["story:https://a/1"]["utility"]
        heavy = self.items(self.replay(br.variant_config({"release": {"minor": 1.25}}), "heavy"))
        self.assertEqual((base, heavy["story:https://a/1"]["utility"]), (0.02, 1.25))

    def test_the_days_source_guard_exemptions_sum_every_run(self):
        def labelled(url: str, job: str, hour: int) -> dict:
            reader = {"job": job, "distance": "core", "measured": 0.9, "actionable": 0.4}
            return row(url, hour=hour, reader=reader)

        rows = [labelled(f"https://a/new{n}", "new", 1) for n in range(5)]
        rows += [labelled("https://a/proven", "proven", 3), labelled("https://a/late", "new", 9)]
        write_pool(self.pool, DAY, rows)
        out = self.replay(br.variant_config({}))
        diagnostics = json.loads((out / f"{DAY}.json").read_text(encoding="utf-8"))["diagnostics"]
        self.assertEqual(diagnostics["source_quota_exempted"], 1)
        self.assertIn("story:https://a/proven", self.items(out))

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
        self.assertEqual(sorted(c["url"] for c in orders[0]), ["https://a/high", "https://a/low"])
        self.assertIsNone(orders[1])

    def test_every_card_of_one_source_is_served_and_the_ledgers_are_left_alone(self):
        self.write("2026-11-26", [self.card("https://a/yesterday", 9.0, day="2026-11-26", hour=8)])
        self.write(DAY, [self.card(f"https://a/{n}", 9.0 - n, source="hackernews_ai") for n in range(7)])
        order = br.served_orders([(datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc), self.brief)])[0]
        self.assertEqual(sorted(c["url"] for c in order), [f"https://a/{n}" for n in range(7)])
        self.assertEqual(sorted(p.name for p in self.brief.iterdir()), ["2026-11-26.json", f"{DAY}.json"])


if __name__ == "__main__":
    unittest.main()
