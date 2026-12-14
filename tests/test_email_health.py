from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from publish import email_health

# A Sunday, 12:30 UTC: the ops summary run after Saturday's 23:00 UTC send.
SUNDAY = datetime(2026, 12, 13, 12, 30, tzinfo=timezone.utc)
SATURDAY = datetime(2026, 12, 12, 12, 30, tzinfo=timezone.utc)
ENV = {"EMAIL_API_KEY": "re_test", "EMAIL_FROM": "digest@example.com", "EMAIL_TEST_TO": "owner@example.com"}


def bc(name: str, hours_ago: float, now: datetime = SUNDAY, status: str = "sent", ident: str = "") -> dict:
    t = (now - timedelta(hours=hours_ago)).isoformat()
    return {"id": ident or f"{name}-{hours_ago}", "name": name, "status": status, "created_at": t, "sent_at": t}


def daily_week(now: datetime, labels: tuple[str, ...] = ("", " [ko]", " [ru]")) -> list[dict]:
    """A daily brief for each edition every day for a week, newest 13.5h ago."""
    rows = []
    for day in range(7):
        for label in labels:
            rows.append(bc(f"Daily brief — 2026-12-{12 - day:02d}{label}", 13.5 + 24 * day, now))
    return rows


def getter(rows: list[dict], metrics: list[dict] | None = None):
    def get(path: str, params: dict) -> dict:
        if path == "/broadcasts":
            return {"data": rows, "has_more": False}
        if path == "/emails/metrics":
            return {"data": metrics or []}
        raise AssertionError(path)

    return get


class ParseTest(unittest.TestCase):
    def test_names(self) -> None:
        self.assertEqual(email_health.parse_name("Daily brief — 2026-12-12"), ("daily", "en"))
        self.assertEqual(email_health.parse_name("Daily brief — 2026-12-12 [zh-tw]"), ("daily", "zh-tw"))
        self.assertEqual(email_health.parse_name("Weekly recap — 2026-W50 [en us]"), ("weekly", "en us"))
        self.assertIsNone(email_health.parse_name("[TEST] ru routing check"))


class FindProblemsTest(unittest.TestCase):
    def test_healthy_day_has_no_problems(self) -> None:
        self.assertEqual(email_health.find_problems(getter(daily_week(SUNDAY)), SUNDAY), [])

    def test_edition_that_stopped_is_reported(self) -> None:
        rows = [r for r in daily_week(SUNDAY) if r["name"] != "Daily brief — 2026-12-12 [ru]"]
        problems = email_health.find_problems(getter(rows), SUNDAY)
        self.assertEqual(len(problems), 1)
        self.assertIn("ru edition", problems[0])

    def test_run_that_never_started_reports_every_edition(self) -> None:
        rows = [r for r in daily_week(SUNDAY) if "2026-12-12" not in r["name"]]
        problems = email_health.find_problems(getter(rows), SUNDAY)
        self.assertEqual(len(problems), 3)

    def test_edition_older_than_history_is_not_expected(self) -> None:
        rows = daily_week(SUNDAY) + [bc("Daily brief — 2026-11-20 [zh-tw]", 24 * 20)]
        self.assertEqual(email_health.find_problems(getter(rows), SUNDAY), [])

    def test_weekly_checked_on_saturday_only(self) -> None:
        rows = daily_week(SATURDAY, ("",)) + [bc("Weekly recap — 2026-W49 [ko]", 13.5 + 24 * 7, SATURDAY)]
        problems = email_health.find_problems(getter(rows), SATURDAY)
        self.assertEqual(problems, ["No weekly recap went out for the ko edition in the last 26 hours"])
        sunday_rows = daily_week(SUNDAY, ("",)) + [bc("Weekly recap — 2026-W49 [ko]", 13.5 + 24 * 8)]
        self.assertEqual(email_health.find_problems(getter(sunday_rows), SUNDAY), [])

    def test_stuck_broadcast_is_reported(self) -> None:
        rows = daily_week(SUNDAY)
        rows[0] = {**rows[0], "status": "queued", "sent_at": None}
        problems = email_health.find_problems(getter(rows), SUNDAY)
        self.assertEqual(problems, ["Daily brief — 2026-12-12 is still queued"])

    def test_bounces_and_complaints_are_reported(self) -> None:
        rows = daily_week(SUNDAY)
        metrics = [
            {"broadcast_id": rows[0]["id"], "sent": 12, "bounced": 1, "complained": 0, "failed": 0},
            {"broadcast_id": rows[1]["id"], "sent": 2, "bounced": 0, "complained": 0, "failed": 0},
        ]
        problems = email_health.find_problems(getter(rows, metrics), SUNDAY)
        self.assertEqual(problems, ["Daily brief — 2026-12-12: 1 bounced of 12 sent"])

    def test_resend_outage_is_a_problem(self) -> None:
        def broken(path: str, params: dict) -> dict:
            raise RuntimeError("503")

        problems = email_health.find_problems(broken, SUNDAY)
        self.assertEqual(len(problems), 1)
        self.assertIn("Could not read broadcasts", problems[0])


class MainTest(unittest.TestCase):
    def run_main(self, get) -> tuple[int, list[dict], str]:
        sent: list[dict] = []

        class Ok:
            def raise_for_status(self) -> None:
                return None

        def post(url, headers=None, json=None, timeout=None):
            sent.append(json)
            return Ok()

        out = io.StringIO()
        with patch.dict("os.environ", ENV), patch.object(email_health.requests, "post", post), redirect_stdout(out):
            code = email_health.main(now=SUNDAY, get=get)
        return code, sent, out.getvalue()

    def test_healthy_sends_nothing(self) -> None:
        code, sent, out = self.run_main(getter(daily_week(SUNDAY)))
        self.assertEqual((code, sent), (0, []))
        self.assertIn("ok=true", out)

    def test_problem_sends_one_email(self) -> None:
        rows = [r for r in daily_week(SUNDAY) if "2026-12-12" not in r["name"]]
        code, sent, out = self.run_main(getter(rows))
        self.assertEqual(code, 0)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["to"], ["owner@example.com"])
        self.assertIn("3 problem(s)", sent[0]["subject"])
        self.assertNotIn("owner@example.com", out)

    def test_not_configured_is_a_no_op(self) -> None:
        out = io.StringIO()
        with patch.dict("os.environ", {}, clear=True), redirect_stdout(out):
            self.assertEqual(email_health.main(now=SUNDAY, get=getter([])), 0)
        self.assertIn("not_configured", out.getvalue())


if __name__ == "__main__":
    unittest.main()
