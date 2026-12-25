from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / ".agents" / "skills" / "weekly-summary" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import weekly_common  # noqa: E402


class CloseGapTest(unittest.TestCase):
    """A weekly recap starts no later than the day after the previous one ended."""

    def start(self, week: str, start: date, **ends: str) -> date:
        with tempfile.TemporaryDirectory() as tmp:
            for stem, end in ends.items():
                (Path(tmp) / f"2026-{stem}.json").write_text(json.dumps({"end": end}), encoding="utf-8")
            (Path(tmp) / "latest.json").write_text(json.dumps({"end": "2027-01-01"}), encoding="utf-8")
            with patch.object(weekly_common, "WEEKLY_DIR", Path(tmp)):
                return weekly_common.close_gap(week, start)

    def test_a_monday_start_reaches_back_over_the_skipped_weekend(self) -> None:
        self.assertEqual(self.start("2026-W51", date(2026, 12, 14), W50="2026-12-11"), date(2026, 12, 12))

    def test_an_overlap_keeps_the_normal_window(self) -> None:
        self.assertEqual(self.start("2026-W52", date(2026, 12, 19), W51="2026-12-20"), date(2026, 12, 19))

    def test_a_long_pause_adds_at_most_a_week(self) -> None:
        self.assertEqual(self.start("2026-W51", date(2026, 12, 14), W40="2026-10-02"), date(2026, 12, 7))

    def test_rebuilding_an_old_week_ignores_later_ones(self) -> None:
        self.assertEqual(
            self.start("2026-W50", date(2026, 12, 7), W49="2026-12-04", W51="2026-12-20"), date(2026, 12, 5)
        )

    def test_no_earlier_recap_keeps_the_window(self) -> None:
        self.assertEqual(self.start("2026-W01", date(2026, 1, 1)), date(2026, 1, 1))


if __name__ == "__main__":
    unittest.main()
