from __future__ import annotations

import html as html_lib
import json
import io
import re
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from pipeline import render_static_pages as render
from pipeline import site_chrome


ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://www.llm-digest.com"


def committed_ko_title(rel: str) -> str:
    """The committed Korean title for a page, as the renderer escapes it.

    Topic and Foundations pages are re-translated whenever their English source
    changes, so their expected heading comes from the artifact, not a literal.
    """
    artifact = json.loads((ROOT / "data" / "i18n" / "ko" / f"{rel}.json").read_text(encoding="utf-8"))
    return html_lib.escape(artifact["title"])


class I18nStaticPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.stories = render.load_store()
        cls.storylines = {
            str(item.get("slug")): item
            for item in render.load_storyline_details()
            if isinstance(item, dict) and item.get("slug")
        }
        cls.wiki = render.load_wiki()
        cls.foundations = render.load_foundations()
        cls.artifact_paths = sorted((ROOT / "data" / "i18n" / "ko").glob("**/*.json"))
        ko_dir = ROOT / "data" / "i18n" / "ko"
        cls.all_artifacts = [
            json.loads(path.read_text(encoding="utf-8"))
            for path in cls.artifact_paths
            if path.name != "manifest.json"
            and path.relative_to(ko_dir).parts[0] not in render.I18N_API_SERVED_SURFACES
        ]
        cls.i18n_pages = render.collect_i18n_pages(
            cls.stories,
            list(cls.storylines.values()),
            cls.wiki,
            cls.foundations,
        )
        cls.artifacts = [
            page["artifact"]
            for pages in cls.i18n_pages.values()
            for page in pages
            if page["locale"] == "ko"
        ]

    def test_every_localized_surface_still_has_committed_artifacts(self) -> None:
        # One artifact per translated surface, asserted against what is
        # COMMITTED rather than what is currently publishable: staleness is
        # normal (the wiki-curator rewrites topic pages, which correctly
        # withholds their Korean pages until retranslation), so pinning the
        # *fresh* set made this fail on ordinary content updates. This still
        # catches the real regression - the exporter dropping a whole surface.
        expected = [
            "daily/2026-07-04",
            "foundations/context-compaction-safety",
            "story/ee2eab4f35a2124a",
            "topic/agent-observability",
            "weekly/2026-W27",
        ]
        for rel in expected:
            with self.subTest(artifact=rel):
                self.assertTrue(
                    (ROOT / "data" / "i18n" / "ko" / f"{rel}.json").is_file(),
                    f"Missing committed baseline artifact: {rel}",
                )

    def test_korean_artifacts_are_fresh_for_their_sources(self) -> None:
        self.assertTrue(self.artifacts, "no Korean pages published at all")
        for artifact in self.artifacts:
            source = render.i18n_source_for_path(
                artifact["source_path"],
                self.stories,
                self.storylines,
                self.wiki,
                self.foundations,
            )
            self.assertIsNotNone(source, artifact["source_path"])
            self.assertTrue(render.i18n_hash_matches(artifact["source_hash"], source), artifact["source_path"])
            self.assertEqual(artifact["locale"], "ko")
            self.assertEqual(artifact["review_status"], "machine")

    def test_stale_korean_artifacts_are_not_published(self) -> None:
        # In Korean: a page that is stale here may be current in another language.
        published_paths = {path for path, pages in self.i18n_pages.items() if any(page["locale"] == "ko" for page in pages)}
        for artifact in self.all_artifacts:
            source_path = artifact["source_path"]
            source = render.i18n_source_for_path(
                source_path,
                self.stories,
                self.storylines,
                self.wiki,
                self.foundations,
            )
            if source and not render.i18n_hash_matches(artifact.get("source_hash"), source):
                self.assertNotIn(source_path, published_paths)

    def test_korean_pages_are_rendered_with_language_and_alternates(self) -> None:
        for artifact in self.artifacts:
            html_path = ROOT / "web" / "ko" / artifact["source_path"].strip("/")
            html_path = html_path.with_suffix(".html")
            html = html_path.read_text(encoding="utf-8")
            ko_url = f'{BASE_URL}/ko{artifact["source_path"]}'
            en_url = f'{BASE_URL}{artifact["source_path"]}'

            self.assertRegex(html, r'<html lang="ko"[ >]')
            self.assertIn(f'<link rel="canonical" href="{ko_url}" />', html)
            self.assertIn(f'hreflang="ko" href="{ko_url}"', html)
            self.assertIn(f'hreflang="en" href="{en_url}"', html)
            self.assertIn(f'hreflang="x-default" href="{en_url}"', html)
            self.assertIn('class="site-language-action"', html)
            self.assertIn('data-language-link data-language-locale="en" hidden', html)
            self.assertRegex(html, r'<meta property="og:image" content="https://www\.llm-digest\.com/og/[^"]+-ko\.png" />')
            self.assertRegex(html, r'<meta name="twitter:image" content="https://www\.llm-digest\.com/og/[^"]+-ko\.png" />')

    def test_korean_pages_preserve_source_page_structure(self) -> None:
        structural_markers = [
            "<article",
            "<section",
            'class="cat"',
            'class="articles"',
            'class="story-actions"',
            'class="sl-card"',
            'class="foundation-section"',
            'class="wiki-section"',
        ]

        for artifact in self.artifacts:
            source_path = artifact["source_path"]
            english_path = ROOT / "web" / source_path.strip("/")
            korean_path = ROOT / "web" / "ko" / source_path.strip("/")
            english_html = english_path.with_suffix(".html").read_text(encoding="utf-8")
            korean_html = korean_path.with_suffix(".html").read_text(encoding="utf-8")

            for marker in structural_markers:
                english_count = english_html.count(marker)
                if english_count:
                    self.assertEqual(
                        korean_html.count(marker),
                        english_count,
                        f"{source_path} lost marker {marker}",
                    )

    def test_korean_daily_page_renders_nested_translated_fields(self) -> None:
        html = (ROOT / "web" / "ko" / "daily" / "2026-07-04.html").read_text(
            encoding="utf-8"
        )

        self.assertIn("Coding agent 책임성 유지", html)
        self.assertIn("Causari는 LLM 요청 로그와 파일시스템 diff를 연결한다", html)
        self.assertNotIn('class="playbook-takeaway"', html)
        self.assertNotIn("Keeping Coding Agents Accountable", html)
        self.assertNotIn("Causari correlates LLM request logs", html)

    def test_korean_weekly_page_renders_nested_translated_fields(self) -> None:
        html = (ROOT / "web" / "ko" / "weekly" / "2026-W27.html").read_text(
            encoding="utf-8"
        )

        self.assertIn("Sonnet 5, Fable 5, 그리고 그 뒤의 인프라", html)
        self.assertIn("Anthropic의 가장 agentic한 Sonnet", html)
        self.assertNotIn('class="playbook-takeaway"', html)
        self.assertNotIn("Sonnet 5, Fable 5, and the Infrastructure Behind Them", html)
        self.assertNotIn("Anthropic&#x27;s most agentic Sonnet", html)

    def test_korean_topic_page_renders_translated_heading(self) -> None:
        html = (ROOT / "web" / "ko" / "topic" / "agent-cost.html").read_text(
            encoding="utf-8"
        )
        self.assertIn(committed_ko_title("topic/agent-cost"), html)
        self.assertNotIn("Agent token costs are unpredictable and easily run away", html)

    def test_korean_foundation_page_renders_translated_heading(self) -> None:
        html = (ROOT / "web" / "ko" / "foundations" / "context-compaction-safety.html").read_text(
            encoding="utf-8"
        )
        self.assertIn(committed_ko_title("foundations/context-compaction-safety"), html)
        self.assertNotIn("Does compacting an agent&#x27;s context put its safety rules at risk?", html)
        self.assertNotIn("Does compacting an agent's context put its safety rules at risk?", html)

    def test_i18n_availability_drives_english_page_language_links(self) -> None:
        i18n_pages = render.collect_i18n_pages(
            self.stories,
            list(self.storylines.values()),
            self.wiki,
            self.foundations,
        )

        daily_links = render.language_links_for_path("/daily/2026-07-04", i18n_pages)
        daily_alternates = render.alternate_links_for_path(
            BASE_URL,
            "/daily/2026-07-04",
            i18n_pages,
        )

        self.assertEqual(daily_links, [("ko", "/ko/daily/2026-07-04", "Korean")])
        self.assertIn(("ko", f"{BASE_URL}/ko/daily/2026-07-04"), daily_alternates)
        self.assertIn(("x-default", f"{BASE_URL}/daily/2026-07-04"), daily_alternates)

    def test_the_sitemap_lists_only_served_storylines_in_every_language(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.object(render, "WEB_DIR", Path(tmp)):
            render.write_sitemap(
                BASE_URL,
                [],
                [],
                storylines=[("served", None)],
                i18n_pages=[
                    (path, None)
                    for code in ("ko", "ru", "zh-tw")
                    for path in (f"/{code}/storyline/served", f"/{code}/storyline/aged-out", f"/{code}/daily/2026-07-04")
                ],
            )
            sitemap = (Path(tmp) / "sitemap.xml").read_text(encoding="utf-8")

        self.assertNotIn("aged-out", sitemap)
        self.assertIn(f"<loc>{BASE_URL}/storyline/served</loc>", sitemap)
        for code in ("ko", "ru", "zh-tw"):
            self.assertIn(f"<loc>{BASE_URL}/{code}/storyline/served</loc>", sitemap)
            self.assertIn(f"<loc>{BASE_URL}/{code}/daily/2026-07-04</loc>", sitemap)

    def test_worker_routes_expose_korean_pages(self) -> None:
        # The Worker owns page routing now (no vercel.json); assert its table.
        worker = (ROOT / "worker" / "src" / "index.js").read_text(encoding="utf-8")

        self.assertIn("/web/ko/daily/", worker)
        self.assertIn("/web/ko/weekly/", worker)
        self.assertIn("/web/ko/story/", worker)
        self.assertIn("/web/ko/storyline/", worker)
        self.assertIn("/web/ko/topic/", worker)
        self.assertIn("/web/ko/foundations/", worker)
        self.assertIn("^\\/ko\\/?$", worker)

    def test_playbook_i18n_artifacts_are_not_static_pages(self) -> None:
        # /ko/playbook is a client shell over /api/playbook; there is no
        # English /playbook/<date> static page to localize. A fresh, valid
        # edition artifact (plus its index list and latest copy) must not
        # become a static page, a sitemap entry or an hreflang link.
        edition = next(
            (p for p in sorted((ROOT / "data" / "playbook").glob("20*.json"))), None
        )
        self.assertIsNotNone(edition, "no Playbook edition to test against")
        source = json.loads(edition.read_text(encoding="utf-8"))
        source_path = f"/playbook/{edition.stem}"
        artifact = {
            "locale": "ko",
            "source_path": source_path,
            "source_hash": render.i18n_source_hash(source),
            "review_status": "machine",
            "title": "플레이북",
        }
        original_i18n_dir = render.I18N_DIR
        with tempfile.TemporaryDirectory() as tmp:
            playbook_dir = Path(tmp) / "ko" / "playbook"
            playbook_dir.mkdir(parents=True)
            for name in (f"{edition.stem}.json", "latest.json"):
                (playbook_dir / name).write_text(json.dumps(artifact), encoding="utf-8")
            (playbook_dir / "index.json").write_text("[]", encoding="utf-8")
            try:
                render.I18N_DIR = Path(tmp)
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    pages = render.collect_i18n_pages({}, [], {}, {})
            finally:
                render.I18N_DIR = original_i18n_dir

        self.assertEqual(pages, {})
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(render.language_links_for_path(source_path, pages), [])

    def test_feed_i18n_artifacts_are_not_static_pages(self) -> None:
        original_i18n_dir = render.I18N_DIR
        with tempfile.TemporaryDirectory() as tmp:
            tmp_i18n = Path(tmp)
            feed_dir = tmp_i18n / "ko" / "feed"
            feed_dir.mkdir(parents=True)
            (feed_dir / "latest.json").write_text(
                json.dumps(
                    {
                        "locale": "ko",
                        "surface": "feed",
                        "source_path": "/",
                        "target_path": "/ko/",
                    }
                ),
                encoding="utf-8",
            )

            try:
                render.I18N_DIR = tmp_i18n
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    pages = render.collect_i18n_pages({}, [], {}, {})
            finally:
                render.I18N_DIR = original_i18n_dir

        self.assertEqual(pages, {})
        self.assertEqual(stderr.getvalue(), "")

    def test_desk_title_store_is_not_a_static_page(self) -> None:
        original_i18n_dir = render.I18N_DIR
        with tempfile.TemporaryDirectory() as tmp:
            tmp_i18n = Path(tmp)
            updates_dir = tmp_i18n / "ko" / "updates"
            updates_dir.mkdir(parents=True)
            (updates_dir / "titles.json").write_text(
                json.dumps({"locale": "ko", "updated_at": "x", "items": {"daily:2026-11-22": {"title": "제목"}}}),
                encoding="utf-8",
            )

            try:
                render.I18N_DIR = tmp_i18n
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    pages = render.collect_i18n_pages({}, [], {}, {})
            finally:
                render.I18N_DIR = original_i18n_dir

        self.assertEqual(pages, {})
        self.assertEqual(stderr.getvalue(), "")


if __name__ == "__main__":
    unittest.main()


class SupersededStorylineI18nTest(unittest.TestCase):
    def test_merged_storyline_translation_is_not_published(self) -> None:
        def detail(slug: str, sids: list[str]) -> dict:
            return {"slug": slug, "days": [{"items": [{"sid": s} for s in sids]}]}

        details = [detail("live-thread", ["a", "b", "c"]), detail("old-fork", ["a", "b"])]
        index = {"storylines": [{"slug": "live-thread", "member_sids": ["a", "b", "c"]}]}

        self.assertEqual(render.superseded_storyline_slugs(details, index), {"old-fork"})

        with tempfile.TemporaryDirectory() as tmp:
            locale_dir = Path(tmp) / "ko" / "storyline"
            locale_dir.mkdir(parents=True)
            for slug in ("live-thread", "old-fork"):
                source = next(d for d in details if d["slug"] == slug)
                (locale_dir / f"{slug}.json").write_text(
                    json.dumps({
                        "source_path": f"/storyline/{slug}",
                        "source_hash": render.i18n_source_hash(source),
                    }),
                    encoding="utf-8",
                )
            original = render.I18N_DIR
            render.I18N_DIR = Path(tmp)
            try:
                with redirect_stderr(io.StringIO()):
                    pages = render.collect_i18n_pages({}, details, {}, {}, {"old-fork"})
            finally:
                render.I18N_DIR = original

        self.assertIn("/storyline/live-thread", pages)
        self.assertNotIn("/storyline/old-fork", pages)


def worker_rewrites() -> list[tuple["re.Pattern[str]", str]]:
    """STATIC_REWRITES from worker/src/index.js as (compiled pattern, target)."""
    import re

    worker = (ROOT / "worker" / "src" / "index.js").read_text(encoding="utf-8")
    table = worker.split("const STATIC_REWRITES = [", 1)[1].split("\n];", 1)[0]
    rows = []
    for line in table.splitlines():
        match = re.match(r"\s*\[/(.+?)/,\s*(?:'([^']+)'|\(m\) => `([^`]+)`)\],?\s*$", line)
        if match:
            rows.append((re.compile(match.group(1)), match.group(2) or match.group(3)))
    return rows


def route_target(path: str) -> str | None:
    for pattern, target in worker_rewrites():
        if pattern.search(path):
            return target
    return None


class I18nRecapHubTest(unittest.TestCase):
    def test_welcome_email_buttons_have_a_page_route(self) -> None:
        # api/subscribe.js welcomeEmail links the bare recap URL for the
        # signup's language; an unrouted path 404s with no asset fallback.
        self.assertEqual(route_target("/daily"), "/web/daily/index.html")
        self.assertEqual(route_target("/weekly"), "/web/weekly/index.html")
        self.assertEqual(route_target("/ko/daily"), "/web/ko/daily/index.html")
        self.assertEqual(route_target("/ko/daily/"), "/web/ko/daily/index.html")
        self.assertEqual(route_target("/ko/weekly"), "/web/ko/weekly/index.html")
        self.assertEqual(route_target("/ko/daily/2026-11-18"), "/web/ko/daily/${m[1]}.html")

    def test_hub_is_the_newest_page_per_locale_and_kind(self) -> None:
        hubs = render.pick_i18n_recap_hubs(
            [
                ("ko", "/daily/2026-11-15", "old"),
                ("ko", "/daily/2026-11-18", "new"),
                ("ko", "/daily/2026-11-14", "older"),
                ("ko", "/weekly/2026-W46", "w46"),
                ("ko", "/weekly/2026-W47", "w47"),
                ("ko", "/story/ee2eab4f35a2124a", "story"),
                ("ja", "/daily/2026-11-10", "ja"),
            ]
        )
        self.assertEqual(
            hubs,
            {
                ("ko", "daily"): ("2026-11-18", "new"),
                ("ko", "weekly"): ("2026-W47", "w47"),
                ("ja", "daily"): ("2026-11-10", "ja"),
            },
        )

    def test_hub_pages_are_written_as_index_files(self) -> None:
        previous = render.WEB_DIR
        with tempfile.TemporaryDirectory() as tmp:
            render.WEB_DIR = Path(tmp)
            try:
                render.write_i18n_recap_hubs(
                    {("ko", "daily"): ("2026-11-18", "<html>daily</html>"),
                     ("ko", "weekly"): ("2026-W47", "<html>weekly</html>")}
                )
                self.assertEqual(
                    (Path(tmp) / "ko" / "daily" / "index.html").read_text(encoding="utf-8"),
                    "<html>daily</html>",
                )
                self.assertEqual(
                    (Path(tmp) / "ko" / "weekly" / "index.html").read_text(encoding="utf-8"),
                    "<html>weekly</html>",
                )
            finally:
                render.WEB_DIR = previous


class EditorialOpenedMarkTest(unittest.TestCase):
    """A localized page marks its English catalog item read only while its
    translation is current (web/nav-updates.js reads data-editorial-opened)."""

    OPENED = re.compile(r'<html lang="[^"]+"(?: data-editorial-opened="([^"]*)")?>')

    def opened(self, path: Path) -> str | None:
        match = self.OPENED.search(path.read_text(encoding="utf-8"))
        self.assertIsNotNone(match, path)
        return match.group(1)

    def test_committed_pages_carry_the_mark_exactly_when_current(self) -> None:
        stories = render.load_store()
        details = render.load_storyline_details()
        pages = render.collect_i18n_pages(stories, details, render.load_wiki(), render.load_foundations())
        current = {
            (page["locale"], source_path)
            for source_path, group in pages.items()
            for page in group
            if render.editorial_href(source_path)
        }
        self.assertTrue(current, "some localized catalog pages are current")
        checked = {True: 0, False: 0}
        for code in ("ko", "ru", "zh-tw"):
            for section in ("daily", "weekly", "storyline", "topic", "foundations"):
                for path in sorted((ROOT / "web" / code / section).glob("*.html")):
                    if path.name == "index.html":
                        continue
                    source_path = f"/{section}/{path.stem}"
                    is_current = (code, source_path) in current
                    with self.subTest(page=f"{code}{source_path}"):
                        self.assertEqual(self.opened(path), source_path if is_current else None)
                    checked[is_current] += 1
        # No page lags after a full translation run; test_a_translation_that_went_stale_loses_its_mark_and_keeps_todays_chrome covers a lagging one.
        self.assertTrue(checked[True], f"some current pages were checked: {checked}")

    def test_bare_recap_hubs_mark_the_edition_they_show(self) -> None:
        for path in sorted((ROOT / "web").glob("*/daily/index.html")) + sorted((ROOT / "web").glob("*/weekly/index.html")):
            if path.parts[-3] == "web":
                continue
            with self.subTest(hub=str(path.relative_to(ROOT))):
                canonical = re.search(r'<link rel="canonical" href="[^"]+/[a-z-]+(/(?:daily|weekly)/[^"/]+)" />', path.read_text(encoding="utf-8"))
                self.assertEqual(self.opened(path), canonical.group(1))

    def test_localized_community_threads_mark_the_english_thread(self) -> None:
        threads = sorted((ROOT / "web" / "ko" / "community").glob("*/*.html"))
        self.assertTrue(threads)
        for path in threads:
            with self.subTest(page=str(path.relative_to(ROOT))):
                self.assertEqual(self.opened(path), f"/community/{path.parent.name}/{path.stem}")
        english = ROOT / "web" / "community" / threads[0].parent.name / threads[0].name
        self.assertIsNone(self.opened(english), "an English page marks by its path, not by the attribute")

    def test_a_translation_that_went_stale_loses_its_mark_and_keeps_todays_chrome(self) -> None:
        previous = render.WEB_DIR
        with tempfile.TemporaryDirectory() as tmp:
            render.WEB_DIR = Path(tmp)
            try:
                chrome = '<header class="site-chrome" data-site-section="/map">{bar}{menu}</header>{footer}'
                old = chrome.format(
                    bar='<div class="site-bar"><div class="site-bar-actions"><button>Desk</button></div></div>',
                    menu='<nav class="site-nav-fallback">old</nav>', footer="<footer>old</footer>",
                )
                page = f'<!doctype html>\n<html lang="ko" data-editorial-opened="/topic/a">\n<body>{old}</body>'
                rendered, lagging = Path(tmp) / "ko" / "topic" / "b.html", Path(tmp) / "ko" / "topic" / "a.html"
                rendered.parent.mkdir(parents=True)
                rendered.write_text(page.replace("/topic/a", "/topic/b"), encoding="utf-8")
                lagging.write_text(page, encoding="utf-8")
                render.refresh_lagging_i18n_pages({rendered})
                links = render.render_home.localized_links("ko")
                now = chrome.format(
                    bar=site_chrome.bar("ko", lambda href: links.get(href, href), "/map"),
                    menu=site_chrome.menu("ko", lambda href: links.get(href, href), "/map"),
                    footer=site_chrome.footer("ko", lambda href: links.get(href, href)),
                )
                self.assertEqual(lagging.read_text(encoding="utf-8"), f'<!doctype html>\n<html lang="ko">\n<body>{now}</body>')
                self.assertIn('data-editorial-opened="/topic/b"', rendered.read_text(encoding="utf-8"))
            finally:
                render.WEB_DIR = previous

    def test_a_topic_translation_that_went_stale_says_so_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.object(render, "WEB_DIR", Path(tmp)):
            page = '<html lang="ko" data-editorial-opened="/topic/a">\n    <section id="recap">\n      옛 글</section>'
            topic, daily = Path(tmp) / "ko" / "topic" / "a.html", Path(tmp) / "ko" / "daily" / "a.html"
            for path in (topic, daily):
                path.parent.mkdir(parents=True)
                path.write_text(page, encoding="utf-8")
            render.refresh_lagging_i18n_pages(set())
            first = topic.read_text(encoding="utf-8")
            render.refresh_lagging_i18n_pages(set())
            self.assertEqual(topic.read_text(encoding="utf-8"), first)
            self.assertEqual(first.count("translation-behind"), 1)
            self.assertIn('<a href="/topic/a" hreflang="en">최신 영문 페이지 보기</a>', first)
            self.assertNotIn("translation-behind", daily.read_text(encoding="utf-8"))

    def test_only_catalog_pages_get_a_mark(self) -> None:
        self.assertEqual(render.editorial_href("/weekly/2026-W49"), "/weekly/2026-W49")
        self.assertIsNone(render.editorial_href("/story/ee2eab4f35a2124a"))
        self.assertIsNone(render.editorial_href("/daily"))


class SiblingLanguageLinksTest(unittest.TestCase):
    """A translated page links to English and to every other translation of the
    same page, never to itself."""

    def page(self, locale):
        return {"locale": locale, "source_path": "/daily/2026-11-29", "canonical_path": f"/{locale}/daily/2026-11-29",
                "language_label": locale}

    def test_links_and_alternates_cover_english_and_the_siblings(self):
        import render_static_pages as rsp

        ko, ru, zh = self.page("ko"), self.page("ru"), self.page("zh-tw")
        ko["siblings"] = [("ru", ru["canonical_path"], "Russian"), ("zh-tw", zh["canonical_path"], "Traditional Chinese")]
        links = rsp.i18n_language_links(ko)
        self.assertEqual([code for code, _, _ in links], ["en", "ru", "zh-tw"])
        self.assertNotIn("/ko/daily/2026-11-29", [href for _, href, _ in links])
        hreflangs = [code for code, _ in rsp.i18n_alternates("https://x", ko)]
        self.assertEqual(hreflangs, ["ko", "en", "ru", "zh-tw", "x-default"])
        html = rsp.render_i18n_language_action(ko)
        self.assertEqual(html.count("data-language-link"), 3)
