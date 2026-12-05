from __future__ import annotations

import unittest

from pipeline import judge, judgment_store


class SystemOnePayloadTest(unittest.TestCase):
    def cfg(self):
        return judge.load_judge_config(judge.DEFAULT_CONFIG)

    def test_category_question_has_criteria(self) -> None:
        payload = judge.build_systemone_payload(
            {
                "title": "A concrete serving optimization",
                "source": "vllm_blog",
                "source_role": "first_party",
                "published": "2026-10-24T00:00:00Z",
                "url": "https://example.com/post",
                "excerpt": "x" * 1000,
            },
            self.cfg(),
        )
        self.assertIn("questions", payload)
        self.assertIn("keep", payload["questions"])
        self.assertIn("category", payload["questions"])
        self.assertEqual(payload["questions"]["category"]["type"], "choice")
        self.assertGreaterEqual(len(payload["questions"]["category"]["criteria"]), 6)
        self.assertIn("agent_engineering", payload["questions"]["category"]["criteria"])

    def test_answers_and_choices_are_split(self) -> None:
        response = {
            "answers": {
                "keep": {"type": "noul", "noul": 0.75},
                "category": {
                    "type": "choice",
                    "choice": "inference_serving",
                    "confidence": 0.81,
                    "probabilities": {"inference_serving": 0.81, "agent_engineering": 0.12},
                },
            }
        }
        signals = judge.extract_systemone_answers(response)
        choices = judge.extract_systemone_choices(response)
        self.assertEqual(signals, {"keep": 0.75})
        self.assertEqual(choices["category"]["choice"], "inference_serving")
        self.assertAlmostEqual(choices["category"]["confidence"], 0.81)
        self.assertAlmostEqual(choices["category"]["probabilities"]["agent_engineering"], 0.12)

    def test_hybrid_primary_and_gates(self) -> None:
        hybrid = {
            "primary": "keep",
            "drop_if_above": {"release_lane": 0.6},
            "drop_if_below": {"platform_relevant": 0.35},
            "gate_score": 0.1,
        }
        self.assertAlmostEqual(
            judge.hybrid_score({"keep": 0.7, "release_lane": 0.1, "platform_relevant": 0.9}, hybrid),
            0.7,
        )
        self.assertAlmostEqual(
            judge.hybrid_score({"keep": 0.7, "release_lane": 0.8, "platform_relevant": 0.9}, hybrid),
            0.1,
        )
        self.assertAlmostEqual(
            judge.hybrid_score({"keep": 0.7, "release_lane": 0.1, "platform_relevant": 0.2}, hybrid),
            0.1,
        )

    def test_verdict_and_adjustment(self) -> None:
        self.assertEqual(judge.judge_verdict(0.05), "drop")
        self.assertEqual(judge.judge_verdict(0.35), "review")
        self.assertEqual(judge.judge_verdict(0.75), "keep")
        self.assertEqual(judge.judge_verdict(None), "unjudged")
        cfg = {"judge_adjustment": {"keep_at": 0.6, "keep_bonus": 0.15, "drop_at": 0.25, "drop_penalty": 0.30}}
        self.assertAlmostEqual(judge.judge_adjustment({"judge_score": 0.8}, cfg), 0.15)
        self.assertAlmostEqual(judge.judge_adjustment({"judge_score": 0.1}, cfg), -0.30)
        self.assertEqual(judge.judge_adjustment({"judge_score": 0.4}, cfg), 0.0)
        self.assertEqual(judge.judge_adjustment({}, cfg), 0.0)

    def test_openrouter_requires_configuration(self) -> None:
        provider = judge.OpenRouterSystemOneProvider(
            {"openrouter": {"endpoint": "https://openrouter.ai/api/v1/systemone", "api_key_env": "MISSING_OPENROUTER_KEY"}}
        )
        self.assertFalse(provider.configured())
        with self.assertRaises(RuntimeError):
            provider.score({"title": "x"}, {})


if __name__ == "__main__":
    unittest.main()


