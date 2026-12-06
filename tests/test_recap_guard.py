from __future__ import annotations

import contextlib
import dataclasses
import io
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from publish import recap_guard as guard

UTC = timezone.utc
DAILY = guard.Recap("daily", "2026-12-05")
PASSED = (guard.Check("quality", "completed", "success"), guard.Check("scan", "completed", "neutral"))
RECAP_FILES = (
    "data/daily/2026-12-05.json",
    "data/daily/index.json",
    "data/daily/input/2026-12-05.json",
    "data/i18n/zh-tw/daily/2026-12-05.json",
    "data/community/daily/2026-12-05.json",
    "web/daily/2026-12-05.html",
    "web/ko/daily/index.html",
    "web/ru/community/daily/2026-12-05.html",
    "web/community/index.html",
    "web/sitemap.xml",
)


def pull_request(**changes) -> guard.PullRequest:
    base = guard.PullRequest(
        number=698,
        head_sha="24316f66",
        draft=False,
        cross_repo=False,
        mergeable="MERGEABLE",
        changed_files=len(RECAP_FILES),
        files=RECAP_FILES,
        listed_files=len(RECAP_FILES),
        checks=PASSED,
    )
    if "files" in changes and "changed_files" not in changes:
        changes = {**changes, "changed_files": len(changes["files"]), "listed_files": len(changes["files"])}
    return dataclasses.replace(base, **changes)


class MissingRecapTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        dc = guard.daily_common()
        for name in ("DAILY_DIR", "DAILY_STATE_PATH"):
            patcher = mock.patch.object(dc, name, self.tmp / "data" / "daily" / ("state.json" if "STATE" in name else ""))
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.tmp / "data" / "daily").mkdir(parents=True)
        (self.tmp / "data" / "weekly").mkdir(parents=True)

    def _publish(self, kind: str, recap_id: str) -> None:
        (self.tmp / "data" / kind / f"{recap_id}.json").write_text("{}", encoding="utf-8")

    def test_the_morning_the_december_5_recap_was_stuck_in_a_pull_request(self) -> None:
        self._publish("daily", "2026-12-04")
        at_send_time = datetime(2026, 12, 5, 23, 1, tzinfo=UTC)
        self.assertEqual(guard.missing_recap("daily", at_send_time, self.tmp), DAILY)

    def test_nothing_is_missing_once_the_recap_is_on_main(self) -> None:
        self._publish("daily", "2026-12-05")
        for now in (datetime(2026, 12, 5, 23, 1, tzinfo=UTC), datetime(2026, 12, 6, 11, 30, tzinfo=UTC)):
            self.assertIsNone(guard.missing_recap("daily", now, self.tmp))

    def test_a_day_the_routine_recorded_as_empty_is_not_missing(self) -> None:
        self._publish("daily", "2026-12-04")
        guard.daily_common().record_skipped_date("2026-12-05")
        self.assertIsNone(guard.missing_recap("daily", datetime(2026, 12, 5, 23, 1, tzinfo=UTC), self.tmp))

    def test_the_us_morning_send_still_recovers_yesterdays_recap(self) -> None:
        self._publish("daily", "2026-12-04")
        self.assertEqual(guard.missing_recap("daily", datetime(2026, 12, 6, 11, 30, tzinfo=UTC), self.tmp), DAILY)

    def test_weekly_recap_is_due_from_friday_21_utc(self) -> None:
        self._publish("weekly", "2026-W48")
        friday = datetime(2026, 12, 4, 21, 0, tzinfo=UTC)
        self.assertIsNone(guard.missing_recap("weekly", friday - timedelta(minutes=1), self.tmp))
        self.assertEqual(guard.missing_recap("weekly", friday, self.tmp), guard.Recap("weekly", "2026-W49"))
        saturday_us_send = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
        self.assertEqual(guard.missing_recap("weekly", saturday_us_send, self.tmp), guard.Recap("weekly", "2026-W49"))
        self._publish("weekly", "2026-W49")
        self.assertIsNone(guard.missing_recap("weekly", saturday_us_send, self.tmp))

    def test_a_weekly_routine_run_writes_the_missing_week_only_until_sunday(self) -> None:
        w49 = guard.Recap("weekly", "2026-W49")
        self.assertTrue(guard.routine_targets(w49, datetime(2026, 12, 4, 23, 15, tzinfo=UTC)))
        self.assertTrue(guard.routine_targets(w49, datetime(2026, 12, 6, 23, 59, tzinfo=UTC)))
        # On Monday the routine would write W50 under W49's deadline.
        self.assertFalse(guard.routine_targets(w49, datetime(2026, 12, 7, 0, 0, tzinfo=UTC)))
        self.assertTrue(guard.routine_targets(DAILY, datetime(2026, 12, 7, 0, 0, tzinfo=UTC)))

    def test_latest_recap(self) -> None:
        self.assertIsNone(guard.latest_recap("daily", self.tmp))
        for day in ("2026-12-04", "2026-12-05"):
            self._publish("daily", day)
        (self.tmp / "data" / "daily" / "index.json").write_text("{}", encoding="utf-8")
        self.assertEqual(guard.latest_recap("daily", self.tmp), DAILY)

    def test_week_id_across_the_year_boundary(self) -> None:
        self.assertEqual(guard.due_week(datetime(2027, 1, 1, 23, 0, tzinfo=UTC)), "2026-W53")
        self.assertEqual(guard.due_week(datetime(2027, 1, 8, 20, 59, tzinfo=UTC)), "2026-W53")
        self.assertEqual(guard.due_week(datetime(2027, 1, 8, 21, 0, tzinfo=UTC)), "2027-W01")


