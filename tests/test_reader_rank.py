"""Reader-question ranking: the labels, the score, and the numbers the feed API composes with."""
from __future__ import annotations

import copy
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import reader_rank  # noqa: E402

TRIAL = json.loads((ROOT / "tests" / "fixtures" / "reader_rank_trial.json").read_text(encoding="utf-8"))
CFG = reader_rank.load_config()
LABELS = {"job": "proven", "distance": "core", "measured": 0.8, "actionable": 0.4}
GRACE = {"changed": 48, "new": 96, "proven": 168, "noise": 48}
HALF_LIFE = {"changed": 24, "new": 72, "proven": 168, "noise": 24}


class ScoreTest(unittest.TestCase):
    def test_the_formula_reproduces_every_score_of_the_jev_trial_to_three_decimals(self):
        self.assertEqual(len(TRIAL["cards"]), 71)
        for c in TRIAL["cards"]:
            with self.subTest(served=c["served"]):
                score = reader_rank.reader_score(c["reader"], c["judge_score"], CFG, c["lag_hours"])
                self.assertAlmostEqual(score, c["trial_score"], delta=0.00051)
                stamped = reader_rank.card_fields(c["reader"], c["judge_score"], CFG, c["lag_hours"])
                self.assertAlmostEqual(stamped["reader_score"], c["trial_score"], delta=0.00056)

    def test_the_score_multiplies_the_two_weights_the_two_probability_terms_and_the_judge_term(self):
        labels = {"job": "new", "distance": "adjacent", "measured": 0.2, "actionable": 0.6}
        want = 0.6 * 0.55 * (0.5 + 0.5 * 0.2) * (0.5 + 0.5 * 0.6) * (0.5 + 0.5 * 0.8)
        self.assertAlmostEqual(reader_rank.reader_score(labels, 0.8, CFG), want)

    def test_a_change_is_not_scored_on_measurements(self):
        low = {**LABELS, "job": "changed", "measured": 0.0}
        high = {**LABELS, "job": "changed", "measured": 1.0}
        self.assertEqual(reader_rank.reader_score(low, 0.9, CFG), reader_rank.reader_score(high, 0.9, CFG))
        self.assertAlmostEqual(reader_rank.reader_score(low, 0.9, CFG), 1.0 * 1.0 * (0.5 + 0.5 * 0.4) * (0.5 + 0.5 * 0.9))

    def test_an_unjudged_card_scores_as_judge_one_half(self):
        self.assertEqual(reader_rank.reader_score(LABELS, None, CFG), reader_rank.reader_score(LABELS, 0.5, CFG))

    def test_a_card_carries_its_labels_the_rubric_version_and_a_rounded_score(self):
        fields = reader_rank.card_fields(LABELS, 0.98, CFG, lag_hours=30.0)
        self.assertEqual(fields["reader"], {**LABELS, "rubric": CFG["version"]})
        self.assertEqual(fields["reader_score"], round(0.9 * 1.0 * 0.9 * 0.7 * 0.99, 4))
        self.assertEqual(set(fields), {"reader", "reader_score"})


