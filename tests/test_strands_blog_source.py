"""The Strands Agents blog is collected from its sitemap and /blog index (it has no RSS)."""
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
from collectors import collect  # noqa: E402
from pipeline.sources_config import load_sources  # noqa: E402

SOURCE = "strands_blog"
NOW = datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc)
BASE = "https://strandsagents.com"
FACTORY = f"{BASE}/blog/introducing-strands-factory/"
JIT = f"{BASE}/blog/jit-context-retrieval/"
V1 = f"{BASE}/blog/strands-agents-1-0/"

# The sitemap predates the newest posts, re-stamps old ones on each build and
# also lists the docs and the /blog index itself.
SITEMAP = f"""
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>{BASE}/blog/</loc><lastmod>2026-10-07T16:05:13.000Z</lastmod></url>
  <url><loc>{V1}</loc><lastmod>2026-09-21T18:03:27.000Z</lastmod></url>
  <url><loc>{BASE}/docs/user-guide/quickstart/</loc><lastmod>2026-10-07T16:05:13.000Z</lastmod></url>
  <url><loc>{BASE}/blog/tags/evals/</loc><lastmod>2026-10-07T16:05:13.000Z</lastmod></url>
</urlset>
"""
INDEX = """
<html><body>
  <a href="/docs/">Docs</a>
  <a href="/blog/jit-context-retrieval/">Just-in-time context retrieval</a>
  <a href="/blog/introducing-strands-factory/">Strands Factory</a>
  <a href="/blog/tags/evals/">evals</a>
  <a href="/blog/2/">Older posts</a>
</body></html>
"""


def _post(title: str, description: str, published: str) -> str:
    return (
        "<html><head>"
        f"<title>{title} | Strands Agents</title>"
        f'<meta name="description" content="{description}">'
        f'<meta property="og:title" content="{title}">'
        f'<meta property="og:description" content="{description}">'
        f'<meta property="article:published_time" content="{published}">'
        "</head></html>"
    )


FACTORY_TITLE = "Strands Factory: how we build software with autonomous agents"
PAGES = {
    f"{BASE}/sitemap-0.xml": SITEMAP,
    f"{BASE}/blog/": INDEX,
    JIT: _post("Just-in-time context retrieval", "Agents fetch context when a step needs it.", "2026-12-10T10:00:00.000Z"),
    FACTORY: _post(
        FACTORY_TITLE,
        "Strands Factory is an open source software factory built on Strands.",
        "2026-11-30T10:00:00.000Z",
    ),
    V1: _post("Strands Agents 1.0", "Strands Agents reaches 1.0.", "2025-07-15T10:00:00.000Z"),
}


class _Response:
    def __init__(self, body: str) -> None:
        self.body = body.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def read(self) -> bytes:
        return self.body


def _source_config() -> dict:
    return next(source for source in load_sources() if source["name"] == SOURCE)


def _collect() -> list[dict]:
    with (
        mock.patch.object(collect.urllib.request, "urlopen", side_effect=lambda req, timeout=30: _Response(PAGES[req.full_url])),
        mock.patch.object(collect, "_load_sitemap_meta_cache", return_value={}),
        mock.patch.object(collect, "_save_sitemap_meta_cache"),
    ):
        return collect.collect_from_sitemap(_source_config(), NOW)


def test_strands_blog_is_mapped_like_its_practitioner_vendor_peers():
    for path in (ROOT / "config" / "ranking.yaml", ROOT / "config" / "presets" / "balanced.yaml"):
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert SOURCE in cfg["slots"]["practitioner_analysis"]["sources"], path
        assert SOURCE in cfg["source_bias"], path
    editorial = yaml.safe_load((ROOT / "config" / "editorial.yaml").read_text(encoding="utf-8"))
    assert SOURCE in editorial["source_roles"]["first_party"]


def test_only_posts_are_collected_with_their_page_dates():
    items = {item["url"]: item for item in _collect()}

    assert list(items) == [JIT, FACTORY, V1]
    factory = items[FACTORY]
    assert factory["title"] == FACTORY_TITLE
    assert factory["published"] == "2026-11-30T10:00:00+00:00"
    assert factory["summary"].startswith("Strands Factory is an open source software factory")
    assert items[V1]["published"] == "2025-07-15T10:00:00+00:00"


def test_fresh_factory_post_can_reach_the_feed():
    profile = yaml.safe_load((ROOT / "config" / "profile.yaml").read_text(encoding="utf-8"))
    post = {
        "id": "strands-factory-fixture",
        "source": SOURCE,
        "title": FACTORY_TITLE,
        "url": FACTORY,
        "summary": (
            "Strands Factory is an open source software factory built on Strands: coding agents "
            "triage and reproduce issues, open tested pull requests, review changes and maintain "
            "codebases on a schedule, running unattended for hours."
        ),
        "published": "2026-12-10T10:00:00+00:00",
    }

    label_module = sys.modules[ranking.label_items.__module__]
    with tempfile.TemporaryDirectory() as tmp:
        labels = Path(tmp) / "labels.json"
        with (
            mock.patch.object(ranking, "_now_utc", lambda: NOW),
            mock.patch.multiple(label_module, CACHE_FILE=labels, CACHE_FILE_V2=labels),
        ):
            top, _ = ranking.run_ranking([post], profile, {"enabled": False}, {SOURCE: 1.0})

    assert len(top) == 1
    assert top[0]["source"] == SOURCE
    assert top[0]["slot"] == "practitioner_analysis"


load_tests = function_tests.load_tests_for(__name__)