class AssessTest(unittest.TestCase):
    def test_the_routines_recap_pull_request_is_adopted(self) -> None:
        self.assertEqual(guard.assess(pull_request(), DAILY), guard.Verdict("adopt", "ok"))
        self.assertEqual(guard.assess(pull_request(draft=True), DAILY).action, "adopt")

    def test_a_pull_request_that_touches_anything_else_is_rejected(self) -> None:
        for extra in (
            "pipeline/ranking.py",
            ".github/workflows/email-digest.yml",
            "data/email/state.json",
            "data/weekly/2026-W49.json",
            "web/index.html",
            "web/og/daily/2026-12-05.png",
            "data/i18n/xx/daily/2026-12-05.json",
        ):
            verdict = guard.assess(pull_request(files=RECAP_FILES + (extra,)), DAILY)
            self.assertEqual(verdict, guard.Verdict("reject", "paths_outside_recap"), extra)

    def test_a_rename_out_of_another_directory_is_rejected(self) -> None:
        # GitHub lists a rename under its new path; the guard also reads the old one.
        moved = RECAP_FILES + ("data/daily/ranking.py", "pipeline/ranking.py")
        verdict = guard.assess(pull_request(files=moved, changed_files=11, listed_files=11), DAILY)
        self.assertEqual(verdict, guard.Verdict("reject", "paths_outside_recap"))

    def test_a_file_list_shorter_than_the_pull_request_is_rejected(self) -> None:
        verdict = guard.assess(pull_request(changed_files=3001, listed_files=3000), DAILY)
        self.assertEqual(verdict, guard.Verdict("reject", "file_list_incomplete"))

    def test_the_ci_check_must_have_run(self) -> None:
        only_the_scanner = (guard.Check("GitGuardian Security Checks", "completed", "success"),)
        self.assertEqual(guard.assess(pull_request(checks=only_the_scanner), DAILY), guard.Verdict("wait", "checks_pending"))
        self.assertEqual(guard.assess(pull_request(checks=only_the_scanner), DAILY, required_checks=()).action, "adopt")

    def test_a_pull_request_without_the_recap_file_is_rejected(self) -> None:
        verdict = guard.assess(pull_request(files=RECAP_FILES[1:]), DAILY)
        self.assertEqual(verdict, guard.Verdict("reject", "recap_file_missing"))

    def test_a_fork_is_rejected(self) -> None:
        self.assertEqual(guard.assess(pull_request(cross_repo=True), DAILY), guard.Verdict("reject", "fork"))

    def test_a_conflict_or_a_failed_check_is_rejected(self) -> None:
        self.assertEqual(guard.assess(pull_request(mergeable="CONFLICTING"), DAILY).reason, "conflict")
        failed = PASSED + (guard.Check("quality", "completed", "failure"),)
        self.assertEqual(guard.assess(pull_request(checks=failed), DAILY), guard.Verdict("reject", "checks_failed"))

    def test_unfinished_checks_wait(self) -> None:
        running = (guard.Check("quality", "in_progress", None),)
        self.assertEqual(guard.assess(pull_request(checks=running), DAILY), guard.Verdict("wait", "checks_pending"))
        self.assertEqual(guard.assess(pull_request(checks=()), DAILY), guard.Verdict("wait", "checks_pending"))
        self.assertEqual(guard.assess(pull_request(mergeable="UNKNOWN"), DAILY), guard.Verdict("wait", "mergeable_unknown"))

    def test_weekly_recap_paths(self) -> None:
        weekly = guard.Recap("weekly", "2026-W49")
        files = ("data/weekly/2026-W49.json", "web/weekly/2026-W49.html", "web/ko/weekly/index.html", "web/robots.txt")
        self.assertEqual(guard.assess(pull_request(files=files), weekly).action, "adopt")
        self.assertEqual(
            guard.assess(pull_request(files=files + ("data/daily/2026-12-05.json",)), weekly).reason,
            "paths_outside_recap",
        )


