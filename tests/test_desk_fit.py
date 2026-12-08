"""The desk-fit pass: what it asks, what it stores, what a failure leaves behind, and that the gate is untouched."""
from __future__ import annotations

import copy
import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import desk_fit  # noqa: E402
import editorial_judge  # noqa: E402
import judge  # noqa: E402
import judged_pool  # noqa: E402
import judgment_store  # noqa: E402
import reader_labels  # noqa: E402
import reader_rank  # noqa: E402

READER_CFG = reader_rank.load_config()
FIT_CFG = desk_fit.load_config()
DESK_QUESTIONS = {"desk_playbook", "desk_foundations"}
READER_QUESTIONS = {"reader_job", "reader_distance", "reader_measured", "reader_actionable"}
FIT = {"playbook": 0.82, "foundations": 0.11}
LONG = "Measured latency and cost on a production agent fleet. " * 12


class FakeJev(judge.OpenRouterSystemOneProvider):
    """Jev with canned answers to the gate, reader and desk questions. ``fit`` overrides the desk
    answers per title; a value of None leaves that answer out."""

    def __init__(self, cfg, cache_dir, sent, fit=None, error=False, configured=True):
        super().__init__(cfg)
        self.api_key = "test" if configured else ""
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.sent = sent
        self.fit = fit or {}
        self.error = error

    def _post(self, payload):
        title = payload["state"].splitlines()[0].removeprefix("Title: ")
        questions = set(payload["questions"])
        self.sent.append((title, questions))
        if self.error:
            raise RuntimeError("openrouter_http_500")
        if questions & DESK_QUESTIONS:
            fit = {**FIT, **self.fit.get(title, {})}
            return {"answers": {f"desk_{desk}": {"type": "noul", "noul": p} for desk, p in fit.items() if p is not None}}, 1
        if questions & READER_QUESTIONS:
            return {"answers": {
                "reader_job": {"type": "choice", "choice": "proven", "confidence": 0.9, "probabilities": {}},
                "reader_distance": {"type": "choice", "choice": "core", "confidence": 0.9, "probabilities": {}},
                "reader_measured": {"type": "noul", "noul": 0.9},
                "reader_actionable": {"type": "noul", "noul": 0.4},
            }}, 1
        answers = {"keep": 0.8, "platform_relevant": 0.9, "release_lane": 0.05, "corporate_marketing": 0.05, "filler": 0.04}
        return {"answers": {
            **{q: {"type": "noul", "noul": answers[q]} for q in questions if q in answers},
            **({"category": {"type": "choice", "choice": "agent_engineering", "confidence": 0.8, "probabilities": {}}}
               if "category" in questions else {}),
        }}, 1


def article(n: int, **extra) -> dict:
    return {
        "id": f"article-{n}",
        "title": f"Agent fleet report {n}",
        "source": "vllm_blog",
        "source_role": "first_party",
        "url": f"https://example.com/{n}",
        "content_excerpt": LONG,
        "freshness": 1.0,
        **extra,
    }


def post(**extra) -> dict:
    return {
        "id": "post",
        "title": "evals need error bars",
        "source": "x_hamelhusain",
        "source_role": "practitioner",
        "url": "https://x.com/HamelHusain/status/1",
        "type": "opinion",
        "summary": "evals need error bars",
        "evidence_complete": True,
        "freshness": 1.0,
        **extra,
    }


def store_block(path: Path) -> dict:
    return {"path": str(path), "ttl_days": 14, "max_entries": 6000}


class DeskFitCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.sent: list[tuple[str, set[str]]] = []
        self.cfg = self.judge_cfg(self.tmp)

    def judge_cfg(self, directory: Path, reader_on: bool = True, **fit) -> dict:
        cfg = judge.load_judge_config()
        cfg["judgment_store"] = store_block(directory / "judgments.json")
        cfg["reader_labels"] = {**cfg["reader_labels"], "enabled": reader_on, "store": store_block(directory / "reader_labels.json")}
        cfg["desk_fit"] = {**cfg["desk_fit"], "enabled": True, **fit, "store": store_block(directory / "desk_fit.json")}
        return cfg

    def gate(self, items, cfg=None):
        cfg = cfg or self.cfg
        with (
            patch.object(editorial_judge, "provider_from_config", return_value=FakeJev(cfg, self.tmp / "cache", self.sent)),
            patch.object(editorial_judge, "build_paragraph_map", return_value={}),
            patch.object(editorial_judge, "CLASSIFIED_DIR", self.tmp),
            patch.object(editorial_judge, "COMPACT_CLASSIFIED", self.tmp / "classified.json"),
        ):
            return editorial_judge.apply_judge(copy.deepcopy(items), cfg)[0]

    def fit(self, judged, cfg=None, fit_cfg=FIT_CFG, **provider):
        cfg = cfg or self.cfg
        jev = FakeJev(desk_fit.request_config(cfg, READER_CFG, fit_cfg), self.tmp / "cache", self.sent, **provider)
        return desk_fit.apply(judged, cfg, READER_CFG, fit_cfg, provider=jev)

    def desk_requests(self):
        return [(title, questions) for title, questions in self.sent if questions & DESK_QUESTIONS]