class StaleTest(unittest.TestCase):
    def test_no_penalty_below_and_at_the_grace_of_each_job(self):
        for job, grace in GRACE.items():
            with self.subTest(job=job):
                self.assertEqual(reader_rank.stale_factor(job, grace - 1, CFG), 1.0)
                self.assertEqual(reader_rank.stale_factor(job, grace, CFG), 1.0)

    def test_one_half_life_past_the_grace_halves_the_score_of_each_job(self):
        for job, grace in GRACE.items():
            with self.subTest(job=job):
                self.assertAlmostEqual(reader_rank.stale_factor(job, grace + HALF_LIFE[job], CFG), 0.5)
                self.assertAlmostEqual(reader_rank.stale_factor(job, grace + HALF_LIFE[job] / 2, CFG), 0.5 ** 0.5)

    def test_the_factor_stops_at_the_floor(self):
        for job, grace in GRACE.items():
            with self.subTest(job=job):
                self.assertEqual(reader_rank.stale_factor(job, grace + 2 * HALF_LIFE[job], CFG), 0.25)
                self.assertEqual(reader_rank.stale_factor(job, grace + 40 * HALF_LIFE[job], CFG), 0.25)

    def test_a_card_with_no_publish_time_or_published_after_its_sighting_is_not_stale(self):
        self.assertEqual(reader_rank.stale_factor("changed", None, CFG), 1.0)
        self.assertEqual(reader_rank.stale_factor("changed", -5.0, CFG), 1.0)

    def test_a_stale_card_scores_lower_and_says_by_how_much(self):
        labels = {**LABELS, "job": "changed"}
        fresh = reader_rank.card_fields(labels, 0.9, CFG, lag_hours=47.0)
        stale = reader_rank.card_fields(labels, 0.9, CFG, lag_hours=72.0)
        self.assertNotIn("stale", fresh["reader"])
        self.assertEqual(stale["reader"]["stale"], 0.5)
        self.assertAlmostEqual(stale["reader_score"], fresh["reader_score"] / 2, places=3)

    def test_no_card_of_the_trial_is_past_its_grace(self):
        for c in TRIAL["cards"]:
            with self.subTest(served=c["served"]):
                self.assertEqual(reader_rank.stale_factor(c["reader"]["job"], c["lag_hours"], CFG), 1.0)


def vouch_cfg(**vouch) -> dict:
    cfg = copy.deepcopy(CFG)
    cfg["score"]["vouch"] = {
        "roles": ["community", "research", "aggregator"],
        "publishers": ["scale.com", "microsoft.github.io"],
        "signals": {"hn_points": 10, "github_stars": 100, "hf_upvotes": 10, "arxiv_accepted": 1},
        "unvouched": 0.5,
        **vouch,
    }
    return cfg


VOUCH = vouch_cfg()


