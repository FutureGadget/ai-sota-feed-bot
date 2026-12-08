"""What the Playbook, wiki and Foundations agents see: bundles in the desk order.

Every test runs a real bundle builder over a temp tree and reads the bundle it
wrote, so it asserts the file an agent is handed. The daily and weekly
builders are covered by ``test_recap_reader_wiring.py``.
"""
from __future__ import annotations

import contextlib
import copy
import importlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "pipeline", ROOT / "tests"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import desk_order  # noqa: E402
import hn_signal  # noqa: E402
from test_deck_bundle_plumbing import _fixed_datetime  # noqa: E402

LAUNCH_URL = "https://openai.com/index/gpt-6-2"
HN_URL = "https://a.example/show"
DROP_URL = "https://c.example/dropped"
POLICY_URL = "https://d.example/policy"
OLD_LOW_URL = "https://old.example/low"
OLD_HIGH_URL = "https://old.example/high"
NO_READ_URL = "https://old.example/no-read"
SUMMARY = "An evaluation and benchmark write-up."


def story(url, title, source, published):
    return {"id": url, "url": url, "title": title, "source": source, "type": "news", "published": published,
            "summary": f"{title}. {SUMMARY}"}


def rows(day):
    stale = f"{day}T02:00:00Z"  # 20h or more before the fixed build time
    return [
        story(LAUNCH_URL, "Introducing GPT-6.2 Astra", "openai_blog", f"{day}T09:00:00Z"),
        story(HN_URL, "Show HN: a tiny agent harness", "hackernews_ai", f"{day}T12:00:00Z"),
        story(DROP_URL, "A dropped harness post", "simon_willison", f"{day}T08:00:00Z"),
        story(POLICY_URL, "A policy harness post", "simon_willison", f"{day}T07:00:00Z"),
        story(OLD_LOW_URL, "Show HN: a low-vote harness", "hackernews_ai", stale),
        story(OLD_HIGH_URL, "Show HN: a well-voted harness", "hackernews_ai", stale),
        story(NO_READ_URL, "Show HN: a harness with no stored read", "hackernews_ai", stale),
    ]


JUDGE = {
    LAUNCH_URL: (0.9, "keep", "agent_engineering"),
    HN_URL: (0.95, "keep", "agent_engineering"),
    DROP_URL: (0.7, "drop", "agent_engineering"),
    POLICY_URL: (0.8, "keep", "business_policy"),
}
HN_POINTS = {HN_URL: 12, OLD_LOW_URL: 3, OLD_HIGH_URL: 25}


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def write_judge(processed: Path) -> None:
    items = [
        {"id": url, "url": url, "judge_score": score, "judge_verdict": verdict, "judge_category": category}
        for url, (score, verdict, category) in JUDGE.items()
    ]
    write_json(processed / "classified.json", {"items": items})


def write_pool(root: Path, day: str, desk: str) -> None:
    """Desk fit for every row but the launch; the bundle must not show it."""
    items = {url: {"url": url, "desk_fit": {desk: 0.9, "version": desk_order.current_fit_version()}} for url in (HN_URL, DROP_URL)}
    write_json(root / "data" / "quality" / "pool" / f"{day}.json", {"date": day, "items": items})


HN_STORE = {
    "version": 1,
    "items": {str(100 + i): {"url": url, "points": n, "comments": 0} for i, (url, n) in enumerate(HN_POINTS.items())},
}


def load_script(skill: str, *names: str):
    scripts = ROOT / ".agents" / "skills" / skill / "scripts"
    for name in names:
        sys.modules.pop(name, None)
    sys.path.insert(0, str(scripts))
    try:
        return [importlib.import_module(name) for name in names]
    finally:
        sys.path.remove(str(scripts))


