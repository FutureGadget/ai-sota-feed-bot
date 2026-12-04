from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "check_coverage", ROOT / ".agents" / "skills" / "video-common" / "scripts" / "check_coverage.py"
)
cc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cc)

RECAP = {
    "highlights": ["h0", "h1", "h2", "h3", "h4"],
    "categories": [{"slug": "a"}, {"slug": "b"}, {"slug": "c"}],
}
NARRATION = [{"id": f"s{n}", "text": "x"} for n in range(1, 7)]


def picture() -> dict:
    return {
        "image": "a restaurant buzzer",
        "maps": [["counter", "editor"], ["buzzer", "inbox"]],
        "limit": "a kitchen cooks one order at a time",
    }


def words(n: int) -> str:
    return " ".join(["word"] * n) + "."


def spoken(**scenes: list) -> list:
    """A daily narration that passes pacing: cold open, lead s2, deep s3 and s4, quick s5, close s6."""
    base = {
        "s1": [words(7), words(8)],
        "s2": [words(12)] * 9,
        "s3": [words(12)] * 4,
        "s4": [words(12)] * 4,
        "s5": [words(14)] * 2,
        "s6": [words(15)],
    }
    return [{"id": k, "text": " ".join(scenes.get(k, v))} for k, v in base.items()]


def full() -> dict:
    return {
        "highlights": [
            {"i": 0, "scene": "s2", "tier": "lead", "picture": picture()},
            {"i": 1, "scene": "s3", "tier": "deep"},
            {"i": 2, "scene": "s4", "tier": "deep"},
            {"i": 3, "scene": "s5", "tier": "quick"},
            {"i": 4, "scene": "s5", "tier": "quick"},
        ],
        "categories": [{"slug": "a", "scene": "s2"}, {"slug": "b", "scene": "s3"}, {"slug": "c", "scene": "s5"}],
    }


def has(errors: list[str], text: str) -> bool:
    return any(text in e for e in errors)