class SystemOneStateTest(unittest.TestCase):
    def test_video_state_declares_the_medium(self) -> None:
        state = judge.build_systemone_state(
            {
                "title": "A talk",
                "source": "ai_native_dev",
                "source_role": "practitioner",
                "published": "2026-10-28T00:00:00Z",
                "url": "https://youtu.be/AAAAAAAAAAA",
                "type": "video",
                "content_excerpt": "Show notes: " + ("x" * 1000),
            }
        )
        self.assertIn("Medium: video", state)
        self.assertIn("Show notes:", state)

    def test_article_state_has_no_medium_line(self) -> None:
        state = judge.build_systemone_state(
            {
                "title": "An article",
                "source": "vllm_blog",
                "source_role": "first_party",
                "url": "https://example.com/post",
                "content_excerpt": "x" * 1000,
            }
        )
        self.assertNotIn("Medium: video", state)


def _without_rubrics(cfg):
    return {key: value for key, value in cfg.items() if key != "rubrics"}


ARTICLE = {
    "title": "Cutting our inference bill by 68%",
    "source": "cloudflare_blog",
    "source_role": "first_party",
    "published": "2026-10-24T00:00:00Z",
    "url": "https://blog.cloudflare.com/inference-bill",
    "excerpt": "We cut inference cost with speculative decoding. " * 30,
}
POST = {
    "title": "AI benchmarks should report error bars.",
    "source": "x_hamelhusain",
    "source_role": "practitioner",
    "published": "2026-12-01T00:00:00Z",
    "url": "https://x.com/HamelHusain/status/1",
    "type": "opinion",
    "summary": "AI benchmarks should report error bars. Very few do.",
    "evidence_complete": True,
}


class OpinionRubricTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = judge.load_judge_config(judge.DEFAULT_CONFIG)

    def test_article_judging_is_unchanged_by_the_opinion_rubric(self) -> None:
        before = _without_rubrics(self.cfg)
        for item in (ARTICLE, {**ARTICLE, "type": "video"}, {**ARTICLE, "type": "paper"}):
            self.assertEqual(judge.build_systemone_payload(item, self.cfg), judge.build_systemone_payload(item, before))
            self.assertEqual(judge.build_payload(item, self.cfg), judge.build_payload(item, before))
            self.assertEqual(judgment_store.judgment_key(item, self.cfg), judgment_store.judgment_key(item, before))

    def test_an_opinion_is_asked_the_opinion_question(self) -> None:
        opinion = judge.build_systemone_payload(POST, self.cfg)["questions"]
        article = judge.build_systemone_payload(ARTICLE, self.cfg)["questions"]

        self.assertEqual(set(opinion), {"filler", "keep", "platform_relevant"})
        self.assertIn("learn something from this post", opinion["keep"]["instructions"])
        self.assertNotIn("learn something from this post", article["keep"]["instructions"])
        self.assertIn("category", article)
        self.assertIn("release_lane", article)

    def test_a_gated_opinion_is_a_drop_not_a_review(self) -> None:
        hybrid = judge.rubric_config(POST, self.cfg)["openrouter"]["hybrid"]
        drop_below = self.cfg["ranking"]["drop_below"]

        chatter = judge.hybrid_score({"keep": 0.6, "filler": 0.9}, hybrid)
        take = judge.hybrid_score({"keep": 0.6, "filler": 0.1}, hybrid)

        self.assertEqual(judge.judge_verdict(chatter, drop_below=drop_below), "drop")
        self.assertEqual(take, 0.6)

    def test_store_keys_differ_by_rubric(self) -> None:
        as_opinion = judgment_store.judgment_key(POST, self.cfg)
        as_article = judgment_store.judgment_key({**POST, "type": "news"}, self.cfg)
        under_the_old_config = judgment_store.judgment_key(POST, _without_rubrics(self.cfg))

        self.assertNotEqual(as_opinion, as_article)
        self.assertNotEqual(as_opinion, under_the_old_config)
        self.assertEqual(as_article, under_the_old_config)

    def test_resolving_twice_is_a_no_op(self) -> None:
        once = judge.rubric_config(POST, self.cfg)
        self.assertEqual(judge.rubric_config(POST, once), once)
        self.assertEqual(once["version"], "opinion-quality-v1")
        self.assertEqual(once["openrouter"]["endpoint"], self.cfg["openrouter"]["endpoint"])
        self.assertIs(judge.rubric_config(ARTICLE, self.cfg), self.cfg)
