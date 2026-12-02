"""What each editor desk's agent sees: bundles ranked by importance.

Every test runs a real bundle builder over a temp tree and reads the bundle it
wrote, so it asserts the file an agent is handed. The fixture is one launch
(GPT-6.2 Astra) reported by three publishers and a newer, single-publisher
Hacker News post that the Jev gate scored higher.
"""
from __future__ import annotations

import contextlib
import importlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "pipeline", ROOT / "tests"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import deck_importance  # noqa: E402
import hn_signal  # noqa: E402
from test_deck_bundle_plumbing import SCENARIOS, BundleCase, _fixed_datetime  # noqa: E402

LAUNCH_URL = "https://openai.com/index/gpt-6-2"
HN_URL = "https://a.example/show"
LAUNCH_TITLE = "Introducing GPT-6.2 Astra and Sol"
HN_TITLE = "Show HN: a tiny agent harness"
OLD_LOW_URL = "https://old.example/low"
OLD_HIGH_URL = "https://old.example/high"
NO_READ_URL = "https://old.example/no-read"


def story(url, title, source, published, **extra):
    return {
        "id": url,
        "url": url,
        "title": title,
        "source": source,
        "type": "news",
        "published": published,
        "summary": f"{title}. An evaluation and benchmark write-up.",
        **extra,
    }


def launch(published):
    return story(LAUNCH_URL, LAUNCH_TITLE, "openai_blog", published)


def hn_story(published):
    return story(HN_URL, HN_TITLE, "hackernews_ai", published)


def press(published_a, published_b):
    """Two more publishers of the same launch, only ever seen in the raw items."""
    return [
        story(
            "https://news.google.com/rss/articles/abc",
            "OpenAI ships GPT-6.2 Astra with a faster tier",
            "search_agent_engineering_news",
            published_a,
            publisher_domain="theverge.com",
        ),
        story(
            "https://simonwillison.net/2026/gpt-6-2",
            "Notes on GPT-6.2 Astra after a day of use",
            "simon_willison",
            published_b,
        ),
    ]


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def write_raw(root: Path, rows) -> None:
    by_day: dict[str, list] = {}
    for row in rows:
        by_day.setdefault(row["published"][:10], []).append(row)
    for day, day_rows in by_day.items():
        write_json(root / "data" / "raw" / day / "items.json", {"items": day_rows})


def write_judge_scores(processed: Path, scores: dict[str, float]) -> None:
    rows = [{"id": url, "url": url, "judge_score": score, "judge_verdict": "keep"} for url, score in scores.items()]
    write_json(processed / "classified.json", {"items": rows})


def hn_store(points: dict[str, int]) -> dict:
    return {
        "version": 1,
        "items": {str(100 + i): {"url": url, "points": n, "comments": 0} for i, (url, n) in enumerate(points.items())},
    }


class RecapBundleCase(BundleCase):
    """daily and weekly: BundleCase plus the raw items the index reads."""

    def scenario(self, *, late=False):
        s = self.s
        day = s["pub_in_window"][:10]
        if late:
            self.write_previous_bundle()
            launch_at = s["pub_late"]
            stamp = datetime.fromisoformat(launch_at.replace("Z", "+00:00"))
            extra = [(stamp + timedelta(minutes=10)).isoformat(), (stamp + timedelta(minutes=25)).isoformat()]
            run_at = s["run_after_prev"]
        else:
            launch_at, extra, run_at = f"{day}T09:00:00Z", [f"{day}T10:00:00Z", f"{day}T11:00:00Z"], s["run_in_window"]
        hn_at = f"{day}T12:00:00Z"
        rows = [launch(launch_at), hn_story(hn_at)]
        self.add_run(run_at, rows)
        write_raw(self.root, rows + press(*extra))
        write_judge_scores(self.processed, {LAUNCH_URL: 0.5, HN_URL: 0.99})
        self.hn_store = hn_store({HN_URL: 12})

    def build_bundle(self):
        with patch.object(self.common, "ROOT", self.root):
            return self.run_builder()

    def ranks(self, bundle):
        return [a["url"] for a in bundle["articles"]]