class VouchTest(unittest.TestCase):
    def test_a_story_from_an_open_route_with_no_outside_pickup_counts_at_the_unvouched_factor(self):
        for role in ("community", "research", "aggregator"):
            with self.subTest(role=role):
                self.assertEqual(reader_rank.vouch_factor({"source_role": role, "traction": None}, VOUCH), 0.5)
                self.assertEqual(reader_rank.vouch_factor({"source_role": role, "traction": {}}, VOUCH), 0.5)
                self.assertEqual(reader_rank.vouch_factor({"source_role": role, "traction": {"hn_comments": 400}}, VOUCH), 0.5)

    def test_any_one_signal_at_its_threshold_vouches_and_one_under_does_not(self):
        for signal, threshold in VOUCH["score"]["vouch"]["signals"].items():
            with self.subTest(signal=signal):
                self.assertEqual(reader_rank.vouch_factor({"source_role": "community", "traction": {signal: threshold}}, VOUCH), 1.0)
                self.assertEqual(reader_rank.vouch_factor({"source_role": "community", "traction": {signal: threshold - 1}}, VOUCH), 0.5)
        under_all = {"hn_points": 9, "github_stars": 99, "hf_upvotes": 9, "arxiv_accepted": 0}
        self.assertEqual(reader_rank.vouch_factor({"source_role": "research", "traction": under_all}, VOUCH), 0.5)
        self.assertEqual(reader_rank.vouch_factor({"source_role": "research", "traction": {**under_all, "github_stars": 894}}, VOUCH), 1.0)

    def test_a_story_from_a_curated_route_needs_no_vouch(self):
        for role in ("first_party", "practitioner", "launch", "release", "", None):
            with self.subTest(role=role):
                self.assertEqual(reader_rank.vouch_factor({"source_role": role, "traction": None}, VOUCH), 1.0)

    def test_a_story_on_a_known_publishers_own_site_is_vouched_without_traction(self):
        def factor(url: str, cfg: dict = VOUCH) -> float:
            return reader_rank.vouch_factor({"source_role": "community", "url": url}, cfg)

        self.assertEqual(factor("https://scale.com/research/agents"), 1.0, "the domain itself")
        self.assertEqual(factor("https://www.scale.com/blog/x"), 1.0, "a www. prefix")
        self.assertEqual(factor("https://labs.scale.com/x"), 1.0, "a subdomain")
        self.assertEqual(factor("https://microsoft.github.io/project/"), 1.0, "a publisher's own subdomain of a shared host")
        self.assertEqual(factor("https://notscale.com/x"), 0.5, "a label boundary, not a suffix")
        self.assertEqual(factor("https://scale.com.evil.example/x"), 0.5)
        self.assertEqual(factor("https://someone.github.io/x"), 0.5, "another subdomain of the shared host")
        self.assertEqual(factor("https://scale.com/x", vouch_cfg(publishers=[])), 0.5, "an empty list vouches for nothing")
        reader_rank.validate_config(vouch_cfg(publishers=[]))

    def test_the_shipped_list_vouches_for_publishers_own_hosts_and_not_for_anyones_pages(self):
        reader_rank.validate_config(CFG)

        def factor(url: str) -> float:
            return reader_rank.vouch_factor({"source_role": "community", "url": url}, CFG)

        for url in ("https://labs.scale.com/x", "https://alignment.openai.com/post", "https://ideas.fin.ai/p/x", "https://www.uber.com/blog/x"):
            with self.subTest(url=url):
                self.assertEqual(factor(url), 1.0)
        for url in ("https://docs.google.com/document/d/x", "https://buy.stripe.com/abc", "https://someone.github.io/post"):
            with self.subTest(url=url):
                self.assertLess(factor(url), 1.0)

    def test_a_publisher_entry_that_is_not_a_publishers_own_bare_host_does_not_load(self):
        for entry in (
            "github.io", "google.com", "stripe.com", "substack.com", "news.ycombinator.com",
            "https://scale.com", "scale.com/blog", "Scale.com", "www.scale.com", "localhost", "", 3,
        ):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                reader_rank.validate_config(vouch_cfg(publishers=[entry]))
        with self.assertRaises(ValueError):
            reader_rank.validate_config(vouch_cfg(publishers=["scale.com", "scale.com"]))
        reader_rank.validate_config(vouch_cfg(publishers=["microsoft.github.io", "developer.apple.com", "stripe.dev"]))

    def test_only_an_open_route_story_off_a_known_publishers_site_needs_a_vouch(self):
        # Catches a lookup list that spends requests on stories whose score traction cannot change.
        self.assertTrue(reader_rank.needs_vouch({"source_role": "community", "url": "https://github.com/me/tool"}, VOUCH))
        self.assertFalse(reader_rank.needs_vouch({"source_role": "release", "url": "https://github.com/org/repo"}, VOUCH))
        self.assertFalse(reader_rank.needs_vouch({"source_role": "community", "url": "https://labs.scale.com/x"}, VOUCH))
        self.assertFalse(reader_rank.needs_vouch({"source_role": "community", "url": "https://github.com/me/tool"}, vouch_cfg(roles=[])))

    def test_the_rule_is_off_with_no_roles_or_a_factor_of_one(self):
        for cfg in (vouch_cfg(roles=[]), vouch_cfg(unvouched=1)):
            reader_rank.validate_config(cfg)
            self.assertEqual(reader_rank.vouch_factor({"source_role": "community", "traction": None}, cfg), 1.0)

    def test_the_factor_multiplies_the_score_and_the_card_says_so_only_under_one(self):
        whole = reader_rank.card_fields(LABELS, 0.9, VOUCH)
        half = reader_rank.card_fields(LABELS, 0.9, VOUCH, vouch=0.5)
        self.assertNotIn("vouch", whole["reader"])
        self.assertEqual(half["reader"]["vouch"], 0.5)
        self.assertEqual(half["reader_score"], round(reader_rank.reader_score(LABELS, 0.9, VOUCH) * 0.5, 4))
        self.assertEqual({k: v for k, v in half["reader"].items() if k != "vouch"}, whole["reader"])

    def test_a_config_with_a_malformed_vouch_block_does_not_load(self):
        missing = copy.deepcopy(CFG)
        del missing["score"]["vouch"]
        for broken in (
            missing,
            vouch_cfg(roles="community"),
            vouch_cfg(roles=["community", 3]),
            vouch_cfg(signals={}),
            vouch_cfg(signals={"hn_points": 0}),
            vouch_cfg(signals={"hn_points": "10"}),
            vouch_cfg(unvouched=0),
            vouch_cfg(unvouched=1.5),
            vouch_cfg(unvouched=None),
            vouch_cfg(publishers="scale.com"),
        ):
            with self.subTest(vouch=broken["score"].get("vouch")), self.assertRaises(ValueError):
                reader_rank.validate_config(broken)


