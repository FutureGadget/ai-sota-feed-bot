"""The reader pass: which items the judge labels, what the gate keeps, and what a failure leaves behind."""
from __future__ import annotations

import copy
import io
import json
import re
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import editorial_judge  # noqa: E402
import judge  # noqa: E402
import judgment_store  # noqa: E402
import reader_labels  # noqa: E402
import reader_rank  # noqa: E402

READER_CFG = reader_rank.load_config()
READER_QUESTIONS = {"reader_job", "reader_distance", "reader_measured", "reader_actionable"}
LABELS = {"job": "proven", "distance": "core", "measured": 0.9, "actionable": 0.4}
LONG = "Measured latency and cost on a production agent fleet. " * 12


class FakeJev(judge.OpenRouterSystemOneProvider):
    """Jev with canned answers: the gate's questions, and the reader questions per title."""

    def __init__(self, cfg, cache_dir, sent, reader=None, error=False, configured=True):
        super().__init__(cfg)
        self.api_key = "test" if configured else ""
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.sent = sent
        self.reader = reader or {}
        self.error = error

    def _post(self, payload):
        title = payload["state"].splitlines()[0].removeprefix("Title: ")
        questions = set(payload["questions"])
        self.sent.append((title, questions))
        if self.error:
            raise RuntimeError("openrouter_http_500")
        if questions & READER_QUESTIONS:
            labels = {**LABELS, **self.reader.get(title, {})}
            return {"answers": {
                "reader_job": {"type": "choice", "choice": labels["job"], "confidence": 0.9, "probabilities": {}},
                "reader_distance": {"type": "choice", "choice": labels["distance"], "confidence": 0.9, "probabilities": {}},
                "reader_measured": {"type": "noul", "noul": labels["measured"]},
                "reader_actionable": {"type": "noul", "noul": labels["actionable"]},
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


class ReaderPassCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.sent: list[tuple[str, set[str]]] = []
        self.cfg = self.judge_cfg(self.tmp)

    def judge_cfg(self, directory: Path, **reader) -> dict:
        cfg = judge.load_judge_config()
        cfg["judgment_store"] = {"path": str(directory / "judgments.json"), "ttl_days": 14, "max_entries": 6000}
        cfg["reader_labels"] = {
            **cfg["reader_labels"], "enabled": True, **reader,
            "store": {"path": str(directory / "reader_labels.json"), "ttl_days": 14, "max_entries": 6000},
        }
        # build_digest chains the desk-fit pass after this one; keep its store out of the repo.
        cfg["desk_fit"] = {**cfg["desk_fit"], "store": {"path": str(directory / "desk_fit.json"), "ttl_days": 14, "max_entries": 6000}}
        return cfg

    def gate(self, items, cfg=None, directory=None):
        cfg = cfg or self.cfg
        directory = directory or self.tmp
        with (
            patch.object(editorial_judge, "provider_from_config", return_value=FakeJev(cfg, directory / "cache", self.sent)),
            patch.object(editorial_judge, "build_paragraph_map", return_value={}),
            patch.object(editorial_judge, "CLASSIFIED_DIR", directory),
            patch.object(editorial_judge, "COMPACT_CLASSIFIED", directory / "classified.json"),
        ):
            return editorial_judge.apply_judge(copy.deepcopy(items), cfg)[0]

    def label(self, judged, cfg=None, reader_cfg=READER_CFG, **provider):
        cfg = cfg or self.cfg
        jev = FakeJev(reader_labels.request_config(cfg, reader_cfg), self.tmp / "cache", self.sent, **provider)
        return reader_labels.apply(judged, cfg, reader_cfg, provider=jev)

    def reader_requests(self):
        return [(title, questions) for title, questions in self.sent if questions & READER_QUESTIONS]


class LabelTest(ReaderPassCase):
    def test_every_item_the_gate_judged_gets_the_four_labels_and_the_rubric(self):
        judged = self.gate([article(1), article(2)])
        out, diag = self.label(judged, reader={"Agent fleet report 2": {"job": "changed", "distance": "adjacent"}})
        self.assertEqual(out[0]["reader"], {**LABELS, "rubric": "reader-v1"})
        self.assertEqual(out[1]["reader"], {**LABELS, "job": "changed", "distance": "adjacent", "rubric": "reader-v1"})
        self.assertEqual((diag["labelled"], diag["cached"], diag["failed"], diag["skipped"]), (2, 0, 0, 0))

    def test_the_reader_questions_travel_alone_for_every_item_type(self):
        judged = self.gate([article(1), post()])
        out, _ = self.label(judged)
        self.assertEqual({title: questions for title, questions in self.reader_requests()},
                         {"Agent fleet report 1": READER_QUESTIONS, "evals need error bars": READER_QUESTIONS})
        gate_requests = [questions for _title, questions in self.sent if not questions & READER_QUESTIONS]
        self.assertTrue(all("keep" in questions for questions in gate_requests))
        self.assertEqual(out[1]["reader"]["job"], "proven")

    def test_a_short_post_that_is_its_own_whole_text_is_labelled(self):
        out, diag = self.label(self.gate([post()]))
        self.assertIn("reader", out[0])
        self.assertEqual(diag["labelled"], 1)

    def test_an_item_the_gate_left_unjudged_is_not_asked(self):
        thin = article(3, content_excerpt="A teaser.")
        judged = self.gate([thin, article(1)])
        self.assertIsNone(judged[0].get("judge_score"))
        out, diag = self.label(judged)
        self.assertNotIn("reader", out[0])
        self.assertEqual([title for title, _ in self.reader_requests()], ["Agent fleet report 1"])
        self.assertEqual(diag["judged"], 1)

    def test_the_given_items_are_not_changed(self):
        judged = self.gate([article(1)])
        before = copy.deepcopy(judged)
        self.label(judged)
        self.assertEqual(judged, before)


class StoreTest(ReaderPassCase):
    def test_a_second_run_reads_the_store_and_asks_nothing(self):
        judged = self.gate([article(1), article(2)])
        first, _ = self.label(judged)
        asked = len(self.reader_requests())
        (self.tmp / "cache").rename(self.tmp / "cache-gone")
        second, diag = self.label(judged)
        self.assertEqual(len(self.reader_requests()), asked)
        self.assertEqual((diag["labelled"], diag["cached"]), (0, 2))
        self.assertEqual([item["reader"] for item in second], [item["reader"] for item in first])

    def test_a_run_with_nothing_new_leaves_the_store_file_untouched(self):
        judged = self.gate([article(1)])
        self.label(judged)
        store = self.tmp / "reader_labels.json"
        before = store.read_bytes()
        self.label(judged)
        self.assertEqual(store.read_bytes(), before)

    def test_the_store_entry_holds_the_labels_and_no_gate_field(self):
        self.label(self.gate([article(1)]))
        entries = json.loads((self.tmp / "reader_labels.json").read_text(encoding="utf-8"))["entries"]
        (entry,) = entries.values()
        self.assertEqual(entry["labels"], LABELS)
        self.assertEqual((entry["rubric"], entry["url"]), ("reader-v1", "https://example.com/1"))
        self.assertFalse([field for field in entry if field.startswith("judge_") and field != "judge_judged_at"])

    def test_new_question_wording_asks_again_and_a_new_gate_rubric_does_not(self):
        judged = self.gate([article(1)])
        self.label(judged)
        gate_edit = copy.deepcopy(self.cfg)
        gate_edit["instructions"]["task"] = "A different gate question?"
        gate_edit["version"] = "feed-quality-v9"
        _, diag = self.label(judged, cfg=gate_edit)
        self.assertEqual((diag["labelled"], diag["cached"]), (0, 1))
        reworded = copy.deepcopy(READER_CFG)
        reworded["labels"]["measured"]["asks"] = "Does it report numbers?"
        _, diag = self.label(judged, reader_cfg=reworded)
        self.assertEqual((diag["labelled"], diag["cached"]), (1, 0))

    def test_longer_evidence_asks_again(self):
        self.label(self.gate([article(1)]))
        _, diag = self.label(self.gate([article(1, content_excerpt=LONG * 3)]))
        self.assertEqual((diag["labelled"], diag["cached"]), (1, 0))


class FailOpenTest(ReaderPassCase):
    def assert_untouched(self, judged, out):
        self.assertEqual(len(out), len(judged))
        for before, after in zip(judged, out):
            self.assertIs(after, before)

    def test_a_failing_request_leaves_the_items_as_they_were(self):
        judged = self.gate([article(1), article(2)])
        out, diag = self.label(judged, error=True)
        self.assert_untouched(judged, out)
        self.assertEqual((diag["labelled"], diag["failed"], diag["skipped"]), (0, 2, 0))
        self.assertFalse((self.tmp / "reader_labels.json").exists())

    def test_an_answer_outside_the_label_words_is_not_kept_and_is_asked_again(self):
        judged = self.gate([article(1), article(2)])
        out, diag = self.label(judged, reader={"Agent fleet report 1": {"job": "launched"}})
        self.assertNotIn("reader", out[0])
        self.assertIn("reader", out[1])
        self.assertEqual((diag["labelled"], diag["failed"]), (1, 1))
        # The next build starts on a new runner, with no response cache.
        (self.tmp / "cache").rename(self.tmp / "cache-gone")
        out, diag = self.label(judged)
        self.assertEqual(out[0]["reader"]["job"], "proven")
        self.assertEqual((diag["labelled"], diag["cached"]), (1, 1))

    def test_without_a_key_nothing_is_asked_and_stored_labels_still_apply(self):
        judged = self.gate([article(1)])
        self.label(judged)
        more = self.gate([article(1), article(2)])
        asked = len(self.reader_requests())
        out, diag = self.label(more, configured=False)
        self.assertEqual(len(self.reader_requests()), asked)
        self.assertIn("reader", out[0])
        self.assertIs(out[1], more[1])
        self.assertEqual((diag["cached"], diag["skipped"], diag["reason"]), (1, 1, "not_configured"))

    def test_the_switch_turns_the_pass_off(self):
        judged = self.gate([article(1)])
        out, diag = self.label(judged, cfg=self.judge_cfg(self.tmp, enabled=False))
        self.assert_untouched(judged, out)
        self.assertEqual(self.reader_requests(), [])
        self.assertEqual((diag["skipped"], diag["reason"]), (1, "disabled"))

    def test_requests_that_miss_the_time_budget_leave_the_items_unlabelled(self):
        judged = self.gate([article(n) for n in range(4)])
        jev = FakeJev(reader_labels.request_config(self.cfg, READER_CFG), self.tmp / "cache", self.sent)
        answer = jev._post

        def slow_post(payload):
            time.sleep(0.2)
            return answer(payload)

        jev._post = slow_post
        out, diag = reader_labels.apply(judged, self.judge_cfg(self.tmp, time_budget_seconds=0.01), READER_CFG, provider=jev)
        self.assertEqual((diag["labelled"], diag["skipped"], diag["reason"]), (0, 4, "time_budget"))
        self.assert_untouched(judged, out)

    def test_slow_requests_do_not_outlast_the_time_budget(self):
        judged = self.gate([article(n) for n in range(8)])
        jev = FakeJev(reader_labels.request_config(self.cfg, READER_CFG), self.tmp / "cache", self.sent)
        answer = jev._post

        def slow_post(payload):
            time.sleep(0.4)
            return answer(payload)

        jev._post = slow_post
        cfg = self.judge_cfg(self.tmp, time_budget_seconds=0.2, max_workers=2)
        started = time.monotonic()
        out, diag = reader_labels.apply(judged, cfg, READER_CFG, provider=jev)
        elapsed = time.monotonic() - started
        # Eight requests of 0.4s on two workers take 1.6s when the pass waits for all of them.
        self.assertLess(elapsed, 0.9)
        self.assertEqual(diag["reason"], "time_budget")
        self.assertGreaterEqual(diag["skipped"], 6)
        self.assertEqual(diag["labelled"] + diag["skipped"] + diag["failed"], 8)
        self.assertEqual(len([item for item in out if "reader" in item]), diag["labelled"])

    def test_a_broken_reader_config_does_not_raise(self):
        judged = self.gate([article(1)])
        out, diag = reader_labels.apply(judged, self.cfg, {"version": "reader-v1"})
        self.assert_untouched(judged, out)
        self.assertTrue(diag["reason"].startswith("error:"))

    def test_the_log_line_is_one_greppable_line(self):
        _, diag = self.label(self.gate([article(1)]))
        line = reader_labels.log_line(diag)
        self.assertRegex(line, r"^reader_labels labelled=1 cached=0 failed=0 skipped=0 judged=1 store_entries=1 seconds=\S+ reason=ok$")
        self.assertTrue(re.fullmatch(r"reader_labels labelled=0 cached=0 failed=0 skipped=0 .* reason=not_run", reader_labels.log_line(None)))


class GateUnchangedTest(ReaderPassCase):
    """The gate's scores, store entries and cache keys are the same with the reader pass on or off."""

    GATE_FIELDS = (
        "judge_score", "judge_verdict", "judge_signals", "judge_choices", "judge_category",
        "judge_category_confidence", "judge_category_probabilities", "judge_model", "judge_rubric_version",
        "judge_evidence_chars", "judge_error",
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
            patch.object(reader_labels.judge, "load_judge_config", return_value=cfg),
            patch.object(reader_labels.judge, "OpenRouterSystemOneProvider", jev),
        ):
            out, diag = reader_labels.after_gate(gate)([article(1), article(2), post(), article(3, content_excerpt="A teaser.")])
        self.assertEqual(diag["reader_labels"]["labelled"], 3 if enabled else 0)
        return out

    def store_entries(self, directory: Path) -> dict:
        entries = json.loads((directory / "judgments.json").read_text(encoding="utf-8"))["entries"]
        return {key: {k: v for k, v in entry.items() if k != "judge_judged_at"} for key, entry in entries.items()}

    def gate_cache_keys(self, directory: Path) -> set[str]:
        keys = set()
        for path in (directory / "cache").glob("*.json"):
            if not set(json.loads(path.read_text(encoding="utf-8"))["payload"]["questions"]) & READER_QUESTIONS:
                keys.add(path.name)
        return keys

    def test_gate_fields_store_entries_and_cache_keys_match_with_the_pass_on_and_off(self):
        off = self.run_build(self.tmp / "off", enabled=False)
        on = self.run_build(self.tmp / "on", enabled=True)
        self.assertEqual(sum(1 for item in on if "reader" in item), 3)
        self.assertFalse([item for item in off if "reader" in item])
        for a, b in zip(off, on):
            self.assertEqual({f: a.get(f) for f in self.GATE_FIELDS}, {f: b.get(f) for f in self.GATE_FIELDS})
            self.assertEqual({k: v for k, v in b.items() if k != "reader" and k != "judge_judged_at"},
                             {k: v for k, v in a.items() if k != "judge_judged_at"})
        self.assertEqual(self.store_entries(self.tmp / "off"), self.store_entries(self.tmp / "on"))
        self.assertEqual(self.gate_cache_keys(self.tmp / "off"), self.gate_cache_keys(self.tmp / "on"))
        self.assertEqual(len(self.gate_cache_keys(self.tmp / "on")), 3)

    def test_the_reader_block_in_the_judge_config_does_not_rekey_the_gate(self):
        with_block = judge.load_judge_config()
        without = {key: value for key, value in with_block.items() if key != "reader_labels"}
        for item in (article(1), post()):
            self.assertEqual(judgment_store.judgment_key(item, with_block), judgment_store.judgment_key(item, without))
            self.assertEqual(judge.build_systemone_payload(item, with_block), judge.build_systemone_payload(item, without))


class BuildWiringTest(ReaderPassCase):
    """build_digest.run(): the ranking's judge step is the gate, then the reader pass."""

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
            patch.object(build_digest, "write_run_snapshot", return_value=("2026-11-20T12:00:00+00:00", "run.json")),
            patch.object(build_digest, "record_judged_pool", side_effect=lambda candidates, edition, run_at: pooled.extend(candidates) or {}),
            patch.object(build_digest, "record_brief_ledger", return_value={}),
            patch.object(build_digest, "apply_judge", fake_gate),
            patch.object(build_digest.summaries, "for_build", broken_summaries),
            patch.object(ranking, "run_ranking", fake_ranking),
            patch.object(reader_labels.judge, "load_judge_config", return_value=self.cfg),
            patch.object(reader_labels.judge, "OpenRouterSystemOneProvider", jev),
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

    def test_the_gated_items_reach_the_pool_and_the_edition_with_their_labels(self):
        card, pooled, log = self.run_build()
        self.assertEqual(card["reader"], {**LABELS, "rubric": "reader-v1"})
        self.assertEqual(pooled[0]["reader"], card["reader"])
        lines = [line for line in log.splitlines() if line.startswith("reader_labels ")]
        self.assertEqual(len(lines), 1)
        self.assertIn("labelled=1 cached=0 failed=0 skipped=0", lines[0])

    def test_a_build_without_a_key_runs_as_before_and_says_so(self):
        card, pooled, log = self.run_build(configured=False)
        self.assertNotIn("reader", card)
        self.assertNotIn("reader", pooled[0])
        self.assertEqual(card["judge_score"], 0.8)
        self.assertRegex(log, r"(?m)^reader_labels labelled=0 cached=0 failed=0 skipped=1 .* reason=not_configured$")


class SharedArtifactTest(unittest.TestCase):
    def write(self) -> dict:
        import editorial

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(editorial, "EDITORIAL_ARTIFACT", Path(tmp) / "editorial.json"):
                return json.loads(editorial.write_editorial_artifact().read_text(encoding="utf-8"))

    def test_the_editorial_artifact_carries_the_composition_rules_for_the_api(self):
        self.assertEqual(self.write()["reader_rank"], reader_rank.shared_config(READER_CFG))

    def test_an_unreadable_reader_config_still_writes_the_artifact(self):
        with patch.object(reader_rank, "load_config", side_effect=ValueError("broken")):
            artifact = self.write()
        self.assertEqual(artifact["reader_rank"], {})
        self.assertIn("caps", artifact)


if __name__ == "__main__":
    unittest.main()
