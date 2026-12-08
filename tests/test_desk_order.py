"""The desk order (pipeline/desk_order.py): config, gate, HN floor, order, credible, must_consider."""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import deck_select  # noqa: E402
import desk_order  # noqa: E402
import reader_rank  # noqa: E402
import traction  # noqa: E402

CFG = deck_select.load_config()
SPEC = desk_order.load_config(CFG)
FIT_VERSION = desk_order.current_fit_version()
READER = reader_rank.load_config()
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
EMPTY = {"version": 1, "items": {}}


def gate(desk):
    return SPEC["desks"][desk]["gate"]


def floor(desk):
    return SPEC["desks"][desk]["hn_floor"]


def ago(hours):
    return (NOW - timedelta(hours=hours)).isoformat()


def row(url="https://x.example/a", **fields):
    return {"url": url, "title": url, "source": "s", **fields}


def urls(rows):
    return [r["url"] for r in rows]


class ConfigTest(unittest.TestCase):
    def test_every_desk_has_the_four_blocks_and_valid_parts(self):
        for desk in desk_order.DESKS:
            entry = SPEC["desks"][desk]
            for block in desk_order.BLOCKS:
                self.assertIsInstance(entry[block], dict, f"{desk}.{block}")
            self.assertLessEqual(set(entry["order"]["parts"]), set(desk_order.PARTS))
            factor = entry["order"]["credibility"]
            self.assertTrue(factor is None or 0 < factor <= 1)

    def test_the_loaded_values_are_the_settled_decisions(self):
        # data/quality/desk_benchmark/decisions-2026-12-08.md, "Final decisions", and decisions-2026-12-08-round2.md
        # (Foundations must_consider k 0). A change needs a deliberate edit here.
        self.assertEqual(SPEC["judge_floor"], 0.6)
        settled = {
            "daily": ([], [], None, (10, 0.80, False), ["judge_score", "reader_score"], None, (6, True, False)),
            "weekly": (["release_note"], [], None, (0, None, False), ["judge_score", "reader_score"], None, (10, True, False)),
            "playbook": (["business_policy", "off_topic"], ["drop"], None, (0, None, False), ["judge_score", "desk_fit", "newest"], 0.75, (8, False, False)),
            "foundations": (["frontier_product", "business_policy"], [], 0.65, (10, 0.85, True), ["judge_score", "desk_fit", "newest"], 0.75, (0, True, True)),
            "wiki": (["release_note", "business_policy", "off_topic"], [], None, (10, 0.50, False), ["judge_score", "newest"], 0.9, (8, True, False)),
        }
        for desk, (cats, verdicts, min_score, hn, parts, factor, mc) in settled.items():
            entry = SPEC["desks"][desk]
            self.assertEqual(entry["gate"]["exclude_categories"], cats, desk)
            self.assertEqual(entry["gate"]["drop_verdicts"], verdicts, desk)
            self.assertEqual(entry["gate"]["min_judge_score"], min_score, desk)
            self.assertEqual(entry["gate"]["release_exempt"], desk == "playbook", desk)
            self.assertEqual(entry["gate"]["exclude_filed"], desk == "wiki", desk)
            self.assertEqual(
                (entry["hn_floor"]["min_points"], entry["hn_floor"].get("exempt_judge"), bool(entry["hn_floor"].get("exempt_publisher"))),
                hn,
                desk,
            )
            if hn[0]:
                self.assertEqual(entry["hn_floor"]["min_age_hours"], 12, desk)
            self.assertEqual(entry["order"]["parts"], parts, desk)
            self.assertEqual(entry["order"]["credibility"], factor, desk)
            mc_spec = entry["must_consider"]
            self.assertEqual((mc_spec["k"], mc_spec["require_credible"], mc_spec["exclude_filed"]), mc, desk)

    def test_a_missing_desk_is_a_config_error(self):
        broken = copy.deepcopy(CFG)
        del broken["desk_order"]["desks"]["wiki"]
        with self.assertRaises(ValueError):
            desk_order.load_config(broken)

    def test_an_hn_floor_that_is_on_must_name_its_age(self):
        # No silent default: the replay's production variant and the builders must read the same floor.
        broken = copy.deepcopy(CFG)
        del broken["desk_order"]["desks"]["daily"]["hn_floor"]["min_age_hours"]
        with self.assertRaises(ValueError):
            desk_order.load_config(broken)
        broken = copy.deepcopy(CFG)
        del broken["desk_order"]["desks"]["weekly"]["hn_floor"]["min_points"]
        with self.assertRaises(ValueError):
            desk_order.load_config(broken)

    def test_the_old_reader_order_and_hn_min_points_are_gone(self):
        self.assertNotIn("reader_order", CFG)
        for desk in CFG["decks"].values():
            self.assertNotIn("hn_min_points", desk.get("bundle") or {})