class RescoreTest(unittest.TestCase):
    def card(self, role: str, traction: dict | None = None, *, vouch: float = 1.0, lag: float | None = None) -> dict:
        card = {"source_role": role, "judge_score": 0.85, **reader_rank.card_fields(LABELS, 0.85, VOUCH, lag, vouch)}
        if traction is not None:
            card["traction"] = traction
        return card

    def test_a_card_whose_factor_moved_scores_as_if_scored_fresh(self):
        lifted = self.card("community", {"hn_points": 152}, vouch=0.5)
        self.assertEqual(reader_rank.rescore(lifted, VOUCH), reader_rank.card_fields(LABELS, 0.85, VOUCH))
        dropped = self.card("research", {"hf_upvotes": 3})
        self.assertEqual(reader_rank.rescore(dropped, VOUCH), reader_rank.card_fields(LABELS, 0.85, VOUCH, vouch=0.5))

    def test_the_rescore_reads_the_cards_url_for_a_known_publisher(self):
        card = {**self.card("community", {"hn_points": 2}, vouch=0.5), "url": "https://scale.com/blog/leaderboard"}
        self.assertEqual(reader_rank.rescore(card, VOUCH), reader_rank.card_fields(LABELS, 0.85, VOUCH))

    def test_a_stale_card_keeps_its_stale_factor_through_a_rescore(self):
        stale = self.card("community", {"hn_points": 40}, vouch=0.5, lag=168 + 84.0)
        fields = reader_rank.rescore(stale, VOUCH)
        self.assertEqual(fields["reader"]["stale"], stale["reader"]["stale"])
        self.assertNotIn("vouch", fields["reader"])
        self.assertAlmostEqual(fields["reader_score"], stale["reader_score"] * 2, places=3)

    def test_a_card_whose_factor_did_not_move_comes_back_byte_for_byte(self):
        for card in (
            self.card("community", {"hn_points": 2}, vouch=0.5),
            self.card("community", {"hn_points": 200}),
            self.card("practitioner"),
            {**self.card("community", vouch=0.5, lag=300.0), "reader_score": 0.12345678},
        ):
            with self.subTest(card=card):
                fields = reader_rank.rescore(card, VOUCH)
                self.assertEqual(json.dumps(fields, sort_keys=True), json.dumps(
                    {"reader": card["reader"], "reader_score": card["reader_score"]}, sort_keys=True,
                ))

    def test_a_card_without_clean_labels_is_not_rescored(self):
        self.assertIsNone(reader_rank.rescore({"source_role": "community", "title": "x"}, VOUCH))
        self.assertIsNone(reader_rank.rescore({"source_role": "community", "reader": {"job": "new"}, "reader_score": 0.3}, VOUCH))


