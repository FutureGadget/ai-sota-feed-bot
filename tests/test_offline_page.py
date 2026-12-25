"""Offline page, service worker wiring, manifest shortcuts and the iOS label."""

from __future__ import annotations

import hashlib
import html as htmllib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import locales, render_home
from pipeline import render_static_pages as render

ROOT = render_home.ROOT
WORKER = (ROOT / "worker" / "src" / "index.js").read_text(encoding="utf-8")


class OfflinePageTest(unittest.TestCase):
    def test_every_language_has_a_self_contained_noindex_page(self) -> None:
        for code in locales.LOCALES:
            with self.subTest(code=code):
                html = render_home.output_path(code, "offline").read_text(encoding="utf-8")
                self.assertIn('<meta name="robots" content="noindex" />', html)
                self.assertIn(f'<html lang="{code}">', html)
                # Nothing that needs the network: no external script, stylesheet or font.
                self.assertNotIn("<script src", html)
                self.assertNotIn('rel="stylesheet"', html)
                self.assertNotIn("posthog", html.lower())
                self.assertIn("prefers-color-scheme: dark", html)
                strings = locales.ui(code)
                for key in ("offline.heading", "offline.body", "offline.retry"):
                    self.assertIn(htmllib.escape(strings[key], quote=True), html)

    def test_the_page_is_not_in_the_sitemap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.object(render, "WEB_DIR", Path(tmp)):
            render.write_sitemap("https://example.com", [], [])
            self.assertNotIn("offline", (Path(tmp) / "sitemap.xml").read_text(encoding="utf-8"))

    def test_offline_routes_exist_in_the_worker_table(self) -> None:
        self.assertIn("[/^\\/offline\\/?$/, '/web/offline.html']", WORKER)
        self.assertIn("[/^\\/(ko|ru|zh-tw)\\/offline\\/?$/, (m) => `/web/${m[1]}/offline.html`]", WORKER)

    def test_the_worker_precaches_exactly_the_generated_pages(self) -> None:
        source = (ROOT / "web" / "sw.js").read_text(encoding="utf-8")
        listed = re.search(r"OFFLINE_PAGES = \[(.*?)\]", source).group(1)
        self.assertEqual(
            re.findall(r"'([^']+)'", listed),
            [render_home.page_path(code, "offline") for code in locales.LOCALES],
        )

    def test_the_worker_version_is_the_hash_of_the_offline_pages(self) -> None:
        # A changed offline page must change sw.js, or installed readers keep
        # the old copy: the browser only reinstalls a worker whose bytes changed.
        pages = b"".join(render_home.output_path(code, "offline").read_bytes() for code in locales.LOCALES)
        expected = hashlib.sha256(pages).hexdigest()[:10]
        source = (ROOT / "web" / "sw.js").read_text(encoding="utf-8")
        self.assertIn(f"const VERSION = '{expected}';", source, "set VERSION in web/sw.js to " + expected)

    def test_the_worker_never_caches_pages_or_data(self) -> None:
        source = (ROOT / "web" / "sw.js").read_text(encoding="utf-8")
        self.assertNotIn("cache.put", source)
        self.assertNotIn(".put(", source)

    def test_registration_has_a_reader_kill_switch(self) -> None:
        chrome = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")
        self.assertIn('register("/sw.js")', chrome)
        self.assertIn('searchParams.get("sw") === "off"', chrome)
        self.assertIn('getEntriesByType("navigation")', chrome)
        self.assertIn("unregister()", chrome)


class ManifestShortcutsTest(unittest.TestCase):
    def test_shortcuts_use_the_languages_nav_names_and_existing_pages(self) -> None:
        for code in locales.LOCALES:
            with self.subTest(code=code):
                data = json.loads(render_home.manifest_path(code).read_text(encoding="utf-8"))
                strings = locales.ui(code)
                self.assertEqual(
                    [s["name"] for s in data["shortcuts"]],
                    [strings["nav.daily"], strings["nav.weekly"], strings["nav.models"]],
                )
                for shortcut in data["shortcuts"]:
                    self.assertEqual(shortcut["icons"][0]["src"], "/icon-192.png")
                    self.assertTrue(shortcut["url"].startswith("/"))

    def test_a_language_without_the_page_links_the_english_one(self) -> None:
        urls = {s["name"]: s["url"] for s in render_home.manifest("ko")["shortcuts"]}
        self.assertEqual(urls[locales.ui("ko")["nav.models"]], "/models")
        self.assertEqual(urls[locales.ui("ko")["nav.daily"]], render_home.localize("ko", "/daily"))
        self.assertEqual([s["url"] for s in render_home.manifest(locales.DEFAULT)["shortcuts"]], ["/daily", "/weekly", "/models"])


class IosLabelTest(unittest.TestCase):
    LABEL = '<meta name="apple-mobile-web-app-title" content="LLM Digest" />'

    def test_generated_pages_carry_the_short_label(self) -> None:
        for page in render_home.PAGES:
            for code in render_home.page_locales(page):
                with self.subTest(page=page, code=code):
                    self.assertEqual(render_home.output_path(code, page).read_text(encoding="utf-8").count(self.LABEL), 1)

    def test_static_page_head_carries_it(self) -> None:
        head = render.render_head(title="T", description="D", canonical="https://www.llm-digest.com/x", published=None)
        self.assertIn(self.LABEL, head)

    def test_hand_edited_shells_that_link_a_manifest_carry_it(self) -> None:
        for name in ("daily", "weekly", "models", "models-compare", "playbook", "storyline", "voices"):
            with self.subTest(shell=name):
                self.assertIn(self.LABEL, (ROOT / "web" / f"{name}.html").read_text(encoding="utf-8"))
        self.assertIn(self.LABEL, (ROOT / "web" / "ko" / "playbook.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
