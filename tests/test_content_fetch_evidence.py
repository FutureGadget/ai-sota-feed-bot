"""Page evidence for the judge: large pages, stub excerpts, per-source fetch stats.

The AWS-shaped page is synthetic. It reproduces what production stored for
aws_ml_blog from 2026-11-19: a title, "Skip to Main Content Filter: All", then
navigation markup with no text, so a read cut at 800 KB ends inside a tag.

The GitHub Next-shaped page is synthetic too. It reproduces the markup of
githubnext.com on 2026-12-11: Tailwind child-selector classes such as
`[&>img]:col-[breakout-md]`, which put ">" inside a quoted attribute value.
"""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))

import content_fetch  # noqa: E402
import editorial_judge  # noqa: E402
from judge import build_systemone_state  # noqa: E402

AWS_URL = "https://aws.amazon.com/blogs/machine-learning/new-in-aws-quick-more-capable-flows-an-updated-web-experience-and-agents-that-work-together/"
AWS_TITLE = "New in AWS Quick: More capable flows, an updated web experience, and agents that work together"
# The RSS summary production held for this post (315 characters).
AWS_SUMMARY = (
    "AWS Quick is the AI workspace built only for work. Today we're releasing updates that help your "
    "team get more done: build and run business-process flows in chat, triage your day in the updated "
    "web app, get more complete answers from multiple agents at once, and connect new data sources like "
    "Meta ads and Amplitude."
)
ARTICLE = [
    "Flows now run inside chat: describe a business process once, and the agent turns it into steps that "
    "call your connected data sources, pause for approval, and resume where they stopped.",
    "The updated web experience groups the day's tasks by the system that raised them, so a reviewer can "
    "triage incidents, approvals and reports from one queue instead of five browser tabs.",
    "Multiple agents can now answer one question together. Each agent queries its own index and the "
    "workspace merges the answers with citations back to every source document it used.",
]
NAV_UNIT = '<div class="rggn_34338690 rggn_cfc97a30"><span class="rggn_53dc9aec" data-testid="nav-item"></span></div>\n'


