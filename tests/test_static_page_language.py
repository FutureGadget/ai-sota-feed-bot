"""Generated static pages speak their page's language in the shared chrome.

Pages from render_static_pages.py have no embedded dictionary, so before
2026-12-05 every /ko/, /ru/ and /zh-tw/ recap, story and community page showed
"Subscribe" and "Editor's Desk", and everything the shared scripts drew was
English. They now render the header from config/ui/<code>.json and load
web/ui-text-<code>.js, which gives the shared scripts the same window.UI and t()
the templates embed.
"""

from __future__ import annotations

import json
import re
import unittest

from pipeline import locales, render_home
from pipeline import render_static_pages as render

ROOT = render_home.ROOT
OTHERS = locales.others(locales.DEFAULT)


def page(lang: str, canonical: str = "https://www.llm-digest.com/daily/2026-12-01") -> str:
    return render.render_page(
        title="T", description="D", canonical=canonical, published=None, h1="T", meta_line="",
        json_href="/api/daily", archive="", recap_title="", recap_range="", intro_html="", body_html="", lang=lang,
    )


def header(html: str) -> str:
    return html.split('<header class="site-chrome"', 1)[1].split("</header>", 1)[0]


def script_data(code: str) -> dict:
    text = render_home.ui_text_path(code).read_text(encoding="utf-8")
    return json.loads(text.split("window.UI = ", 1)[1].split(";\n", 1)[0])


class StaticChromeTest(unittest.TestCase):
    def test_the_header_reads_the_pages_dictionary(self) -> None:
        for code in [locales.DEFAULT, *OTHERS]:
            ui = locales.ui(code)
            with self.subTest(code=code):
                chrome = header(page(code))
                for key in ("chrome.subscribe", "chrome.desk", "chrome.viewJson", "chrome.sharePage", "nav.daily", "nav.digest"):
                    self.assertIn(f">{render.escape(ui[key], quote=False)}<", chrome, key)
                for key in ("chrome.homeLabel", "chrome.subscribeLabel", "chrome.deskOpen", "chrome.pageActions", "chrome.themeToggle"):
                    self.assertIn(f'aria-label="{render.escape(ui[key], quote=True)}"', chrome, key)
                self.assertIn(f'data-copied-label="{render.escape(ui["share.copied"], quote=True)}"', chrome)

    def test_localized_pages_link_within_their_language(self) -> None:
        for code in OTHERS:
            with self.subTest(code=code):
                chrome = header(page(code))
                self.assertIn(f'class="site-brand" href="{render_home.localize(code, "/")}"', chrome)
                self.assertIn(f'href="{render_home.localize(code, "/daily")}" data-site-destination="/daily"', chrome)

    def test_only_localized_pages_load_their_dictionary_before_the_shared_chrome(self) -> None:
        english = page(locales.DEFAULT)
        self.assertNotIn("/ui-text-", english)
        for code in OTHERS:
            with self.subTest(code=code):
                html = page(code)
                src = render_home.ui_text_src(code)
                self.assertRegex(src, rf"^/ui-text-{code}\.js\?v=[0-9a-f]{{10}}$")
                self.assertLess(html.index(f'<script defer src="{src}">'), html.index('src="/site-chrome.js'))

    def test_a_localized_copy_of_an_english_page_gets_the_languages_chrome(self) -> None:
        english = page(locales.DEFAULT, "https://www.llm-digest.com/story/abc")
        for code in OTHERS:
            with self.subTest(code=code):
                localized = render.localize_chrome(english, code, "/")
                self.assertEqual(header(localized), header(page(code, "https://www.llm-digest.com/story/abc")))
                self.assertIn(render_home.ui_text_src(code), localized)
                self.assertNotIn('href="/subscribe"', localized)


class DictionaryScriptTest(unittest.TestCase):
    def test_each_script_is_current(self) -> None:
        for code in OTHERS:
            with self.subTest(code=code):
                self.assertEqual(render_home.ui_text_path(code).read_text(encoding="utf-8"), render_home.ui_text_script(code))
        self.assertFalse(render_home.ui_text_path(locales.DEFAULT).exists())

    def test_it_holds_every_key_the_shared_scripts_name(self) -> None:
        call = re.compile(r"""\btr\(\s*(['"])([\w.]+)\1""")
        named = set()
        for src in render_home.SHARED_SCRIPTS:
            scripts = [src.lstrip("/"), *render_home.LAZY_SCRIPTS.get(src, ())]
            for name in scripts:
                named |= {m.group(2) for m in call.finditer((ROOT / "web" / name).read_text(encoding="utf-8"))}
        self.assertGreater(len(named), 50)
        for code in OTHERS:
            with self.subTest(code=code):
                data = script_data(code)
                self.assertEqual((data["locale"], data["defaultLocale"]), (code, locales.DEFAULT))
                strings = data["strings"]
                self.assertEqual(sorted(named - strings.keys()), [])
                self.assertEqual({k: locales.ui(code)[k] for k in strings}, strings)
                self.assertEqual(data["links"], render_home.localized_links(code))

    def test_every_shared_script_a_generated_page_loads_is_covered(self) -> None:
        html = page("ko")
        loaded = {src for src in re.findall(r'<script[^>]*\bsrc="(/[\w-]+\.js)', html) if not src.startswith("/ui-text-")}
        loaded -= {"/posthog-client.js"}
        self.assertLessEqual(loaded, set(render_home.SHARED_SCRIPTS))


if __name__ == "__main__":
    unittest.main()
