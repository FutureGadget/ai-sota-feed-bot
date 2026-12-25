"""Tests for the home section reach rollup and review (pipeline/home_section_metrics.py)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import home_section_metrics as hsm  # noqa: E402
import ops_daily_summary  # noqa: E402

NOW = datetime(2026, 12, 30, 9, 0, tzinfo=timezone.utc)  # a Wednesday; this week is 12-28
ENV = {"POSTHOG_PERSONAL_API_KEY": "k", "POSTHOG_PROJECT_ID": "1"}

# (week_start, distinct_id, event, section, collapsed, count), the HogQL row shape.
WEEK = "2026-12-21"
FIXTURE = [
    (WEEK, "alice", "$pageview", None, None, 3),
    (WEEK, "alice", "home_section_view", "storylines", None, 2),
    (WEEK, "alice", "home_section_view", "radar", None, 1),
    (WEEK, "alice", "home_section_click", "storylines", None, 2),
    (WEEK, "alice", "home_section_collapse", "radar", True, 1),
    (WEEK, "alice", "home_section_collapse", "radar", False, 1),
    (WEEK, "alice", "home_index_click", "weekly", None, 1),
    (WEEK, "bob", "page_view", None, None, 1),
    (WEEK, "bob", "$pageview", None, None, 1),
    (WEEK, "bob", "home_section_view", "storylines", None, 1),
    (WEEK, "crawler", "$pageview", None, None, 1),
    (WEEK, "crawler", "home_section_view", "map", None, 1),
]


def _week(sections: dict[str, dict], week_start: str) -> dict:
    full = {s: dict.fromkeys(hsm.COUNTS, 0) for s in hsm.COUNTED}
    for section, counts in sections.items():
        full[section].update(counts)
    return {"week_start": week_start, "non_reader_events": 0, "sections": full}


class SyncTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "home_sections.json"
        for patcher in (
            mock.patch.object(hsm, "HISTORY_PATH", self.path),
            mock.patch.object(hsm.nsm, "utc_now", return_value=NOW),
            mock.patch.dict(os.environ, ENV),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def sync(self, rows):
        with mock.patch.object(hsm, "fetch_rows", return_value=rows) as fetch:
            self.assertEqual(hsm.main(["sync"]), 0)
        return fetch

    def weeks(self):
        return {r["week_start"]: r for r in json.loads(self.path.read_text())["weeks"]}

    def test_weekly_rollup_counts_readers_not_crawlers_or_reopens(self):
        # Catches: a single-pageview crawler making a section "seen", click
        # events counted as clicking readers, and a reopen counted as a collapse.
        self.sync(FIXTURE)
        row = self.weeks()[WEEK]
        sections = row["sections"]
        self.assertEqual(
            sections["storylines"],
            {"view_readers": 2, "click_readers": 1, "clicks": 2, "collapses": 0, "index_clicks": 0},
        )
        self.assertEqual(sections["radar"]["view_readers"], 1)
        self.assertEqual(sections["radar"]["collapses"], 1)
        self.assertEqual(sections["weekly"]["index_clicks"], 1)
        self.assertEqual(sections["weekly"]["click_readers"], 0)
        self.assertEqual(sections["map"]["view_readers"], 0)
        self.assertEqual(row["non_reader_events"], 1)

    def test_resync_replaces_the_window_and_keeps_older_weeks(self):
        # Catches: a resync adding counts on top of the stored week, a week
        # outside the lookback being dropped, a stale row surviving inside the
        # window, and the in-progress week being written.
        old = _week({"radar": {"view_readers": 5}}, "2026-10-05")
        stale = _week({"map": {"view_readers": 9}}, "2026-12-07")
        hsm.save_history({r["week_start"]: r for r in (old, stale)}, self.path)
        rows = FIXTURE + [
            ("2026-12-28", "alice", "$pageview", None, None, 4),
            ("2026-12-28", "alice", "home_section_view", "playbook", None, 1),
        ]
        self.sync(rows)
        first = self.weeks()
        self.sync(rows)
        second = self.weeks()

        self.assertEqual(first, second)
        self.assertEqual(sorted(second), ["2026-10-05", WEEK])
        self.assertEqual(second["2026-10-05"], old)
        self.assertEqual(second[WEEK]["sections"]["storylines"]["clicks"], 2)

    def test_query_reads_the_last_four_completed_weeks_of_section_and_pageview_events(self):
        # Catches: a query window that misses the oldest week the merge replaces,
        # or one that leaves out pageviews and so treats every reader as a crawler.
        fetch = self.sync([])
        hogql = fetch.call_args.args[3]
        self.assertIn("timestamp >= toDateTime('2026-11-30 00:00:00')", hogql)
        for event in hsm.SECTION_EVENTS + hsm.PAGEVIEW_EVENTS:
            self.assertIn(f"'{event}'", hogql)

    def test_sync_without_credentials_writes_nothing(self):
        # Catches: the daily workflow failing, or writing an empty file, where
        # PostHog secrets are absent.
        with mock.patch.dict(os.environ, {"POSTHOG_PERSONAL_API_KEY": ""}), \
                mock.patch.object(hsm, "fetch_rows") as fetch:
            self.assertEqual(hsm.main(["sync"]), 0)
        fetch.assert_not_called()
        self.assertFalse(self.path.exists())


class RollupTest(unittest.TestCase):
    def test_a_resync_keeps_the_retired_sections_beside_the_row(self):
        # Catches: the weeks around the change losing the old sections' counts,
        # or the review still judging sections the page no longer has.
        rows = FIXTURE + [(WEEK, "alice", "home_section_view", "problems", None, 1)]
        week = hsm.rollup_weeks(rows)[WEEK]
        self.assertEqual(week["sections"]["problems"]["view_readers"], 1)
        self.assertEqual(week["sections"]["storylines"]["view_readers"], 2)
        review = hsm.review_sections([week], date(2026, 12, 7), date(2026, 12, 28))
        self.assertEqual(review["sections"], {"problems": hsm.SEEN_NEVER_CLICKED})

    def test_unknown_sections_are_dropped(self):
        # Catches: a typo or a future section id growing the file and the
        # review with a section no config names.
        rows = [
            (WEEK, "alice", "$pageview", None, None, 2),
            (WEEK, "alice", "home_section_view", "ads", None, 1),
            (WEEK, "alice", "home_section_click", None, None, 1),
        ]
        self.assertEqual(hsm.rollup_weeks(rows), {})
        rows.append((WEEK, "alice", "home_section_view", "map", None, 1))
        week = hsm.rollup_weeks(rows)[WEEK]
        self.assertEqual(set(week["sections"]), set(hsm.COUNTED))
        self.assertEqual(week["sections"]["map"]["view_readers"], 1)
        self.assertEqual(week["non_reader_events"], 0)

    def test_reader_floor_is_per_week(self):
        # Catches: pageviews from another week lifting an id over the floor.
        rows = [
            ("2026-12-14", "alice", "$pageview", None, None, 5),
            (WEEK, "alice", "$pageview", None, None, 1),
            (WEEK, "alice", "home_section_view", "radar", None, 1),
        ]
        week = hsm.rollup_weeks(rows)[WEEK]
        self.assertEqual(week["sections"]["radar"]["view_readers"], 0)
        self.assertEqual(week["non_reader_events"], 1)


RELEASE = date(2026, 12, 7)  # a Monday
HISTORY = [
    _week({"radar": {"view_readers": 3, "click_readers": 2}}, "2026-11-30"),
    _week({"storylines": {"view_readers": 4}, "radar": {"view_readers": 3}}, "2026-12-07"),
    _week({"storylines": {"view_readers": 4, "click_readers": 1}}, "2026-12-14"),
    _week({"map": {"index_clicks": 2}, "playbook": {"collapses": 1}}, "2026-12-21"),
]


class ReviewTest(unittest.TestCase):
    def setUp(self):
        # Several sections under review, as before 2026-12-25, exercise every state.
        patch = mock.patch.object(hsm, "SECTIONS", hsm.RETIRED)
        patch.start()
        self.addCleanup(patch.stop)

    def test_three_states_since_release(self):
        # Catches: a pre-release click saving a section, an index click or a
        # collapse counting as "seen" or "clicked", and a seen section that a
        # later week's click should mark clicked.
        review = hsm.review_sections(HISTORY, RELEASE, date(2026, 12, 28))
        self.assertEqual(review["sections"]["storylines"], hsm.CLICKED)
        self.assertEqual(review["sections"]["radar"], hsm.SEEN_NEVER_CLICKED)
        for section in ("weekly", "playbook", "map", "foundations", "community"):
            self.assertEqual(review["sections"][section], hsm.NOT_SEEN, section)

    def test_full_weeks_boundary_at_three(self):
        # Catches: an off-by-one that opens the review a week early, or counts
        # the days of the in-progress week the history does not hold yet.
        self.assertEqual(hsm.review_sections(HISTORY, RELEASE, date(2026, 12, 27))["full_weeks"], 2)
        self.assertEqual(hsm.review_sections(HISTORY, RELEASE, date(2026, 12, 28))["full_weeks"], 3)
        self.assertEqual(hsm.full_weeks_since(date(2026, 12, 9), date(2026, 12, 30)), 2)
        self.assertEqual(hsm.full_weeks_since(date(2026, 12, 9), date(2027, 1, 4)), 3)
        self.assertEqual(hsm.full_weeks_since(date(2026, 12, 9), date(2026, 12, 9)), 0)

    def test_no_release_date_means_no_review(self):
        # Catches: every section reported as not_seen before the UI ships.
        self.assertIsNone(hsm.review_sections(HISTORY, None, date(2026, 12, 28)))

    def test_config_parses_null_and_a_date(self):
        # Catches: a quoted date string or YAML's date type breaking the release date.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.yaml"
            path.write_text("release_date: null\nreview_after_weeks: 3\n")
            self.assertEqual(hsm.load_config(path), (None, 3))
            path.write_text("release_date: 2026-12-07\nreview_after_weeks: 3\n")
            self.assertEqual(hsm.load_config(path), (RELEASE, 3))
            path.write_text("release_date: '2026-12-07'\n")
            self.assertEqual(hsm.load_config(path), (RELEASE, 3))
        # The committed file must load: a typo in it would silently stop the review.
        release, weeks = hsm.load_config(hsm.CONFIG_PATH)
        self.assertTrue(release is None or isinstance(release, date))
        self.assertGreaterEqual(weeks, 1)


class OpsSummaryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.history = self.dir / "home_sections.json"
        self.config = self.dir / "home_section_metrics.yaml"
        patch = mock.patch.object(hsm, "SECTIONS", hsm.RETIRED)
        patch.start()
        self.addCleanup(patch.stop)

    def block(self, release: str, today: date):
        self.config.write_text(f"release_date: {release}\nreview_after_weeks: 3\n")
        return ops_daily_summary.home_sections_summary(self.history, self.config, today)

    def test_block_absent_without_the_file(self):
        # Catches: the ops summary crashing, or printing empty fields, before
        # the first sync wrote the file.
        self.assertIsNone(self.block("null", date(2026, 12, 28)))
        self.assertEqual(ops_daily_summary.home_sections_log_fields(None), "")

    def test_block_reports_latest_week_and_flags_after_three_weeks(self):
        # Catches: the summary reading the oldest week instead of the latest,
        # and the seen-never-clicked list showing before the review is due.
        hsm.save_history({r["week_start"]: r for r in HISTORY}, self.history)

        before = self.block("2026-12-07", date(2026, 12, 27))
        self.assertEqual(before["week_start"], "2026-12-21")
        self.assertEqual(before["sections"]["playbook"], {"view_readers": 0, "click_readers": 0, "collapses": 1})
        self.assertIsNone(before["seen_never_clicked"])

        due = self.block("2026-12-07", date(2026, 12, 28))
        self.assertEqual(due["seen_never_clicked"], ["radar"])
        line = ops_daily_summary.home_sections_log_fields(due)
        self.assertIn(" home_sections_seen_never_clicked=radar", line)
        self.assertIn(" home_sections_collapses=storylines:0,radar:0,weekly:0,playbook:1", line)

        unreleased = self.block("null", date(2026, 12, 28))
        self.assertIsNone(unreleased["seen_never_clicked"])
        self.assertIsNone(unreleased["full_weeks"])


if __name__ == "__main__":
    unittest.main()