class VideoCoverageTest(unittest.TestCase):
    def test_complete_mapping_passes(self):
        self.assertEqual(cc.check(RECAP, NARRATION, full(), "daily"), [])

    def test_unmapped_highlight_and_category_fail(self):
        cov = full()
        cov["highlights"].pop()
        cov["categories"].pop()
        errors = cc.check(RECAP, NARRATION, cov)
        self.assertTrue(has(errors, "highlights: i 4"))
        self.assertTrue(has(errors, "categories: slug 'c'"))

    def test_cut_needs_reason_and_is_capped(self):
        cov = full()
        cov["highlights"][4] = {"i": 4, "cut": ""}
        self.assertTrue(has(cc.check(RECAP, NARRATION, cov), "needs a scene or a cut reason"))
        cov = full()
        for i in (3, 4):
            cov["highlights"][i] = {"i": i, "cut": "no room"}
        self.assertTrue(has(cc.check(RECAP, NARRATION, cov), "2 cut"))

    def test_scene_must_exist(self):
        cov = full()
        cov["highlights"][3]["scene"] = "s9"
        self.assertTrue(has(cc.check(RECAP, NARRATION, cov), "'s9'"))

    def test_depth_follows_priority_order(self):
        cov = full()
        cov["highlights"][2]["tier"], cov["highlights"][3]["tier"] = "quick", "deep"
        cov["highlights"][3]["scene"] = "s4"
        cov["highlights"][2]["scene"] = "s5"
        self.assertTrue(has(cc.check(RECAP, NARRATION, cov), "deep must be highlights [1, 2]"))
        cov = full()
        cov["highlights"][0]["tier"], cov["highlights"][1]["tier"] = "deep", "lead"
        self.assertTrue(has(cc.check(RECAP, NARRATION, cov), "lead must be highlight 0"))

    def test_swap_with_reason_promotes_the_next_highlight(self):
        cov = full()
        cov["highlights"][1] = {"i": 1, "scene": "s5", "tier": "quick", "swap": "announcement only"}
        cov["highlights"][3] = {"i": 3, "scene": "s3", "tier": "deep"}
        self.assertEqual(cc.check(RECAP, NARRATION, cov), [])
        cov["highlights"][1]["swap"] = " "
        self.assertTrue(has(cc.check(RECAP, NARRATION, cov), "swap needs tier quick and a reason"))

    def test_weekly_needs_three_deep_and_one_scene_each(self):
        self.assertTrue(has(cc.check(RECAP, NARRATION, full(), "weekly"), "deep must be highlights [1, 2, 3]"))
        cov = full()
        cov["highlights"][2]["scene"] = "s3"
        self.assertTrue(has(cc.check(RECAP, NARRATION, cov), "one scene each"))

    def test_lead_declares_its_picture(self):
        cov = full()
        del cov["highlights"][0]["picture"]
        self.assertTrue(has(cc.check(RECAP, NARRATION, cov), "lead needs a picture"))
        for broken, message in (
            ({"none": " "}, "picture none needs a reason"),
            ({**picture(), "image": ""}, "picture needs an image"),
            ({**picture(), "maps": [["counter", "editor"]]}, "at least 2 maps pairs"),
            ({**picture(), "maps": [["counter", "editor"], ["buzzer", ""]]}, "[picture part, real part] pairs"),
            ({**picture(), "limit": None}, "picture needs a limit"),
            ("a buzzer", "picture must be an object"),
        ):
            cov = full()
            cov["highlights"][0]["picture"] = broken
            self.assertTrue(has(cc.check(RECAP, NARRATION, cov), message), message)

    def test_deep_picture_is_optional_but_checked(self):
        cov = full()
        cov["highlights"][1]["picture"] = picture()
        self.assertEqual(cc.check(RECAP, NARRATION, cov), [])
        cov["highlights"][1]["picture"] = {**picture(), "limit": ""}
        self.assertTrue(has(cc.check(RECAP, NARRATION, cov), "i 1 picture needs a limit"))

    def test_paced_storyboard_passes(self):
        self.assertEqual(cc.pacing(spoken(), full(), "daily"), [])

    def test_sentences_stay_short_enough_to_speak(self):
        narration = spoken(s3=["Why does it break?"] + [words(20)] * 2)
        self.assertEqual(cc.pacing(narration, full()), [])
        narration = spoken(s3=["Short one.", words(21), words(19)])
        self.assertTrue(has(cc.pacing(narration, full()), "narration: s3 has a 21-word sentence"))
        narration = spoken(s6=["Also today: one thing."])
        self.assertTrue(has(cc.pacing(narration, full()), "s6 has a colon or semicolon"))

    def test_cold_open_is_two_short_sentences(self):
        self.assertTrue(has(cc.pacing(spoken(s1=[words(9), words(8)]), full()), "the cold open is 2 sentences and 17 words"))
        self.assertTrue(has(cc.pacing(spoken(s1=[words(4)] * 3), full()), "the cold open is 3 sentences and 12 words"))

    def test_runtime_is_estimated_before_voicing(self):
        # 6 scenes: 6 * 3.6 s of padding plus words / 2.5.
        long_lead = spoken(s2=[words(20)] * 11)
        self.assertTrue(has(cc.pacing(long_lead, full()), "at most 140; cut "))
        thin = spoken(s2=[words(10)] * 8, s3=[words(10)] * 3, s4=[words(10)] * 3, s5=[words(10)] * 2)
        errors = cc.pacing(thin, full())
        self.assertTrue(has(errors, "at least 100; add "))
        self.assertFalse(has(errors, "lead scene"))
        self.assertTrue(has(cc.pacing(spoken(s2=[words(10)] * 7), full()), "lead scene s2 is about 32 s estimated, at least 35"))
        self.assertTrue(has(cc.pacing(spoken(s4=[words(9)] * 3), full()), "deep scene s4 is about 14 s estimated, at least 15"))
        self.assertTrue(has(cc.pacing(spoken(), full(), "weekly"), "at least 150"))

    def test_scene_count_is_capped_per_kind(self):
        nine = spoken() + [{"id": f"s{n}", "text": "Short."} for n in (7, 8, 9)]
        self.assertTrue(has(cc.pacing(nine, full(), "daily"), "9 scenes, at most 8"))
        self.assertFalse(has(cc.pacing(nine, full(), "weekly"), "scenes, at most"))

    def test_few_highlights_still_pass(self):
        recap = {"highlights": ["h0", "h1", "h2"], "categories": [{"slug": "a"}]}
        cov = {
            "highlights": [
                {"i": 0, "scene": "s2", "tier": "lead", "picture": {"none": "the recap gives a price, not a mechanism"}},
                {"i": 1, "scene": "s3", "tier": "deep"},
                {"i": 2, "scene": "s4", "tier": "deep"},
            ],
            "categories": [{"slug": "a", "scene": "s2"}],
        }
        self.assertEqual(cc.check(recap, NARRATION, cov, "weekly"), [])

    def test_reference_example_obeys_the_rules_it_demonstrates(self):
        ref = ROOT / ".agents" / "skills" / "video-common" / "reference"
        narration = json.loads((ref / "example-narration.json").read_text(encoding="utf-8"))
        coverage = json.loads((ref / "example-coverage.json").read_text(encoding="utf-8"))
        self.assertEqual(cc.pacing(narration, coverage, "daily"), [])
        lead = next(r for r in coverage["highlights"] if r.get("tier") == "lead")
        self.assertEqual(cc.picture_errors(lead["i"], lead["picture"]), [])
        animation = (ref / "example-animation.html").read_text(encoding="utf-8")
        for scene in narration:
            self.assertIn(f"SC.{scene['id']}=", animation)
        for part, _real in lead["picture"]["maps"]:
            self.assertIn(f"'{part}'", animation)

    def test_latest_published_recaps_have_highlights_and_slugs(self):
        for kind in ("daily", "weekly"):
            recap = json.loads((ROOT / "data" / kind / "latest.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(recap.get("highlights") or []), 3)
            self.assertTrue(all(c.get("slug") for c in recap["categories"]))


if __name__ == "__main__":
    unittest.main()
