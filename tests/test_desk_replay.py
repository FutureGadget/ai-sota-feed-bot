"""scripts/desk_replay.py: metric math, gates, the trial overlay, wiki flattening and the run report."""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "pipeline"))

import deck_select  # noqa: E402
import desk_order  # noqa: E402
import desk_replay as dr  # noqa: E402
import judged_pool  # noqa: E402
import reader_rank  # noqa: E402

READER = reader_rank.load_config()
DEFAULTS = {"k": 3, "judge_floor": 0.6, "min_score": 0.35}
LABELS = {"job": "changed", "distance": "core", "measured": 0.9, "actionable": 0.9}


def url(n: int) -> str:
    return f"https://example.org/post/{n}"


def row(n: int, **fields) -> dict:
    return {
        "url": url(n),
        "title": f"Story {n}",
        "source": "example_blog",
        "source_role": "first_party",
        "published": "2026-12-01T00:00:00+00:00",
        **fields,
    }


def make_pair(rows: list[dict], cited: list[int], *, desk: str = "playbook", must_consider: list[dict] | None = None, pool=None) -> dict:
    return {
        "desk": desk,
        "id": "2026-12-02",
        "sha": "a" * 40,
        "committed_at": "2026-12-02T00:00:00+00:00",
        "generated_at": "2026-12-02T00:00:00+00:00",
        "slice": "judged" if dr.is_judged(rows) else "pre_judge",
        "rows": [dict(r, _chars=100) for r in rows],
        "cited": [sorted(dr.row_keys({"url": url(n)})) for n in cited],
        "must_consider": must_consider or [],
        "pool": pool or {},
        "traction": {},
    }


def variant(**spec) -> dict:
    return {"name": "test", **spec}


def replay(pair: dict, trials: dict | None = None, desk: str | None = None, **spec) -> dict:
    prepared = dr.prepare(pair, trials or {}, READER)
    return dr.replay_bundle(prepared, dr.resolve(variant(**spec), desk or pair["desk"]), DEFAULTS, READER)


class MetricMathTest(unittest.TestCase):
    def setUp(self):
        # Bundle a: cited rows score 0.9 and 0.7 against uncited 0.8 and 0.1.
        self.a = make_pair([row(1, judge_score=0.9), row(2, judge_score=0.8), row(3, judge_score=0.7), row(4, judge_score=0.1)], [1, 3])
        # Bundle b: the cited row scores 0.2 against an uncited 0.95.
        self.b = make_pair([row(5, judge_score=0.2), row(6, judge_score=0.95)], [5])

    def test_ranks_recall_and_auc_within_and_across_bundles(self):
        bundles = [replay(p, order={"by": "judge_score"}) for p in (self.a, self.b)]
        self.assertEqual(bundles[0]["ranks"], [1, 3])
        self.assertEqual(bundles[1]["ranks"], [2])
        metrics = dr.summarize(bundles, [0, 1], dr.u_matrix(bundles))
        self.assertEqual(metrics["median_rank"], 2)
        self.assertEqual(metrics["recall@10"], 1.0)
        # Within: (3 of 4 pairs in a + 0 of 1 in b) / 5. Across: 4 of 9 pairs.
        self.assertAlmostEqual(metrics["auc"], 0.6)
        self.assertAlmostEqual(metrics["auc_pooled"], 4 / 9)
        self.assertAlmostEqual(metrics["cited_share"], 3 / 6)

    def test_a_gate_loss_counts_as_a_recall_miss(self):
        bundles = [replay(p, gate={"min_judge_score": 0.5}) for p in (self.a, self.b)]
        metrics = dr.summarize(bundles, [0, 1], dr.u_matrix(bundles))
        counts = dr.counts(bundles, [0, 1])
        self.assertEqual((counts["lost"], counts["cited"]), (1, 3))
        self.assertAlmostEqual(metrics["recall@10"], 2 / 3)
        self.assertAlmostEqual(metrics["rows_kept"], 4 / 6)
        self.assertEqual(counts["removed_by"], {"floor": 2})

    def test_a_resample_that_repeats_a_bundle_counts_it_twice(self):
        bundles = [replay(p, order={"by": "judge_score"}) for p in (self.a, self.b)]
        twice = dr.summarize(bundles, [1, 1], dr.u_matrix(bundles))
        self.assertEqual(twice["recall@10"], 1.0)
        self.assertEqual(twice["auc"], 0.0)

    def test_the_bootstrap_is_seeded_and_brackets_the_point(self):
        bundles = [replay(p, order={"by": "judge_score"}) for p in (self.a, self.b)]
        umat = dr.u_matrix(bundles)
        first = dr.bootstrap(bundles, [0, 1], umat, 200, seed=3)
        self.assertEqual(first, dr.bootstrap(bundles, [0, 1], umat, 200, seed=3))
        lo, hi = first["auc"]
        self.assertLessEqual(lo, 0.6)
        self.assertGreaterEqual(hi, 0.6)

    def test_shipped_order_scores_rows_by_position(self):
        bundle = replay(self.a)
        self.assertEqual(bundle["ranks"], [1, 3])
        for got, want in zip(sorted(bundle["pos"] + bundle["neg"]), [0.0, 1 / 3, 2 / 3, 1.0]):
            self.assertAlmostEqual(got, want)

    def test_combo_scores_a_row_on_the_parts_it_has(self):
        rows = [row(1, judge_score=0.9, reader=LABELS), row(2, judge_score=0.95), row(3, judge_score=0.5, reader=LABELS), row(4)]
        prepared = dr.prepare(make_pair(rows, []), {}, READER)["rows"]
        order = dr.resolve(variant(order={"by": "combo", "weights": {"judge_score": 1, "reader_score": 1}}), "wiki")["order"]
        ordered, scores = dr.order_rows(prepared, order, READER)
        self.assertEqual([r["url"] for r in ordered], [url(2), url(1), url(3), url(4)])
        self.assertEqual(scores[0], 1.0)
        self.assertIsNone(scores[-1])

    def test_nearest_rank(self):
        self.assertEqual(dr.nearest_rank([5, 1, 3, 2, 4], 0.9), 5)
        self.assertIsNone(dr.nearest_rank([], 0.5))


