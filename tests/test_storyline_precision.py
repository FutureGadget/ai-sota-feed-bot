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

    def test_veto_lapses_when_the_thread_gains_items(self) -> None:
        first = self._build(self._PHRASE_THREAD)
        self._veto(first["storylines"][0]["slug"], first["storylines"][0])

        grown = self._PHRASE_THREAD + [
            _record("g4", "Gemini batch API reaches general availability", "google_blog", "news", 1),
        ]
        index = self._build(grown)

        self.assertEqual(self._labels(index), ["General Availability"])
        self.assertEqual(len(index["storylines"][0]["member_sids"]), 4)


if __name__ == "__main__":
    unittest.main()
