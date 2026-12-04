"""The skill_radar_launches feed source: registry wiring and the collector type.

Skill Radar (pipeline/collect_skills.py) writes data/skills/launches.json; the
collector reads it and emits one item per launch without calling GitHub.
"""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collectors"))

import collect  # noqa: E402
from pipeline import deck_quality, editorial, ranking, source_alerts  # noqa: E402
from pipeline.sources_config import load_sources  # noqa: E402

NOW = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc)
SOURCE = "skill_radar_launches"


def _launch(full_name, detected_hours_ago=2, **extra):
    record = {
        "full_name": full_name,
        "id": 7,
        "url": f"https://github.com/{full_name}",
        "description": "Game Autoresearch Bench measures how well AI agents train game-playing policies. More text.",
        "created_at": "2026-11-22T02:24:56Z",
        "first_seen": "2026-12-03",
        "detected_at": (NOW - timedelta(hours=detected_hours_ago)).isoformat(),
        "stars": 428,
        "forks": 31,
        "age_days": 11.4,
        "stars_per_day": 37.5,
        "license": "MIT",
        "skill_count": 1,
        "skills": ["game-autoresearch"],
        "capability": "eval-benchmark",
        "lens": "core",
    }
    record.update(extra)
    return record


class RegistryTest(unittest.TestCase):
    def source(self):
        return next(s for s in load_sources("fetched") if s["name"] == SOURCE)

    def test_source_is_a_fetched_skill_launches_entry_with_a_reader_name(self):
        source = self.source()
        self.assertEqual(source["type"], "skill_launches")
        self.assertEqual(source["display_name"], "Skill Radar launches")
        self.assertTrue(source.get("fetch_content"), "the README is the judge's evidence")

    def test_mapped_to_its_own_judge_gated_lane_in_both_configs(self):
        for path in (ROOT / "config" / "ranking.yaml", ROOT / "config" / "presets" / "balanced.yaml"):
            cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
            slot = cfg["slots"]["skill_launches"]
            with self.subTest(config=path.name):
                self.assertEqual(slot["sources"], [SOURCE])
                self.assertGreaterEqual(slot["freshness_hours"], 24 * self.source()["lookback_days"])
                self.assertGreater(slot["pool_reserve"], slot["max_per_source"])
                self.assertIn("skill_launches", cfg["dynamic_slot_rerank"]["base_bias"])
                self.assertTrue(cfg["judge_gate"]["slot_overrides"]["skill_launches"])

    def test_launches_have_their_own_role_with_caps_and_a_quota(self):
        self.assertEqual(editorial.source_role(SOURCE), "launch")
        cfg = editorial.load_config()
        self.assertEqual(cfg["caps"]["launch"], 2)
        self.assertEqual(cfg["role_totals"]["launch"], 2)
        brief = yaml.safe_load((ROOT / "config" / "brief.yaml").read_text(encoding="utf-8"))
        self.assertGreater(brief["quotas"]["roles"]["launch"], 0, "HN fills the community quota alone")

    def test_the_daily_news_deck_takes_a_launch(self):
        article = {"source": SOURCE, "source_role": "launch", "type": "news"}
        self.assertTrue(deck_quality.deck_admits(article, {"news"}))

    def test_a_launch_is_news_even_when_its_title_says_version(self):
        item = {"source": SOURCE, "title": "tool: a new version of agent memory", "url": "https://github.com/a/b"}
        self.assertEqual(ranking._infer_item_type(item, "skill_launches"), "news")

    def test_two_quiet_weeks_before_a_zero_yield_alert(self):
        self.assertEqual(source_alerts.zero_yield_hours(self.source()), 24 * 14)


class CollectorTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "launches.json"
        patcher = mock.patch.object(collect, "SKILL_LAUNCHES_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def write(self, *launches):
        self.path.write_text(json.dumps({"launches": {item["full_name"]: item for item in launches}}))

    def collect(self):
        return collect.collect_from_skill_launches({"name": SOURCE, "lookback_days": 7}, NOW)

    def test_missing_file_yields_nothing(self):
        self.assertEqual(self.collect(), [])

    def test_one_clean_item_per_launch_inside_the_lookback(self):
        self.write(
            _launch("gameautoresearch/gameautoresearch.github.io"),
            _launch("old/launch", detected_hours_ago=24 * 8),
        )
        items = self.collect()
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["url"], "https://github.com/gameautoresearch/gameautoresearch.github.io")
        self.assertEqual(
            item["title"],
            "gameautoresearch: Game Autoresearch Bench measures how well AI agents train game-playing policies",
        )
        self.assertEqual(item["published"], (NOW - timedelta(hours=2)).isoformat())
        summary = item["summary"]
        self.assertTrue(summary.startswith("Game Autoresearch Bench measures"))
        for fact in ("created 2026-11-22", "428 stars in 11 days (38 a day)", "1 skill: game-autoresearch.",
                     "Capability: eval-benchmark.", "License: MIT."):
            self.assertIn(fact, summary)
        self.assertNotIn("type", item, "ranking types it from the lane, never as a release")
        self.assertNotIn("publisher_name", item, "the byline stays the source name")

    def test_title_without_description_and_long_descriptions_stay_readable(self):
        long = "An agent skill " + "that does many careful things " * 10
        self.write(
            _launch("acme/bare-skills", description="", skill_count=3, skills=["a", "b", "c"]),
            _launch("acme/long", description="\U0001f680 " + long),
        )
        by_url = {item["url"]: item for item in self.collect()}
        self.assertEqual(by_url["https://github.com/acme/bare-skills"]["title"],
                         "bare-skills: 3 new agent skills on GitHub")
        title = by_url["https://github.com/acme/long"]["title"]
        self.assertTrue(title.startswith("long: An agent skill that"), title)
        self.assertTrue(title.endswith("..."))
        self.assertLessEqual(len(title), len("long: ") + 143)

    def test_newest_run_first_then_fastest_riser_first(self):
        self.write(
            _launch("a/slow", detected_hours_ago=2, stars_per_day=21),
            _launch("a/fast", detected_hours_ago=2, stars_per_day=300),
            _launch("a/older", detected_hours_ago=30, stars_per_day=900),
        )
        self.assertEqual([item["url"].rsplit("/", 1)[-1] for item in self.collect()], ["fast", "slow", "older"])

    def test_skill_list_is_capped_with_a_count_of_the_rest(self):
        self.write(_launch("acme/many", skill_count=15, skills=[f"s{i}" for i in range(12)]))
        (item,) = self.collect()
        self.assertIn("15 skills: s0, s1", item["summary"])
        self.assertIn("s11, and 3 more.", item["summary"])


if __name__ == "__main__":
    unittest.main()