class GateTest(unittest.TestCase):
    def prepared_rows(self, rows):
        return dr.prepare(make_pair(rows, []), {}, READER)["rows"]

    def test_categories_verdicts_release_exemption_and_floor(self):
        rows = self.prepared_rows([
            row(1, judge_score=0.9, judge_verdict="keep", judge_category="agent_engineering"),
            row(2, judge_score=0.9, judge_verdict="keep", judge_category="frontier_product"),
            row(3, judge_score=0.2, judge_verdict="drop", judge_category="release_note", type="release"),
            row(4, judge_score=0.5, judge_verdict="review"),
            row(5),
        ])
        gate = dr.resolve(variant(gate={"exclude_categories": ["frontier_product"], "drop_verdicts": ["drop"], "min_judge_score": 0.6}), "playbook")["gate"]
        self.assertEqual([dr.gate_reason(r, gate) for r in rows], [None, "category:frontier_product", "verdict:drop", "floor", None])
        exempt = {**gate, "release_exempt": True}
        self.assertIsNone(dr.gate_reason(rows[2], exempt))
        self.assertEqual(dr.gate_reason(rows[4], {**gate, "drop_unjudged": True}), "unjudged")

    def test_filed_rows_leave_only_when_asked(self):
        rows = self.prepared_rows([row(1, filed_in=["agent-memory"]), row(2, cited_in=["agent-eval-design"]), row(3)])
        gate = dr.resolve(variant(gate={"exclude_filed": True}), "wiki")["gate"]
        self.assertEqual([dr.gate_reason(r, gate) for r in rows], ["filed", "filed", None])
        self.assertEqual([dr.gate_reason(r, dr.DEFAULT_SPEC["gate"]) for r in rows], [None, None, None])

    def test_unlabelled_rows_leave_only_when_asked(self):
        rows = self.prepared_rows([row(1, reader=LABELS), row(2), row(3, reader={**LABELS, "job": "bogus"})])
        gate = dr.resolve(variant(gate={"drop_unlabelled": True}), "foundations")["gate"]
        self.assertEqual([dr.gate_reason(r, gate) for r in rows], [None, "unlabelled", "unlabelled"])
        self.assertEqual([dr.gate_reason(r, dr.DEFAULT_SPEC["gate"]) for r in rows], [None, None, None])

    def test_hn_floor_spares_young_stories_and_other_roles(self):
        rows = [
            row(1, source="hackernews_ai", source_role="community", hn_points=3, published="2026-12-01T00:00:00+00:00"),
            row(2, source="hackernews_ai", source_role="community", hn_points=3, published="2026-12-01T20:00:00+00:00"),
            row(3, source="hackernews_ai", source_role="community", hn_points=40, published="2026-12-01T00:00:00+00:00"),
            row(4, hn_points=1),
        ]
        pair = make_pair(rows, [])
        aged = replay(pair, hn_floor={"min_points": 10, "min_age_hours": 12})
        self.assertEqual((aged["rows_kept"], aged["removed_by"]), (3, {"hn_floor": 1}))
        anyage = replay(pair, hn_floor={"min_points": 10, "min_age_hours": 0})
        self.assertEqual(anyage["rows_kept"], 2)
        self.assertEqual(replay(pair)["rows_kept"], 4)

    def test_hn_floor_exemptions_keep_known_publishers_and_high_judge_scores(self):
        old = {"source": "hackernews_ai", "source_role": "community", "hn_points": 2, "published": "2026-12-01T00:00:00+00:00"}
        rows = [
            {**row(1), **old, "url": "https://www.anthropic.com/engineering/x", "judge_score": 0.2},
            {**row(2), **old, "judge_score": 0.9},
            {**row(3), **old, "judge_score": 0.5},
            {**row(4), **old},
        ]
        pair = make_pair(rows, [])
        floor = {"min_points": 10, "min_age_hours": 12}
        self.assertEqual(replay(pair, hn_floor=floor)["rows_kept"], 0)
        self.assertEqual(replay(pair, hn_floor={**floor, "exempt_publisher": True})["rows_kept"], 1)
        self.assertEqual(replay(pair, hn_floor={**floor, "exempt_judge": 0.85})["rows_kept"], 1)
        both = replay(pair, hn_floor={**floor, "exempt_publisher": True, "exempt_judge": 0.5})
        self.assertEqual((both["rows_kept"], both["removed_by"]), (3, {"hn_floor": 1}))