class LabelsTest(unittest.TestCase):
    def test_the_judge_is_asked_two_choice_and_two_yes_no_questions(self):
        questions = reader_rank.judge_questions(CFG)
        self.assertEqual(
            {name: q["type"] for name, q in questions.items()},
            {"reader_job": "choice", "reader_distance": "choice", "reader_measured": "noul", "reader_actionable": "noul"},
        )
        self.assertEqual(list(questions["reader_job"]["criteria"]), ["changed", "proven", "new", "noise"])
        self.assertEqual(list(questions["reader_distance"]["criteria"]), ["core", "adjacent", "far"])
        self.assertNotIn("criteria", questions["reader_measured"])

    def test_the_reader_sentence_opens_the_questions_that_name_the_reader(self):
        questions = reader_rank.judge_questions(CFG)
        reader = "The reader is an engineer who uses AI agent tools every day"
        for name in ("reader_job", "reader_distance", "reader_actionable"):
            self.assertTrue(questions[name]["instructions"].startswith(reader), name)
        self.assertTrue(questions["reader_measured"]["instructions"].startswith("Does the item report measured results"))

    def test_the_judges_answers_become_the_four_labels(self):
        signals = {"reader_measured": 0.96, "reader_actionable": 0.412345, "keep": 0.9}
        choices = {"reader_job": {"choice": "Changed", "confidence": 0.9}, "reader_distance": {"choice": "adjacent"}}
        self.assertEqual(
            reader_rank.labels_from_answers(signals, choices, CFG),
            {"job": "changed", "distance": "adjacent", "measured": 0.96, "actionable": 0.4123},
        )

    def test_a_missing_or_out_of_range_answer_rejects_the_whole_set(self):
        good = {"job": "new", "distance": "core", "measured": 0.5, "actionable": 0.5}
        for bad in (
            {**good, "job": "launched"},
            {**good, "distance": None},
            {**good, "measured": 1.2},
            {**good, "actionable": "0.4"},
            {**good, "actionable": True},
            {**good, "measured": float("nan")},
            {k: v for k, v in good.items() if k != "actionable"},
            "changed",
            None,
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(reader_rank.clean_labels(bad, CFG))
        self.assertIsNone(reader_rank.labels_from_answers({"reader_measured": 0.5}, {}, CFG))

    def test_keys_that_are_not_labels_are_dropped(self):
        self.assertEqual(reader_rank.clean_labels({**LABELS, "rubric": "reader-v0", "stale": 0.5}, CFG), LABELS)

    def test_a_config_missing_a_weight_or_a_score_term_does_not_load(self):
        no_weight = copy.deepcopy(CFG)
        del no_weight["labels"]["distance"]["values"]["far"]["weight"]
        no_term = copy.deepcopy(CFG)
        del no_term["score"]["actionable"]
        no_half_life = copy.deepcopy(CFG)
        del no_half_life["score"]["stale"]["half_life_hours"]
        for broken in (no_weight, no_term, no_half_life):
            with self.assertRaises(ValueError):
                reader_rank.validate_config(broken)


class SharedConfigTest(unittest.TestCase):
    def test_the_api_gets_the_rubric_version_and_the_composition_numbers(self):
        self.assertEqual(reader_rank.shared_config(CFG), {
            "rubric": "reader-v1",
            "composition": {
                "size": 12,
                "changed_seats": 3,
                "new_seats": 4,
                "account_seats": 1,
                "extra_new_decay": 0.7,
                "extra_new_floor": 0.3,
                "judge_floor": 0.6,
                "seat_floor": 0.25,
            },
        })

    def test_the_feed_apis_fallback_numbers_equal_the_config(self):
        source = (ROOT / "lib" / "reader-order.js").read_text(encoding="utf-8")

        def block(name: str) -> dict[str, str]:
            body = re.search(name + r"[^{]*\{(.*?)\}", source, re.S).group(1)
            return dict(re.findall(r"(\w+): '?([\w.]+)'?,", body))

        names = block("const COMPOSITION_KEYS =")
        defaults = block("READER_ORDER_DEFAULTS =")
        self.assertEqual(set(names), set(reader_rank.COMPOSITION_KEYS))
        self.assertEqual({key: float(defaults[names[key]]) for key in names}, {k: float(v) for k, v in CFG["composition"].items()})

    def test_a_config_missing_a_composition_number_does_not_load(self):
        broken = copy.deepcopy(CFG)
        del broken["composition"]["account_seats"]
        with self.assertRaises(ValueError):
            reader_rank.validate_config(broken)


if __name__ == "__main__":
    unittest.main()
