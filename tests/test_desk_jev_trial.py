"""The desk Jev trial harness: bundle selection, the production requests, the answer cache, the budget and the answers format."""

from __future__ import annotations

import email.message
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "pipeline"))

import desk_fit  # noqa: E402
import desk_jev_trial as trial_lib  # noqa: E402
import judge  # noqa: E402
import judged_pool  # noqa: E402
import reader_labels  # noqa: E402
import reader_rank  # noqa: E402

LONG = "We measured tool-call latency on a production agent fleet and cut it by 40% by caching tool schemas. " * 6
RAW_LONG = "The raw summary the collector stored, longer than the bundle's copy. " * 12
FIT_DESKS = {"playbook", "foundations", "wiki"}


def write(root: Path, rel: str, payload: object) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def git(repo: Path, *args: str, when: str | None = None) -> None:
    env = {**os.environ, **({"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when} if when else {})}
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
         "-c", "core.hooksPath=/dev/null", *args],
        check=True, capture_output=True, env=env,
    )


def commit(repo: Path, message: str, when: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--no-verify", "-m", message, when=f"{when}T12:00:00+00:00")


def article(url: str, title: str, source: str = "example_blog", summary: str = "bundle copy", **extra: object) -> dict:
    return {"url": url, "title": title, "source": source, "summary": summary, "type": "news",
            "published": "2026-10-05T08:00:00Z", **extra}


class SelectTest(unittest.TestCase):
    """select reads each bundle as its routine committed it and joins rows to the raw text the feed judged."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        repo = self.repo
        git(repo.parent, "init", "-q", str(repo))
        # The collector rewrites a day's raw file each run: the paper is only in the day's first version.
        write(repo, "data/raw/2026-10-05/items.json", [
            {"url": "https://ex.com/a/", "title": "A", "source": "example_blog", "summary": RAW_LONG},
            {"url": "https://ex.com/c", "title": "C", "source": "hackernews_ai",
             "summary": "Article URL: https://ex.com/c Comments URL: https://news.ycombinator.com/item?id=1 Points: 5 # Comments: 2"},
        ])
        write(repo, "data/raw/2026-10-06/items.json", [
            {"url": "http://arxiv.org/abs/2610.00001v1", "title": "P", "source": "arxiv_cs_ai", "summary": "Paper abstract. " * 40},
        ])
        commit(repo, "chore(data): raw", "2026-10-06")
        write(repo, "data/raw/2026-10-06/items.json", [])
        write(repo, "data/playbook/input/2026-10-06.json", {"articles": [
            article("https://ex.com/a/", "A"),
            article("https://ex.com/b#section", "B"),
            article("http://arxiv.org/abs/2610.00001v1", "P", source="arxiv_cs_ai", type="paper"),
        ]})
        commit(repo, "playbook: edition 2026-10-06", "2026-10-06")
        write(repo, "data/playbook/input/2026-10-09.json", {"articles": [
            article("https://ex.com/a", "A again"),
            article("https://ex.com/c", "C", source="hackernews_ai"),
        ]})
        commit(repo, "playbook: edition 2026-10-09", "2026-10-09")
        write(repo, "data/playbook/input/2026-10-27.json", {"articles": [article("https://ex.com/late", "Late")]})
        commit(repo, "playbook: edition 2026-10-27", "2026-10-27")
        # A later rebuild of an old bundle: the agent never read row D.
        write(repo, "data/playbook/input/2026-10-06.json", {"articles": [article("https://ex.com/d", "D")]})
        commit(repo, "fix(playbook): rebuild", "2026-11-01")
        write(repo, "data/wiki/input/latest.json", {"stories_by_area": {"memory": [article("https://ex.com/w1", "W1")]}})
        commit(repo, "wiki: memory", "2026-12-03")
        write(repo, "data/wiki/input/latest.json", {"stories_by_area": {"cost": [article("https://ex.com/chore", "Chore")]}})
        commit(repo, "chore(data): refresh feed artifacts", "2026-12-04")
        write(repo, "data/wiki/input/latest.json", {"stories_by_area": {
            "memory": [article("https://ex.com/w2", "W2")], "cost": [article("https://ex.com/w2/", "W2 twice")],
        }})
        commit(repo, "wiki: cost", "2026-12-05")
        write(repo, "data/weekly/input/2026-W49.json", {"generated_at": "2026-12-04T21:00:00Z", "articles": [article("https://ex.com/wk", "Wk")]})
        self.trial = trial_lib.Trial(Path(self.tmp.name) / "trials" / "t")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_bundles_are_listed_newest_first_and_picked_by_day(self):
        bundles = trial_lib.list_bundles("playbook", self.repo)
        self.assertEqual([b.id for b in bundles], ["2026-10-27", "2026-10-09", "2026-10-06"])
        picked = trial_lib.pick_bundles(bundles, last=5, until="2026-10-26")
        self.assertEqual([b.label for b in picked], ["playbook/2026-10-09", "playbook/2026-10-06"])
        wiki = trial_lib.list_bundles("wiki", self.repo)
        self.assertEqual([b.date for b in wiki], ["2026-12-05", "2026-12-03"], "only routine commits are wiki bundles")
        weekly = trial_lib.list_bundles("weekly", self.repo)
        self.assertEqual([(b.id, b.ref, b.date) for b in weekly], [("2026-W49", None, "2026-12-04")], "an uncommitted bundle is read too")

    def test_rows_are_deduplicated_and_carry_the_raw_text(self):
        picked = trial_lib.select(self.trial, "playbook", last=5, until="2026-10-26", repo=self.repo)
        rows = self.trial.load_rows()["rows"]
        a, b, c, p = (judged_pool.normalize_url(u) for u in (
            "https://ex.com/a/", "https://ex.com/b#section", "https://ex.com/c", "http://arxiv.org/abs/2610.00001v1"))
        self.assertEqual(set(rows), {a, b, c, p}, "one row per normalized URL, and not the rebuilt bundle's row D")
        self.assertEqual((picked.new_rows, picked.new_from_raw, picked.total_rows), (4, 3, 4))
        self.assertEqual(rows[a]["bundles"], ["playbook/2026-10-06", "playbook/2026-10-09"])
        self.assertEqual((rows[a]["summary"], rows[a]["evidence_from"]), (RAW_LONG.strip(), "raw"))
        self.assertEqual(rows[p]["summary"], ("Paper abstract. " * 40).strip(), "found in an earlier commit of the raw day file")
        self.assertNotIn("summary", rows[c], "the build strips the Hacker News boilerplate and leaves no text")
        self.assertEqual((rows[b]["summary"], rows[b]["evidence_from"]), ("bundle copy", "bundle"))
        self.assertEqual((rows[c]["source_role"], rows[p]["source_role"]), ("community", "research"))

        before = self.trial.rows_path.read_bytes()
        trial_lib.select(self.trial, "playbook", last=5, until="2026-10-26", repo=self.repo)
        self.assertEqual(self.trial.rows_path.read_bytes(), before, "the same selection again changes nothing")

    def test_selections_merge_into_one_row_list(self):
        trial_lib.select(self.trial, "playbook", last=5, until="2026-10-26", repo=self.repo)
        trial_lib.select(self.trial, "wiki", last=1, repo=self.repo)
        state = self.trial.load_rows()
        self.assertEqual(len(state["rows"]), 5, "the wiki bundle's two areas hold one story")
        wiki_labels = [label for label in state["bundles"] if label.startswith("wiki/")]
        self.assertEqual(len(wiki_labels), 1)
        self.assertTrue(wiki_labels[0].startswith("wiki/2026-12-05@"))
        self.assertEqual(state["rows"]["https://ex.com/w2"]["bundles"], wiki_labels)

    def test_a_flat_wiki_bundle_and_an_area_grouped_one_both_give_their_rows(self):
        flat = {"stories": [article("https://ex.com/w3", "W3"), article("https://ex.com/w4", "W4")]}
        grouped = {"stories_by_area": {"memory": [article("https://ex.com/w3", "W3")], "cost": [article("https://ex.com/w4", "W4")]}}
        for payload in (flat, grouped):
            self.assertEqual([row["url"] for row in trial_lib.bundle_rows("wiki", payload)], ["https://ex.com/w3", "https://ex.com/w4"])


ROWS = {
    "https://ex.com/long": {"url": "https://ex.com/long", "title": "Schema caching", "source": "example_blog",
                            "source_role": "practitioner", "type": "news", "summary": LONG, "bundles": ["playbook/2026-10-06"],
                            "evidence_from": "raw"},
    "https://x.com/a/status/1": {"url": "https://x.com/a/status/1", "title": "A post", "source": "x_watch_a",
                                 "source_role": "practitioner", "type": "opinion", "summary": "Short take with a number: 3x.",
                                 "evidence_complete": True, "bundles": ["weekly/2026-W49"], "evidence_from": "raw"},
    "https://news.google.com/x": {"url": "https://news.google.com/x", "title": "Snippet", "source": "search_agents",
                                  "source_role": "search", "type": "news", "summary": "A 40-character search snippet here.",
                                  "bundles": ["wiki/2026-12-05@abc"], "evidence_from": "raw"},
    "https://ex.com/teaser": {"url": "https://ex.com/teaser#top", "title": "Teaser", "source": "example_blog",
                              "source_role": "first_party", "type": "news", "summary": "Read more on our blog.",
                              "bundles": ["foundations/2026-12-04"], "evidence_from": "raw"},
}


class Counting(trial_lib.FixtureProvider):
    calls: list[tuple[str, str]] = []
    fail_urls: set[str] = set()

    def score(self, item, cfg):
        Counting.calls.append((item["url"], str(cfg.get("version"))))
        if item["url"] in Counting.fail_urls and cfg is not None and "rubrics" in cfg:
            raise RuntimeError("openrouter_http_500: try later")
        return super().score(item, cfg)


class RunTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.trial = trial_lib.Trial(Path(self.tmp.name) / "t")
        self.trial.save_rows({"name": "t", "updated_at": None, "bundles": {}, "rows": ROWS})
        self.judge_cfg = judge.load_judge_config()
        self.fetched: list[list[str]] = []
        Counting.calls = []
        Counting.fail_urls = set()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def fetch(self, items, **settings):
        self.fetched.append([item["url"] for item in items])
        return {"https://ex.com/teaser": LONG}

    def evidence(self, rows):
        with redirect_stdout(io.StringIO()):
            return trial_lib.gather_evidence(self.trial, rows, self.judge_cfg, fetch_map=self.fetch)

    def sets(self, names=trial_lib.SETS):
        return trial_lib.question_sets(names, self.trial.responses_dir("fixture"))

    def run_trial(self, max_usd=1.0, retries=1, workers=2):
        rows = self.trial.load_rows()["rows"]
        evidence = self.evidence(rows)
        result = trial_lib.run_trial(self.trial, self.sets(), rows, evidence, max_usd=max_usd, provider_factory=Counting,
                                     workers=workers, retries=retries, backoff=0)
        return result, trial_lib.write_outputs(self.trial, rows, evidence)

    def test_requests_are_the_production_requests(self):
        gate, reader, fit = self.sets()
        reader_cfg = reader_rank.load_config()
        article = trial_lib.judge_item(ROWS["https://ex.com/long"], None)
        post = trial_lib.judge_item(ROWS["https://x.com/a/status/1"], None)
        self.assertEqual(gate.payload(article), judge.build_systemone_payload(article, self.judge_cfg))
        self.assertEqual(gate.payload(post), judge.build_systemone_payload(post, self.judge_cfg))
        self.assertIn("filler", gate.payload(post)["questions"], "an X post gets the opinion rubric, as in the feed")
        production_reader = judge.build_systemone_payload(article, reader_labels.request_config(self.judge_cfg, reader_cfg))
        self.assertEqual(reader.payload(article), production_reader)
        fit_payload = fit.payload(article)
        self.assertEqual(set(fit_payload["questions"]), {f"desk_{desk}" for desk in FIT_DESKS})
        production_fit = desk_fit.request_config(self.judge_cfg, reader_cfg, trial_lib.load_fit_config())
        self.assertEqual(fit_payload, judge.build_systemone_payload(article, production_fit), "the production desk-fit request")
        self.assertTrue(all(q["type"] == "noul" for q in fit_payload["questions"].values()))
        self.assertEqual((fit_payload["state"], fit_payload["model"]), (production_reader["state"], production_reader["model"]))
        self.assertNotEqual(gate.rubric(article), gate.rubric(post), "the opinion rubric is cached apart")

    def test_run_writes_the_answers_format(self):
        result, answers = self.run_trial()
        self.assertEqual((result.asked, result.answered, result.errors, result.budget_stop), (9, 9, 0, False))
        self.assertEqual([sorted(batch) for batch in self.fetched],
                         [["https://ex.com/long", "https://ex.com/teaser#top", "https://news.google.com/x"]],
                         "an X post is its own evidence and is not fetched")
        on_disk = json.loads(self.trial.answers_path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk, answers)
        self.assertEqual(set(answers), {"name", "created_at", "rubrics", "rows"})
        self.assertEqual(answers["rubrics"], {"gate": "feed-quality-v3;opinion:opinion-quality-v1", "reader": "reader-v1",
                                              "desk_fit": "desk-fit-v1"})
        self.assertEqual(set(answers["rows"]), {judged_pool.normalize_url(row["url"]) for row in ROWS.values()})
        for key in ("https://ex.com/long", "https://x.com/a/status/1", "https://ex.com/teaser"):
            entry = answers["rows"][key]
            self.assertEqual(list(entry), ["gate", "reader", "desk_fit", "evidence_chars", "error"])
            self.assertEqual(set(entry["gate"]), {"score", "verdict", "category"})
            self.assertIn(entry["gate"]["verdict"], {"keep", "review", "drop"})
            self.assertEqual(list(entry["reader"]), ["job", "distance", "measured", "actionable", "rubric"])
            self.assertEqual(set(entry["desk_fit"]), FIT_DESKS)
            self.assertTrue(all(0.0 <= value <= 1.0 for value in entry["desk_fit"].values()))
            self.assertIsInstance(entry["evidence_chars"], int)
            self.assertIsNone(entry["error"])
        self.assertIsNone(answers["rows"]["https://x.com/a/status/1"]["gate"]["category"], "the opinion rubric has no category question")
        self.assertEqual(answers["rows"]["https://ex.com/teaser"]["evidence_chars"], len(LONG.strip()), "the fetched page is the evidence")
        thin = answers["rows"]["https://news.google.com/x"]
        self.assertEqual((thin["gate"], thin["reader"], thin["desk_fit"], thin["error"]), (None, None, None, "insufficient_evidence"))
        report = self.trial.report_path.read_text(encoding="utf-8")
        self.assertIn("Synthetic answers", report)
        self.assertIn("| gate | 3 | 0 |", report)

    def test_a_rerun_asks_only_what_is_unanswered(self):
        Counting.fail_urls = {"https://ex.com/long"}
        first, answers = self.run_trial(retries=1)
        self.assertEqual((first.asked, first.answered, first.errors), (9, 8, 1))
        self.assertEqual(Counting.calls.count(("https://ex.com/long", "feed-quality-v3")), 2, "one retry, then the error is recorded")
        failed = answers["rows"]["https://ex.com/long"]
        self.assertIsNone(failed["gate"])
        self.assertIn("gate: RuntimeError: openrouter_http_500", failed["error"])
        self.assertIsNotNone(failed["reader"], "one set's error leaves the row's other answers")

        Counting.fail_urls, Counting.calls = set(), []
        second, answers = self.run_trial()
        self.assertEqual(Counting.calls, [("https://ex.com/long", "feed-quality-v3")], "only the failed request is asked again")
        self.assertEqual((second.asked, answers["rows"]["https://ex.com/long"]["error"]), (1, None))
        self.assertEqual(self.fetched[1:], [], "evidence is fetched once")

        Counting.calls = []
        before = self.trial.answers_path.read_text(encoding="utf-8")
        third, _answers = self.run_trial()
        self.assertEqual((third.asked, Counting.calls), (0, []))
        self.assertEqual(self.trial.answers_path.read_text(encoding="utf-8"), before)

    def test_the_budget_stops_before_the_limit(self):
        rows = self.trial.load_rows()["rows"]
        evidence = self.evidence(rows)
        tasks, _thin = trial_lib.plan(rows, self.sets(), evidence, {})
        limit = tasks[0].usd + tasks[1].usd + 1e-12
        result = trial_lib.run_trial(self.trial, self.sets(), rows, evidence, max_usd=limit, provider_factory=Counting,
                                     workers=1, retries=0, backoff=0)
        self.assertEqual((result.asked, result.budget_stop, result.unasked), (2, True, len(tasks) - 2))
        self.assertLessEqual(result.usd, limit)
        answers = trial_lib.write_outputs(self.trial, rows, evidence)
        asked = sum(entry[name] is not None for entry in answers["rows"].values() for name in trial_lib.SETS)
        self.assertEqual(asked, 2)
        self.assertTrue(all(entry["error"] in (None, "insufficient_evidence") for entry in answers["rows"].values()),
                        "a request the budget kept back is not an error")

    def test_the_estimate_counts_what_a_run_would_ask(self):
        rows = self.trial.load_rows()["rows"]
        before = trial_lib.estimate_lines(rows, self.sets(), {}, {}, self.judge_cfg)
        self.assertIn("pending_evidence=4", before[0])
        self.assertIn("set=gate rubric=feed-quality-v3;opinion:opinion-quality-v1 requests=2..4", before[1],
                      "low asks the two rows whose own text clears the floor, high all four")
        evidence = self.evidence(rows)
        known = trial_lib.estimate_lines(rows, self.sets(), evidence, {}, self.judge_cfg)
        self.assertIn("total requests=9 ", known[4])
        tasks, _thin = trial_lib.plan(rows, self.sets(), evidence, {})
        self.assertIn(f"estimated_usd={sum(t.usd for t in tasks):.4f}", known[4])
        self.run_trial()
        done = trial_lib.estimate_lines(rows, self.sets(), evidence, self.trial.load_log(), self.judge_cfg)
        self.assertIn("total requests=0 ", done[4])

    def test_the_command_line_runs_offline_and_keeps_one_provider_per_trial(self):
        argv = ["--root", str(self.trial.dir.parent), "--name", "t"]
        with redirect_stdout(io.StringIO()) as out:
            trial_lib.main(["run", *argv, "--max-usd", "1", "--provider", "fixture", "--no-fetch", "--workers", "2"])
        self.assertIn("desk_trial_run provider=fixture asked=6 answered=6", out.getvalue(),
                      "with no fetch, the teaser stays under the floor")
        self.assertFalse(self.trial.evidence_path.exists(), "--no-fetch saves no evidence")
        with self.assertRaises(SystemExit) as stop:
            trial_lib.main(["run", *argv, "--max-usd", "1", "--provider", "openrouter"])
        self.assertIn("holds fixture answers", str(stop.exception))
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            trial_lib.main(["run", "--name", "t", "--provider", "fixture"])  # --max-usd is required


class FitConfigTest(unittest.TestCase):
    def test_the_desk_questions_are_yes_or_no_questions_per_desk(self):
        cfg = trial_lib.load_fit_config()
        self.assertEqual(set(cfg["questions"]), FIT_DESKS)
        questions = desk_fit.questions(cfg)
        self.assertTrue(all(q["instructions"].startswith("The reader is an engineer") for q in questions.values()))

    def test_a_question_that_is_not_yes_or_no_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fit.yaml"
            path.write_text('version: v\nquestions:\n  playbook: {type: choice, asks: "Which one?"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                trial_lib.load_fit_config(path)


def traction_row(url: str, source: str, role: str, **extra: object) -> dict:
    return {"url": url, "title": url, "source": source, "source_role": role, "type": "news", **extra}


TRACTION_ROWS = {judged_pool.normalize_url(row["url"]): row for row in (
    traction_row("https://github.com/acme/agent/releases/tag/v1", "acme_releases", "release"),
    traction_row("https://github.com/acme/agent", "hackernews_ai", "community"),
    traction_row("https://github.com/acme/agent/issues/3", "hackernews_ai", "community"),
    traction_row("http://arxiv.org/abs/2610.00001v1", "arxiv_cs_ai", "research"),
    traction_row("http://arxiv.org/abs/2610.00002v2", "arxiv_cs_ai", "research"),
    traction_row("https://ex.com/show", "hackernews_ai", "community"),
    traction_row("https://ex.com/dead", "hackernews_ai", "community"),
    traction_row("https://ex.com/post", "example_blog", "practitioner"),
)}
HN_IDS = {"https://github.com/acme/agent": "40", "https://github.com/acme/agent/issues/3": None,
          "https://ex.com/show": "41", "https://ex.com/dead": "42"}
HN_ITEMS = {"40": {"score": 3, "descendants": 1}, "41": {"score": 15, "descendants": 4}, "42": {"score": 9, "dead": True}}


class TractionWorld:
    """The outside services: an answer per key, and keys whose request fails."""

    def __init__(self) -> None:
        self.answers = {
            "github_stars": {"acme/agent": 250},
            "hf_upvotes": {"2610.00001": 12, "2610.00002": None},
            "arxiv_accepted": {"2610.00001": 1},
        }
        self.down: set[str] = set()
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def reader(self, field: str):
        def fetch(keys: list[str]) -> dict:
            self.calls.append((field, tuple(keys)))
            if self.down & set(keys):
                raise ConnectionError("connection reset")
            return {key: self.answers[field][key] for key in keys if key in self.answers[field]}
        return fetch

    def signals(self) -> tuple:
        return tuple(
            trial_lib.traction.Signal(s.field, s.key, self.reader(s.field), s.batch, s.refresh_hours, 0.0)
            for s in trial_lib.traction.SIGNALS
        )

    def hn_item(self, item_id: str) -> dict:
        self.calls.append(("hn", (item_id,)))
        if item_id in self.down:
            raise ConnectionError("connection reset")
        return HN_ITEMS.get(item_id)


class TractionTest(unittest.TestCase):
    """traction reads each row's outside pickup with the production fetchers, once, and keeps failures to read again."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.trial = trial_lib.Trial(Path(self.tmp.name) / "t")
        self.world = TractionWorld()
        self.patches = [
            unittest.mock.patch.object(trial_lib.traction, "SIGNALS", self.world.signals()),
            unittest.mock.patch.object(trial_lib.hn_signal, "fetch_item", self.world.hn_item),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self) -> None:
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    def backfill(self) -> dict:
        trial_lib.backfill_traction(TRACTION_ROWS, self.trial.load_traction(), trial_lib.traction_lookups(HN_IDS), self.trial.save_traction)
        return json.loads(self.trial.traction_path.read_text(encoding="utf-8"))

    def test_each_count_is_read_once_and_only_where_it_applies(self):
        with redirect_stdout(io.StringIO()):
            saved = self.backfill()
        self.assertEqual(saved["rows"], {
            "https://github.com/acme/agent/releases/tag/v1": {"github_stars": 250},
            "https://github.com/acme/agent": {"github_stars": 250, "hn_comments": 1, "hn_points": 3},
            "http://arxiv.org/abs/2610.00001v1": {"arxiv_accepted": 1, "hf_upvotes": 12},
            "http://arxiv.org/abs/2610.00002v2": {"hf_upvotes": None},
            "https://ex.com/show": {"hn_comments": 4, "hn_points": 15},
            "https://ex.com/dead": {"hn_comments": None, "hn_points": None},
        }, "an issue page takes no stars, a blog post no count, a paper with no Hugging Face page a null read")
        self.assertEqual(saved["errors"], {"http://arxiv.org/abs/2610.00002v2": {"arxiv_accepted": "not in the answer"}})
        self.assertIsNotNone(saved["checked_at"])
        self.assertEqual(self.world.calls.count(("github_stars", ("acme/agent",))), 1, "two rows of one repository: one read")
        self.assertIn(("arxiv_accepted", ("2610.00001", "2610.00002")), self.world.calls, "the arXiv API takes a batch")

    def test_a_rerun_reads_only_what_failed_and_clears_the_error(self):
        self.world.down = {"2610.00001", "41"}
        with redirect_stdout(io.StringIO()):
            first = self.backfill()
        self.assertEqual(first["errors"]["https://ex.com/show"], dict.fromkeys(("hn_comments", "hn_points"), "ConnectionError: connection reset"))
        self.assertNotIn("http://arxiv.org/abs/2610.00001v1", first["rows"])
        self.world.down = set()
        self.world.answers["arxiv_accepted"]["2610.00002"] = 0
        self.world.calls.clear()
        with redirect_stdout(io.StringIO()):
            second = self.backfill()
        self.assertEqual(sorted(self.world.calls), [
            ("arxiv_accepted", ("2610.00001", "2610.00002")), ("hf_upvotes", ("2610.00001",)), ("hn", ("41",)),
        ])
        self.assertEqual(second["errors"], {})
        self.assertEqual(second["rows"]["http://arxiv.org/abs/2610.00002v2"], {"arxiv_accepted": 0, "hf_upvotes": None})
        self.assertEqual(second["rows"]["https://ex.com/show"], {"hn_comments": 4, "hn_points": 15})

        self.world.calls.clear()
        with redirect_stdout(io.StringIO()):
            self.backfill()
        self.assertEqual(self.world.calls, [], "a complete backfill reads nothing again")

    def test_requests_of_one_lookup_start_spacing_seconds_apart(self):
        now = [0.0]
        waits: list[float] = []

        def fetch(keys):
            now[0] += 1.0
            return {key: {"n": 1} for key in keys}

        def sleep(seconds):
            waits.append(seconds)
            now[0] += seconds

        lookup = trial_lib.Lookup(("n",), lambda row: row["url"], fetch, batch=1, spacing=3.0)
        rows = {u: {"url": u} for u in ("a", "b", "c")}
        state = {"rows": {}, "errors": {}}
        with redirect_stdout(io.StringIO()):
            trial_lib.backfill_traction(rows, state, [lookup], lambda _state: None, sleep=sleep, clock=lambda: now[0])
        self.assertEqual(waits, [2.0, 2.0], "each request waits out the rest of the 3 seconds after the previous one started")
        self.assertEqual(set(state["rows"]), {"a", "b", "c"})

    def test_a_rate_limit_is_waited_out_and_the_request_sent_again(self):
        answers = iter([429, 429, {"a": {"n": 4}}])
        waits: list[float] = []

        def fetch(keys):
            answer = next(answers)
            if answer == 429:
                headers = email.message.Message()
                headers["Retry-After"] = "7"
                raise urllib.error.HTTPError("https://huggingface.co/api/papers/a", 429, "Too Many Requests", headers, None)
            return answer

        state = {"rows": {}, "errors": {}}
        with redirect_stdout(io.StringIO()):
            trial_lib.backfill_traction({"a": {"url": "a"}}, state, [trial_lib.Lookup(("n",), lambda row: row["url"], fetch)],
                                        lambda _state: None, sleep=waits.append)
        self.assertEqual(waits, [7.0, 7.0])
        self.assertEqual(state, {"rows": {"a": {"n": 4}}, "errors": {}}, "a rate limit is not a failed read")

    def test_coverage_counts_each_field_and_the_rows_past_a_vouch_threshold(self):
        with redirect_stdout(io.StringIO()):
            self.backfill()
        lines = trial_lib.traction_coverage(TRACTION_ROWS, self.trial.load_traction(), trial_lib.traction_lookups(HN_IDS),
                                            HN_IDS, reader_rank.load_config())
        text = "\n".join(lines)
        self.assertIn("field=github_stars applicable=2 read=2 with_value=2 errors=0", text)
        self.assertIn("field=arxiv_accepted applicable=2 read=1 with_value=1 errors=1", text)
        self.assertIn("field=hn_points applicable=3 read=3 with_value=2 errors=0", text)
        self.assertIn("hn_rows_without_id=1", text)
        self.assertIn("signal=github_stars threshold=100 rows=2 open_route_rows=1", text)
        self.assertIn("signal=hn_points threshold=10 rows=1 open_route_rows=1", text)
        # Open routes: the HN repository, issue, show and dead rows, and both papers. Vouched: the
        # repository (stars), the show (points) and the first paper (upvotes and acceptance).
        self.assertIn("any_signal open_route_rows=6 vouched=3 rows=4", text)

    def test_the_command_line_reads_stars_through_gh_only_without_a_token(self):
        self.trial.save_rows({"name": "t", "updated_at": None, "bundles": {}, "rows": TRACTION_ROWS})
        argv = ["traction", "--root", str(self.trial.dir.parent), "--name", "t"]
        batches: list[list[str]] = []

        def gh(repos):
            batches.append(list(repos))
            return {repo: 7 for repo in repos}

        with unittest.mock.patch.object(trial_lib, "hn_item_ids", lambda rows: {}), \
                unittest.mock.patch.object(trial_lib, "gh_graphql_stars", gh), \
                unittest.mock.patch.object(trial_lib.traction, "github_token", lambda: None), \
                redirect_stdout(io.StringIO()) as out:
            trial_lib.main(argv)
        self.assertEqual(batches, [["acme/agent"]])
        self.assertNotIn("github_stars", {field for field, _keys in self.world.calls})
        self.assertEqual(self.trial.load_traction()["rows"]["https://github.com/acme/agent"], {"github_stars": 7})
        self.assertIn("desk_trial_traction_coverage field=github_stars applicable=2 read=2", out.getvalue())

        self.trial.traction_path.unlink()
        with unittest.mock.patch.object(trial_lib, "hn_item_ids", lambda rows: {}), \
                unittest.mock.patch.object(trial_lib, "gh_graphql_stars", gh), \
                unittest.mock.patch.object(trial_lib.traction, "github_token", lambda: "token"), \
                redirect_stdout(io.StringIO()):
            trial_lib.main(argv)
        self.assertEqual(len(batches), 1, "with a token, the production REST read")
        self.assertEqual(self.trial.load_traction()["rows"]["https://github.com/acme/agent"], {"github_stars": 250})


class GhGraphqlTest(unittest.TestCase):
    def run_gh(self, stdout: str, stderr: str = "", code: int = 1):
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, code, stdout, stderr)

        return calls, run

    def test_a_partial_answer_gives_stars_and_unresolved_names(self):
        answer = {"data": {"r0": {"stargazerCount": 1200}, "r1": None, "r2": None},
                  "errors": [{"type": "NOT_FOUND", "path": ["r1"], "message": "Could not resolve"},
                             {"type": "FORBIDDEN", "path": ["r2"], "message": "blocked"}]}
        calls, run = self.run_gh(json.dumps(answer))
        stars = trial_lib.gh_graphql_stars(["acme/agent", "gone/repo", "secret/repo"], run=run)
        self.assertEqual(stars, {"acme/agent": 1200, "gone/repo": None}, "a forbidden repository is left out, so it is read again")
        query = calls[0][-1]
        self.assertTrue(query.startswith("query={"))
        self.assertIn('r1: repository(owner: "gone", name: "repo")', query)

    def test_no_answer_fails_the_request(self):
        _calls, run = self.run_gh("", stderr="gh: HTTP 502")
        with self.assertRaisesRegex(RuntimeError, "HTTP 502"):
            trial_lib.gh_graphql_stars(["acme/agent"], run=run)


class HnItemIdsTest(unittest.TestCase):
    def test_ids_come_from_the_hacker_news_raw_item_of_the_same_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            git(repo.parent, "init", "-q", str(repo))
            # The day file is rewritten each run: the HN items are only in its first version.
            write(repo, "data/raw/2026-11-21/items.json", [
                {"url": "https://ex.com/show/", "source": "example_blog", "summary": "Comments URL: https://news.ycombinator.com/item?id=99"},
                {"url": "https://ex.com/show", "source": "hackernews_ai", "summary": "Comments URL: https://news.ycombinator.com/item?id=41"},
                {"url": "https://openai.com/index/x", "source": "hackernews_ai", "summary": "Comments URL: https://news.ycombinator.com/item?id=43"},
            ])
            commit(repo, "chore(data): raw", "2026-11-21")
            write(repo, "data/raw/2026-11-21/items.json", [])
            commit(repo, "chore(data): raw", "2026-11-21")
            rows = {judged_pool.normalize_url(row["url"]): row for row in (
                traction_row("https://ex.com/show", "hackernews_ai", "community", published="Sat, 21 Nov 2026 05:38:01 +0000"),
                traction_row("https://ex.com/own", "hackernews_ai", "community", published="2026-11-21T05:00:00Z",
                             summary="Comments URL: https://news.ycombinator.com/item?id=44"),
                traction_row("https://ex.com/lost", "hackernews_ai", "community", published="2026-11-21T05:00:00Z"),
                traction_row("https://openai.com/index/x", "openai_blog", "first_party", published="2026-11-20T18:00:00Z"),
                traction_row("https://ex.com/post", "example_blog", "practitioner", published="2026-11-21T05:00:00Z"),
            )}
            ids = trial_lib.hn_item_ids(rows, repo)
        self.assertEqual(ids, {"https://ex.com/show": "41", "https://ex.com/own": "44", "https://ex.com/lost": None,
                               "https://openai.com/index/x": "43"})
        self.assertIn("2026-11-21", trial_lib._days_around("Sat, 21 Nov 2026 05:38:01 +0000"), "an RFC 2822 date names its day")


if __name__ == "__main__":
    unittest.main()