class NextStepTest(unittest.TestCase):
    def step(self, assessed, **kw) -> guard.Step:
        opts = {"elapsed_minutes": 0, "fire_after_minutes": 15, "can_fire": True, "fired": False}
        return guard.next_step(assessed, **{**opts, **kw})

    def test_an_adoptable_pull_request_is_merged_before_anything_else(self) -> None:
        good, bad = pull_request(number=2), pull_request(number=1)
        step = self.step([(bad, guard.Verdict("reject", "conflict")), (good, guard.Verdict("adopt", "ok"))], elapsed_minutes=60)
        self.assertEqual((step.action, step.pr), ("merge", good))

    def test_a_pull_request_still_in_checks_holds_the_routine_back(self) -> None:
        step = self.step([(pull_request(), guard.Verdict("wait", "checks_pending"))], elapsed_minutes=60)
        self.assertEqual((step.action, step.reason), ("wait", "pr_698_checks_pending"))

    def test_the_routine_is_fired_once_after_the_grace_period(self) -> None:
        self.assertEqual(self.step([], elapsed_minutes=14).action, "wait")
        self.assertEqual(self.step([], elapsed_minutes=15), guard.Step("fire", "no_pull_request"))
        self.assertEqual(self.step([], elapsed_minutes=40, fired=True), guard.Step("wait", "routine_fired"))
        self.assertEqual(self.step([], elapsed_minutes=40, can_fire=False), guard.Step("wait", "no_pull_request"))

    def test_a_rejected_pull_request_does_not_stop_a_fresh_routine_run(self) -> None:
        rejected = [(pull_request(), guard.Verdict("reject", "checks_failed"))]
        self.assertEqual(self.step(rejected, elapsed_minutes=20), guard.Step("fire", "pr_698_checks_failed"))


class FakeHub:
    def __init__(self, world: "World") -> None:
        self.world = world
        self.merged: list[int] = []
        self.merge_attempts = 0
        self.deploys = 0
        self.merge_errors: list[Exception] = []
        self.deployed_at: datetime | None = world.time

    def open_recap_prs(self, recap: guard.Recap) -> list[guard.PullRequest]:
        return list(self.world.prs)

    def merge(self, pr: guard.PullRequest) -> None:
        self.merge_attempts += 1
        if self.merge_errors:
            raise self.merge_errors.pop(0)
        self.merged.append(pr.number)
        self.world.prs = []
        self.world.published = True

    def deploy(self) -> None:
        self.deploys += 1

    def deployed(self, recap: guard.Recap) -> bool:
        return self.deployed_at is not None and self.world.time >= self.deployed_at


