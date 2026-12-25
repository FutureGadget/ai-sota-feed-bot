"""The home page is generated from one template for every language.

``ui/templates/index.html`` is the source; ``web/index.html`` and
``web/<prefix>/index.html`` are committed build output of
``pipeline/render_home.py``. These tests keep the output and the source from
drifting apart.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
import unittest
from unittest import mock

from pipeline import render_home

DEFAULT = "en"


class GeneratedPagesTest(unittest.TestCase):
    def test_committed_pages_match_what_the_build_produces(self) -> None:
        stale = [str(p.relative_to(render_home.ROOT)) for p in render_home.stale_pages()]
        self.assertEqual(
            stale, [], "regenerate with: python3 pipeline/render_home.py (edit ui/templates/index.html, not the output)"
        )

    def test_generated_page_says_where_it_comes_from(self) -> None:
        html = render_home.output_path(DEFAULT).read_text(encoding="utf-8")
        self.assertIn("ui/templates/index.html", html.split("<html", 1)[0])
        self.assertTrue(html.startswith("<!doctype html>\n"))

    def test_a_rebuild_keeps_the_feed_snapshot_the_page_already_has(self) -> None:
        template = render_home.TEMPLATE_PATH.read_text(encoding="utf-8")
        committed = render_home.output_path(DEFAULT).read_text(encoding="utf-8")
        self.assertEqual(render_home.render(DEFAULT, template), committed)
        self.assertIn('class="feed-seed"', committed)

    def test_a_new_snapshot_replaces_only_the_marked_region(self) -> None:
        template = render_home.TEMPLATE_PATH.read_text(encoding="utf-8")
        committed = render_home.output_path(DEFAULT).read_text(encoding="utf-8")
        page = render_home.render(DEFAULT, template)
        for name, (start, end) in render_home.SEED_REGIONS.items():
            with self.subTest(region=name):
                seed = f"{start}\n<p>fresh {name}</p>\n{end}"
                html = render_home.render(DEFAULT, template, seeds={name: seed})
                self.assertIn(f"<p>fresh {name}</p>", html)
                self.assertEqual(html.count(start), 1)
                self.assertEqual(html, page.replace(render_home.seed_region(committed, name), seed))

    def test_the_template_keeps_one_pair_of_seed_markers(self) -> None:
        template = render_home.TEMPLATE_PATH.read_text(encoding="utf-8")
        for start, end in render_home.SEED_REGIONS.values():
            self.assertEqual(template.count(start), 1)
            self.assertEqual(template.count(end), 1)


class FirstScreenTest(unittest.TestCase):
    """Masthead, then the short list: nothing else sits above the stories."""

    REMOVED = (
        'id="skillsStrip"', "/skills-strip.", "/skills-top.json",
        'id="modelRadarRail"', "model-radar-inline", "/models-top.json",
        'id="freshUpdates"', "data-editorial-catchup",
    )

    def test_no_removed_block_returns_to_any_home_page(self) -> None:
        from pipeline import locales

        for code in locales.LOCALES:
            html = render_home.output_path(code).read_text(encoding="utf-8")
            for marker in self.REMOVED:
                with self.subTest(code=code, marker=marker):
                    self.assertNotIn(marker, html)

    def test_only_hidden_modules_sit_between_header_and_list(self) -> None:
        from pipeline import locales

        for code in locales.LOCALES:
            with self.subTest(code=code):
                html = render_home.output_path(code).read_text(encoding="utf-8")
                body = html.split("<body>", 1)[1]
                between, main = body.split("</header>", 1)[1].split('<div class="home-main">', 1)
                tags = [(tag, re.search(r'id="(\w+)"', attrs)) for tag, attrs in re.findall(r"<(\w+)([^>]*)>", between)]
                self.assertEqual(
                    [(tag, found.group(1) if found else None) for tag, found in tags],
                    [("section", "watchHome"), ("p", "feedStatus"), ("div", "searchTopics")],
                )
                self.assertRegex(between, r'<section id="watchHome"[^>]*\shidden>')
                self.assertIn('<div id="searchTopics" hidden></div>', between)
                self.assertTrue(main.lstrip().startswith('<section id="list"'))

    def test_the_rail_beside_the_list_holds_the_lesson_slot_and_the_signup(self) -> None:
        from pipeline import locales

        for code in locales.LOCALES:
            with self.subTest(code=code):
                html = render_home.output_path(code).read_text(encoding="utf-8")
                rail = html.split('<aside class="home-rail"', 1)[1].split("</aside>", 1)[0]
                self.assertRegex(rail, r"<div data-home-lesson hidden></div>\s*<div class=\"subscribe-cta home-mail\">")
                self.assertIn('data-subscribe-placement="feed_rail" data-subscribe-inline', rail)
                self.assertIn(f'href="{render_home.localize(code, "/subscribe")}"', rail)


class TokenTest(unittest.TestCase):
    def build(self, template: str, strings: dict[str, str]) -> str:
        with mock.patch.object(render_home.locales, "ui", return_value=strings):
            return render_home.substitute(template, DEFAULT)

    def test_a_missing_key_fails_the_build_and_names_it(self) -> None:
        with self.assertRaisesRegex(KeyError, "no.such.key"):
            self.build("<p>{{t:no.such.key}}</p>", {})

    def test_text_is_escaped_for_html_and_for_json(self) -> None:
        strings = {"a.quote": 'Say <b>"hi"</b> & go'}
        html = self.build('<p title="{{t:a.quote}}">{{t:a.quote}}</p>', strings)
        self.assertNotIn("<b>", html)
        self.assertIn("&quot;hi&quot;", html)
        script = self.build("<script>var s = \"{{json:a.quote}}\";</script>", {"a.quote": 'a "q" </script>'})
        self.assertEqual(json.loads('"' + re.search(r'var s = "(.*)";', script).group(1) + '"'), 'a "q" </script>')
        self.assertNotIn("</script>\";", script)

    def test_a_page_embeds_only_the_keys_its_scripts_name(self) -> None:
        template = "<script>window.UI = {{var:ui_data}}; t('used.key');</script><p>{{t:static.key}}</p>"
        html = self.build(template, {"used.key": "one", "static.key": "two", "other.key": "three"})
        embedded = json.loads(re.search(r"window\.UI = (\{.*?\n    \});", html, re.S).group(1))
        self.assertEqual(embedded["strings"], {"used.key": "one"})


class ManifestTest(unittest.TestCase):
    def test_every_language_has_a_manifest_that_opens_its_own_home(self) -> None:
        from pipeline import locales

        for code in locales.LOCALES:
            with self.subTest(code=code):
                data = json.loads(render_home.manifest_path(code).read_text(encoding="utf-8"))
                root = render_home.page_path(code)
                self.assertEqual((data["lang"], data["id"], data["start_url"]), (code, root, root))
                self.assertEqual(data["scope"], "/")
                self.assertEqual(data["description"], locales.ui(code)["meta.description"])
        self.assertEqual(render_home.manifest(DEFAULT)["start_url"], "/")
        self.assertEqual(render_home.manifest("ko")["start_url"], "/ko/")

    def test_a_stale_manifest_is_reported(self) -> None:
        path = render_home.manifest_path("ko")
        original = path.read_text(encoding="utf-8")
        self.assertNotIn(path, render_home.stale_pages())
        try:
            path.write_text(original.replace('"/ko/"', '"/"'), encoding="utf-8")
            self.assertIn(path, render_home.stale_pages())
        finally:
            path.write_text(original, encoding="utf-8")

    def test_each_generated_page_links_its_own_languages_manifest(self) -> None:
        from pipeline import locales

        for page in render_home.PAGES:
            for code in render_home.page_locales(page):
                with self.subTest(page=page, code=code):
                    html = render_home.output_path(code, page).read_text(encoding="utf-8")
                    self.assertEqual(re.findall(r'<link rel="manifest" href="([^"]+)"', html), [render_home.manifest_href(code)])

    def test_static_page_head_links_the_pages_language_manifest(self) -> None:
        from pipeline import render_static_pages as render

        def head(lang: str) -> str:
            return render.render_head(
                title="T", description="D", canonical="https://www.llm-digest.com/x", published=None, lang=lang
            )

        self.assertIn('rel="manifest" href="/site.webmanifest"', head("en"))
        self.assertIn('rel="manifest" href="/site-ru.webmanifest"', head("ru"))

    def test_the_playbook_exists_only_in_languages_with_translated_editions(self) -> None:
        from pipeline import locales

        for code in locales.LOCALES:
            with self.subTest(code=code):
                translated = (render_home.I18N_DIR / code / "playbook").is_dir()
                expected = code == locales.DEFAULT or translated
                self.assertEqual(code in render_home.page_locales("playbook"), expected)
                self.assertEqual(render_home.output_path(code, "playbook").is_file(), expected)
                linked = render_home.localize(code, "/playbook") != "/playbook"
                self.assertEqual(linked, expected and code != locales.DEFAULT)
                if expected:
                    html = render_home.output_path(code, "playbook").read_text(encoding="utf-8")
                    switches = re.findall(r'data-language-locale="([^"]+)"', html)
                    self.assertEqual(sorted(switches), sorted(c for c in render_home.page_locales("playbook") if c != code))

    def test_a_localized_playbook_reads_its_languages_editions(self) -> None:
        html = render_home.output_path("ko", "playbook").read_text(encoding="utf-8")
        self.assertIn('<html lang="ko">', html)
        self.assertIn('"locale": "ko"', html)
        self.assertIn("locale=${encodeURIComponent(window.UI.locale)}", html)
        self.assertIn("/data/i18n/${window.UI.locale}/playbook", html)

    def test_a_localized_copy_of_an_english_page_links_its_languages_manifest(self) -> None:
        import tempfile
        from unittest import mock

        from pipeline import render_static_pages as render

        english = render.render_page(
            title="T", description="D", canonical="https://www.llm-digest.com/story/abc", published=None,
            h1="T", meta_line="", json_href="", archive="", recap_title="", recap_range="", intro_html="", body_html="",
        )
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "story" / "abc.html"
            source.parent.mkdir(parents=True)
            source.write_text(english, encoding="utf-8")
            page = {
                "source_path": "/story/abc",
                "canonical_path": "/ko/story/abc",
                "locale": "ko",
                "artifact": {"title": "제목", "description": "설명"},
            }
            # localized_og_rel would draw a share card into web/og/.
            with mock.patch.object(render, "WEB_DIR", Path(tmp)), mock.patch.object(render, "localized_og_rel", return_value=""):
                html = render.localize_static_html_page("https://www.llm-digest.com", page)
        self.assertEqual(re.findall(r'<link rel="manifest" href="([^"]+)"', html), ["/site-ko.webmanifest"])


if __name__ == "__main__":
    unittest.main()