def aws_shaped_page(nav_bytes: int) -> bytes:
    head = f"<html><head><title>{AWS_TITLE} | Artificial Intelligence</title></head><body>"
    nav = '<header><a href="#main">Skip to Main Content</a> Filter: All ' + NAV_UNIT * (nav_bytes // len(NAV_UNIT)) + "</header>"
    main = "<main><article>" + "".join(f"<p>{para}</p>" for para in ARTICLE) + "</article></main>"
    return (head + nav + main + "<footer><p>Copyright Amazon Web Services.</p></footer></body></html>").encode("utf-8")


# A page that holds only its title and the skip link: what the judge got for
# every aws_ml_blog post after 2026-11-19, whatever the cause.
STUB_PAGE = (
    f"<html><head><title>{AWS_TITLE} | Artificial Intelligence</title></head>"
    '<body><a href="#main">Skip to Main Content</a> Filter: All <div id="root"></div></body></html>'
).encode("utf-8")


class _Response:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def read(self, amt: int | None = None) -> bytes:
        return self._body if amt is None else self._body[:amt]


def serve(pages: dict[str, bytes | int]):
    """Patch urlopen: a URL maps to a body, or to an HTTP status to raise."""

    def urlopen(req, timeout=None):
        page = pages[req.full_url]
        if isinstance(page, int):
            raise urllib.error.HTTPError(req.full_url, page, "error", None, None)
        return _Response(page)

    return patch("urllib.request.urlopen", side_effect=urlopen)


@contextlib.contextmanager
def empty_fetch_caches():
    with tempfile.TemporaryDirectory() as tmp:
        with (
            patch.object(content_fetch, "PARAGRAPH_CACHE_FILE", Path(tmp) / "content_cache.json"),
            patch.object(content_fetch, "TRANSCRIPT_CACHE_FILE", Path(tmp) / "transcript_cache.json"),
        ):
            yield Path(tmp)


class LargePageTest(unittest.TestCase):
    def test_article_after_800_kb_of_navigation_is_the_excerpt(self) -> None:
        page = aws_shaped_page(nav_bytes=1_200_000)
        self.assertGreater(page.index(b"<main>"), 800_000)
        with serve({AWS_URL: page}):
            text = content_fetch.fetch_paragraph_text(AWS_URL)
        self.assertEqual(text[:100], ARTICLE[0][:100])

    def test_page_cut_inside_a_tag_never_leaves_the_tag_in_the_excerpt(self) -> None:
        cut = aws_shaped_page(nav_bytes=1_200_000)[:800_000].decode("utf-8")
        self.assertRegex(cut, r"<[^>]*\Z")
        text = content_fetch.extract_paragraphs(cut)
        self.assertEqual(text, f"{AWS_TITLE} | Artificial Intelligence Skip to Main Content Filter: All")


GITHUB_NEXT_URL = "https://githubnext.com/projects/projections/"
CHILD_SELECTORS = "[&amp;>astro-island>*]:col-[prose] [&amp;>img]:col-[breakout-md] [&amp;>p:has(>img:only-child)]:col-[breakout-md]"


def github_next_shaped_page(paragraphs: list[str]) -> str:
    body = "".join(f'<p class="[&amp;>a]:underline">{para}</p>' for para in paragraphs)
    return (
        "<html><head><title>Projections</title></head><body>"
        f'<nav class="flex {CHILD_SELECTORS}"><a href="/">Home</a></nav>'
        f'<main><h1>Projections</h1><div data-article-body class="relative grid {CHILD_SELECTORS}">{body}</div></main>'
        "</body></html>"
    )


class AngleBracketInAttributeTest(unittest.TestCase):
    def test_collector_excerpt_holds_the_article_not_the_class_names(self) -> None:
        page = github_next_shaped_page(ARTICLE).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(content_fetch, "CACHE_FILE", Path(tmp) / "content_cache.json"), serve({GITHUB_NEXT_URL: page}):
                excerpt = content_fetch.build_content_map([{"url": GITHUB_NEXT_URL}])[GITHUB_NEXT_URL]
        self.assertEqual(excerpt, "Projections Home Projections " + " ".join(ARTICLE))

    def test_paragraph_text_starts_at_the_prose(self) -> None:
        text = content_fetch.extract_paragraphs(github_next_shaped_page(ARTICLE))
        self.assertEqual(text, " ".join(ARTICLE))

    def test_thin_page_falls_back_to_its_text_without_class_names(self) -> None:
        text = content_fetch.extract_paragraphs(github_next_shaped_page(["A short note."]))
        self.assertEqual(text, "Projections Projections A short note.")

    def test_page_cut_inside_a_quoted_attribute_never_leaves_the_tag_in_the_excerpt(self) -> None:
        page = github_next_shaped_page(["A short note."])
        cut = page[: page.rindex("[&amp;>img]") + len("[&amp;>img]")]
        self.assertIn("<div data-article-body", cut)
        self.assertEqual(content_fetch.extract_paragraphs(cut), "Projections Projections")

    def test_a_less_than_sign_in_prose_is_text(self) -> None:
        raw = "<div>Latency stayed at p99 < 40 ms, and the team's cost fell.</div><div>It's faster > before.</div>"
        self.assertEqual(
            content_fetch.extract_paragraphs(raw),
            "Latency stayed at p99 < 40 ms, and the team's cost fell. It's faster > before.",
        )


class StubExcerptTest(unittest.TestCase):
    def test_stub_shorter_than_the_summary_keeps_the_summary_as_evidence(self) -> None:
        item = {
            "id": "aws-quick",
            "title": AWS_TITLE,
            "source": "aws_ml_blog",
            "source_role": "first_party",
            "url": AWS_URL,
            "summary": AWS_SUMMARY,
        }
        provider = _KeepProvider()
        with empty_fetch_caches() as tmp, serve({AWS_URL: STUB_PAGE}):
            with (
                patch.object(editorial_judge, "provider_from_config", return_value=provider),
                patch.object(editorial_judge, "CLASSIFIED_DIR", tmp / "classified"),
                patch.object(editorial_judge, "COMPACT_CLASSIFIED", tmp / "classified.json"),
            ):
                out, _diag = editorial_judge.apply_judge([item], _judge_cfg(tmp / "judgments.json"))
        observed = {key: out[0].get(key) for key in ("judge_verdict", "judge_error", "judge_evidence_chars", "content_excerpt")}
        self.assertEqual(
            observed,
            {"judge_verdict": "keep", "judge_error": None, "judge_evidence_chars": 315, "content_excerpt": None},
        )
        self.assertIn(AWS_SUMMARY, provider.seen[0])


class FetchStatsTest(unittest.TestCase):
    def test_one_stats_line_per_source_that_was_fetched(self) -> None:
        items = [
            {"source": "aws_ml_blog", "url": AWS_URL, "summary": AWS_SUMMARY},
            {"source": "aws_ml_blog", "url": "https://aws.amazon.com/blogs/machine-learning/stub/", "summary": AWS_SUMMARY},
            {"source": "openai_blog", "url": "https://openai.com/index/a/", "summary": "teaser"},
            {"source": "openai_blog", "url": "https://openai.com/index/b/", "summary": "teaser"},
            {"source": "vllm_releases", "url": "https://github.com/vllm-project/vllm/releases/tag/v1", "summary": ""},
            {"source": "langchain_blog", "url": "https://blog.langchain.com/long/", "summary": "x" * 900},
        ]
        pages = {
            AWS_URL: aws_shaped_page(nav_bytes=1_200_000),
            "https://aws.amazon.com/blogs/machine-learning/stub/": STUB_PAGE,
            "https://openai.com/index/a/": 403,
            "https://openai.com/index/b/": 403,
        }
        log = io.StringIO()
        with empty_fetch_caches(), serve(pages), contextlib.redirect_stdout(log):
            out = content_fetch.build_paragraph_map(items)
        stats = [line for line in log.getvalue().splitlines() if line.startswith("content_fetch_stats ")]
        self.assertEqual(
            stats,
            [
                "content_fetch_stats source=aws_ml_blog ok=1 thin=1 failed=0 reasons=shorter_than_existing*1",
                "content_fetch_stats source=openai_blog ok=0 thin=0 failed=2 reasons=HTTPError:403*2",
            ],
        )
        self.assertEqual(sorted(out), [AWS_URL])


class _KeepProvider:
    name = "fake"

    def __init__(self) -> None:
        self.seen: list[str] = []

    def configured(self) -> bool:
        return True

    def score(self, item, cfg):
        self.seen.append(build_systemone_state(item))
        return {"score": 0.8, "signals": {}, "choices": {}, "cached": False}


def _judge_cfg(store_path: Path) -> dict:
    return {
        "enabled": True,
        "provider": "openrouter",
        "version": "feed-quality-v1",
        "openrouter": {"model": "jev-1.14", "max_items": 10, "max_workers": 1, "time_budget_seconds": 10},
        "ranking": {"drop_below": 0.15, "keep_at": 0.5, "max_drop_share": 0.6},
        "judgment_store": {"path": str(store_path), "ttl_days": 14, "max_entries": 6000},
        "content_fetch": {"enabled": True, "min_evidence_chars": 300, "min_evidence_exempt_roles": ["release"]},
    }


if __name__ == "__main__":
    unittest.main()
