"""The one-off desk-fit backfill (scripts/desk_fit_backfill.py), with a fake provider and no network."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "pipeline", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import desk_fit  # noqa: E402
import desk_fit_backfill as backfill  # noqa: E402
import desk_jev_trial  # noqa: E402
import judge  # noqa: E402
import reader_rank  # noqa: E402

NOW = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
VERSION = desk_fit.load_config()["version"]
STATE_CHARS = int(judge.load_judge_config()["openrouter"]["state_chars"])
LONG = "Measured result of a retrieval change. " * 30  # over the 300-character evidence floor


def url(n: int) -> str:
    return f"https://blog.example/post/{n}"


def pool_row(n: int, **fields) -> dict:
    return {
        "url": url(n),
        "title": f"Story {n}",
        "source": "example_blog",
        "source_role": "default",
        "type": "news",
        "published": "2026-11-30T08:00:00Z",
        "summary": LONG,
        "judge_score": 0.7,
        "judge_verdict": "keep",
        "runs_seen": 3,
        "reader": {"job": "new", "distance": "core", "measured": 0.4, "actionable": 0.6, "rubric": "reader-v1"},
        **fields,
    }


def pool_file(day: str, rows: dict) -> dict:
    return {"date": day, "items": rows, "item_count": len(rows), "runs": 5, "schema_version": 1, "updated_at": f"{day}T23:00:00+00:00"}


class Clock:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


class Recorder(desk_jev_trial.FixtureProvider):
    """The fixture provider, recording every item and request it is asked."""

    calls: list[tuple[dict, dict]]
    cost: float | None = None
    on_call = None

    def score(self, item, cfg):
        self.calls.append((item, cfg))
        if self.on_call:
            self.on_call()
        return super().score(item, cfg)

    def _post(self, payload):
        response, latency = super()._post(payload)
        if self.cost is not None:
            response["usage"]["cost"] = self.cost
        return response, latency


class BackfillCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.pool_dir = self.tmp / "pool"
        self.root = self.tmp / "state"
        self.repo = self.tmp / "repo"
        self.calls: list[tuple[dict, dict]] = []
        self.fetched: list[list[dict]] = []
        self.clock = Clock(NOW)
        self.cost: float | None = None
        self.on_call = None
        hourly = patch.object(desk_fit, "STORE_PATH", self.tmp / "processed" / "desk_fit.json")
        hourly.start()
        self.addCleanup(hourly.stop)
        history = patch.object(desk_jev_trial, "_history_items", return_value={})
        history.start()
        self.addCleanup(history.stop)

    def write_pool(self, day: str, rows: dict) -> Path:
        path = self.pool_dir / f"{day}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(pool_file(day, rows), indent=1, sort_keys=True) + "\n", encoding="utf-8")
        return path

    def write_raw(self, day: str, items: list[dict]) -> None:
        path = self.repo / "data" / "raw" / day / "items.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(items), encoding="utf-8")

    def provider(self, request_cfg):
        recorder = Recorder(request_cfg)
        recorder.calls, recorder.cost, recorder.on_call = self.calls, self.cost, self.on_call
        return recorder

    def fetch_map(self, items, **_settings):
        self.fetched.append(items)
        return {}

    def main(self, *argv: str, provider: str = "openrouter") -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            backfill.main(
                list(argv), now=self.clock, pool_dir=self.pool_dir, root=self.root, repo=self.repo,
                providers={provider: self.provider}, fetch_map=self.fetch_map,
            )
        return out.getvalue()

    def run_line(self, output: str) -> dict:
        line = next(line for line in output.splitlines() if line.startswith("desk_fit_backfill "))
        return dict(part.split("=", 1) for part in line.split()[1:])

    def items(self, path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))["items"]

    def asked_urls(self) -> set[str]:
        return {item["url"] for item, _cfg in self.calls}


class ArgumentsTest(BackfillCase):
    def test_run_needs_max_usd(self):
        with self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()):
            self.main("run")
        self.assertEqual(raised.exception.code, 2)

    def test_the_default_range_is_today_12_to_yesterday(self):
        self.assertEqual(self.run_line(self.main("run", "--max-usd", "1"))["days"], "2026-11-26..2026-12-07")

    def test_today_and_the_day_before_today_13_are_refused(self):
        for argv in (("--until", "2026-12-08"), ("--since", "2026-11-24")):
            with self.subTest(argv=argv), self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()):
                self.main("run", "--max-usd", "1", *argv)
            self.assertEqual(raised.exception.code, 2)
        self.assertEqual(self.run_line(self.main("run", "--max-usd", "1", "--since", "2026-11-25"))["days"], "2026-11-25..2026-12-07")

    def test_a_name_that_leaves_the_state_directory_is_refused(self):
        # ".." put the store and log.jsonl in the state root's parent (data/quality/, not gitignored).
        self.write_pool("2026-12-01", {url(1): pool_row(1)})
        for name in ("..", ".", ".hidden", "run\n"):
            with self.subTest(name=name), self.assertRaises(SystemExit):
                self.main("run", "--max-usd", "1", "--name", name)
        self.assertEqual(self.calls, [])
        self.assertEqual(sorted(path.name for path in self.tmp.iterdir()), ["pool"])
        self.assertEqual(self.run_line(self.main("run", "--max-usd", "1", "--name", "r2.retry-1"))["stamped"], "1")
        self.assertTrue((self.root / "r2.retry-1" / "store.json").exists())


class RangeTest(BackfillCase):
    def test_todays_file_and_the_prune_edge_file_stay_byte_identical(self):
        today = self.write_pool("2026-12-08", {url(1): pool_row(1)})
        edge = self.write_pool("2026-11-24", {url(2): pool_row(2)})
        inside = self.write_pool("2026-12-01", {url(3): pool_row(3)})
        before = {path: path.read_bytes() for path in (today, edge)}
        output = self.main("run", "--max-usd", "1", "--since", "2026-11-25")
        for path, data in before.items():
            self.assertEqual(path.read_bytes(), data, path.name)
        self.assertEqual(self.items(inside)[url(3)]["desk_fit"]["version"], VERSION)
        self.assertEqual(self.asked_urls(), {url(3)})
        self.assertIn(str(inside), output.splitlines())

    def test_a_clock_past_midnight_skips_the_file_that_became_the_prune_edge(self):
        self.clock.moment = datetime(2026, 12, 8, 23, 59, tzinfo=timezone.utc)
        edge = self.write_pool("2026-11-25", {url(1): pool_row(1)})
        inside = self.write_pool("2026-12-01", {url(2): pool_row(2)})
        before = edge.read_bytes()

        def cross_midnight():
            self.clock.moment = datetime(2026, 12, 9, 0, 1, tzinfo=timezone.utc)

        self.on_call = cross_midnight
        output = self.main("run", "--max-usd", "1", "--since", "2026-11-25")
        self.assertEqual(self.asked_urls(), {url(1), url(2)})
        self.assertIn("desk_fit_backfill_skip day=2026-11-25 reason=prune_edge", output)
        self.assertEqual(edge.read_bytes(), before)
        self.assertIn("desk_fit", self.items(inside)[url(2)])
        self.assertIn("push_before=2026-12-10T00:00:00Z", output)


class StoreTest(BackfillCase):
    def test_the_hourly_store_is_never_written(self):
        self.write_pool("2026-12-01", {url(1): pool_row(1)})
        self.main("run", "--max-usd", "1", "--name", "n")
        self.assertFalse(desk_fit.STORE_PATH.exists())
        self.assertTrue((self.root / "n" / "store.json").exists())
        self.assertEqual(len(self.calls), 1)

    def test_a_backfill_store_on_the_hourly_path_stops_before_any_call(self):
        self.write_pool("2026-12-01", {url(1): pool_row(1)})
        with patch.object(desk_fit, "STORE_PATH", self.root / "n" / "store.json"), self.assertRaises(RuntimeError):
            self.main("run", "--max-usd", "1", "--name", "n")
        self.assertEqual(self.calls, [])

    def test_a_fixture_run_writes_no_pool_file_and_keeps_its_own_store(self):
        path = self.write_pool("2026-12-01", {url(1): pool_row(1)})
        before = path.read_bytes()
        output = self.main("run", "--max-usd", "1", "--name", "n", "--provider", "fixture", provider="fixture")
        self.assertEqual(path.read_bytes(), before)
        self.assertIn("dry_run=true", output)
        self.assertTrue((self.root / "n" / "store-fixture.json").exists())
        self.assertFalse((self.root / "n" / "store.json").exists())


class RequestTest(BackfillCase):
    def test_every_request_is_the_production_desk_fit_request(self):
        self.write_pool("2026-12-01", {url(n): pool_row(n) for n in (1, 2)})
        self.write_pool("2026-12-02", {url(3): pool_row(3, type="paper", source="arxiv_cs_ai")})
        self.main("run", "--max-usd", "1")
        production = desk_fit.request_config(judge.load_judge_config(), reader_rank.load_config(), desk_fit.load_config())
        self.assertEqual(len(self.calls), 3)
        for item, cfg in self.calls:
            sent = judge.build_systemone_payload(item, cfg)
            self.assertEqual(sent, judge.build_systemone_payload(item, production))
            self.assertEqual(set(sent["questions"]), {"desk_playbook", "desk_foundations"})

    def test_the_raw_text_is_sent_cut_at_state_chars_and_never_the_pool_excerpt(self):
        raw_text = "R" * (STATE_CHARS + 1000)
        self.write_raw("2026-11-30", [{"url": url(1), "title": "Story 1", "source": "example_blog", "summary": "short", "content_excerpt": raw_text}])
        self.write_pool("2026-12-01", {
            url(1): pool_row(1, excerpt="POOL EXCERPT " * 30),
            url(2): pool_row(2, summary="A teaser under the floor."),
        })
        self.main("run", "--max-usd", "1")
        self.assertEqual(self.asked_urls(), {url(1)})
        item, cfg = self.calls[0]
        self.assertNotIn("excerpt", item)
        self.assertEqual(item["content_excerpt"], raw_text[:STATE_CHARS])
        self.assertNotIn("POOL EXCERPT", judge.build_systemone_payload(item, cfg)["state"])
        self.assertEqual(self.fetched[0][0]["url"], url(1))  # the gate's fetch path, faked here
        self.assertNotIn("desk_fit", self.items(self.pool_dir / "2026-12-01.json")[url(2)])


class StampTest(BackfillCase):
    def test_only_the_desk_fit_of_rows_without_a_current_answer_changes(self):
        hourly = {"playbook": 0.11, "foundations": 0.22, "version": VERSION}
        rows = {
            url(1): pool_row(1),
            url(2): pool_row(2, desk_fit=hourly),
            url(3): pool_row(3, desk_fit={"playbook": 0.5, "foundations": 0.5, "version": "desk-fit-v0"}),
            url(4): pool_row(4, judge_score=None, judge_verdict="unjudged"),
        }
        path = self.write_pool("2026-12-01", rows)
        before = json.loads(path.read_text(encoding="utf-8"))
        output = self.main("run", "--max-usd", "1")
        after = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(self.asked_urls(), {url(1), url(3)})
        self.assertEqual({k: v for k, v in after.items() if k != "items"}, {k: v for k, v in before.items() if k != "items"})
        for key, row in after["items"].items():
            self.assertEqual({k: v for k, v in row.items() if k != "desk_fit"}, {k: v for k, v in before["items"][key].items() if k != "desk_fit"})
        self.assertEqual(after["items"][url(2)]["desk_fit"], hourly)
        self.assertNotIn("desk_fit", after["items"][url(4)])
        for key in (url(1), url(3)):
            fit = after["items"][key]["desk_fit"]
            self.assertEqual(set(fit), {"playbook", "foundations", "version"})
            self.assertEqual(fit["version"], VERSION)
        self.assertEqual(path.read_text(encoding="utf-8"), json.dumps(after, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
        self.assertEqual(self.run_line(output)["stamped"], "2")

    def test_the_same_item_on_two_days_is_asked_once_and_stamped_on_both(self):
        first = self.write_pool("2026-12-01", {url(1): pool_row(1)})
        second = self.write_pool("2026-12-02", {url(1): pool_row(1)})
        line = self.run_line(self.main("run", "--max-usd", "1"))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual((line["rows"], line["unique"], line["stamped"], line["files"]), ("2", "1", "2", "2"))
        self.assertEqual(self.items(first)[url(1)]["desk_fit"], self.items(second)[url(1)]["desk_fit"])


class BudgetAndResumeTest(BackfillCase):
    def test_a_budget_under_three_worst_cases_asks_what_fits_and_stops(self):
        self.write_pool("2026-12-01", {url(n): pool_row(n) for n in range(1, 7)})
        self.cost = 0.02  # every answer reports the worst case of one request
        with patch.object(backfill, "request_usd", return_value=0.01):  # worst case 2 x 0.01
            line = self.run_line(self.main("run", "--max-usd", "0.05"))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(line["budget_stop"], "true")
        self.assertEqual((line["labelled"], line["skipped"], line["stamped"]), ("2", "4", "2"))
        self.assertLessEqual(float(line["usd"]), 0.05)
        log = [json.loads(text) for text in (self.root / "2026-12-08" / "log.jsonl").read_text().splitlines()]
        self.assertEqual([record["labelled"] for record in log], [2])

    def test_a_second_run_makes_no_call_and_changes_no_file(self):
        path = self.write_pool("2026-12-01", {url(n): pool_row(n) for n in (1, 2)})
        original = path.read_bytes()
        self.main("run", "--max-usd", "1")
        self.assertEqual(len(self.calls), 2)
        stamped = path.read_bytes()
        self.calls.clear()
        line = self.run_line(self.main("run", "--max-usd", "1"))
        self.assertEqual(self.calls, [])
        self.assertEqual(path.read_bytes(), stamped)
        self.assertEqual((line["rows"], line["labelled"], line["stamped"], line["files"]), ("0", "0", "0", "0"))
        # A run that stopped after asking and before stamping: the answers come from its store.
        path.write_bytes(original)
        line = self.run_line(self.main("run", "--max-usd", "1"))
        self.assertEqual(self.calls, [])
        self.assertEqual(path.read_bytes(), stamped)
        self.assertEqual((line["cached"], line["labelled"], line["stamped"]), ("2", "0", "2"))

    def test_a_stopped_run_resumes_with_the_rest(self):
        self.write_pool("2026-12-01", {url(n): pool_row(n) for n in range(1, 5)})
        self.cost = 0.02
        with patch.object(backfill, "request_usd", return_value=0.01):
            self.main("run", "--max-usd", "0.05")
            first = self.asked_urls()
            self.calls.clear()
            line = self.run_line(self.main("run", "--max-usd", "1"))
        self.assertEqual(len(first), 2)
        self.assertEqual(self.asked_urls(), {url(n) for n in range(1, 5)} - first)
        self.assertEqual((line["rows"], line["cached"], line["labelled"]), ("2", "0", "2"))

    def test_a_rerun_on_the_next_utc_day_resumes_with_no_call(self):
        # The runbook reruns after a budget stop or a missed push_before, which is the next UTC day.
        path = self.write_pool("2026-12-01", {url(n): pool_row(n) for n in (1, 2)})
        original = path.read_bytes()
        self.main("run", "--max-usd", "1")
        stamped = path.read_bytes()
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(len(self.fetched), 1)
        self.calls.clear()
        self.fetched.clear()
        path.write_bytes(original)  # the runbook's reset of an unpushed commit
        self.clock.moment = datetime(2026, 12, 9, 0, 30, tzinfo=timezone.utc)
        line = self.run_line(self.main("run", "--max-usd", "1", "--since", "2026-11-26", "--until", "2026-12-07"))
        self.assertEqual(self.calls, [])
        self.assertEqual(self.fetched, [])  # the first run's saved page text, not a second fetch
        self.assertEqual(path.read_bytes(), stamped)
        self.assertEqual((line["cached"], line["labelled"], line["stamped"]), ("2", "0", "2"))

    def test_a_failed_fetch_is_fetched_again_by_the_next_run(self):
        # A fetch that failed or timed out saved a record with no page text under the floor.
        for second_name in ("a", "b"):
            with self.subTest(second_name=second_name):
                self.setUp()
                path = self.write_pool("2026-12-01", {url(1): pool_row(1, summary="A teaser under the floor.")})
                original = path.read_bytes()
                online = False

                def fetch(items, **_settings):
                    self.fetched.append(items)
                    return {item["url"]: LONG for item in items} if online else {}

                self.fetch_map = fetch
                first = self.run_line(self.main("run", "--max-usd", "1", "--name", "a"))
                self.assertEqual((first["thin"], first["labelled"]), ("1", "0"))
                online = True
                line = self.run_line(self.main("run", "--max-usd", "1", "--name", second_name))
                self.assertEqual(len(self.fetched), 2)
                self.assertEqual(self.asked_urls(), {url(1)})
                self.assertEqual((line["thin"], line["labelled"], line["stamped"]), ("0", "1", "1"))
                self.assertEqual(self.items(path)[url(1)]["desk_fit"]["version"], VERSION)
                self.fetched.clear()
                path.write_bytes(original)  # the runbook's reset of an unpushed commit
                line = self.run_line(self.main("run", "--max-usd", "1", "--name", "c"))
                self.assertEqual(self.fetched, [])  # the page text the second run saved is not fetched again
                self.assertEqual((line["thin"], line["cached"], line["stamped"]), ("0", "1", "1"))

    def test_a_fixture_answer_is_never_reused_by_a_real_run(self):
        path = self.write_pool("2026-12-01", {url(1): pool_row(1)})
        self.main("run", "--max-usd", "1", "--name", "fake", "--provider", "fixture", provider="fixture")
        self.calls.clear()
        line = self.run_line(self.main("run", "--max-usd", "1", "--name", "real"))
        self.assertEqual(self.asked_urls(), {url(1)})
        self.assertEqual((line["cached"], line["labelled"], line["stamped"]), ("0", "1", "1"))
        self.assertEqual(self.items(path)[url(1)]["desk_fit"]["version"], VERSION)

    def test_max_usd_must_be_a_positive_finite_amount(self):
        self.write_pool("2026-12-01", {url(1): pool_row(1)})
        for value in ("nan", "inf", "-1", "0"):
            with self.subTest(value=value), self.assertRaises(SystemExit) as raised, contextlib.redirect_stderr(io.StringIO()):
                self.main("run", "--max-usd", value)
            self.assertEqual(raised.exception.code, 2)
        self.assertEqual(self.calls, [])


class EstimateTest(BackfillCase):
    def test_estimate_asks_and_fetches_nothing_and_writes_nothing(self):
        path = self.write_pool("2026-12-01", {url(1): pool_row(1), url(2): pool_row(2, desk_fit={"playbook": 0.1, "foundations": 0.1, "version": VERSION})})
        before = path.read_bytes()
        output = self.main("estimate")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.fetched, [])
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.root.exists())
        line = next(text for text in output.splitlines() if text.startswith("desk_fit_backfill_estimate"))
        fields = dict(part.split("=", 1) for part in line.split()[1:])
        self.assertEqual((fields["rows"], fields["already_stamped"], fields["requests"]), ("1", "1", "1"))
        low, high = (float(value) for value in fields["estimated_usd"].split(".."))
        self.assertGreater(low, 0)
        self.assertGreaterEqual(high, low)


class PoolWriterTest(unittest.TestCase):
    def test_the_pool_writer_is_the_one_record_run_uses(self):
        import judged_pool

        self.assertFalse(hasattr(judged_pool, "_atomic_write"))
        with tempfile.TemporaryDirectory() as tmp, patch.object(judged_pool, "write_pool_file", wraps=judged_pool.write_pool_file) as spy:
            judged_pool.record_run([{"url": url(1), "title": "t", "judge_score": 0.5}], [], run_at="2026-12-08T01:00:00+00:00", pool_dir=Path(tmp))
        spy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