class GateTest(unittest.TestCase):
    def kept(self, desk, rows):
        return urls(desk_order.apply_gate(rows, gate(desk))[0])

    def test_weekly_removes_a_release_note_and_keeps_a_drop(self):
        rows = [row("https://a", judge_category="release_note"), row("https://b", judge_verdict="drop", judge_score=0.05)]
        self.assertEqual(self.kept("weekly", rows), ["https://b"])

    def test_daily_keeps_a_drop(self):
        self.assertEqual(self.kept("daily", [row("https://b", judge_verdict="drop", judge_score=0.05)]), ["https://b"])

    def test_playbook_drops_a_non_release_drop_and_two_categories_but_keeps_a_release_drop(self):
        rows = [
            row("https://drop", judge_verdict="drop"),
            row("https://release", judge_verdict="drop", type="release"),
            row("https://policy", judge_category="business_policy"),
            row("https://off", judge_category="off_topic"),
        ]
        self.assertEqual(self.kept("playbook", rows), ["https://release"])

    def test_foundations_floor(self):
        rows = [
            row("https://low", judge_score=0.64),
            row("https://at", judge_score=0.65),
            row("https://unjudged"),
            row("https://release", judge_score=0.30, type="release"),
        ]
        self.assertEqual(self.kept("foundations", rows), ["https://at", "https://unjudged"])

    def test_wiki_removes_a_filed_story(self):
        rows = [row("https://filed", filed_in=["evaluation"]), row("https://new", filed_in=[])]
        kept, removed = desk_order.apply_gate(rows, gate("wiki"))
        self.assertEqual(urls(kept), ["https://new"])
        self.assertEqual(removed, {"filed": 1})


class HnFloorTest(unittest.TestCase):
    def kept(self, desk, rows):
        return urls(desk_order.apply_hn_floor(rows, floor(desk), NOW, READER)[0])

    def hn(self, url="https://x.example/hn", points=5, hours=13, **fields):
        return row(url, source_role="community", traction={"hn_points": points}, published=ago(hours), **fields)

    def test_daily(self):
        self.assertEqual(self.kept("daily", [self.hn(judge_score=0.79)]), [])
        self.assertEqual(len(self.kept("daily", [self.hn(judge_score=0.80)])), 1)
        self.assertEqual(len(self.kept("daily", [self.hn(judge_score=0.79, hours=11)])), 1)

    def test_weekly_and_playbook_are_off(self):
        for desk in ("weekly", "playbook"):
            self.assertEqual(len(self.kept(desk, [self.hn(points=1, hours=48)])), 1, desk)

    def test_foundations_exempts_a_known_publisher_and_a_judge_score_of_085(self):
        rows = [
            self.hn("https://www.anthropic.com/research/x"),
            self.hn("https://a.example/at", judge_score=0.85),
            self.hn("https://a.example/under", judge_score=0.84),
        ]
        kept, diag = desk_order.apply_hn_floor(rows, floor("foundations"), NOW, READER)
        self.assertEqual(urls(kept), ["https://www.anthropic.com/research/x", "https://a.example/at"])
        self.assertEqual((diag["dropped"], diag["exempted"]), (1, 2))

    def test_wiki_exempts_a_judge_score_of_050(self):
        self.assertEqual(len(self.kept("wiki", [self.hn(judge_score=0.50)])), 1)

    def test_a_row_with_no_stored_points_stays_on_every_desk(self):
        for desk in desk_order.DESKS:
            self.assertEqual(len(self.kept(desk, [row(source_role="community", published=ago(48))])), 1, desk)


class PercentileTest(unittest.TestCase):
    def test_ties_take_the_mid_rank_and_missing_values_are_skipped(self):
        self.assertEqual(desk_order.percentiles([1.0, 2.0, 2.0, None, 3.0]), [0.0, 0.5, 0.5, None, 1.0])

    def test_fewer_than_two_values_give_one(self):
        self.assertEqual(desk_order.percentiles([None, 4.0]), [None, 1.0])
        self.assertEqual(desk_order.percentiles([None]), [None])


