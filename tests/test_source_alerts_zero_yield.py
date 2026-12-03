from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from pipeline import source_alerts

NOW = datetime(2026, 12, 3, 0, 0, tzinfo=timezone.utc)
ENV = {"EMAIL_API_KEY": "re_test", "EMAIL_FROM": "feed@example.com", "EMAIL_TEST_TO": "owner@example.com"}


def run(source: str, hours_ago: float, items: int = 0, status: str = "ok") -> dict:
    ts = (NOW - timedelta(hours=hours_ago)).isoformat()
    return {"ts": ts, "source": source, "url": f"https://{source}.example/feed", "status": status, "items": items}


class FakeResponse:
    def raise_for_status(self) -> None:
        return None


class ZeroYieldAlertTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.runs_file = d / "ingest_runs.jsonl"
        self.state_file = d / "alerts_state.json"
        self.out_file = d / "latest_alerts.json"
        self.x_dir = d / "x"
        self.x_dir.mkdir()
        self.sent: list[dict] = []
        self.now = NOW
        for p in (
            patch.object(source_alerts, "RUNS_FILE", self.runs_file),
            patch.object(source_alerts, "ALERTS_STATE_FILE", self.state_file),
            patch.object(source_alerts, "ALERTS_OUT_FILE", self.out_file),
            patch.object(source_alerts, "CIRCUIT_FILE", d / "circuit_breaker.json"),
            patch.object(source_alerts, "X_DIR", self.x_dir),
            patch.object(
                source_alerts,
                "load_sources",
                lambda: [{"name": "dead_blog"}, {"name": "live_blog"}, {"name": "x_quiet", "type": "x_watch"}],
            ),
            patch.object(source_alerts, "now_utc", lambda: self.now),
            patch.object(source_alerts.requests, "post", self._post),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def _post(self, url, headers=None, json=None, timeout=None):
        self.sent.append(json)
        return FakeResponse()

    def write_runs(self, rows: list[dict]) -> None:
        self.runs_file.write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    def main(self, env: dict | None = None) -> None:
        with patch.dict("os.environ", ENV if env is None else env, clear=False):
            source_alerts.main()

    def test_emails_a_source_that_returned_nothing_for_three_days(self) -> None:
        self.write_runs(
            [run("dead_blog", 200, items=4)]
            + [run("dead_blog", h) for h in (100, 80, 50, 1)]
            + [run("live_blog", h, items=3) for h in (100, 1)]
        )
        self.main()

        self.assertEqual(len(self.sent), 1)
        email = self.sent[0]
        self.assertEqual(email["to"], ["owner@example.com"])
        self.assertIn("dead_blog: 0 items in 4 runs over 4 days", email["text"])
        self.assertNotIn("live_blog", email["text"])
        alerts = json.loads(self.out_file.read_text())["alerts"]
        self.assertEqual([a["source"] for a in alerts], ["dead_blog"])

    def test_quiet_for_less_than_three_days_does_not_alert(self) -> None:
        self.write_runs([run("dead_blog", 80, items=2), run("dead_blog", 60), run("dead_blog", 1)])
        self.main()
        self.assertEqual(self.sent, [])

    def test_failed_and_skipped_runs_leave_the_streak_alone(self) -> None:
        self.write_runs(
            [
                run("dead_blog", 100),
                run("dead_blog", 50, status="error"),
                run("dead_blog", 20, status="skipped_cooldown"),
                run("dead_blog", 1),
            ]
        )
        self.main()
        self.assertEqual(len(self.sent), 1)
        self.assertIn("0 items in 2 runs", self.sent[0]["text"])

    def test_latest_run_failing_is_left_to_the_circuit_breaker(self) -> None:
        self.write_runs([run("dead_blog", 100), run("dead_blog", 1, status="error")])
        self.main()
        self.assertEqual(self.sent, [])

    def test_reminds_weekly_and_alerts_again_after_a_relapse(self) -> None:
        rows = [run("dead_blog", 100), run("dead_blog", 1)]
        self.write_runs(rows)
        self.main()
        self.now = NOW + timedelta(days=2)
        self.main()
        self.assertEqual(len(self.sent), 1, "no repeat inside the reminder window")

        self.now = NOW + timedelta(days=7, hours=1)
        self.main()
        self.assertEqual(len(self.sent), 2, "weekly reminder")

        # It yields again, then goes quiet: the relapse alerts once it is 3 days old.
        self.write_runs(rows + [run("dead_blog", -24 * 8, items=5)])
        self.main()
        self.now = NOW + timedelta(days=12)
        self.write_runs(rows + [run("dead_blog", -24 * 8, items=5), run("dead_blog", -24 * 8.5), run("dead_blog", -24 * 12)])
        self.main()
        self.assertEqual(len(self.sent), 3)

    def test_x_accounts_get_two_weeks_before_alerting(self) -> None:
        self.write_runs([run("x_quiet", 24 * 5), run("x_quiet", 1)])
        self.main()
        self.assertEqual(self.sent, [], "a 5-day quiet spell is normal on X")

        self.write_runs([run("x_quiet", 24 * 15), run("x_quiet", 1)])
        self.main()
        self.assertEqual(len(self.sent), 1)
        self.assertIn("x_quiet: 0 items in 2 runs over 15 days", self.sent[0]["text"])

    def test_alerts_when_the_x_routine_stops_saving_posts(self) -> None:
        self.write_runs([])
        (self.x_dir / "2026-12-02.json").write_text("{}")
        self.main()
        self.assertEqual(self.sent, [], "yesterday's file is fresh enough")

        (self.x_dir / "2026-12-01.json").write_text("{}")
        (self.x_dir / "2026-12-02.json").unlink()
        self.main()
        self.assertEqual(len(self.sent), 1)
        self.assertIn("x-watch routine: no X posts saved for 2 days", self.sent[0]["text"])

    def test_unsent_alert_is_retried_on_the_next_run(self) -> None:
        self.write_runs([run("dead_blog", 100), run("dead_blog", 1)])
        self.main(env={"EMAIL_API_KEY": "", "EMAIL_FROM": "", "EMAIL_TEST_TO": ""})
        self.assertEqual(self.sent, [])
        self.main()
        self.assertEqual(len(self.sent), 1)


if __name__ == "__main__":
    unittest.main()
