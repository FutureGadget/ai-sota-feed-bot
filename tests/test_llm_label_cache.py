"""Regression tests for the llm_label cache keying.

These guard the "outdated results" bug: the label cache used to be keyed only on
item id + config, so (a) flipping the LLM on served stale pre-LLM (heuristic)
labels, and (b) an item whose content changed kept its old label forever.
"""
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tests"))

import function_tests  # noqa: E402
import llm_label  # noqa: E402


@contextmanager
def _fresh_cache():
    with tempfile.TemporaryDirectory() as tmp:
        cache = Path(tmp) / "labels.json"
        with mock.patch.multiple(llm_label, CACHE_FILE=cache, CACHE_FILE_V2=cache):
            yield


def _llm_cfg(enabled):
    return mock.patch.object(llm_label, "load_cfg", lambda: {"enabled": enabled, "cache_version": 1})


def _item(**over):
    base = {
        "id": "demo-id-1",
        "source": "anthropic_blog",
        "url": "https://example.com/post",
        "title": "New agentic feature",
        "summary": "Original summary text",
        "content_excerpt": "Original content excerpt",
    }
    base.update(over)
    return base


def test_same_item_same_mode_is_cached():
    it = _item()
    with _fresh_cache(), _llm_cfg(False):
        _, meta1 = llm_label.label_items([it], budget=40, rubric_version="v2.1")
        _, meta2 = llm_label.label_items([it], budget=40, rubric_version="v2.1")

    assert meta1["cache_hits"] == 0
    assert meta2["cache_hits"] == 1  # unchanged item re-served from cache


def test_content_change_busts_cache():
    with _fresh_cache(), _llm_cfg(False):
        out1, _ = llm_label.label_items([_item()], budget=40, rubric_version="v2.1")
        # Same id+url+title, but the article body / summary was updated.
        out2, meta2 = llm_label.label_items(
            [_item(summary="Completely rewritten summary", content_excerpt="updated body")],
            budget=40,
            rubric_version="v2.1",
        )

    assert meta2["cache_hits"] == 0  # updated content forces a re-label
    assert out2["demo-id-1"]["summary_1line"] != out1["demo-id-1"]["summary_1line"]


def test_enabling_llm_does_not_serve_heuristic_cache():
    """The core 'outdated results' reproduction: a label cached while the LLM was
    off must NOT be served once the LLM is turned on."""
    it = _item()
    with _fresh_cache():
        with _llm_cfg(False):
            _, meta_off = llm_label.label_items([it], budget=40, rubric_version="v2.1")
        assert meta_off["cache_hits"] == 0

        # Operator turns the LLM on.
        with _llm_cfg(True):
            _, meta_on = llm_label.label_items([it], budget=40, rubric_version="v2.1")

    # The pre-LLM (heuristic) cache entry from the off run must be ignored.
    assert meta_on["cache_hits"] == 0


load_tests = function_tests.load_tests_for(__name__)

if __name__ == "__main__":
    import unittest

    unittest.main()