class RecapImportanceMixin:
    def test_three_publisher_launch_outranks_a_newer_higher_judge_score_hn_post(self):
        self.scenario()
        bundle = self.build_bundle()
        by_url = {a["url"]: a for a in bundle["articles"]}
        self.assertGreater(by_url[HN_URL]["judge_score"], by_url[LAUNCH_URL]["judge_score"])
        self.assertGreater(by_url[HN_URL]["published"], by_url[LAUNCH_URL]["published"])
        self.assertEqual(by_url[LAUNCH_URL]["importance"]["publishers"], 3)
        self.assertLess(self.ranks(bundle).index(LAUNCH_URL), self.ranks(bundle).index(HN_URL))
        self.assertEqual(bundle["must_consider"][0]["url"], LAUNCH_URL)
        self.assertIn("3 publishers", bundle["must_consider"][0]["reasons"])
        self.assertTrue(all("importance" in a for a in bundle["articles"]))

    def test_the_bundle_records_what_the_index_did(self):
        self.scenario()
        info = self.build_bundle()["importance"]
        self.assertEqual(info["errors"], [])
        self.assertGreaterEqual(info["items"], 4)
        self.assertGreaterEqual(info["events"], 2)
        self.assertEqual(info["config_version"], "importance-v1")
        self.assertIsInstance(info["build_seconds"], float)

    def test_a_late_arrival_is_scored_against_coverage_before_the_window_starts(self):
        self.scenario(late=True)
        bundle = self.build_bundle()
        late = next(a for a in bundle["articles"] if a["url"] == LAUNCH_URL)
        self.assertTrue(late["late_arrival"])
        self.assertEqual(late["importance"]["publishers"], 3)

    def test_an_index_failure_still_yields_a_bundle_in_the_old_order(self):
        self.scenario()
        with patch.object(deck_importance.ImportanceIndex, "build", side_effect=RuntimeError("index down")):
            bundle = self.build_bundle()
        self.assertEqual(self.ranks(bundle), [HN_URL, LAUNCH_URL])  # newest first
        self.assertEqual(bundle["must_consider"], [])
        self.assertIn("index down", " ".join(bundle["importance"]["errors"]))
        self.assertFalse(any("importance" in a for a in bundle["articles"]))

    def test_an_annotation_failure_still_yields_a_bundle_in_the_old_order(self):
        self.scenario()
        with patch.object(deck_importance, "annotate", side_effect=RuntimeError("annotate down")):
            bundle = self.build_bundle()
        self.assertEqual(self.ranks(bundle), [HN_URL, LAUNCH_URL])
        self.assertIn("annotate down", " ".join(bundle["importance"]["errors"]))
        self.assertFalse(any("importance" in a for a in bundle["articles"]))


class DailyImportanceTest(RecapImportanceMixin, RecapBundleCase, unittest.TestCase):
    kind = "daily"


class WeeklyImportanceTest(RecapImportanceMixin, RecapBundleCase, unittest.TestCase):
    kind = "weekly"


# --- Playbook ------------------------------------------------------------

PLAYBOOK_NOW = datetime(2026, 12, 1, 22, 16, 22, tzinfo=timezone.utc)
DAY = "2026-12-01"


def load_playbook_builder():
    scripts = ROOT / ".agents" / "skills" / "playbook" / "scripts"
    for name in ("playbook_common", "build_playbook_input"):
        sys.modules.pop(name, None)
    sys.path.insert(0, str(scripts))
    try:
        return importlib.import_module("build_playbook_input"), importlib.import_module("playbook_common")
    finally:
        sys.path.remove(str(scripts))


def old_hn_rows(day_prefix):
    stale = f"{day_prefix}T02:00:00Z"  # 20h before the fixed build time
    return [
        story(OLD_LOW_URL, "Show HN: a low-vote harness", "hackernews_ai", stale),
        story(OLD_HIGH_URL, "Show HN: a well-voted harness", "hackernews_ai", stale),
        story(NO_READ_URL, "Show HN: a harness with no stored read", "hackernews_ai", stale),
    ]


OLD_HN_POINTS = {OLD_LOW_URL: 3, OLD_HIGH_URL: 25}


class PlaybookImportanceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.processed = self.root / "data" / "processed"
        self.playbook = self.root / "data" / "playbook"
        (self.processed / "runs").mkdir(parents=True)
        self.build, self.common = load_playbook_builder()
        self.runs = []
        self.hn = hn_store({HN_URL: 12, **OLD_HN_POINTS})

    def run_builder(self):
        rows = [launch(f"{DAY}T09:00:00Z"), hn_story(f"{DAY}T12:00:00Z"), *old_hn_rows(DAY)]
        write_json(self.processed / "runs" / "run0.json", {"items": rows})
        write_json(self.processed / "runs_index.json", [{"run_at": f"{DAY}T10:00:00+00:00", "path": "run0.json"}])
        write_raw(self.root, rows + press(f"{DAY}T10:00:00Z", f"{DAY}T11:00:00Z"))
        write_judge_scores(self.processed, {LAUNCH_URL: 0.5, HN_URL: 0.99})
        patches = [
            patch.object(self.common, "ROOT", self.root),
            patch.object(self.common, "PROCESSED_DIR", self.processed),
            patch.object(self.common, "PROCESSED_RUNS_DIR", self.processed / "runs"),
            patch.object(self.common, "PROCESSED_RUNS_INDEX", self.processed / "runs_index.json"),
            patch.object(self.common, "PLAYBOOK_DIR", self.playbook),
            patch.object(self.common, "PLAYBOOK_INPUT_DIR", self.playbook / "input"),
            patch.object(self.build, "PLAYBOOK_DIR", self.playbook),
            patch.object(self.build, "PLAYBOOK_INPUT_DIR", self.playbook / "input"),
            patch.object(hn_signal, "load_store", return_value=self.hn),
            patch.object(self.build, "datetime", _fixed_datetime(PLAYBOOK_NOW)),
            patch.object(sys, "argv", ["build_playbook_input.py", "--date", DAY, "--days", "1"]),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.build.main()
        return json.loads((self.playbook / "input" / f"{DAY}.json").read_text())

    def urls(self, bundle):
        return [a["url"] for a in bundle["articles"]]

    def test_three_publisher_launch_outranks_a_newer_higher_judge_score_hn_post(self):
        bundle = self.run_builder()
        urls = self.urls(bundle)
        self.assertLess(urls.index(LAUNCH_URL), urls.index(HN_URL))
        by_url = {a["url"]: a for a in bundle["articles"]}
        self.assertGreater(by_url[HN_URL]["judge_score"], by_url[LAUNCH_URL]["judge_score"])
        self.assertEqual(bundle["must_consider"][0]["url"], LAUNCH_URL)
        self.assertEqual(bundle["importance"]["errors"], [])
        self.assertTrue(all("importance" in a for a in bundle["articles"]))

    def test_an_index_failure_still_yields_a_bundle(self):
        with patch.object(deck_importance.ImportanceIndex, "build", side_effect=RuntimeError("index down")):
            bundle = self.run_builder()
        self.assertEqual(bundle["must_consider"], [])
        self.assertIn(LAUNCH_URL, self.urls(bundle))
        self.assertIn("index down", " ".join(bundle["importance"]["errors"]))
        self.assertFalse(any("importance" in a for a in bundle["articles"]))

    def test_old_low_vote_hn_story_is_dropped_and_the_rest_kept(self):
        bundle = self.run_builder()
        urls = set(self.urls(bundle))
        self.assertNotIn(OLD_LOW_URL, urls)
        self.assertLessEqual({OLD_HIGH_URL, NO_READ_URL, HN_URL, LAUNCH_URL}, urls)
        self.assertEqual(bundle["deck_filters"]["hn_floor"]["dropped"], 1)
        points = {a["url"]: a.get("hn_points") for a in bundle["articles"]}
        self.assertEqual(points[OLD_HIGH_URL], 25)


# --- wiki and Foundations -------------------------------------------------

STORE_NOW = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)
STORE_DAY = "2026-12-02"


def load_script(skill: str, name: str):
    scripts = ROOT / ".agents" / "skills" / skill / "scripts"
    sys.modules.pop(name, None)
    sys.path.insert(0, str(scripts))
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(str(scripts))