class World:
    """A clock and a main branch the guard's effects act on."""

    def __init__(self) -> None:
        self.time = datetime(2026, 12, 5, 23, 0, tzinfo=UTC)
        self.published = False
        self.prs: list[guard.PullRequest] = []
        self.fired: list[guard.Recap] = []
        self.alerts: list[tuple] = []
        self.publish_after_fire_minutes: float | None = None
        self.fire_configured = True
        self.fire_results: list[bool] = []
        self.hub = FakeHub(self)

    def missing(self, kind: str, now: datetime) -> guard.Recap | None:
        return None if self.published else DAILY

    def sleep(self, seconds: float) -> None:
        self.time += timedelta(seconds=seconds)
        if self.fired and self.publish_after_fire_minutes is not None:
            if self.time >= self.fired_at + timedelta(minutes=self.publish_after_fire_minutes):
                self.published = True

    def fire(self, recap: guard.Recap) -> bool:
        self.fired.append(recap)
        self.fired_at = self.time
        return self.fire_results.pop(0) if self.fire_results else True

    def run(self) -> int:
        return guard.ensure(
            "daily",
            self.hub,
            dict(guard.DEFAULTS),
            sync=lambda: None,
            missing=self.missing,
            latest=lambda kind: DAILY,
            fire=self.fire,
            fire_ready=lambda kind: self.fire_configured,
            alert=lambda *a: self.alerts.append(a) or True,
            now=lambda: self.time,
            sleep=self.sleep,
        )


class EnsureTest(unittest.TestCase):
    def setUp(self) -> None:
        silence = contextlib.redirect_stdout(io.StringIO())
        silence.__enter__()
        self.addCleanup(silence.__exit__, None, None, None)

    def test_published_recap_passes_without_touching_anything(self) -> None:
        world = World()
        world.published = True
        self.assertEqual(world.run(), 0)
        self.assertEqual((world.hub.merged, world.hub.deploys, world.fired, world.alerts), ([], 0, [], []))

    def test_the_stuck_pull_request_is_merged_and_deployed(self) -> None:
        world = World()
        world.prs = [pull_request(draft=True)]
        self.assertEqual(world.run(), 0)
        self.assertEqual((world.hub.merged, world.hub.deploys, world.fired, world.alerts), ([698], 1, [], []))

    def test_waits_for_checks_then_merges(self) -> None:
        world = World()
        world.prs = [pull_request(checks=(guard.Check("quality", "in_progress", None),))]
        real_sleep = world.sleep

        def sleep(seconds: float) -> None:
            real_sleep(seconds)
            if world.time >= datetime(2026, 12, 5, 23, 4, tzinfo=UTC):
                world.prs = [pull_request()]

        world.sleep = sleep
        self.assertEqual(world.run(), 0)
        self.assertEqual((world.hub.merged, world.fired), ([698], []))

    def test_no_output_fires_the_routine_once_and_waits_for_it(self) -> None:
        world = World()
        world.publish_after_fire_minutes = 25
        self.assertEqual(world.run(), 0)
        self.assertEqual(world.fired, [DAILY])
        self.assertEqual(world.fired_at, datetime(2026, 12, 5, 23, 15, tzinfo=UTC))
        self.assertEqual((world.hub.deploys, world.alerts), (0, []))

    def test_gives_up_after_the_wait_holds_the_email_and_alerts_the_owner(self) -> None:
        world = World()
        world.fire_configured = False
        self.assertEqual(world.run(), 1)
        self.assertEqual(world.fired, [])
        self.assertEqual(len(world.alerts), 1)
        recap, reason, waited = world.alerts[0]
        self.assertEqual((recap, reason, round(waited)), (DAILY, "no_pull_request", 75))

    def test_a_merge_that_fails_once_is_tried_again(self) -> None:
        world = World()
        world.fire_configured = False
        world.prs = [pull_request()]
        world.hub.merge_errors = [subprocess.CalledProcessError(1, "gh", stderr="Base branch was modified")]
        self.assertEqual(world.run(), 0)
        self.assertEqual((world.hub.merge_attempts, world.hub.merged), (2, [698]))

    def test_a_merge_that_keeps_failing_stops_after_three_attempts(self) -> None:
        world = World()
        world.fire_configured = False
        world.prs = [pull_request()]
        world.hub.merge_errors = [subprocess.CalledProcessError(1, "gh", stderr="not mergeable")] * 99
        self.assertEqual(world.run(), 1)
        self.assertEqual(world.hub.merge_attempts, guard.ATTEMPTS)
        self.assertEqual(world.alerts[0][1], "pr_698_merge_failed")

    def test_a_refused_routine_start_is_tried_again(self) -> None:
        world = World()
        world.fire_results = [False, True]
        world.publish_after_fire_minutes = 20
        self.assertEqual(world.run(), 0)
        self.assertEqual(len(world.fired), 2)

    def test_the_send_waits_for_the_deploy_that_holds_the_recap(self) -> None:
        world = World()
        world.prs = [pull_request()]
        world.hub.deployed_at = world.time + timedelta(minutes=12)
        self.assertEqual(world.run(), 0)
        self.assertEqual(world.time, datetime(2026, 12, 5, 23, 12, tzinfo=UTC))

    def test_a_deploy_that_never_comes_delays_the_send_and_does_not_block_it(self) -> None:
        world = World()
        world.published = True
        world.hub.deployed_at = None
        self.assertEqual(world.run(), 0)
        self.assertEqual(world.time, datetime(2026, 12, 5, 23, 20, tzinfo=UTC))
        self.assertEqual(world.alerts, [])

    def test_unexpected_github_output_is_survived_and_the_owner_is_told(self) -> None:
        world = World()
        world.fire_configured = False
        world.hub.open_recap_prs = mock.Mock(side_effect=ValueError("Expecting value"))
        self.assertEqual(world.run(), 1)
        self.assertEqual(world.alerts[0][1], "github_unreachable")

    def test_an_unreachable_github_is_retried(self) -> None:
        world = World()
        world.prs = [pull_request()]
        failures = iter([subprocess.CalledProcessError(1, "git", stderr="could not resolve host")] * 3)

        def sync() -> None:
            error = next(failures, None)
            if error:
                raise error

        code = guard.ensure(
            "daily", world.hub, dict(guard.DEFAULTS), sync=sync, missing=world.missing,
            latest=lambda kind: DAILY, fire=world.fire, fire_ready=lambda kind: False, alert=lambda *a: True,
            now=lambda: world.time, sleep=world.sleep,
        )
        self.assertEqual((code, world.hub.merged), (0, [698]))
        self.assertEqual(world.time, datetime(2026, 12, 5, 23, 3, tzinfo=UTC))

    def test_a_failed_deploy_start_does_not_hold_the_email(self) -> None:
        world = World()
        world.prs = [pull_request()]
        world.hub.deploy = mock.Mock(side_effect=subprocess.CalledProcessError(1, "gh", stderr="boom"))
        self.assertEqual(world.run(), 0)
        self.assertEqual(world.hub.merged, [698])


