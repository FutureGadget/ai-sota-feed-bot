"""Unit tests for the hf_daily_papers collector (collectors/collect.py).

Covers only the pure listing->entries mapping; the Hugging Face API call is
exercised by validate_source.py runs, not CI.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collectors"))
sys.path.insert(0, str(ROOT / "tests"))

import collect  # noqa: E402
import function_tests  # noqa: E402

NOW = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)


def _row(pid, title="A Paper", repo="", summary="abstract", featured="2026-12-09T08:00:00.000Z"):
    return {
        "paper": {"id": pid, "title": title, "summary": summary, "githubRepo": repo,
                  "publishedAt": "2026-12-08T17:00:00.000Z"},
        "publishedAt": featured,
        "title": title,
        "thumbnail": f"https://cdn-thumbnails.huggingface.co/social-thumbnails/papers/{pid}.png",
    }


def test_links_to_arxiv_and_uses_featured_date():
    [e] = collect.hf_daily_papers_to_entries([_row("2612.12493", "Recoverable  Context\nCompression")], NOW)
    assert e["url"] == "https://arxiv.org/abs/2612.12493"
    assert e["title"] == "Recoverable Context Compression"
    assert e["published"] == "2026-12-09T08:00:00.000Z"
    assert e["summary"] == "abstract"


def test_drops_duplicates_and_rows_without_id_or_title():
    rows = [_row("2612.1"), _row("2612.1"), _row(""), _row("2612.2", title=""), "junk"]
    assert [e["url"] for e in collect.hf_daily_papers_to_entries(rows, NOW)] == ["https://arxiv.org/abs/2612.1"]


def test_require_code_keeps_only_papers_with_a_repo():
    rows = [_row("2612.1"), _row("2612.2", repo="https://github.com/x/y")]
    out = collect.hf_daily_papers_to_entries(rows, NOW, require_code=True)
    assert [e["url"] for e in out] == ["https://arxiv.org/abs/2612.2"]


load_tests = function_tests.load_tests_for(__name__)