class DeskWiringCase:
    desk = ""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def build(self) -> tuple[dict, list[dict], object]:
        """(bundle, its rows, the rank_bundle mock)."""
        spy = patch.object(desk_order, "rank_bundle", wraps=desk_order.rank_bundle)
        empty = {"version": 1, "items": {}}
        with spy as mock, patch.object(hn_signal, "load_store", return_value=HN_STORE), patch.object(
            desk_order.traction, "load_store", return_value=empty
        ):
            bundle = self.run_builder()
        return bundle, self.rows_of(bundle), mock

    def test_the_builder_calls_rank_bundle_with_its_desk(self):
        _, _, mock = self.build()
        mock.assert_called_once()
        self.assertEqual(mock.call_args.args[0], self.desk)

    def test_bundle_fields(self):
        bundle, rows, _ = self.build()
        self.assertNotIn("importance", bundle)
        self.assertIn("gate", bundle["deck_filters"])
        self.assertIn("hn_floor", bundle["deck_filters"])
        self.assertEqual(bundle["desk_order"]["errors"], [])
        self.assertTrue(rows)
        for row in rows:
            self.assertIn("credible", row)
            self.assertNotIn("desk_fit", row)
            self.assertNotIn("_desk_fit", row)
            self.assertNotIn("importance", row)
            self.assertNotIn("reader_score", row)

    def test_gate_and_hn_floor(self):
        bundle, rows, _ = self.build()
        urls = {row["url"] for row in rows}
        self.assertNotIn(POLICY_URL, urls)  # business_policy leaves every knowledge desk
        self.assertEqual(DROP_URL in urls, self.desk != "playbook")
        self.assertEqual(OLD_LOW_URL in urls, self.desk == "playbook")
        self.assertLessEqual({LAUNCH_URL, HN_URL, OLD_HIGH_URL, NO_READ_URL}, urls)
        removed = bundle["deck_filters"]["gate"]["removed_by"]
        self.assertEqual(removed.get("category:business_policy"), 1)


class PlaybookWiringTest(DeskWiringCase, unittest.TestCase):
    desk = "playbook"
    day = "2026-12-01"

    def run_builder(self):
        build, common = load_script("playbook", "build_playbook_input", "playbook_common")
        processed = self.root / "data" / "processed"
        playbook = self.root / "data" / "playbook"
        write_json(processed / "runs" / "run0.json", {"items": rows(self.day)})
        write_json(processed / "runs_index.json", [{"run_at": f"{self.day}T13:00:00+00:00", "path": "run0.json"}])
        write_judge(processed)
        write_pool(self.root, self.day, self.desk)
        patches = [
            patch.object(common, "ROOT", self.root),
            patch.object(common, "PROCESSED_DIR", processed),
            patch.object(common, "PROCESSED_RUNS_DIR", processed / "runs"),
            patch.object(common, "PROCESSED_RUNS_INDEX", processed / "runs_index.json"),
            patch.object(common, "PLAYBOOK_DIR", playbook),
            patch.object(common, "PLAYBOOK_INPUT_DIR", playbook / "input"),
            patch.object(build, "PLAYBOOK_DIR", playbook),
            patch.object(build, "PLAYBOOK_INPUT_DIR", playbook / "input"),
            patch.object(build, "datetime", _fixed_datetime(datetime(2026, 12, 1, 22, 16, tzinfo=timezone.utc))),
            patch.object(sys, "argv", ["build_playbook_input.py", "--date", self.day, "--days", "1"]),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            build.main()
        return json.loads((playbook / "input" / f"{self.day}.json").read_text())

    def rows_of(self, bundle):
        return bundle["articles"]

    def test_must_consider_takes_not_credible_rows(self):
        bundle, _, _ = self.build()
        entries = {p["url"]: p for p in bundle["must_consider"]}
        self.assertIn(OLD_LOW_URL, entries)  # unjudged, community, 3 points
        self.assertFalse(entries[OLD_LOW_URL]["credible"])


STORE_NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)
STORE_DAY = "2026-12-02"


class StoreDeskCase(DeskWiringCase):
    def store(self):
        write_judge(self.root / "data" / "processed")
        write_pool(self.root, STORE_DAY, self.desk)
        return {f"sid{i}": row for i, row in enumerate(rows(STORE_DAY))}


