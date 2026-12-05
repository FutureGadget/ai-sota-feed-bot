import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import auto_tune  # noqa: E402


class AutoTuneShippedConfigTest(unittest.TestCase):
    """The shipped config/ranking.yaml, applied to a synthetic window: one
    source ranked often with zero clicks, one with every click, one with
    explicit reader votes."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        now = auto_tune.utc_now()
        runs_dir = tmp / "runs"
        runs_dir.mkdir()
        items = [
            {"source": "never_clicked", "url": "https://a.example/1"},
            {"source": "always_clicked", "url": "https://b.example/1"},
            {"source": "voted_up", "url": "https://c.example/1"},
        ]
        for i in range(60):
            (runs_dir / f"run-{i}.json").write_text(
                json.dumps({"run_at": now.isoformat(), "items": items}), encoding="utf-8"
            )
        clicks = tmp / "ctr_clicks.json"
        clicks.write_text(
            json.dumps({"generated_at": now.isoformat(), "clicks": {"always_clicked": 40}}),
            encoding="utf-8",
        )
        events = [
            {"ts": now.isoformat(), "signal": "useful", "item_source": "voted_up", "item_id": f"v{i}", "reader_id": f"r{i}"}
            for i in range(3)
        ]
        self.patches = [
            mock.patch.object(auto_tune, "RUNS_DIR", runs_dir),
            mock.patch.object(auto_tune, "CTR_CLICKS_PATH", clicks),
            mock.patch.object(auto_tune, "load_events", lambda: events),
        ]
        for p in self.patches:
            p.start()
        self.result = auto_tune.compute_adjustments(auto_tune.load_tune_cfg())

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_zero_click_source_gets_no_penalty(self):
        self.assertNotIn("never_clicked", self.result["adjustments"])
        self.assertNotIn("always_clicked", self.result["adjustments"])
        self.assertEqual(self.result["details"]["never_clicked"]["delta_ctr"], 0.0)

    def test_explicit_votes_still_move_a_source(self):
        self.assertEqual(self.result["adjustments"].get("voted_up"), 0.1)


if __name__ == "__main__":
    unittest.main()
