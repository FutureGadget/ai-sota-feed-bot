"""Every page carries the one bar, menu and footer of pipeline/site_chrome.py."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from pipeline import locales, render_home, render_static_pages, site_chrome

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
# Self-contained: they must render with no network, so they load no site script.
OFFLINE = "offline.html"


def link_for(code: str):
    links = render_home.localized_links(code)
    return lambda path: links.get(path, path)


def pages() -> list[tuple[str, Path]]:
    """(language, file) of every page directly in web/ and web/<code>/."""
    found = [(locales.DEFAULT, path) for path in sorted(WEB.glob("*.html"))]
    for code in locales.LOCALES:
        if code != locales.DEFAULT:
            found += [(code, path) for path in sorted((WEB / code).glob("*.html"))]
    return [(code, path) for code, path in found if path.name != OFFLINE]


class EveryPageTest(unittest.TestCase):
    def test_every_page_holds_the_current_bar_menu_and_footer(self) -> None:
        for code, path in pages():
            with self.subTest(page=str(path.relative_to(ROOT))):
                page, link = path.read_text(encoding="utf-8"), link_for(code)
                found = re.search(r'<header class="site-chrome" data-site-section="([^"]*)"', page)
                self.assertIsNotNone(found, 'no <header class="site-chrome" data-site-section="...">')
                section = found.group(1)
                home = path.name == "index.html"
                for name, part in (
                    ("bar", site_chrome.bar(code, link, section)),
                    ("menu", site_chrome.menu(code, link, section)),
                    ("recap switch", site_chrome.recap_switch(code, link, section)),
                    ("footer", site_chrome.footer(code, link, home=home)),
                ):
                    self.assertTrue(part in page, f"{path.name}: no current {name}; run pipeline/render_home.py and pipeline/render_static_pages.py")
                self.assertEqual(page.count("<footer"), 1)

    def test_every_generated_section_holds_them(self) -> None:
        for path, section in (
            ("/daily/2026-06-22", "/daily"), ("/weekly/2026-W25", "/weekly"), ("/story/0123456789abcdef", "/"),
            ("/storyline/x", "/storylines"), ("/topic/x", "/map"), ("/foundations/x", "/foundations"),
            ("/models/x", "/models"), ("/skills/x", "/skills"), ("/community/daily/2026-06-22", "/community"),
        ):
            with self.subTest(path=path):
                page = render_static_pages.render_page(
                    title="T", description="T", canonical=f"https://www.llm-digest.com{path}", published=None, h1="T",
                    meta_line="", json_href="", archive="", recap_title="T", recap_range="", intro_html="", body_html="",
                )
                for part in (site_chrome.bar, site_chrome.menu, site_chrome.recap_switch):
                    self.assertIn(part("en", lambda href: href, section), page)
                self.assertIn(site_chrome.footer("en", lambda href: href), page)


class DestinationsTest(unittest.TestCase):
    def test_the_header_marks_the_section_a_page_belongs_to(self) -> None:
        for section, marked in (
            ("/", "/"), ("/daily", "/daily"), ("/weekly", "/daily"), ("/map", "/map"), ("/playbook", "/map"),
            ("/foundations", "/map"), ("/models", "/models"), ("/skills", None), ("/storylines", None),
        ):
            with self.subTest(section=section):
                bar = site_chrome.bar("en", lambda path: path, section)
                self.assertEqual(re.findall(r'data-site-bar-destination="([^"]*)" aria-current="page"', bar), [marked] if marked else [])

    def test_the_menu_starts_with_the_header_sections(self) -> None:
        self.assertEqual([path for path, *_ in site_chrome.MENU_MAIN], [path for path, _ in site_chrome.HEADER])

    def test_every_link_in_every_language_has_a_route_and_a_page(self) -> None:
        worker = (ROOT / "worker" / "src" / "index.js").read_text(encoding="utf-8")
        routes = [
            (re.compile(pattern.replace(r"\/", "/")), target.replace("${m[1]}", "{0}"))
            for pattern, target in re.findall(r"^  \[/(\^.*?\$)/, (?:\(m\) => )?['`]([^'`]+)['`]\]", worker, re.M)
        ]
        for code in locales.LOCALES:
            link = link_for(code)
            markup = site_chrome.bar(code, link, "/") + site_chrome.menu(code, link, "/") + site_chrome.footer(code, link) + site_chrome.recap_switch(code, link, "/daily")
            for href in sorted(set(re.findall(r'href="([^"#]*)', markup)) - {"/rss.xml"}):
                with self.subTest(language=code, href=href):
                    targets = [target.format(*found.groups()) for pattern, target in routes if (found := pattern.match(href))]
                    self.assertTrue(targets, "no route in worker/src/index.js")
                    self.assertTrue((ROOT / targets[0].lstrip("/")).is_file(), f"{targets[0]} is missing")

    def test_the_footer_link_to_the_problems_reaches_the_row(self) -> None:
        for code in locales.LOCALES:
            home = WEB / locales.get(code).path_prefix.lstrip("/") / "index.html"
            with self.subTest(language=code):
                self.assertIn(f'id="{site_chrome.PROBLEMS_ANCHOR}"', home.read_text(encoding="utf-8"))


class OneNameTest(unittest.TestCase):
    def test_a_page_heading_is_the_name_its_links_use(self) -> None:
        for code in locales.LOCALES:
            ui, copy = locales.ui(code), render_static_pages.RECAP_COPY[code]
            with self.subTest(language=code):
                self.assertEqual(copy["h1_daily"], ui["nav.daily"])
                self.assertEqual(copy["h1_weekly"], ui["nav.weekly"])
        ui = locales.ui(locales.DEFAULT)
        for name, key in (("daily", "nav.daily"), ("weekly", "nav.weekly"), ("map", "nav.map"), ("models", "nav.models"), ("foundations", "nav.foundations"), ("storyline", "nav.storylines"),
                          ("playbook", "nav.playbook"), ("voices", "nav.voices"), ("updates", "nav.updates"), ("subscribe", "nav.digest"), ("index", "nav.feed")):
            with self.subTest(page=name):
                self.assertRegex((WEB / f"{name}.html").read_text(encoding="utf-8"), rf"<h1[^>]*>{re.escape(ui[key])}</h1>")


class RefreshTest(unittest.TestCase):
    PAGE = (WEB / "voices.html").read_text(encoding="utf-8")

    def test_refreshing_a_current_page_changes_nothing(self) -> None:
        self.assertEqual(site_chrome.refresh(self.PAGE, "en", lambda path: path), self.PAGE)

    def test_a_page_without_a_part_is_refused_by_name(self) -> None:
        for part, pattern in (("menu", r'<nav class="site-nav-fallback".*?</nav>'), ("footer", r"<footer.*?</footer>")):
            with self.subTest(part=part), self.assertRaisesRegex(ValueError, f"no site {part}"):
                site_chrome.refresh(re.sub(pattern, "", self.PAGE, flags=re.S), "en", lambda path: path)


if __name__ == "__main__":
    unittest.main()
