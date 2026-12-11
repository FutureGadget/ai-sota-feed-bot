"""Warp's blog is collected from its sitemap and /blog index, not its RSS."""
from __future__ import annotations

import re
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

SOURCE = "warp_blog"
NOW = datetime(2026, 12, 11, 2, 0, tzinfo=timezone.utc)
TAGLINE = (
    "Warp is an open platform for building software with agents. Build cloud software "
    "factories with Oz, and build locally with Warp's open source agentic terminal. Free to start."
)
BLUEPRINTS = "https://www.warp.dev/blog/factory-blueprints-a-new-format-for-defining-software-factories-as-code"
PROGRAM = "https://www.warp.dev/blog/program-software-factory-as-code"
OFFSITE = "https://www.warp.dev/blog/warp-team-offsite-fall-2026"

# The sitemap predates the Factory Blueprints post and lists a category page.
SITEMAP = f"""
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://www.warp.dev/blog</loc><lastmod>2026-11-26T10:00:00.000Z</lastmod></url>
  <url><loc>{PROGRAM}</loc><lastmod>2026-11-24T23:12:30.000Z</lastmod></url>
  <url><loc>https://www.warp.dev/blog/category/product</loc><lastmod>2026-11-20T10:00:00.000Z</lastmod></url>
  <url><loc>{OFFSITE}</loc><lastmod>2026-11-06T19:17:00.000Z</lastmod></url>
</urlset>
"""
INDEX = """
<html><body>
  <a href="/blog/category/product">Product</a>
  <a href="/blog/factory-blueprints-a-new-format-for-defining-software-factories-as-code">Factory Blueprints</a>
  <a href="/blog/program-software-factory-as-code">Program your software factory as code</a>
</body></html>
"""


def _post(title: str, published: str) -> str:
    return (
        "<html><head>"
        f'<meta property="og:title" content="{title}">'
        f'<meta name="description" content="{TAGLINE}">'
        f'<meta property="og:description" content="{TAGLINE}">'
        f'<meta property="article:published_time" content="{published}">'
        f"<title>{title} | Warp</title></head></html>"
    )


PAGES = {
    "https://www.warp.dev/sitemap.xml": SITEMAP,
    "https://www.warp.dev/blog": INDEX,
    BLUEPRINTS: _post("Factory Blueprints: A new format for defining software factories as code", "2026-12-02T01:30:00.000Z"),
    PROGRAM: _post("Program your software factory as code", "2026-11-24T17:00:00.000Z"),
    OFFSITE: _post("Build the factory. Let it run. Go kayaking.", "2026-10-03T16:00:00.000Z"),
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


def test_warp_blog_is_mapped_like_its_practitioner_vendor_peers():
    for path in (ROOT / "config" / "ranking.yaml", ROOT / "config" / "presets" / "balanced.yaml"):
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert SOURCE in cfg["slots"]["practitioner_analysis"]["sources"], path
        assert SOURCE in cfg["source_bias"], path
    editorial = yaml.safe_load((ROOT / "config" / "editorial.yaml").read_text(encoding="utf-8"))
    assert SOURCE in editorial["source_roles"]["first_party"]


def test_index_post_missing_from_sitemap_is_collected_with_its_page_date():
    items = {item["url"]: item for item in _collect()}

    assert list(items) == [BLUEPRINTS, PROGRAM, OFFSITE]
    blueprints = items[BLUEPRINTS]
    assert blueprints["title"] == "Factory Blueprints: A new format for defining software factories as code"
    assert blueprints["published"] == "2026-12-02T01:30:00+00:00"
    assert items[OFFSITE]["published"] == "2026-10-03T16:00:00+00:00"


def test_site_tagline_is_not_kept_as_a_post_summary():
    excludes = [re.compile(p) for p in _source_config()["exclude_summary_regex"]]
    for item in _collect():
        assert item["summary"] == TAGLINE
        assert collect.clean_summary(item["summary"], excludes) == ""
    assert collect.clean_summary("Blueprints define stages and gates.", excludes) == "Blueprints define stages and gates."


def test_fresh_factory_post_can_reach_the_feed():
    profile = yaml.safe_load((ROOT / "config" / "profile.yaml").read_text(encoding="utf-8"))
    post = {
        "id": "warp-blueprints-fixture",
        "source": SOURCE,
        "title": "Factory Blueprints: A new format for defining software factories as code",
        "url": BLUEPRINTS,
        "summary": "",
        "content_excerpt": (
            "Factory Blueprints define a software factory's agent workflow in YAML: stages, "
            "transitions and human approval gates that coding agents follow, which teams can "
            "measure with evals and reuse across repositories."
        ),
        "published": "2026-12-10T01:30:00+00:00",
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
