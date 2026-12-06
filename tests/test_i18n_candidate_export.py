from __future__ import annotations

import unittest
from unittest.mock import patch

from pipeline import export_i18n_candidates as export


class I18nCandidateExportTest(unittest.TestCase):
    def test_export_covers_all_supported_surfaces(self) -> None:
        payload = export.build_export(locale="zz", include_fresh=True, limit=None)
        surfaces = {item["surface"] for item in payload["items"]}

        self.assertEqual(
            surfaces,
            {"daily", "weekly", "playbook", "story", "storyline", "topic", "foundations"},
        )
        self.assertEqual(payload["excluded_surfaces"][0]["surface"], "feed")
        self.assertIn("/api/feed", payload["excluded_surfaces"][0]["reason"])

    def storyline_candidate(self, source: dict, artifact: dict | None) -> dict:
        with patch.object(export, "_load_artifact", return_value=artifact):
            return export._candidate(
                locale="ko", surface="storyline", ident="a", source_path="/storyline/a",
                source=source, include_source=False,
            )

    def test_a_storyline_narrative_is_translated_string_by_string(self) -> None:
        source = {
            "slug": "a", "label": "A",
            "editorial": {
                "tldr": "So far", "whats_new": "New", "why_it_matters": "Why", "take_for_builders": "Do",
                "status": {"state": "Developing", "tone": "warn", "detail": "Detail", "changed": "2026-12-01"},
                "beats": [{"kicker": "NOW", "tone": "launch", "headline": "Head", "summary": "Sum", "sids": ["s"]}],
                "open_questions": ["One?", "Two?"], "generated_at": "2026-12-01T00:00:00Z",
            },
            "days": [{"date": "2026-12-01", "items": [{"sid": "s", "title": "T", "editor_note": "Note"}]}],
        }
        fields = export.i18n_fields.SURFACE_CONTRACTS["storyline"]["translated_fields"]
        self.assertEqual(
            sorted(text for _, text in export.i18n_fields.entries(source, fields)),
            sorted(["So far", "New", "Why", "Do", "Developing", "Detail", "NOW", "Head", "Sum", "One?", "Two?", "Note"]),
        )

    def test_an_artifact_that_lacks_a_contract_field_is_a_candidate_again(self) -> None:
        fields = export.i18n_fields
        source = {
            "slug": "a", "editorial": {"tldr": "So far"},
            "days": [{"items": [{"editor_note": "Note"}]}],
        }
        fresh = {"source_hash": export.render.i18n_source_hash(source)}
        notes_only = {
            **fresh, "days": [{"items": [{"editor_note": "노트"}]}],
            fields.FIELD_RECORD_KEY: fields.field_record([(["days", 0, "items", 0, "editor_note"], "Note")], 1),
        }
        whole = {
            **notes_only, "editorial": {"tldr": "지금까지"},
            fields.FIELD_RECORD_KEY: fields.field_record(
                fields.entries(source, fields.SURFACE_CONTRACTS["storyline"]["translated_fields"]), 1
            ),
        }
        self.assertEqual(self.storyline_candidate(source, notes_only)["status"], "stale")
        self.assertEqual(self.storyline_candidate(source, whole)["status"], "fresh")
        # No record: translated whole by hand or by an agent, judged by its hash.
        self.assertEqual(self.storyline_candidate(source, fresh)["status"], "fresh")

    def test_candidate_status_tracks_artifact_source_hash(self) -> None:
        source = {"title": "Agent tracing", "summary": "Current source text"}
        source_hash = export.render.i18n_source_hash(source)

        for artifact, expected in [
            (None, "missing"),
            ({"source_hash": "old-hash"}, "stale"),
            ({"source_hash": source_hash}, "fresh"),
        ]:
            with self.subTest(expected=expected), patch.object(
                export, "_load_artifact", return_value=artifact
            ):
                candidate = export._candidate(
                    locale="ko",
                    surface="story",
                    ident="0123456789abcdef",
                    source_path="/story/0123456789abcdef",
                    source=source,
                    include_source=False,
                )

            self.assertEqual(candidate["status"], expected)
            self.assertEqual(candidate["source_hash"], source_hash)

    def test_default_export_omits_fresh_artifacts(self) -> None:
        payload = export.build_export(locale="ko", surfaces={"daily"}, limit=None)
        paths = {item["source_path"] for item in payload["items"]}

        self.assertNotIn("/daily/2026-07-04", paths)

    def test_source_payload_is_optional(self) -> None:
        without_source = export.build_export(locale="ko", surfaces={"weekly"}, limit=1)
        with_source = export.build_export(
            locale="ko", surfaces={"weekly"}, include_source=True, limit=1
        )

        self.assertNotIn("source", without_source["items"][0])
        self.assertIn("source", with_source["items"][0])

    def test_is_within_days(self) -> None:
        from datetime import datetime, timedelta
        current_date_str = datetime.now().date().strftime("%Y-%m-%d")
        yesterday_str = (datetime.now().date() - timedelta(days=1)).strftime("%Y-%m-%d")
        three_days_ago_str = (datetime.now().date() - timedelta(days=3)).strftime("%Y-%m-%d")

        # daily recap delta checks: threshold is days + 1
        # delta = 1 day (yesterday recap tested with days=1) -> True (1 <= 2)
        self.assertTrue(export._is_within_days("daily", "xyz", {"date": yesterday_str}, 1))
        # delta = 3 days (tested with days=1) -> False (3 <= 2 is False)
        self.assertFalse(export._is_within_days("daily", "xyz", {"date": three_days_ago_str}, 1))
        # delta = 3 days (tested with days=2) -> True (3 <= 3)
        self.assertTrue(export._is_within_days("daily", "xyz", {"date": three_days_ago_str}, 2))

        # weekly recap delta checks: threshold is days + 7, measured from the
        # Monday the week label parses to. Derive the label from today rather
        # than hardcoding one, or the assertion only holds during that week.
        this_week_str = datetime.now().date().strftime("%Y-W%W")
        self.assertTrue(export._is_within_days("weekly", "xyz", {"week": this_week_str}, 1))

        # topic / foundations: always True
        self.assertTrue(export._is_within_days("topic", "xyz", {}, 1))
        self.assertTrue(export._is_within_days("foundations", "xyz", {}, 1))
        self.assertTrue(export._is_within_days("storyline", "xyz", {"last_updated": "2026-01-01"}, 1))

        # standard surface (e.g. story): threshold is days
        self.assertTrue(export._is_within_days("story", "xyz", {"published": yesterday_str}, 1))
        self.assertFalse(export._is_within_days("story", "xyz", {"published": three_days_ago_str}, 1))


if __name__ == "__main__":
    unittest.main()