class ConfigTest(unittest.TestCase):
    def test_the_wording_is_the_trial_wording_for_playbook_and_foundations_only(self):
        trial = yaml.safe_load((ROOT / "data" / "quality" / "desk_trial" / "desk_fit.yaml").read_text(encoding="utf-8"))
        self.assertEqual(FIT_CFG["version"], "desk-fit-v1")
        self.assertEqual(FIT_CFG["reader"], trial["reader"])
        self.assertEqual(set(FIT_CFG["questions"]), {"playbook", "foundations"})
        for desk in ("playbook", "foundations"):
            self.assertEqual(FIT_CFG["questions"][desk], trial["questions"][desk])

    def test_the_request_holds_the_two_questions_with_the_reader_requests_settings(self):
        cfg = judge.load_judge_config()
        request = desk_fit.request_config(cfg, READER_CFG, FIT_CFG)
        reader_request = reader_labels.request_config(cfg, READER_CFG)
        reader = " ".join(FIT_CFG["reader"].split())
        self.assertEqual(request["openrouter"]["questions"], {
            f"desk_{desk}": {"type": "noul", "instructions": f"{reader} {' '.join(FIT_CFG['questions'][desk]['asks'].split())}"}
            for desk in ("playbook", "foundations")
        })
        self.assertEqual(request["version"], "desk-fit-v1")
        shared = ("endpoint", "model", "api_key_env", "state_chars", "timeout_seconds", "max_retries", "score_mode", "use_holistic_keep")
        self.assertEqual({k: request["openrouter"].get(k) for k in shared}, {k: reader_request["openrouter"].get(k) for k in shared})
        self.assertEqual((request["openrouter"]["timeout_seconds"], request["openrouter"]["max_retries"]), (20.0, 1))
        self.assertEqual(request["content_fetch"], reader_request["content_fetch"])
        item = article(1)
        payload = judge.build_systemone_payload(item, request)
        reader_payload = judge.build_systemone_payload(item, reader_request)
        self.assertEqual((payload["state"], payload["model"]), (reader_payload["state"], reader_payload["model"]))
        self.assertEqual(set(payload["questions"]), DESK_QUESTIONS)

    def test_a_question_that_is_not_yes_or_no_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fit.yaml"
            path.write_text('version: v\nquestions:\n  playbook: {type: choice, asks: "Which one?"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                desk_fit.load_config(path)

    def test_the_desk_fit_block_in_the_judge_config_does_not_rekey_the_gate_or_the_reader(self):
        with_block = judge.load_judge_config()
        without = {key: value for key, value in with_block.items() if key != "desk_fit"}
        for item in (article(1), post()):
            self.assertEqual(judgment_store.judgment_key(item, with_block), judgment_store.judgment_key(item, without))
            self.assertEqual(judge.build_systemone_payload(item, with_block), judge.build_systemone_payload(item, without))
            reader_with = reader_labels.request_config(with_block, READER_CFG)
            reader_without = reader_labels.request_config(without, READER_CFG)
            self.assertEqual(judgment_store.judgment_key(item, reader_with), judgment_store.judgment_key(item, reader_without))


class FitTest(DeskFitCase):
    def test_every_item_the_gate_judged_gets_both_answers_and_the_version(self):
        judged = self.gate([article(1), post()])
        out, diag = self.fit(judged, fit={"Agent fleet report 1": {"foundations": 0.7}})
        self.assertEqual(out[0]["desk_fit"], {"playbook": 0.82, "foundations": 0.7, "version": "desk-fit-v1"})
        self.assertEqual(out[1]["desk_fit"], {**FIT, "version": "desk-fit-v1"})
        self.assertEqual((diag["labelled"], diag["cached"], diag["failed"], diag["skipped"]), (2, 0, 0, 0))

    def test_one_request_per_item_holds_only_the_desk_questions(self):
        self.fit(self.gate([article(1), post()]))
        self.assertEqual(sorted(self.desk_requests()), [("Agent fleet report 1", DESK_QUESTIONS), ("evals need error bars", DESK_QUESTIONS)])

    def test_an_item_the_gate_left_unjudged_is_not_asked(self):
        judged = self.gate([article(3, content_excerpt="A teaser."), article(1)])
        self.assertIsNone(judged[0].get("judge_score"))
        out, diag = self.fit(judged)
        self.assertNotIn("desk_fit", out[0])
        self.assertEqual([title for title, _ in self.desk_requests()], ["Agent fleet report 1"])
        self.assertEqual(diag["judged"], 1)

    def test_the_given_items_are_not_changed(self):
        judged = self.gate([article(1)])
        before = copy.deepcopy(judged)
        self.fit(judged)
        self.assertEqual(judged, before)


class StoreTest(DeskFitCase):
    def test_a_second_run_reads_the_store_and_asks_nothing(self):
        judged = self.gate([article(1), article(2)])
        first, _ = self.fit(judged)
        asked = len(self.desk_requests())
        # The next build starts on a new runner, with no response cache.
        (self.tmp / "cache").rename(self.tmp / "cache-gone")
        second, diag = self.fit(judged)
        self.assertEqual(len(self.desk_requests()), asked)
        self.assertEqual((diag["labelled"], diag["cached"]), (0, 2))
        self.assertEqual([item["desk_fit"] for item in second], [item["desk_fit"] for item in first])

    def test_a_run_with_nothing_new_leaves_the_store_file_untouched(self):
        judged = self.gate([article(1)])
        self.fit(judged)
        store = self.tmp / "desk_fit.json"
        before = store.read_bytes()
        self.fit(judged)
        self.assertEqual(store.read_bytes(), before)

    def test_the_store_entry_holds_the_answers_and_no_gate_field(self):
        self.fit(self.gate([article(1)]))
        (entry,) = json.loads((self.tmp / "desk_fit.json").read_text(encoding="utf-8"))["entries"].values()
        self.assertEqual(entry["desk_fit"], FIT)
        self.assertEqual((entry["version"], entry["url"], entry["model"]), ("desk-fit-v1", "https://example.com/1", "jev-1.14"))
        self.assertFalse([field for field in entry if field.startswith("judge_") and field != "judge_judged_at"])

    def test_new_wording_asks_again_and_a_new_reader_rubric_does_not(self):
        judged = self.gate([article(1)])
        self.fit(judged)
        reader_edit = copy.deepcopy(READER_CFG)
        reader_edit["labels"]["measured"]["asks"] = "Does it report numbers?"
        reader_edit["version"] = "reader-v9"
        jev = FakeJev(desk_fit.request_config(self.cfg, reader_edit, FIT_CFG), self.tmp / "cache", self.sent)
        _, diag = desk_fit.apply(judged, self.cfg, reader_edit, FIT_CFG, provider=jev)
        self.assertEqual((diag["labelled"], diag["cached"]), (0, 1))
        reworded = copy.deepcopy(FIT_CFG)
        reworded["questions"]["playbook"]["asks"] = "Does it name a technique?"
        _, diag = self.fit(judged, fit_cfg=reworded)
        self.assertEqual((diag["labelled"], diag["cached"]), (1, 0))

    def test_longer_evidence_asks_again(self):
        self.fit(self.gate([article(1)]))
        _, diag = self.fit(self.gate([article(1, content_excerpt=LONG * 3)]))
        self.assertEqual((diag["labelled"], diag["cached"]), (1, 0))


class FailOpenTest(DeskFitCase):
    def assert_untouched(self, judged, out):
        self.assertEqual(len(out), len(judged))
        for before, after in zip(judged, out):
            self.assertIs(after, before)

    def test_the_switch_turns_the_pass_off(self):
        judged = self.gate([article(1)])
        out, diag = self.fit(judged, cfg=self.judge_cfg(self.tmp, enabled=False))
        self.assert_untouched(judged, out)
        self.assertEqual(self.desk_requests(), [])
        self.assertEqual((diag["skipped"], diag["reason"]), (1, "disabled"))

    def test_a_failing_request_leaves_the_items_as_they_were(self):
        judged = self.gate([article(1), article(2)])
        out, diag = self.fit(judged, error=True)
        self.assert_untouched(judged, out)
        self.assertEqual((diag["labelled"], diag["failed"], diag["skipped"]), (0, 2, 0))
        self.assertFalse((self.tmp / "desk_fit.json").exists())

    def test_a_missing_answer_is_not_kept_and_is_asked_again(self):
        judged = self.gate([article(1), article(2), article(3)])
        out, diag = self.fit(judged, fit={"Agent fleet report 1": {"foundations": None}, "Agent fleet report 2": {"playbook": None}})
        self.assertNotIn("desk_fit", out[0])
        self.assertNotIn("desk_fit", out[1])
        self.assertIn("desk_fit", out[2])
        self.assertEqual((diag["labelled"], diag["failed"]), (1, 2))
        (self.tmp / "cache").rename(self.tmp / "cache-gone")
        out, diag = self.fit(judged)
        self.assertEqual(out[0]["desk_fit"]["foundations"], 0.11)
        self.assertEqual((diag["labelled"], diag["cached"]), (2, 1))

    def test_without_a_key_nothing_is_asked_and_stored_answers_still_apply(self):
        self.fit(self.gate([article(1)]))
        more = self.gate([article(1), article(2)])
        asked = len(self.desk_requests())
        out, diag = self.fit(more, configured=False)
        self.assertEqual(len(self.desk_requests()), asked)
        self.assertIn("desk_fit", out[0])
        self.assertIs(out[1], more[1])
        self.assertEqual((diag["cached"], diag["skipped"], diag["reason"]), (1, 1, "not_configured"))

    def test_a_stored_answer_outside_zero_to_one_is_not_used(self):
        self.assertIsNone(desk_fit.clean({"playbook": 1.5, "foundations": 0.1}, FIT_CFG))
        self.assertIsNone(desk_fit.clean({"playbook": True, "foundations": 0.1}, FIT_CFG))
        self.assertEqual(desk_fit.clean({"playbook": 1, "foundations": 0.123456}, FIT_CFG), {"playbook": 1.0, "foundations": 0.1235})

    def test_a_broken_desk_config_does_not_raise(self):
        judged = self.gate([article(1)])
        out, diag = desk_fit.apply(judged, self.cfg, READER_CFG, {"version": "desk-fit-v1"})
        self.assert_untouched(judged, out)
        self.assertTrue(diag["reason"].startswith("error:"))

    def test_the_log_line_is_one_greppable_line(self):
        _, diag = self.fit(self.gate([article(1)]))
        self.assertRegex(desk_fit.log_line(diag),
                         r"^desk_fit labelled=1 cached=0 failed=0 skipped=0 judged=1 store_entries=1 seconds=\S+ reason=ok$")
        self.assertRegex(desk_fit.log_line(None), r"^desk_fit labelled=0 cached=0 failed=0 skipped=0 .* reason=not_run$")


class GateUnchangedTest(DeskFitCase):
    """The gate's and the reader pass's scores, stores and cache keys are the same with desk fit on or off."""

    GATE_FIELDS = (
        "judge_score", "judge_verdict", "judge_signals", "judge_choices", "judge_category",
        "judge_category_confidence", "judge_category_probabilities", "judge_model", "judge_rubric_version",
        "judge_evidence_chars", "judge_error", "reader",
    )

    def run_build(self, directory: Path, enabled: bool) -> list[dict]:
        directory.mkdir()
        cfg = self.judge_cfg(directory, enabled=enabled)
        sent: list = []

        def gate(items):
            with (
                patch.object(editorial_judge, "provider_from_config", return_value=FakeJev(cfg, directory / "cache", sent)),
                patch.object(editorial_judge, "build_paragraph_map", return_value={}),
                patch.object(editorial_judge, "CLASSIFIED_DIR", directory),
                patch.object(editorial_judge, "COMPACT_CLASSIFIED", directory / "classified.json"),
            ):
                return editorial_judge.apply_judge(items, cfg)

        def jev(request_cfg):
            return FakeJev(request_cfg, directory / "cache", sent)

        with (
            patch.object(judge, "load_judge_config", return_value=cfg),
            patch.object(judge, "OpenRouterSystemOneProvider", jev),
        ):
            out, diag = desk_fit.after_gate(reader_labels.after_gate(gate))(
                [article(1), article(2), post(), article(3, content_excerpt="A teaser.")])
        self.assertEqual(diag["desk_fit"]["labelled"], 3 if enabled else 0)
        self.assertEqual(diag["reader_labels"]["labelled"], 3)
        return out

    @staticmethod
    def entries(path: Path) -> dict:
        entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
        return {key: {k: v for k, v in entry.items() if k != "judge_judged_at"} for key, entry in entries.items()}

    @staticmethod
    def cache_files(directory: Path) -> dict[str, dict]:
        out = {}
        for path in (directory / "cache").glob("*.json"):
            cached = json.loads(path.read_text(encoding="utf-8"))
            if not set(cached["payload"]["questions"]) & DESK_QUESTIONS:
                out[path.name] = {k: v for k, v in cached.items() if k != "created_at"}
        return out

    def test_gate_and_reader_fields_stores_and_cache_match_with_the_pass_on_and_off(self):
        off = self.run_build(self.tmp / "off", enabled=False)
        on = self.run_build(self.tmp / "on", enabled=True)
        self.assertEqual(sum(1 for item in on if "desk_fit" in item), 3)
        self.assertFalse([item for item in off if "desk_fit" in item])
        for a, b in zip(off, on):
            self.assertEqual({f: a.get(f) for f in self.GATE_FIELDS}, {f: b.get(f) for f in self.GATE_FIELDS})
            self.assertEqual({k: v for k, v in b.items() if k not in ("desk_fit", "judge_judged_at")},
                             {k: v for k, v in a.items() if k != "judge_judged_at"})
        for store in ("judgments.json", "reader_labels.json"):
            self.assertEqual(self.entries(self.tmp / "off" / store), self.entries(self.tmp / "on" / store))
        self.assertEqual(self.cache_files(self.tmp / "off"), self.cache_files(self.tmp / "on"))
        self.assertEqual(len(self.cache_files(self.tmp / "on")), 6, "three gate and three reader responses")
        self.assertFalse((self.tmp / "off" / "desk_fit.json").exists())


class PoolTest(unittest.TestCase):
    RUN1 = "2026-12-08T01:10:00+00:00"
    RUN2 = "2026-12-08T02:10:00+00:00"

    def test_the_pool_row_keeps_desk_fit_and_a_later_run_without_it_does_not_erase_it(self):
        fitted = article(1, judge_score=0.7, judge_verdict="keep", desk_fit={**FIT, "version": "desk-fit-v1"})
        pool = judged_pool.merge_run({}, [fitted], [], self.RUN1)
        self.assertEqual(pool["items"]["https://example.com/1"]["desk_fit"], {**FIT, "version": "desk-fit-v1"})
        pool = judged_pool.merge_run(pool, [article(1, judge_score=0.7, judge_verdict="keep")], [], self.RUN2)
        self.assertEqual(pool["items"]["https://example.com/1"]["desk_fit"], {**FIT, "version": "desk-fit-v1"})


class BuildWiringTest(DeskFitCase):
    """build_digest.run(): the ranking's judge step is the gate, the reader pass, then desk fit."""

    def run_build(self, configured: bool = True) -> tuple[dict, list[dict], str]:
        import build_digest
        import ranking

        root = self.tmp / "repo"
        pooled: list[dict] = []

        def fake_gate(items):
            return [{**item, "judge_score": 0.8, "judge_verdict": "keep"} for item in items], {"enabled": True, "judged": len(items)}

        def fake_ranking(items, _profile, _llm_cfg, _health, judge_fn=None, pool_sink=None):
            judged, diag = judge_fn(items)
            pool_sink(judged)
            return judged, {"judge": diag}

        def broken_summaries():
            raise RuntimeError("not under test")

        def jev(request_cfg):
            return FakeJev(request_cfg, self.tmp / "cache", self.sent, configured=configured)

        patches = [
            patch.object(build_digest, "ROOT", root),
            patch.object(build_digest, "load_profile", return_value={}),
            patch.object(build_digest, "load_items_for_tier0", return_value=([article(1)], "raw", Path("items.json"))),
            patch.object(build_digest, "apply_pre_ranking", side_effect=lambda items: (items, {})),
            patch.object(build_digest, "load_source_health", return_value={}),
            patch.object(build_digest, "load_llm_cfg", return_value={}),
            patch.object(build_digest, "write_editorial_artifact"),
            patch.object(build_digest, "write_run_snapshot", return_value=("2026-12-08T12:00:00+00:00", "run.json")),
            patch.object(build_digest, "record_judged_pool", side_effect=lambda candidates, edition, run_at: pooled.extend(candidates) or {}),
            patch.object(build_digest, "record_brief_ledger", return_value={}),
            patch.object(build_digest, "apply_judge", fake_gate),
            patch.object(build_digest.summaries, "for_build", broken_summaries),
            patch.object(ranking, "run_ranking", fake_ranking),
            patch.object(judge, "load_judge_config", return_value=self.cfg),
            patch.object(judge, "OpenRouterSystemOneProvider", jev),
            patch.dict("os.environ", {"TIER0_INCREMENTAL": "0"}),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        out = io.StringIO()
        with redirect_stdout(out):
            build_digest.run()
        latest = json.loads((root / "data" / "processed" / "latest.json").read_text(encoding="utf-8"))
        return latest[0], pooled, out.getvalue()

    def test_the_gated_items_reach_the_pool_with_reader_labels_and_desk_fit(self):
        card, pooled, log = self.run_build()
        self.assertEqual(pooled[0]["desk_fit"], {**FIT, "version": "desk-fit-v1"})
        self.assertIn("reader", pooled[0])
        self.assertEqual(card["desk_fit"], pooled[0]["desk_fit"])
        lines = [line for line in log.splitlines() if line.startswith("desk_fit ")]
        self.assertEqual(len(lines), 1)
        self.assertIn("desk_fit labelled=1 cached=0 failed=0 skipped=0", lines[0])

    def test_a_build_without_a_key_runs_as_before_and_says_so(self):
        card, pooled, log = self.run_build(configured=False)
        self.assertNotIn("desk_fit", pooled[0])
        self.assertEqual(card["judge_score"], 0.8)
        self.assertTrue(re.search(r"(?m)^desk_fit labelled=0 cached=0 failed=0 skipped=1 .* reason=not_configured$", log))


if __name__ == "__main__":
    unittest.main()