class FireRoutineTest(unittest.TestCase):
    def setUp(self) -> None:
        silence = contextlib.redirect_stdout(io.StringIO())
        silence.__enter__()
        self.addCleanup(silence.__exit__, None, None, None)

    ENV = {
        "RECAP_ROUTINE_FIRE_URL_DAILY": "https://api.anthropic.com/v1/claude_code/routines/trig_x/fire",
        "RECAP_ROUTINE_FIRE_TOKEN_DAILY": "token",
    }

    def test_not_configured_means_it_cannot_fire(self) -> None:
        with mock.patch.dict(guard.os.environ, {}, clear=True):
            self.assertFalse(guard.can_fire("daily"))
        with mock.patch.dict(guard.os.environ, self.ENV, clear=True):
            self.assertTrue(guard.can_fire("daily"))
            self.assertFalse(guard.can_fire("weekly"))

    def test_posts_to_the_routines_own_endpoint(self) -> None:
        with mock.patch.dict(guard.os.environ, self.ENV, clear=True), \
                mock.patch.object(guard.requests, "post", return_value=mock.Mock(status_code=200)) as post:
            self.assertTrue(guard.fire_routine(DAILY))
        (url,), kwargs = post.call_args
        self.assertEqual(url, self.ENV["RECAP_ROUTINE_FIRE_URL_DAILY"])
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer token")
        self.assertEqual(kwargs["headers"]["anthropic-beta"], guard.FIRE_BETA)
        self.assertIn("daily recap: 2026-12-05", kwargs["json"]["text"])

    def test_a_refused_fire_is_reported_not_raised(self) -> None:
        with mock.patch.dict(guard.os.environ, self.ENV, clear=True), \
                mock.patch.object(guard.requests, "post", return_value=mock.Mock(status_code=429)):
            self.assertFalse(guard.fire_routine(DAILY))
        with mock.patch.dict(guard.os.environ, self.ENV, clear=True), \
                mock.patch.object(guard.requests, "post", side_effect=guard.requests.ConnectionError("down")):
            self.assertFalse(guard.fire_routine(DAILY))


if __name__ == "__main__":
    unittest.main()
