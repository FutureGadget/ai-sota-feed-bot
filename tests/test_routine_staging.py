from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROUTINES = ROOT / ".agents" / "routines"


class RoutineStagingTest(unittest.TestCase):
    def test_routines_that_stage_english_recap_pages_also_stage_every_localized_one(self) -> None:
        # The recap index builder re-renders every localized recap page whenever
        # it renders the English ones (attach_video.py runs it too). A routine
        # that commits only web/daily/ leaves those pages behind on main until
        # the next feed run, and test_korean_pages_preserve_source_page_structure
        # fails.
        locales = [loc["code"] for loc in json.loads((ROOT / "config" / "locales.json").read_text(encoding="utf-8"))["locales"][1:]]
        checked = 0
        for prompt in sorted(ROUTINES.glob("*/prompt.md")):
            staged = {m.group(1) for m in re.finditer(r"^\s*(web/[\w/-]+/)\s*$", prompt.read_text(encoding="utf-8"), re.M)}
            for kind in ("daily", "weekly"):
                if f"web/{kind}/" not in staged:
                    continue
                for code in locales:
                    if (ROOT / "web" / code / kind).is_dir():
                        checked += 1
                        self.assertIn(f"web/{code}/{kind}/", staged, f"{prompt.relative_to(ROOT)} stages web/{kind}/ without web/{code}/{kind}/")
        self.assertGreaterEqual(checked, 4)

    def test_the_storyline_routine_stages_the_pages_of_the_storylines_it_publishes(self) -> None:
        # tests/test_editorial_catalog.mjs requires a rendered page for every
        # storyline in data/storylines/index.json. A routine that commits only
        # the data left main's CI red from each run that added a storyline
        # until the next feed run rendered it (2026-12-03, 12-04, 12-05).
        staged = {m.group(1) for m in re.finditer(
            r"^\s*((?:data|web)/[\w./-]+)\s*$",
            (ROUTINES / "storyline-five-hourly" / "prompt.md").read_text(encoding="utf-8"), re.M)}
        self.assertIn("data/storylines/", staged)
        self.assertIn("web/storyline/", staged)

    def test_skills_leave_staging_to_their_routine(self) -> None:
        # Commit policy lives in the routine prompt (AGENTS.md). A skill that
        # also names what to stage drifts from it: daily-video's "Stage only
        # web/daily/" made the 2026-12-03 run discard the rebuilt Korean page.
        for skill in sorted((ROOT / ".agents" / "skills").glob("*/SKILL.md")):
            text = skill.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"Stage only `[^`]*web/(daily|weekly)/", f"{skill.relative_to(ROOT)} names staging paths")

if __name__ == "__main__":
    unittest.main()