class ScoreTest(unittest.TestCase):
    def test_a_playbook_row_without_desk_fit_scores_its_judge_and_newest_mean(self):
        # The regression: a missing part once counted as 0.
        rows = [
            row("https://a", judge_score=0.9, _desk_fit=0.2, published=ago(1), credible=True),
            row("https://b", judge_score=0.5, published=ago(2), credible=True),
            row("https://c", judge_score=0.1, _desk_fit=0.8, published=ago(3), credible=True),
        ]
        scores = desk_order.scores(rows, ["judge_score", "desk_fit", "newest"], 0.75)
        self.assertAlmostEqual(scores[1], (0.5 + 0.5) / 2)
        self.assertAlmostEqual(scores[0], (1.0 + 0.0 + 1.0) / 3)

    def test_a_daily_unlabelled_row_scores_its_judge_percentile(self):
        rows = [row("https://a", judge_score=0.9, reader_score=0.1), row("https://b", judge_score=0.5), row("https://c", judge_score=0.1, reader_score=0.7)]
        self.assertEqual(desk_order.scores(rows, ["judge_score", "reader_score"], None)[1], 0.5)

    def test_credibility_multiplies_only_rows_that_are_not_credible(self):
        rows = [row("https://a", judge_score=0.9, credible=False), row("https://b", judge_score=0.9, credible=True)]
        self.assertEqual(desk_order.scores(rows, ["judge_score"], 0.9), [0.5 * 0.9, 0.5])

    def test_rows_with_no_part_go_last_newest_first(self):
        rows = [row("https://old", published=ago(9)), row("https://scored", judge_score=0.1, published=ago(20)), row("https://new", published=ago(1))]
        ordered, values = desk_order.order(rows, ["judge_score"], None)
        self.assertEqual(urls(ordered), ["https://scored", "https://new", "https://old"])
        self.assertEqual(values, [1.0, None, None])

    def test_ties_go_newest_first_then_by_url(self):
        rows = [
            row("https://b", judge_score=0.5, published=ago(5)),
            row("https://a", judge_score=0.5, published=ago(5)),
            row("https://c", judge_score=0.5, published=ago(1)),
            row("https://d", judge_score=0.5, first_seen=ago(3)),
        ]
        ordered, _ = desk_order.order(rows, ["judge_score"], None)
        self.assertEqual(urls(ordered), ["https://c", "https://d", "https://a", "https://b"])

    def test_the_same_input_gives_the_same_output(self):
        rows = [row(f"https://{i}", judge_score=(i * 7 % 5) / 5, published=ago(i % 3)) for i in range(12)]
        first, _ = desk_order.order(copy.deepcopy(rows), ["judge_score", "newest"], 0.9)
        second, _ = desk_order.order(list(reversed(copy.deepcopy(rows))), ["judge_score", "newest"], 0.9)
        self.assertEqual(urls(first), urls(second))


class CredibleTest(unittest.TestCase):
    def credible(self, **card):
        return desk_order.is_credible({"url": "https://x.example/a", **card}, READER)

    def test_roles_that_need_no_vouch(self):
        for role in ("first_party", "launch", "search", "release"):
            self.assertTrue(self.credible(source_role=role), role)

    def test_community_needs_ten_points(self):
        self.assertFalse(self.credible(source_role="community", traction={"hn_points": 9}))
        self.assertTrue(self.credible(source_role="community", traction={"hn_points": 10}))

    def test_an_accepted_arxiv_paper_and_a_known_publisher(self):
        self.assertTrue(self.credible(source_role="research", url="https://arxiv.org/abs/1", traction={"arxiv_accepted": 1}))
        self.assertTrue(self.credible(source_role="community", url="https://openai.com/index/x"))

    def test_the_build_never_goes_to_the_network(self):
        rows = [row("https://github.com/a/b", source_role="community"), row("https://arxiv.org/abs/2512.00001", source_role="research")]
        with patch.object(traction, "_get", side_effect=AssertionError("network")):
            ranked, _, diag = desk_order.rank_bundle(
                "daily", rows, NOW, NOW, now=NOW, pool_dir=Path(tempfile.mkdtemp()), reader_cfg=READER,
                traction_store=EMPTY, hn_store=EMPTY,
            )
        self.assertEqual(diag["errors"], [])
        self.assertTrue(all("credible" in r for r in ranked))


