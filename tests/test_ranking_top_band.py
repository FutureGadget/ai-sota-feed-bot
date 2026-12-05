from __future__ import annotations

import unittest

from pipeline.ranking import enforce_top_band_constraints


def _item(source: str, slot: str, global_score: float, **extra) -> dict:
    it = {
        "source": source,
        "slot": slot,
        "global_score": global_score,
        "url": f"https://example.com/{source}/{global_score}",
        "title": f"{source} {global_score}",
    }
    it.update(extra)
    return it


class LeadExcludesResearchTest(unittest.TestCase):
    """The lead (position 0) should not be a niche research paper when any
    non-research item exists in the band — but the rest of the band keeps its
    global_score order and the research-count cap still holds."""

    CFG = {
        "top_band_constraints": {
            "enabled": True,
            "top_n": 10,
            "min_frontier_official": 0,
            "min_anthropic_frontier": 0,
            "max_research_in_top_n": 3,
            "lead_excludes_research": True,
        }
    }

    def test_lifts_best_non_research_to_lead(self) -> None:
        items = [
            _item("arxiv_cs_ai", "research_watch", 3.15),
            _item("arxiv_cs_lg", "research_watch", 2.89),
            _item("simon_willison", "practitioner_analysis", 2.76),
            _item("openai_blog", "frontier_official", 2.71),
        ]
        out, diag = enforce_top_band_constraints(items, self.CFG)
        self.assertEqual(diag["lead_lifted"], 1)
        self.assertEqual(out[0]["source"], "simon_willison")  # best non-research
        # The displaced papers keep their relative order right behind the lead.
        self.assertEqual([x["source"] for x in out[1:4]], ["arxiv_cs_ai", "arxiv_cs_lg", "openai_blog"])

    def test_research_category_also_counts_as_research(self) -> None:
        items = [
            _item("anthropic_research", "research_watch", 3.0, llm_category="research"),
            _item("infoq_ai_ml", "practitioner_analysis", 2.5),
        ]
        out, diag = enforce_top_band_constraints(items, self.CFG)
        self.assertEqual(out[0]["source"], "infoq_ai_ml")
        self.assertEqual(diag["lead_lifted"], 1)

    def test_noop_when_band_is_all_research(self) -> None:
        items = [
            _item("arxiv_cs_ai", "research_watch", 3.15),
            _item("arxiv_cs_lg", "research_watch", 2.89),
        ]
        out, diag = enforce_top_band_constraints(items, self.CFG)
        self.assertEqual(diag["lead_lifted"], 0)
        self.assertEqual(out[0]["source"], "arxiv_cs_ai")  # unchanged

    def test_noop_when_lead_already_non_research(self) -> None:
        items = [
            _item("openai_blog", "frontier_official", 3.0),
            _item("arxiv_cs_ai", "research_watch", 2.9),
        ]
        out, diag = enforce_top_band_constraints(items, self.CFG)
        self.assertEqual(diag["lead_lifted"], 0)
        self.assertEqual(out[0]["source"], "openai_blog")

    def test_disabled_knob_leaves_research_lead(self) -> None:
        cfg = {"top_band_constraints": {**self.CFG["top_band_constraints"], "lead_excludes_research": False}}
        items = [
            _item("arxiv_cs_ai", "research_watch", 3.15),
            _item("simon_willison", "practitioner_analysis", 2.76),
        ]
        out, diag = enforce_top_band_constraints(items, cfg)
        self.assertEqual(diag["lead_lifted"], 0)
        self.assertEqual(out[0]["source"], "arxiv_cs_ai")


class AnthropicEngineeringBandTest(unittest.TestCase):
    CFG = {
        "top_band_constraints": {
            "enabled": True,
            "top_n": 4,
            "min_frontier_official": 1,
            "min_anthropic_frontier": 1,
            "max_research_in_top_n": 3,
        }
    }

    def test_corporate_newsroom_does_not_satisfy_the_anthropic_engineering_seat(self) -> None:
        items = [
            _item("openai_blog", "frontier_official", 3.0),
            _item("google_deepmind_blog", "frontier_official", 2.9),
            _item("simon_willison", "practitioner_analysis", 2.8),
            _item("anthropic_newsroom", "frontier_corporate", 1.2),
        ]
        out, diag = enforce_top_band_constraints(items, self.CFG)
        self.assertEqual(diag["promoted_anthropic_frontier"], 0)
        self.assertNotEqual(out[0]["source"], "anthropic_newsroom")

    def test_engineering_post_is_promoted_over_corporate_news(self) -> None:
        items = [
            _item("openai_blog", "frontier_official", 3.0),
            _item("google_deepmind_blog", "frontier_official", 2.9),
            _item("simon_willison", "practitioner_analysis", 2.8),
            _item("anthropic_newsroom", "frontier_corporate", 2.1),
            _item("anthropic_engineering", "frontier_official", 1.5),
        ]
        out, diag = enforce_top_band_constraints(items, self.CFG)
        self.assertEqual(diag["promoted_anthropic_frontier"], 1)
        self.assertIn("anthropic_engineering", [item["source"] for item in out[:4]])


class PromotionJudgeFloorTest(unittest.TestCase):
    CFG = {
        "judge_ranking": {"headroom_min_score": 0.35},
        "top_band_constraints": {
            "enabled": True,
            "top_n": 3,
            "min_frontier_official": 0,
            "min_anthropic_frontier": 1,
            "max_research_in_top_n": 3,
        },
    }

    def _band(self) -> list[dict]:
        return [
            _item("simon_willison", "practitioner_analysis", 3.0, judge_score=0.8, judge_verdict="keep"),
            _item("infoq_ai_ml", "practitioner_analysis", 2.9, judge_score=0.8, judge_verdict="keep"),
            _item("latent_space", "practitioner_analysis", 2.8, judge_score=0.8, judge_verdict="keep"),
        ]

    def _top_sources(self, anthropic_item: dict) -> tuple[list[str], dict]:
        out, diag = enforce_top_band_constraints(self._band() + [anthropic_item], self.CFG)
        return [item["source"] for item in out[:3]], diag

    def test_item_below_the_judge_floor_is_not_promoted(self) -> None:
        weak = _item("anthropic_engineering", "frontier_official", 0.5, judge_score=0.12, judge_verdict="review")
        top, diag = self._top_sources(weak)
        self.assertNotIn("anthropic_engineering", top)
        self.assertEqual(diag["promoted_anthropic_frontier"], 0)

    def test_item_at_the_judge_floor_is_promoted(self) -> None:
        ok = _item("anthropic_engineering", "frontier_official", 0.5, judge_score=0.35, judge_verdict="keep")
        top, diag = self._top_sources(ok)
        self.assertIn("anthropic_engineering", top)
        self.assertEqual(diag["promoted_anthropic_frontier"], 1)

    def test_unjudged_item_is_promoted(self) -> None:
        unjudged = _item("anthropic_engineering", "frontier_official", 0.5)
        top, diag = self._top_sources(unjudged)
        self.assertIn("anthropic_engineering", top)
        self.assertEqual(diag["promoted_anthropic_frontier"], 1)


if __name__ == "__main__":
    unittest.main()
