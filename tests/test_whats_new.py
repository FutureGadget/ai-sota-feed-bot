"""What counts as new, and that the home page's line counts the labels behind its links (pipeline/whats_new.py)."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import locales  # noqa: E402
import page_seeds  # noqa: E402
import render_home  # noqa: E402
import render_static_pages as render  # noqa: E402
import whats_new  # noqa: E402

NOW = "2026-12-26T02:00:00+00:00"


def models(*rows: dict, at: str = NOW) -> dict:
    artifact = {"generated_at": at, "sources": {}, "models": [{"primary": True, "url_slug": f"m{n}", **row} for n, row in enumerate(rows)]}
    whats_new.mark_models(artifact, 7)
    return artifact


def fresh(artifact: dict) -> list:
    return [row.get("new") for row in artifact["models"]]


class ModelTest(unittest.TestCase):
    def test_the_window_runs_from_the_release_date(self) -> None:
        found = fresh(models({"release_date": "2026-12-20"}, {"release_date": "2026-12-19"}, {"release_date": "2026-12-26"}, {"release_date": "2027-01-05"}, {}))
        self.assertEqual([bool(new) for new in found], [True, False, True, False, False])
        self.assertEqual(found[0], {"basis": "released", "date": "2026-12-20"})

    def test_a_listing_date_counts_only_without_a_release_date(self) -> None:
        listed = "2026-12-24T04:01:42+00:00"
        found = fresh(models({"catalog_added_at": listed}, {"catalog_added_at": listed, "release_date": "2026-06-01"}))
        self.assertEqual(found, [{"basis": "listed", "date": "2026-12-24"}, None])

    def test_a_new_effort_level_does_not_make_a_model_new(self) -> None:
        rows = ({"url_slug": "a", "release_date": "2026-12-25"}, {"url_slug": "a", "primary": False, "release_date": "2026-10-01"})
        self.assertEqual(fresh(models(*rows)), [None, None])

    def test_a_label_expires_while_only_the_prices_are_refreshed(self) -> None:
        artifact = models({"release_date": "2026-12-25"})
        self.assertTrue(artifact["models"][0]["new"])
        artifact["sources"] = {"openrouter": {"catalog_checked_at": "2027-01-10T00:00:00+00:00"}}
        whats_new.mark_models(artifact, 7)
        self.assertEqual(fresh(artifact), [None])


class SkillTest(unittest.TestCase):
    def board(self, *ages) -> dict:
        return {"generated_at": NOW, "lanes": {"rising": [{"id": f"s{n}", "lead": f"o/s{n}", "age_days": age, "first_seen": "2026-12-26"} for n, age in enumerate(ages)]}}

    def test_age_is_the_repository_not_when_we_first_saw_it(self) -> None:
        board = self.board(9, 103, 13, 14, None)
        whats_new.mark_skills(board, date(2026, 12, 26), 14)
        self.assertEqual([entry.get("new") for entry in board["lanes"]["rising"]], [{"date": "2026-12-17"}, None, {"date": "2026-12-13"}, None, None])

    def test_a_label_expires_while_the_skill_refresh_is_down(self) -> None:
        board = self.board(9)
        whats_new.mark_skills(board, date(2027, 1, 5), 14)
        self.assertNotIn("new", board["lanes"]["rising"][0])


class HomeLineTest(unittest.TestCase):
    def test_nothing_new_leaves_no_line(self) -> None:
        self.assertEqual(whats_new.seed_block({"models": 0, "skills": 0}, "en"), render_home.seed("whats-new", ""))

    def test_a_part_with_nothing_new_is_left_out(self) -> None:
        block = whats_new.seed_block({"models": 1, "skills": 0}, "en")
        self.assertIn(">1 model</a>", block)
        self.assertNotIn("/skills", block)

    def test_an_empty_region_replaces_yesterdays_line(self) -> None:
        template = render_home.template_path("index").read_text(encoding="utf-8")
        for code in locales.LOCALES:
            with self.subTest(code=code):
                full = render_home.render(code, template, seeds={"whats-new": whats_new.seed_block({"models": 2, "skills": 3}, code)})
                self.assertEqual(len(re.findall(r'<a href="[^"]+" data-track="whats-new">[^<{]*\d[^<{]*</a>', full)), 2)
                none = render_home.render(code, template, seeds={"whats-new": whats_new.seed_block({}, code)})
                self.assertNotIn('class="whats-new"', none)

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_line_counts_the_labels_behind_its_links(self) -> None:
        listed = {"joined_sources": ["openrouter"], "open_weights": None}
        artifact = models(
            {**listed, "name": "Scored", "aa_intelligence_index": 40, "release_date": "2026-12-25"},
            {**listed, "name": "Unscored", "aa_intelligence_index": None, "catalog_added_at": "2026-12-24T00:00:00+00:00"},
            {**listed, "name": "Old", "aa_intelligence_index": 50, "release_date": "2026-10-01"},
        )
        board = SkillTest().board(3, 200, 12)
        whats_new.mark_skills(board, whats_new.data_day(artifact, board), 14)
        self.assertEqual(whats_new.counts(artifact, board), {"models": 2, "skills": 2})
        self.assertEqual(render.skills_board_body(board).count('class="skills-badge skills-new"'), 2)

        def drawn(data: dict, search: str) -> str:
            payload = json.dumps({"data": data, "now": None, "search": search})
            done = subprocess.run(["node", "tests/fixtures/page_script.mjs", "web/models.html"], input=payload, capture_output=True, text=True, encoding="utf-8", cwd=ROOT, check=True)
            return json.loads(done.stdout)["radar"]

        page = drawn(artifact, "?new=1")
        self.assertEqual(page.count('class="mr-row"'), 2)
        self.assertEqual(page.count('class="mr-new-tag"'), 2)
        self.assertIn('title="Listed Dec 24, 2026"', page)
        # The same labels are in the HTML a reader without JavaScript gets.
        self.assertEqual(page_seeds.models_blocks(artifact)["models"].count('class="mr-new-tag"'), 2)
        # A bookmark of the new models shows every model once none is new.
        later = copy.deepcopy(artifact)
        later["generated_at"] = "2027-02-01T00:00:00+00:00"
        whats_new.mark_models(later, 7)
        self.assertEqual(drawn(later, "?new=1").count('class="mr-row"'), 3)


if __name__ == "__main__":
    unittest.main()
