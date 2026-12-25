from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROUTINES = ROOT / ".agents" / "routines"


# A section whose English source a routine edits, and the directories of the
# pages that show it. The renderer writes the same directories under
# web/<code>/ for every other language. A topic page also shows the Playbook
# cards and the Foundations concepts linked to it (pipeline/topic_links.py).
PAGES_OF = {
    "data/daily/": ("web/daily/",),
    "data/weekly/": ("web/weekly/",),
    "data/storylines/": ("web/storyline/",),
    "data/wiki/": ("web/topic/",),
    "data/foundations/": ("web/foundations/", "web/topic/"),
    "data/playbook/": ("web/topic/",),
}
PAGE_DIRS = sorted({pages for dirs in PAGES_OF.values() for pages in dirs})


def staged_paths(prompt: Path) -> set[str]:
    """The paths a routine prompt lists one per line: what it stages."""
    return {m.group(1) for m in re.finditer(r"^\s*((?:data|web)/[\w./-]+)\s*$", prompt.read_text(encoding="utf-8"), re.M)}


class RoutineStagingTest(unittest.TestCase):
    def test_a_routine_that_stages_a_sections_source_stages_its_pages(self) -> None:
        # tests/test_editorial_catalog.mjs requires a rendered page for every
        # storyline in data/storylines/index.json. A routine that commits only
        # the data left main's CI red from each run that added a storyline
        # until the next feed run rendered it (2026-12-03, 12-04, 12-05).
        owners = dict.fromkeys(PAGES_OF, 0)
        for prompt in sorted(ROUTINES.glob("*/prompt.md")):
            staged = staged_paths(prompt)
            for source, dirs in PAGES_OF.items():
                if source in staged:
                    owners[source] += 1
                    for pages in dirs:
                        self.assertIn(pages, staged, f"{prompt.relative_to(ROOT)} stages {source} without {pages}")
        self.assertEqual([source for source, count in owners.items() if not count], [], "every section has a routine that stages its source")

    def test_a_routine_that_stages_english_pages_also_stages_every_localized_one(self) -> None:
        # The renderer rewrites a section's localized pages whenever its
        # English source changes: it re-renders a current translation and
        # drops the read mark from a lagging one. A routine that commits only
        # web/<section>/ leaves those pages behind on main until the next feed
        # run, and test_korean_pages_preserve_source_page_structure or
        # test_committed_pages_carry_the_mark_exactly_when_current fails
        # (recap videos since 2026-11-23, storylines on 2026-12-07).
        locales = [loc["code"] for loc in json.loads((ROOT / "config" / "locales.json").read_text(encoding="utf-8"))["locales"][1:]]
        localized = dict.fromkeys(PAGE_DIRS, 0)
        for prompt in sorted(ROUTINES.glob("*/prompt.md")):
            staged = staged_paths(prompt)
            for pages in PAGE_DIRS:
                if pages not in staged:
                    continue
                section = pages.removeprefix("web/")
                for code in locales:
                    if (ROOT / "web" / code / section).is_dir():
                        localized[pages] += 1
                        self.assertIn(f"web/{code}/{section}", staged, f"{prompt.relative_to(ROOT)} stages {pages} without web/{code}/{section}")
        self.assertEqual([pages for pages, count in localized.items() if not count], [], "every section has localized pages a routine stages")

    def test_skills_leave_staging_to_their_routine(self) -> None:
        # Commit policy lives in the routine prompt (AGENTS.md). A skill that
        # also names what to stage drifts from it: daily-video's "Stage only
        # web/daily/" made the 2026-12-03 run discard the rebuilt Korean page.
        for skill in sorted((ROOT / ".agents" / "skills").glob("*/SKILL.md")):
            text = skill.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"Stage only `[^`]*web/(daily|weekly)/", f"{skill.relative_to(ROOT)} names staging paths")

if __name__ == "__main__":
    unittest.main()
