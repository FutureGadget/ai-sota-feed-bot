"""Regression coverage for the targeted agent-systems research source."""
from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tests"))

import function_tests  # noqa: E402
import ranking  # noqa: E402
from pipeline.sources_config import load_sources


NOW = datetime(2026, 9, 3, 12, 0, 0, tzinfo=timezone.utc)
SOURCE = "arxiv_agent_systems_research"


def _source_config() -> dict:
    sources = load_sources()
    return next(source for source in sources if source["name"] == SOURCE)


def test_targeted_agent_systems_source_is_configured_and_mapped_to_research_watch():
    source = _source_config()
    assert source["type"] == "arxiv_api"
    assert "prompt optimization" in source["search_query"].lower()

    for path in (ROOT / "config" / "ranking.yaml", ROOT / "config" / "presets" / "balanced.yaml"):
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert SOURCE in cfg["slots"]["research_watch"]["sources"], path
        assert SOURCE in cfg["source_bias"], path


def test_query_covers_self_improvement_and_harness_optimization():
    query = _source_config()["search_query"].lower()
    for term in ('abs:"self-improvement"', 'abs:"self-improving"', 'abs:"harness optimization"', 'abs:"agent harness"'):
        assert term in query, term
    assert query.count("(") == query.count(")")


def _rank_one(paper: dict) -> list[dict]:
    profile = yaml.safe_load((ROOT / "config" / "profile.yaml").read_text(encoding="utf-8"))
    # Keep the heuristic label pass off the committed data/llm/labels.json.
    label_module = sys.modules[ranking.label_items.__module__]
    with tempfile.TemporaryDirectory() as tmp:
        labels = Path(tmp) / "labels.json"
        with (
            mock.patch.object(ranking, "_now_utc", lambda: NOW),
            mock.patch.multiple(label_module, CACHE_FILE=labels, CACHE_FILE_V2=labels),
        ):
            top, _ = ranking.run_ranking([paper], profile, {"enabled": False}, {SOURCE: 1.0})
    return top


def test_fresh_agent_optimization_paper_can_reach_the_feed():
    top = _rank_one({
        "id": "gepa-fixture",
        "source": SOURCE,
        "title": "GEPA: Reflective Prompt Evolution for Agent Systems",
        "url": "https://arxiv.org/abs/2609.00001",
        "summary": "Prompt optimization improves agent trajectories, tool use, and evaluation efficiency.",
        "published": "2026-09-03T11:00:00+00:00",
    })

    assert len(top) == 1
    assert top[0]["source"] == SOURCE
    assert top[0]["slot"] == "research_watch"


def test_fresh_harness_self_improvement_paper_can_reach_the_feed():
    top = _rank_one({
        "id": "self-improvement-memory-fixture",
        "source": SOURCE,
        "title": "Self-Improvement Memory Enables Continual Recursive Self-Improvement",
        "url": "https://arxiv.org/abs/2611.18856",
        "summary": (
            "A memory for the harness optimizer records past harness edits, their reasoning and observed "
            "outcomes, so harness-optimization runs can continue across benchmarks and coding agents."
        ),
        "published": "2026-09-03T11:00:00+00:00",
    })

    assert len(top) == 1
    assert top[0]["source"] == SOURCE
    assert top[0]["slot"] == "research_watch"


load_tests = function_tests.load_tests_for(__name__)