class WikiWiringTest(StoreDeskCase, unittest.TestCase):
    desk = "wiki"

    def run_builder(self):
        (module,) = load_script("wiki-curator", "build_wiki_input")
        store, out = self.store(), self.root / "wiki-input.json"
        wiki = self.root / "data" / "wiki"
        # One topic already cites the launch.
        (wiki / "obstacles").mkdir(parents=True)
        (wiki / "obstacles" / "evaluation.md").write_text("---\nslug: evaluation\nevidence: [sid0]\n---\nBody\n")
        patches = [
            patch.object(module, "ROOT", self.root),
            patch.object(module, "WIKI_DIR", wiki),
            patch.object(module, "ENTRIES_DIR", wiki / "entries"),
            patch.object(module, "load_store", return_value=store),
            patch.object(module, "datetime", _fixed_datetime(STORE_NOW)),
            patch.object(sys, "argv", ["build_wiki_input.py", "--days", "7", "--out", str(out)]),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            module.main()
        return json.loads(out.read_text())

    def rows_of(self, bundle):
        return bundle["stories"]

    def test_stories_are_flat_one_per_story_with_areas_and_no_filed_story(self):
        bundle, stories, _ = self.build()
        self.assertNotIn("stories_by_area", bundle)
        sids = [s["sid"] for s in stories]
        self.assertEqual(len(sids), len(set(sids)))
        self.assertNotIn("sid0", sids)  # filed
        self.assertEqual(bundle["deck_filters"]["gate"]["removed_by"].get("filed"), 1)
        for row in stories:
            self.assertTrue(row["areas"])
            self.assertNotIn("filed_in", row)

    def test_gate_and_hn_floor(self):
        # The launch is filed here, so it leaves with the gate.
        bundle, stories, _ = self.build()
        urls = {row["url"] for row in stories}
        self.assertNotIn(LAUNCH_URL, urls)
        self.assertNotIn(POLICY_URL, urls)
        self.assertNotIn(OLD_LOW_URL, urls)
        self.assertLessEqual({HN_URL, DROP_URL, OLD_HIGH_URL, NO_READ_URL}, urls)


class FoundationsWiringTest(StoreDeskCase, unittest.TestCase):
    desk = "foundations"

    def run_builder(self):
        (module,) = load_script("foundations-curator", "build_foundations_input")
        store = self.store()
        foundations = self.root / "data" / "foundations"
        concept = foundations / "concepts" / "evals.md"
        concept.parent.mkdir(parents=True)
        concept.write_text("---\nslug: evals\nevidence:\n- {id: e1, sid: sid1, added: '2026-12-02'}\n---\nBody\n")
        patches = [
            patch.object(module, "ROOT", self.root),
            patch.object(module, "FOUNDATIONS_DIR", foundations),
            patch.object(module, "INPUT_DIR", foundations / "input"),
            patch.object(module, "load_store", return_value=store),
            patch.object(module, "datetime", _fixed_datetime(STORE_NOW)),
            patch.object(sys, "argv", ["build_foundations_input.py", "--days", "14"]),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            module.main()
        return json.loads((foundations / "input" / "latest.json").read_text())

    def rows_of(self, bundle):
        return bundle["candidate_stories"]

    def test_foundations_must_consider_is_empty(self):
        # k 0 (decisions-2026-12-08-round2.md): the key stays, always a list.
        bundle, stories, _ = self.build()
        self.assertEqual(bundle["must_consider"], [])
        by_url = {s["url"]: s for s in stories}
        self.assertEqual(by_url[HN_URL]["cited_in"], ["evals"])  # sid1
        self.assertIn(HN_URL, [s["url"] for s in bundle["candidate_stories"]])

    def test_k_8_would_list_the_same_bundle(self):
        # The empty list comes from k 0, not from an empty order: k 8 lists rows and skips the cited one.
        cfg = copy.deepcopy(desk_order.deck_select.load_config())
        cfg["desk_order"]["desks"]["foundations"]["must_consider"]["k"] = 8
        with patch.object(desk_order.deck_select, "load_config", return_value=cfg):
            bundle, _, _ = self.build()
        listed = [p["url"] for p in bundle["must_consider"]]
        self.assertIn(LAUNCH_URL, listed)
        self.assertNotIn(HN_URL, listed)


if __name__ == "__main__":
    unittest.main()
