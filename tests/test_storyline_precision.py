from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import build_storylines  # noqa: E402


def _record(sid: str, title: str, source: str, kind: str, days_ago: int) -> dict:
    published = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {
        "sid": sid,
        "url": f"https://example.com/{sid}",
        "title": title,
        "source": source,
        "type": kind,
        "published": published.isoformat(),
    }


class StorylinePrecisionTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        out = Path(self._tmp.name)
        (out / "narratives").mkdir()
        self.out = out
        self._patches = [
            patch.object(build_storylines, "OUT_DIR", out),
            patch.object(build_storylines, "NARRATIVE_DIR", out / "narratives"),
            patch.object(build_storylines, "LINKS_FILE", out / "links.json"),
            patch.object(build_storylines, "REJECTED_FILE", out / "rejected" / "grown.json"),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self) -> None:
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()

    def _build(self, records: list[dict]) -> dict:
        store = {r["sid"]: r for r in records}
        with patch.object(build_storylines, "load_store", return_value=store):
            return build_storylines.build()

    def _labels(self, index: dict) -> list[str]:
        return [s["label"] for s in index["storylines"]]

    def test_papers_alone_do_not_make_a_storyline(self) -> None:
        index = self._build([
            _record("p1", "Check Your Blind Spots in Robot Perception", "arxiv_cs_ai", "paper", 3),
            _record("p2", "Evaluation Blind Spots in Coding Agent Edits", "arxiv_cs_cl", "paper", 2),
            _record("p3", "Blind Spots of Streaming Video Diffusion", "arxiv_cs_lg", "paper", 1),
        ])

        self.assertEqual(index["storylines"], [])

    def test_paper_joins_a_thread_that_news_started(self) -> None:
        index = self._build([
            _record("n1", "Vera Rubin day-0 serving results", "vllm_blog", "news", 4),
            _record("n2", "CoreWeave MLPerf run on Vera Rubin", "coreweave_blog", "news", 3),
            _record("n3", "Vera Rubin reaches EC2 general availability", "nvidia_blog", "news", 2),
            _record("p1", "Scheduling MoE decode on Vera Rubin racks", "arxiv_cs_lg", "paper", 1),
        ])

        self.assertEqual(self._labels(index), ["Vera Rubin"])
        self.assertEqual(sorted(index["storylines"][0]["member_sids"]), ["n1", "n2", "n3", "p1"])

    def _veto(self, slug: str, entry: dict) -> None:
        sidecar = {
            "slug": slug,
            "generated_at": "2026-12-02T00:00:00+00:00",
            "covers_last_updated": entry["last_updated"],
            "covers_member_sids": entry["member_sids"],
            "coherent": False,
            "reason": "Three unrelated launches that share the phrase.",
        }
        (self.out / "narratives" / f"{slug}.json").write_text(json.dumps(sidecar), encoding="utf-8")

    _PHRASE_THREAD = [
        _record("g1", "DocumentDB 1.0 reaches general availability", "infoq", "news", 4),
        _record("g2", "Lakebase sink reaches general availability", "databricks_blog", "news", 3),
        _record("g3", "Azure AI Gateway reaches general availability", "azure_blog", "news", 2),
    ]

    def test_editor_veto_removes_the_thread(self) -> None:
        first = self._build(self._PHRASE_THREAD)
        self.assertEqual(self._labels(first), ["General Availability"])
        self._veto(first["storylines"][0]["slug"], first["storylines"][0])

        index = self._build(self._PHRASE_THREAD)

        self.assertEqual(index["storylines"], [])

    def test_a_thread_that_gains_many_items_at_once_is_judged_again_under_a_new_slug(self) -> None:
        first = self._build(self._PHRASE_THREAD)
        self._veto(first["storylines"][0]["slug"], first["storylines"][0])

        grown = self._PHRASE_THREAD + [
            _record("g4", "Gemini batch API reaches general availability", "google_blog", "news", 1),
        ]
        index = self._build(grown)

        self.assertEqual(self._labels(index), ["General Availability"])
        self.assertEqual(len(index["storylines"][0]["member_sids"]), 4)
        self.assertNotEqual(index["storylines"][0]["slug"], "general-availability")

    _VENDORS = "Alder Birch Cedar Dogwood Elm Fir Ginkgo Hazel Ivy Juniper Kapok Larch Maple Nutmeg Oak Pine".split()

    # A store large enough that a phrase in 16 titles still counts as rare.
    _BACKGROUND = [_record(f"b{n}", f"Background{n}", "infoq", "news", 5) for n in range(800)]

    def _launches(self, first: int, last: int) -> list[dict]:
        """Unrelated launches number ``first`` to ``last`` that share one phrase."""
        return [
            _record(f"v{n}", f"{self._VENDORS[n]} reaches general availability", f"blog_{n % 3}", "news", 18 - n)
            for n in range(first, last + 1)
        ]

    def test_a_rejected_thread_stays_rejected_whatever_slug_it_would_take_next(self) -> None:
        first = self._build(self._launches(0, 4))["storylines"][0]
        self._veto(first["slug"], first)

        for _ in range(3):
            self.assertEqual(self._build(self._launches(0, 4))["storylines"], [])

    def test_a_rejected_thread_does_not_come_back_by_growing_slowly(self) -> None:
        first = self._build(self._launches(0, 4))["storylines"][0]
        self._veto(first["slug"], first)

        for last in range(5, 16):
            # From the tenth launch on the oldest ones age out, until no member
            # of the thread the editor read is left.
            launches = self._launches(max(0, last - 9), last)
            index = self._build(self._BACKGROUND + launches)
            self.assertEqual(index["storylines"], [], f"back with launch {last}")

        # The same ten stories are a thread to everyone but this editor.
        (self.out / "narratives" / f"{first['slug']}.json").unlink()
        self.assertEqual(len(self._build(self._BACKGROUND + launches)["storylines"]), 1)

    def test_a_rejected_thread_does_not_hide_the_accepted_one_inside_it(self) -> None:
        news = [
            _record("n1", "Vera Rubin day-0 serving results", "vllm_blog", "news", 4),
            _record("n2", "CoreWeave MLPerf run on Vera Rubin", "coreweave_blog", "news", 3),
            _record("n3", "Vera Rubin reaches EC2 capacity blocks", "nvidia_blog", "news", 2),
        ]
        accepted = self._build(news)["storylines"][0]
        sidecar = {
            "slug": accepted["slug"],
            "covers_last_updated": accepted["last_updated"],
            "covers_member_sids": accepted["member_sids"],
            "coherent": True,
            "tldr": "Vera Rubin shipped.",
        }
        (self.out / "narratives" / f"{accepted['slug']}.json").write_text(json.dumps(sidecar), encoding="utf-8")
        others = self._launches(0, 1)
        self._veto("junk", {**accepted, "member_sids": [*accepted["member_sids"], *(r["sid"] for r in others)]})

        self.assertEqual([s["slug"] for s in self._build(news + others)["storylines"]], [accepted["slug"]])

    def test_a_real_thread_once_inside_a_rejected_cluster_goes_back_to_the_editor(self) -> None:
        thread = self._build(self._launches(0, 3))["storylines"][0]
        others = [
            _record("x1", "Quantized tokenizer for Welsh", "blog_a", "news", 3),
            _record("x2", "Postgres planner regression", "blog_b", "news", 3),
            _record("x3", "Browser extension hijacks cookies", "blog_c", "news", 3),
            _record("x4", "Datacenter cooling contract signed", "blog_d", "news", 3),
            _record("x5", "Robotics startup raises funding", "blog_e", "news", 3),
        ]
        self._veto("junk", {**thread, "member_sids": [*thread["member_sids"], *(r["sid"] for r in others)]})

        self.assertEqual(len(self._build(self._launches(0, 3) + others)["storylines"]), 1)

    def test_a_retired_slug_is_not_handed_to_an_unrelated_thread(self) -> None:
        old = self._build(self._PHRASE_THREAD)["storylines"][0]
        page = (self.out / f"{old['slug']}.json").read_text(encoding="utf-8")

        index = self._build(self._launches(3, 7))

        self.assertEqual(self._labels(index), ["General Availability"])
        self.assertNotEqual(index["storylines"][0]["slug"], old["slug"])
        self.assertEqual((self.out / f"{old['slug']}.json").read_text(encoding="utf-8"), page)

    def test_a_cluster_that_swallows_a_thread_does_not_take_its_slug(self) -> None:
        self._build(self._PHRASE_THREAD)

        index = self._build(self._BACKGROUND + self._PHRASE_THREAD + self._launches(0, 9))

        self.assertNotEqual(index["storylines"][0]["slug"], "general-availability")

    def test_a_thread_that_left_the_index_returns_to_its_slug(self) -> None:
        first = self._build(self._PHRASE_THREAD)["storylines"][0]
        self.assertEqual(self._build([])["storylines"], [])

        self.assertEqual(self._build(self._PHRASE_THREAD)["storylines"][0]["slug"], first["slug"])


if __name__ == "__main__":
    unittest.main()