class StoreDeckCase:
    """wiki and Foundations read the durable story store, not run snapshots."""

    skill = ""
    script = ""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.module = load_script(self.skill, self.script)
        self.hn = hn_store({HN_URL: 12, **OLD_HN_POINTS})

    def store(self):
        rows = [launch(f"{STORE_DAY}T09:00:00Z"), hn_story(f"{STORE_DAY}T12:00:00Z"), *old_hn_rows(STORE_DAY)]
        write_raw(self.root, rows + press(f"{STORE_DAY}T10:00:00Z", f"{STORE_DAY}T11:00:00Z"))
        write_judge_scores(self.root / "data" / "processed", {LAUNCH_URL: 0.5, HN_URL: 0.99})
        return {f"sid{i}": row for i, row in enumerate(rows)}

    def run_builder(self):
        raise NotImplementedError

    def stories(self, bundle):
        raise NotImplementedError

    def test_three_publisher_launch_outranks_a_newer_higher_judge_score_hn_post(self):
        bundle = self.run_builder()
        urls = [s["url"] for s in self.stories(bundle)]
        self.assertLess(urls.index(LAUNCH_URL), urls.index(HN_URL))
        by_url = {s["url"]: s for s in self.stories(bundle)}
        self.assertGreater(by_url[HN_URL]["judge_score"], by_url[LAUNCH_URL]["judge_score"])
        self.assertEqual(by_url[LAUNCH_URL]["importance"]["publishers"], 3)
        self.assertEqual(bundle["must_consider"][0]["url"], LAUNCH_URL)
        self.assertEqual(bundle["importance"]["errors"], [])
        self.assertTrue(all("importance" in s for s in self.stories(bundle)))

    def test_an_index_failure_still_yields_a_bundle(self):
        with patch.object(deck_importance.ImportanceIndex, "build", side_effect=RuntimeError("index down")):
            bundle = self.run_builder()
        self.assertEqual(bundle["must_consider"], [])
        self.assertIn(LAUNCH_URL, [s["url"] for s in self.stories(bundle)])
        self.assertIn("index down", " ".join(bundle["importance"]["errors"]))
        self.assertFalse(any("importance" in s for s in self.stories(bundle)))

    def test_old_low_vote_hn_story_is_dropped_and_the_rest_kept(self):
        bundle = self.run_builder()
        urls = {s["url"] for s in self.stories(bundle)}
        self.assertNotIn(OLD_LOW_URL, urls)
        self.assertLessEqual({OLD_HIGH_URL, NO_READ_URL, HN_URL, LAUNCH_URL}, urls)
        self.assertEqual(bundle["deck_filters"]["hn_floor"]["dropped"], 1)


class WikiImportanceTest(StoreDeckCase, unittest.TestCase):
    skill, script = "wiki-curator", "build_wiki_input"

    def run_builder(self):
        store, out = self.store(), self.root / "wiki-input.json"
        wiki = self.root / "data" / "wiki"
        patches = [
            patch.object(self.module, "ROOT", self.root),
            patch.object(self.module, "WIKI_DIR", wiki),
            patch.object(self.module, "ENTRIES_DIR", wiki / "entries"),
            patch.object(self.module, "load_store", return_value=store),
            patch.object(hn_signal, "load_store", return_value=self.hn),
            patch.object(self.module, "datetime", _fixed_datetime(STORE_NOW)),
            patch.object(sys, "argv", ["build_wiki_input.py", "--days", "7", "--out", str(out)]),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.module.main()
        return json.loads(out.read_text())

    def stories(self, bundle):
        # every story here matches the same area (its summary says "benchmark")
        return bundle["stories_by_area"]["evaluation"]


class FoundationsImportanceTest(StoreDeckCase, unittest.TestCase):
    skill, script = "foundations-curator", "build_foundations_input"

    def run_builder(self):
        store = self.store()
        foundations = self.root / "data" / "foundations"
        patches = [
            patch.object(self.module, "ROOT", self.root),
            patch.object(self.module, "FOUNDATIONS_DIR", foundations),
            patch.object(self.module, "INPUT_DIR", foundations / "input"),
            patch.object(self.module, "load_store", return_value=store),
            patch.object(hn_signal, "load_store", return_value=self.hn),
            patch.object(self.module, "datetime", _fixed_datetime(STORE_NOW)),
            patch.object(sys, "argv", ["build_foundations_input.py", "--days", "14"]),
        ]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            self.module.main()
        return json.loads((foundations / "input" / "latest.json").read_text())

    def stories(self, bundle):
        return bundle["candidate_stories"]


if __name__ == "__main__":
    unittest.main()
