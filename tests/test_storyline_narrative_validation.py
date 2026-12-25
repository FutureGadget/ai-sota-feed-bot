from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = (
    Path(__file__).resolve().parents[1]
    / ".agents"
    / "skills"
    / "storyline-editor"
    / "scripts"
)
sys.path.insert(0, str(SCRIPTS))

from storyline_common import validate_narrative  # noqa: E402


class StorylineNarrativeValidationTest(unittest.TestCase):
    def _narrative(self) -> dict:
        return {
            "slug": "example",
            "generated_at": "2026-06-21T00:00:00+00:00",
            "covers_last_updated": "2026-06-20T00:00:00+00:00",
            "covers_member_sids": ["a", "b"],
            "tldr": "Background.",
            "beats": [
                {
                    "headline": "First beat",
                    "tone": "launch",
                    "sids": ["a"],
                }
            ],
        }

    def test_beats_must_cover_every_displayed_sid(self) -> None:
        errors = validate_narrative(
            self._narrative(),
            valid_sids={"a", "b"},
            required_beat_sids={"a", "b"},
        )

        self.assertTrue(any("unassigned" in error and "b" in error for error in errors))

    def test_beats_must_not_assign_sid_twice(self) -> None:
        narrative = self._narrative()
        narrative["beats"].append(
            {"headline": "Second beat", "tone": "now", "sids": ["a", "b"]}
        )

        errors = validate_narrative(
            narrative,
            valid_sids={"a", "b"},
            required_beat_sids={"a", "b"},
        )

        self.assertTrue(any("more than once" in error and "a" in error for error in errors))

    def _veto(self) -> dict:
        return {
            "slug": "example",
            "generated_at": "2026-12-02T00:00:00+00:00",
            "covers_last_updated": "2026-12-01T00:00:00+00:00",
            "covers_member_sids": ["a", "b"],
            "coherent": False,
            "reason": "Two unrelated papers that share a phrase.",
        }

    def test_veto_needs_no_narrative_fields(self) -> None:
        self.assertEqual(validate_narrative(self._veto(), valid_sids={"a", "b"}), [])

    def test_veto_needs_a_reason(self) -> None:
        veto = self._veto()
        del veto["reason"]

        self.assertNotEqual(validate_narrative(veto), [])

    def test_coherent_must_be_a_bool(self) -> None:
        narrative = self._narrative()
        narrative["coherent"] = "no"

        self.assertNotEqual(validate_narrative(narrative), [])

    def test_coherent_thread_still_needs_a_tldr(self) -> None:
        narrative = self._narrative()
        narrative["coherent"] = True
        del narrative["tldr"]

        self.assertNotEqual(validate_narrative(narrative), [])

    def test_a_summary_that_calls_its_items_unrelated_must_be_a_veto(self) -> None:
        narrative = self._narrative()
        narrative["coherent"] = True
        self.assertEqual(validate_narrative(narrative), [])

        narrative["tldr"] = "This is a loose cluster of three unrelated papers, not one event."

        self.assertIn("veto", " ".join(validate_narrative(narrative)))


if __name__ == "__main__":
    unittest.main()