class MustConsiderTest(unittest.TestCase):
    def pick(self, rows, **spec):
        spec = {"k": 8, "require_credible": False, "exclude_filed": False, **spec}
        values = [1.0 - i / 100 for i in range(len(rows))]
        return urls(desk_order.must_consider(rows, values, spec, 0.6))

    def test_stops_at_k(self):
        rows = [row(f"https://{i}", credible=True) for i in range(10)]
        self.assertEqual(len(self.pick(rows, k=6)), 6)

    def test_k_0_lists_nothing_for_rows_that_k_8_lists(self):
        rows = [row(f"https://{i}", credible=True) for i in range(10)]
        self.assertEqual(len(self.pick(rows, k=8)), 8)
        self.assertEqual(self.pick(rows, k=0), [])

    def test_skips_a_judge_score_under_the_floor_and_lists_an_unjudged_row(self):
        rows = [row("https://low", judge_score=0.59), row("https://none")]
        self.assertEqual(self.pick(rows), ["https://none"])

    def test_require_credible(self):
        rows = [row("https://no", credible=False), row("https://yes", credible=True)]
        self.assertEqual(self.pick(rows, require_credible=True), ["https://yes"])

    def test_foundations_skips_a_cited_row(self):
        rows = [row("https://cited", cited_in=["evals"]), row("https://new", cited_in=[])]
        self.assertEqual(self.pick(rows, exclude_filed=True), ["https://new"])

    def test_one_entry_per_event_group_story_key_and_x_account(self):
        rows = [
            row("https://a", event_group="kimi|3.1"),
            row("https://b", event_group="kimi|3.1"),
            row("https://c", story_key="s1"),
            row("https://d", story_key="s1"),
            row("https://x.com/a/1", source="x_karpathy", type="opinion"),
            row("https://x.com/a/2", source="x_karpathy", type="opinion"),
        ]
        self.assertEqual(self.pick(rows), ["https://a", "https://c", "https://x.com/a/1"])

    def test_there_is_no_reader_score_minimum_and_rows_without_a_score_are_skipped(self):
        rows = [row("https://weak", reader_score=0.01), row("https://unscored")]
        out = desk_order.must_consider(rows, [0.1, None], {"k": 8}, 0.6)
        self.assertEqual(urls(out), ["https://weak"])
        self.assertEqual(set(out[0]), {"url", "title", "source", "judge_category", "credible"})


class RankBundleTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pool = Path(tmp.name)

    def write_pool(self, items):
        (self.pool / NOW.date().isoformat()).with_suffix(".json").write_text(json.dumps({"items": items}))

    def rank(self, desk, rows):
        return desk_order.rank_bundle(desk, rows, NOW, NOW, now=NOW, pool_dir=self.pool, reader_cfg=READER, traction_store=EMPTY, hn_store=EMPTY)

    def test_desk_fit_orders_the_playbook_and_never_reaches_the_bundle(self):
        self.write_pool({"https://fit": {"url": "https://fit", "desk_fit": {"playbook": 0.95, "foundations": 0.1, "version": FIT_VERSION}},
                         "https://unfit": {"url": "https://unfit", "desk_fit": {"playbook": 0.05, "version": FIT_VERSION}}})
        rows = [
            row("https://unfit", judge_score=0.7, published=ago(1), source_role="first_party"),
            row("https://fit", judge_score=0.7, published=ago(1), source_role="first_party"),
        ]
        ranked, _, diag = self.rank("playbook", rows)
        self.assertEqual(urls(ranked), ["https://fit", "https://unfit"])
        self.assertEqual(diag["desk_fit"], 2)
        self.assertFalse(any("_desk_fit" in r or "desk_fit" in r for r in ranked))

    def test_a_desk_fit_asked_with_another_question_version_is_ignored(self):
        self.write_pool({"https://old": {"url": "https://old", "desk_fit": {"playbook": 0.99, "version": "desk-fit-v0"}},
                         "https://cur": {"url": "https://cur", "desk_fit": {"playbook": 0.01, "version": FIT_VERSION}}})
        rows = [
            row("https://old", judge_score=0.7, published=ago(1), source_role="first_party"),
            row("https://cur", judge_score=0.7, published=ago(1), source_role="first_party"),
        ]
        ranked, _, diag = self.rank("playbook", rows)
        self.assertEqual(diag["desk_fit"], 1)
        self.assertEqual(diag["desk_fit_version"], FIT_VERSION)
        self.assertIsNone(desk_order.fit_for({"playbook": 0.99, "version": "desk-fit-v0"}, "playbook", FIT_VERSION))
        self.assertIsNone(desk_order.fit_for({"playbook": 0.99}, "playbook", FIT_VERSION))
        self.assertIsNone(desk_order.fit_for({"playbook": True, "version": FIT_VERSION}, "playbook", FIT_VERSION))
        self.assertEqual(desk_order.fit_for({"playbook": 0.01, "version": FIT_VERSION}, "playbook", FIT_VERSION), 0.01)

    def test_an_unreadable_desk_fit_config_drops_the_part_not_the_order(self):
        self.write_pool({"https://a": {"url": "https://a", "desk_fit": {"playbook": 0.9, "version": FIT_VERSION}}})
        with patch.object(desk_order.desk_fit, "load_config", side_effect=FileNotFoundError("config/desk_fit.yaml")):
            ranked, _, diag = self.rank("playbook", [row("https://a", judge_score=0.7, published=ago(1))])
        self.assertEqual(diag["errors"], [])
        self.assertIsNone(diag["desk_fit_version"])
        self.assertEqual(diag["desk_fit"], 0)
        self.assertEqual(urls(ranked), ["https://a"])

    def test_the_pool_row_fills_judge_score_and_story_key(self):
        self.write_pool({"https://a": {"url": "https://a", "judge_score": 0.8, "story_key": "s|a"}})
        ranked, _, _ = self.rank("wiki", [row("https://a", published=ago(1))])
        self.assertEqual((ranked[0]["judge_score"], ranked[0]["story_key"]), (0.8, "s|a"))

    def test_reader_fields_stay_only_on_desks_that_order_by_them(self):
        labels = {"job": "changed", "distance": "core", "measured": 0.6, "actionable": 0.2}
        self.write_pool({"https://a": {"url": "https://a", "reader": labels, "first_seen_run": ago(1)}})
        for desk, shown in (("daily", True), ("playbook", False)):
            ranked, _, diag = self.rank(desk, [row("https://a", judge_score=0.8, published=ago(2), source_role="first_party")])
            self.assertEqual("reader_score" in ranked[0], shown, desk)
            self.assertEqual(diag["labelled"], 1)

    def test_the_hn_floor_reads_points_joined_by_normalized_url(self):
        # The HN store holds the submitted URL with a trailing slash; the story store row has none.
        hn_store = {"version": 1, "items": {"1": {"url": "https://scio.md/", "points": 3, "comments": 1}}}
        rows = [row("https://scio.md", source="hackernews_ai", source_role="community", judge_score=0.7, published=ago(13))]
        ranked, _, diag = desk_order.rank_bundle(
            "foundations", rows, NOW, NOW, now=NOW, pool_dir=self.pool, reader_cfg=READER, traction_store=EMPTY, hn_store=hn_store,
        )
        self.assertEqual(ranked, [])
        self.assertEqual(diag["deck_filters"]["hn_floor"]["dropped"], 1)

    def test_fail_open_when_the_pool_load_raises(self):
        rows = [row("https://old", published=ago(9), judge_score=0.9), row("https://new", published=ago(1), judge_score=0.1)]
        with patch.object(desk_order.judged_pool, "load_pool_days", side_effect=RuntimeError("pool down")):
            ranked, picks, diag = self.rank("daily", rows)
        self.assertEqual(urls(ranked), ["https://new", "https://old"])
        self.assertEqual(picks, [])
        self.assertIn("pool down", diag["errors"][0])
        self.assertFalse(any("credible" in r for r in ranked))