class OverlayTest(unittest.TestCase):
    def write_trial(self, directory: Path, name: str, rows: dict) -> str:
        path = directory / name / "answers.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"name": name, "created_at": "2026-12-08T00:00:00Z", "rubrics": {}, "rows": rows}), encoding="utf-8")
        return str(path)

    def test_later_trials_replace_blocks_and_merge_desk_fit(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = self.write_trial(Path(tmp), "a", {
                url(1): {"gate": {"score": 0.3, "verdict": "drop", "category": "off_topic"}, "reader": None, "desk_fit": {"wiki": 0.2}, "evidence_chars": 900, "error": None},
            })
            second = self.write_trial(Path(tmp), "b", {
                url(1) + "/": {"gate": {"score": 0.95, "verdict": "keep", "category": None}, "reader": None, "desk_fit": {"playbook": 0.9}, "evidence_chars": 900, "error": None},
                url(2): {"gate": None, "reader": {**LABELS, "rubric": "trial-reader"}, "desk_fit": None, "evidence_chars": 0, "error": None},
            })
            trials, meta = dr.load_trials([first, second])
        self.assertEqual([m["name"] for m in meta], ["a", "b"])
        self.assertEqual(trials[url(1)]["gate"]["score"], 0.95)
        self.assertEqual(trials[url(1)]["desk_fit"], {"wiki": 0.2, "playbook": 0.9})
        self.assertNotIn("reader", trials[url(1)])

        pair = make_pair([row(1, judge_score=0.4, judge_verdict="review", judge_category="frontier_product"), row(2, judge_score=0.7), row(3, judge_score=0.8)], [1])
        prepared = dr.prepare(pair, trials, READER)
        first_row, second_row, third_row = prepared["rows"]
        self.assertEqual((first_row["judge_score"], first_row["judge_verdict"], first_row["judge_category"]), (0.95, "keep", None))
        self.assertEqual(first_row["_fit"], 0.9)
        self.assertEqual(second_row["_labels"], LABELS)
        self.assertIsNone(third_row["_labels"])
        self.assertEqual(prepared["overlay"], {"rows": 2, "gate": 1, "reader": 1, "desk_fit": 1})
        by_fit = dr.replay_bundle(prepared, dr.resolve(variant(order={"by": "desk_fit", "then": "judge_score"}), "playbook"), DEFAULTS, READER)
        self.assertEqual(by_fit["ranks"], [1])

    def test_trial_blocks_limit_what_is_laid_over(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_trial(Path(tmp), "a", {
                url(1): {"gate": {"score": 0.1, "verdict": "drop", "category": "off_topic"}, "reader": LABELS, "desk_fit": {"wiki": 0.8}},
            })
            trials, meta = dr.load_trials([path], ("reader", "desk_fit"))
        self.assertEqual(set(trials[url(1)]), {"reader", "desk_fit"})
        self.assertEqual(meta[0]["blocks"], ["reader", "desk_fit"])
        prepared = dr.prepare(make_pair([row(1, judge_score=0.9, judge_verdict="keep")], []), trials, READER)["rows"][0]
        self.assertEqual((prepared["judge_score"], prepared["judge_verdict"]), (0.9, "keep"))
        self.assertEqual(prepared["_labels"], LABELS)

    def test_the_trial_reader_label_beats_the_bundle_and_pool(self):
        pool = {url(1): {"reader": {**LABELS, "job": "noise"}, "first_seen_run": "2026-12-01T01:00:00+00:00"}}
        pair = make_pair([row(1, judge_score=0.9)], [], pool=pool)
        self.assertEqual(dr.prepare(pair, {}, READER)["rows"][0]["_labels"]["job"], "noise")
        trials = {url(1): {"reader": LABELS}}
        self.assertEqual(dr.prepare(pair, trials, READER)["rows"][0]["_labels"]["job"], "changed")


class TractionLookupTest(unittest.TestCase):
    def test_a_later_lookup_merges_next_to_the_pairs_own_traction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "traction.json"
            path.write_text(json.dumps({"checked_at": "2026-12-08T00:00:00Z", "errors": {}, "rows": {
                url(1) + "/": {"hn_points": 4, "github_stars": None, "hf_upvotes": 12},
                url(2): {"hn_points": None},
                "https://arxiv.org/abs/2612.00001v1": {"arxiv_accepted": 1, "hf_upvotes": 0},
            }}), encoding="utf-8")
            lookups, meta = dr.load_traction(str(path))
        self.assertEqual(meta["rows"], 2)
        self.assertNotIn(url(2), lookups)
        self.assertEqual(lookups[url(1)], {"hn_points": 4, "hf_upvotes": 12})
        community = {"source": "hackernews_ai", "source_role": "community"}
        rows = [row(1, **community, hn_points=30), row(2, **community), {**row(3), "url": "https://arxiv.org/abs/2612.00001v1", "source_role": "research"}]
        pair = make_pair(rows, [])
        pair["traction"] = {url(1): {"github_stars": 5}}
        plain = dr.prepare(pair, {}, READER)["rows"]
        self.assertEqual(plain[0]["_traction"], {"github_stars": 5, "hn_points": 30})
        self.assertFalse(plain[2]["_credible"])
        merged = dr.prepare(pair, {}, READER, lookups)
        first, second, third = merged["rows"]
        # The larger count wins; a null in the lookup never replaces what the pair had.
        self.assertEqual(first["_traction"], {"github_stars": 5, "hn_points": 30, "hf_upvotes": 12})
        self.assertEqual(second["_traction"], {})
        self.assertFalse(second["_credible"])
        self.assertTrue(third["_credible"])
        self.assertEqual(merged["overlay"]["traction"], 2)
        self.assertEqual(merged["coverage"]["traction"], 2)

    def test_no_path_is_no_lookup(self):
        self.assertEqual(dr.load_traction(None), ({}, None))


class CredibilityOrderTest(unittest.TestCase):
    def test_a_factor_scales_rows_that_are_not_credible_on_the_percentile_scale(self):
        community = {"source": "hackernews_ai", "source_role": "community", "url": "https://someone.dev/a"}
        rows = [row(1, judge_score=0.9, **{**community, "url": "https://someone.dev/1"}), row(2, judge_score=0.6), row(3, judge_score=0.1)]
        prepared = dr.prepare(make_pair(rows, []), {}, READER)["rows"]
        plain = dr.resolve(variant(order={"by": "judge_score"}), "daily")["order"]
        self.assertEqual([r["_i"] for r in dr.order_rows(prepared, plain, READER)[0]], [0, 1, 2])
        # Percentiles 1, 0.5, 0: at factor 0.4 the community row falls below the credible 0.6.
        strict = dr.resolve(variant(order={"by": "judge_score", "credibility": 0.4}), "daily")["order"]
        ordered, scores = dr.order_rows(prepared, strict, READER)
        self.assertEqual([r["_i"] for r in ordered], [1, 0, 2])
        self.assertEqual(scores, [0.5, 0.4, 0.0])
        # At 0.5 the two tie and keep the bundle order.
        half = dr.resolve(variant(order={"by": "judge_score", "credibility": 0.5}), "daily")["order"]
        self.assertEqual([r["_i"] for r in dr.order_rows(prepared, half, READER)[0]], [0, 1, 2])

    def test_the_factor_must_be_a_share(self):
        for value in (0, 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                dr.resolve(variant(order={"by": "newest", "credibility": value}), "daily")


class WikiFlatteningTest(unittest.TestCase):
    def setUp(self):
        rows = [
            dict(row(1, sid="s1"), _area="memory"),
            dict(row(2, sid="s2"), _area="memory"),
            dict(row(1, sid="s1"), _area="evaluation"),
            dict(row(3, sid="s3"), _area="evaluation"),
        ]
        self.pair = make_pair(rows, [3], desk="wiki")
        self.pair["cited"] = [["s3"], ["s1"]]

    def test_one_row_per_story_keeps_the_first_area_copy(self):
        story = replay(self.pair)
        self.assertEqual((story["rows_total"], story["chars_total"]), (3, 300))
        self.assertEqual(story["ranks"], [1, 3])
        self.assertAlmostEqual(story["pos"][0], 1.0)

    def test_one_row_per_area_copy_counts_every_copy(self):
        area = replay(self.pair, wiki_rows="area")
        self.assertEqual((area["rows_total"], area["chars_total"]), (4, 400))
        self.assertEqual(area["ranks"], [1, 4])
        self.assertEqual(area["cited"], 2)
        # Both copies of a cited story count as cited rows.
        self.assertEqual(len(area["pos"]), 3)

    def test_other_desks_keep_duplicate_urls(self):
        daily = make_pair([row(1), row(1), row(2)], [1], desk="daily")
        self.assertEqual(replay(daily)["rows_total"], 3)


class MustConsiderTest(unittest.TestCase):
    def test_reader_rule_skips_noise_low_judges_and_repeat_events(self):
        rows = [
            row(1, judge_score=0.9, reader={**LABELS, "job": "noise"}),
            row(2, judge_score=0.5, reader=LABELS),
            row(3, judge_score=0.9, reader=LABELS, story_key="model|x1"),
            row(4, judge_score=0.9, reader=LABELS, story_key="model|x1"),
            row(5, judge_score=0.9, reader=LABELS),
            row(6, judge_score=0.9),
        ]
        pair = make_pair(rows, [3, 6])
        bundle = replay(pair, must_consider={"rule": "reader"})
        self.assertEqual(bundle["mc_size"], 2)
        self.assertEqual(bundle["mc_cited"], 1)

    def test_credibility_requirement_and_shipped_list(self):
        community = {"source": "hackernews_ai", "source_role": "community"}
        rows = [
            {**row(1, judge_score=0.9, reader=LABELS), **community, "url": "https://someone.dev/post"},
            row(2, judge_score=0.9, reader=LABELS),
        ]
        shipped = [{"url": rows[0]["url"]}, {"url": "https://elsewhere.org/x", "source": "hackernews_ai"}]
        pair = make_pair(rows, [2], must_consider=shipped)
        credible = replay(pair, must_consider={"rule": "reader", "require_credible": True})
        self.assertEqual((credible["mc_size"], credible["mc_credible"], credible["mc_cited"]), (1, 1, 1))
        as_shipped = replay(pair)
        self.assertEqual((as_shipped["mc_size"], as_shipped["mc_cited"], as_shipped["mc_credible"]), (2, 0, 0))

    def test_filed_picks_are_counted_with_and_without_the_exclusion(self):
        rows = [row(1, judge_score=0.95, reader=LABELS, filed_in=["agent-memory"]), row(2, judge_score=0.9, reader=LABELS)]
        pair = make_pair(rows, [2], desk="wiki", must_consider=[{"url": url(1)}])
        self.assertEqual(replay(pair)["mc_filed"], 1)
        keep = replay(pair, must_consider={"rule": "reader"})
        self.assertEqual((keep["mc_size"], keep["mc_filed"]), (2, 1))
        drop = replay(pair, must_consider={"rule": "reader", "exclude_filed": True})
        self.assertEqual((drop["mc_size"], drop["mc_filed"], drop["mc_cited"]), (1, 0, 1))

    def test_credible_sources(self):
        # The site's vouch rule: only the open-route roles need a vouch.
        self.assertTrue(dr.credible("practitioner", "https://x.dev/a", {}, READER))
        self.assertTrue(dr.credible("launch", "https://x.dev/a", {}, READER))
        self.assertTrue(dr.credible("research", "https://arxiv.org/abs/2612.00001", {"arxiv_accepted": 1}, READER))
        self.assertTrue(dr.credible("community", "https://www.anthropic.com/news/a", {}, READER))
        self.assertTrue(dr.credible("community", "https://x.dev/a", {"hn_points": 10}, READER))
        self.assertFalse(dr.credible("community", "https://x.dev/a", {"hn_points": 9, "github_stars": 99}, READER))
        self.assertFalse(dr.credible("research", "https://arxiv.org/abs/2612.00001", {}, READER))


class VariantFileTest(unittest.TestCase):
    def load(self, text: str) -> list[dict]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "v.yaml"
            path.write_text(text, encoding="utf-8")
            return dr.load_variants([path])

    def test_defaults_variants_and_desk_overrides_merge(self):
        variants = self.load(
            "defaults:\n"
            "  gate: {drop_verdicts: [drop], exclude_categories: [off_topic]}\n"
            "  desks: {playbook: {gate: {exclude_categories: [off_topic, release_note]}}}\n"
            "variants:\n"
            "  - name: plain\n"
            "  - name: floored\n"
            "    hn_floor: off\n"
            "    desks: {playbook: {gate: {min_judge_score: 0.8}}}\n"
        )
        self.assertEqual([v["name"] for v in variants], ["plain", "floored"])
        playbook = dr.resolve(variants[1], "playbook")
        self.assertEqual(playbook["gate"]["exclude_categories"], ["off_topic", "release_note"])
        self.assertEqual(playbook["gate"]["min_judge_score"], 0.8)
        self.assertEqual(playbook["gate"]["drop_verdicts"], ["drop"])
        self.assertEqual(playbook["hn_floor"]["min_points"], 0)
        self.assertEqual(dr.resolve(variants[1], "daily")["gate"]["exclude_categories"], ["off_topic"])

    def test_bad_specs_are_refused(self):
        for text in (
            "name: x\ngate: {exclude_category: [a]}\n",
            "name: x\norder: {by: popularity}\n",
            "name: x\norder: {by: combo, weights: {clicks: 1}}\n",
            "name: x\nmust_consider: {rule: best}\n",
            "name: x\ndesks: {news: {}}\n",
            "variants:\n  - name: a\n  - name: a\n",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.load(text)

    def test_the_committed_variant_files_load(self):
        variants = dr.load_variants(sorted(dr.VARIANTS_DIR.glob("*.yaml")))
        self.assertIn("baseline", [v["name"] for v in variants])
        for path in sorted((dr.VARIANTS_DIR / "experiments").glob("*.yaml")):
            self.assertTrue(dr.load_variants([path]), path.name)


class PairTest(unittest.TestCase):
    def test_build_pair_labels_the_judge_era_and_joins_the_pool(self):
        pool = {url(1): {"reader": LABELS, "first_seen_run": "2026-12-01T02:00:00+00:00", "runs_seen": 4}}
        ref = {"id": "2026-10-06", "sha": "b" * 40, "at": "2026-10-06T10:00:00+00:00"}
        found = {"bundle": {"generated_at": "2026-10-06T09:00:00+00:00"}, "rows": [row(1), row(2)], "cited": [{url(1)}]}
        with patch.object(dr, "_store_at", return_value={"version": 1, "items": {}}):
            pair = dr.build_pair("playbook", ref, found, pool, "2026-12-07")
            judged = dr.build_pair("playbook", ref, {**found, "rows": [row(1, judge_score=0.5)]}, pool, "2026-12-07")
        self.assertEqual(pair["slice"], "pre_judge")
        self.assertEqual(judged["slice"], "judged")
        self.assertEqual(pair["pool"], {url(1): {"reader": LABELS, "first_seen_run": "2026-12-01T02:00:00+00:00"}})
        self.assertEqual(pair["cited"], [[url(1)]])
        self.assertTrue(all(r["_chars"] > 0 for r in pair["rows"]))


class RunReportTest(unittest.TestCase):
    def test_run_writes_reports_and_compare_lines_name_each_variant(self):
        pair = make_pair([row(1, judge_score=0.9), row(2, judge_score=0.2), row(3, judge_score=0.6)], [1, 3])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "cache" / "playbook").mkdir(parents=True)
            (tmp / "cache" / "playbook" / "p.json").write_text(json.dumps({**pair, "schema": dr.CACHE_SCHEMA}), encoding="utf-8")
            (tmp / "cache" / "playbook" / "index.json").write_text(json.dumps({"pairs": ["p.json"]}), encoding="utf-8")
            spec = tmp / "v.yaml"
            spec.write_text("variants:\n  - name: shipped\n  - name: judge\n    order: {by: judge_score}\n", encoding="utf-8")
            args = argparse.Namespace(
                name="t", variant=[str(spec)], trial=None, trial_blocks=None, traction=None, min_trial_coverage=0.0, last_bundles=0,
                desk=["playbook"], reps=50, seed=1, out=str(tmp / "run")
            )
            with patch.object(dr, "CACHE_DIR", tmp / "cache"), contextlib.redirect_stdout(io.StringIO()):
                dr.cmd_run(args)
            report = json.loads((tmp / "run" / "report.json").read_text(encoding="utf-8"))
            self.assertTrue((tmp / "run" / "report.md").read_text(encoding="utf-8").startswith("# Desk replay: t"))
        judge = report["results"]["playbook"]["judge"]["slices"]["all"]
        self.assertEqual(judge["metrics"]["median_rank"], 1.5)
        self.assertEqual(judge["metrics"]["auc"], 1.0)
        lines = "\n".join(dr.compare_lines([report, {**report, "name": "u"}], ["playbook"], "all", None))
        self.assertIn("t:shipped", lines)
        self.assertIn("u:judge", lines)


class ProductionVariantTest(unittest.TestCase):
    def test_the_production_variant_resolves_from_desk_order(self):
        cfg = deck_select.load_config()
        spec = desk_order.load_config(cfg)
        variant = dr.production_variant(cfg, READER)
        for desk in dr.DESKS:
            resolved, entry = dr.resolve(variant, desk), spec["desks"][desk]
            self.assertEqual(resolved["order"]["by"], "combo")
            self.assertEqual(set(resolved["order"]["weights"]), set(entry["order"]["parts"]))
            self.assertEqual(resolved["order"]["credibility"], entry["order"]["credibility"])
            self.assertEqual(resolved["order"]["vouch"], READER["score"]["vouch"]["unvouched"])
            for key in desk_order.GATE_KEYS:
                self.assertEqual(resolved["gate"][key], entry["gate"][key], f"{desk}.gate.{key}")
            self.assertEqual(resolved["hn_floor"]["min_points"], entry["hn_floor"]["min_points"])
            self.assertEqual(resolved["must_consider"]["rule"], "top")
            self.assertEqual(resolved["must_consider"]["k"], entry["must_consider"]["k"])
            self.assertEqual(resolved["must_consider"]["judge_floor"], spec["judge_floor"])
        self.assertEqual(dr.desk_defaults("wiki", cfg), {"k": 8, "judge_floor": 0.6})


NOW = "2026-12-08T12:00:00+00:00"
CHANGED = {"job": "changed", "distance": "core", "measured": 0.6, "actionable": 0.4}
NEW = {"job": "new", "distance": "adjacent", "measured": 0.2, "actionable": 0.7}


def fixture_rows() -> list[dict]:
    """Rows that exercise every order input: judge scores with ties, labels, desk fit, credibility,
    shared events, an X account, rows with no part and old low-vote Hacker News stories."""
    hn = {"source": "hackernews_ai", "source_role": "community"}
    rows = [
        row(1, judge_score=0.9, published="2026-12-08T09:00:00+00:00", event_group="kimi|3.1"),
        row(2, judge_score=0.9, published="2026-12-08T09:00:00+00:00", event_group="kimi|3.1"),
        row(3, judge_score=0.7, published="2026-12-08T08:00:00+00:00", story_key="s|3"),
        row(4, judge_score=0.7, published="2026-12-07T08:00:00+00:00", story_key="s|3"),
        row(5, judge_score=0.95, published="2026-12-08T11:00:00+00:00", **hn),
        row(6, judge_score=0.62, published="2026-12-07T01:00:00+00:00", hn_points=3, **hn),
        row(7, judge_score=0.85, published="2026-12-07T01:00:00+00:00", hn_points=3, **hn),
        row(8, published="2026-12-07T01:00:00+00:00", **hn),
        row(9, judge_score=0.55, published="2026-12-08T10:00:00+00:00", source="arxiv_cs_ai", source_role="research"),
        row(10, judge_score=0.8, published="2026-12-08T07:00:00+00:00", source="x_karpathy", type="opinion"),
        row(11, judge_score=0.81, published="2026-12-08T06:00:00+00:00", source="x_karpathy", type="opinion"),
        row(12, judge_score=0.66, first_seen="2026-12-06T06:00:00+00:00", published=None),
        row(13, published=None),
        row(14, judge_score=0.7, published="2026-12-08T05:00:00+00:00", source_role="practitioner"),
    ]
    for r in rows:
        r["areas"] = ["evaluation"]
        r["sid"] = f"sid{r['url'][-2:]}"
    return rows


def fixture_pool() -> dict:
    labels = {1: CHANGED, 3: NEW, 5: CHANGED, 7: NEW, 9: CHANGED, 14: NEW}
    fits = {1: 0.9, 2: 0.2, 5: 0.7, 9: 0.95, 12: 0.4, 14: 0.9}
    items = {}
    for n in range(1, 15):
        entry = {"url": url(n), "first_seen_run": "2026-12-08T11:30:00+00:00"}
        if n in labels:
            entry["reader"] = labels[n]
        if n in fits:
            entry["desk_fit"] = {"playbook": fits[n], "foundations": 1 - fits[n]}
        items[url(n)] = entry
    return items


class ParityTest(unittest.TestCase):
    """The replay's production variant orders a bundle and lists must_consider as desk_order does."""

    def test_replay_and_desk_order_agree_on_every_desk(self):
        cfg = deck_select.load_config()
        variant = dr.production_variant(cfg, READER)
        hn_store = {"version": 1, "items": {"1": {"url": url(6), "points": 3, "comments": 0}, "2": {"url": url(7), "points": 3, "comments": 0}}}
        traction_store = {"version": 1, "items": {judged_pool.normalize_url(url(9)): {"arxiv_accepted": 1}}}
        now = dr.deck_candidates.parse_ts(NOW)
        for desk in dr.DESKS:
            with self.subTest(desk=desk), tempfile.TemporaryDirectory() as tmp:
                pool_dir = Path(tmp)
                (pool_dir / "2026-12-08.json").write_text(json.dumps({"items": fixture_pool()}), encoding="utf-8")
                ranked, picks, diag = desk_order.rank_bundle(
                    desk, fixture_rows(), now, now, now=now, pool_dir=pool_dir,
                    cfg=cfg, reader_cfg=READER, traction_store=traction_store, hn_store=hn_store,
                )
                self.assertEqual(diag["errors"], [])
                # Foundations has k 0 (decisions-2026-12-08-round2.md); every other desk lists rows here.
                self.assertEqual(bool(picks), desk != "foundations")
                key = {"foundations": "candidate_stories", "wiki": "stories"}.get(desk, "articles")
                # Shuffled, so the replay has to order the rows itself.
                bundle = {"generated_at": NOW, "must_consider": picks, key: list(reversed(ranked))}
                pool = judged_pool.load_pool_days(["2026-12-08"], pool_dir=pool_dir)
                prepared = dr.prepare(dr.pair_from_bundle(desk, bundle, [], pool), {}, READER)
                _, _, removed, ordered, _, mc = dr.replay_rows(prepared, dr.resolve(variant, desk), dr.desk_defaults(desk, cfg), READER)
                self.assertEqual(sum(removed.values()), 0)
                self.assertEqual([r["url"] for r in ordered], [r["url"] for r in ranked])
                self.assertEqual([e["group"] for e in mc], [judged_pool.normalize_url(p["url"]) for p in picks])

    def test_check_passes_a_bundle_desk_order_built(self):
        cfg = deck_select.load_config()
        now = dr.deck_candidates.parse_ts(NOW)
        with tempfile.TemporaryDirectory() as tmp:
            pool_dir = Path(tmp)
            (pool_dir / "2026-12-08.json").write_text(json.dumps({"items": fixture_pool()}), encoding="utf-8")
            ranked, picks, _ = desk_order.rank_bundle(
                "wiki", fixture_rows(), now, now, now=now, pool_dir=pool_dir, cfg=cfg, reader_cfg=READER,
                traction_store={"version": 1, "items": {}}, hn_store={"version": 1, "items": {}},
            )
            pool = judged_pool.load_pool_days(["2026-12-08"], pool_dir=pool_dir)
        bundle = {"generated_at": NOW, "must_consider": picks, "stories": ranked}
        committed = {"generated_at": NOW, "stories_by_area": {"evaluation": list(reversed(ranked))}}
        cited = [{ranked[0]["sid"]}]
        results = {name: (value, ok) for name, value, ok in dr.check_bundle("wiki", bundle, cited, pool, READER, cfg, committed)}
        for name in ("order_matches", "must_consider_matches", "credible_share", "no_importance", "wiki_one_row_per_story", "lost", "committed_auc"):
            self.assertTrue(results[name][1], name)
        self.assertEqual(results["lost"][0], 0)
        shuffled = {**bundle, "stories": list(reversed(ranked))}
        results = {name: ok for name, _, ok in dr.check_bundle("wiki", shuffled, cited, pool, READER, cfg)}
        self.assertFalse(results["order_matches"])


class NoMustConsiderTest(unittest.TestCase):
    """Foundations has no must_consider list (k 0, decisions-2026-12-08-round2.md)."""

    def test_the_production_variant_replays_foundations_with_no_list(self):
        cfg = deck_select.load_config()
        variant = dr.production_variant(cfg, READER)
        self.assertEqual(dr.resolve(variant, "foundations")["must_consider"]["k"], 0)
        pair = make_pair([row(1, judge_score=0.9), row(2, judge_score=0.8), row(3, judge_score=0.7)], [1], desk="foundations")
        prepared = dr.prepare(pair, {}, READER)
        result = dr.replay_bundle(prepared, dr.resolve(variant, "foundations"), dr.desk_defaults("foundations", cfg), READER)
        self.assertEqual(result["mc_size"], 0)
        metrics = dr.summarize([result], [0], dr.u_matrix([result]))
        self.assertIsNone(metrics["mc_precision"])
        self.assertEqual(metrics["mc_size"], 0)
        self.assertEqual(metrics["auc"], 1.0)

    def test_check_passes_a_foundations_bundle_with_an_empty_list(self):
        cfg = deck_select.load_config()
        now = dr.deck_candidates.parse_ts(NOW)
        with tempfile.TemporaryDirectory() as tmp:
            pool_dir = Path(tmp)
            (pool_dir / "2026-12-08.json").write_text(json.dumps({"items": fixture_pool()}), encoding="utf-8")
            ranked, picks, _ = desk_order.rank_bundle(
                "foundations", fixture_rows(), now, now, now=now, pool_dir=pool_dir, cfg=cfg, reader_cfg=READER,
                traction_store={"version": 1, "items": {}}, hn_store={"version": 1, "items": {}},
            )
            pool = judged_pool.load_pool_days(["2026-12-08"], pool_dir=pool_dir)
        self.assertEqual(picks, [])
        bundle = {"generated_at": NOW, "must_consider": [], "candidate_stories": ranked}
        results = {name: (value, ok) for name, value, ok in dr.check_bundle("foundations", bundle, [], pool, READER, cfg)}
        self.assertEqual(results["must_consider_matches"], (True, True))
        self.assertTrue(results["order_matches"][1])


if __name__ == "__main__":
    unittest.main()