class DeletionTest(unittest.TestCase):
    def test_the_importance_packet_and_the_reader_order_module_are_gone(self):
        for name in ("deck_importance", "deck_reader"):
            self.assertIsNone(importlib.util.find_spec(name), name)
        self.assertFalse((ROOT / "config" / "importance.yaml").exists())
        hits = []
        for top in ("pipeline", "scripts", ".agents/skills", "config"):
            for path in (ROOT / top).rglob("*"):
                if path.is_file() and path.suffix in {".py", ".md", ".yaml", ".yml", ".json", ".sh"} and "__pycache__" not in path.parts:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    if "importance.yaml" in text or "deck_importance" in text:
                        hits.append(str(path.relative_to(ROOT)))
        self.assertEqual(hits, [])


class SkillTextTest(unittest.TestCase):
    SKILLS = ("daily-summary", "weekly-summary", "playbook", "foundations-curator", "wiki-curator")

    def test_no_desk_skill_mentions_the_retired_fields(self):
        for skill in self.SKILLS:
            text = (ROOT / ".agents" / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
            for phrase in ("importance.score", "stories_by_area", "relevance hint", "--include-dropped"):
                self.assertNotIn(phrase, text, f"{skill}: {phrase}")

    def test_every_desk_skill_describes_the_desk_order(self):
        for skill in self.SKILLS:
            text = (ROOT / ".agents" / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
            for phrase in ("desk order", "`credible`"):
                self.assertIn(phrase, text, f"{skill}: {phrase}")
            if skill == "foundations-curator":
                # Foundations gets no must_consider list (k 0, decisions-2026-12-08-round2.md).
                self.assertIn("`must_consider` is always empty on this desk", text, skill)
                self.assertNotIn("Read `must_consider` first", text, skill)
            else:
                self.assertIn("Read `must_consider` first", text, skill)


if __name__ == "__main__":
    unittest.main()
