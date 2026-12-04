"""The site's controls use the CSS icon set in web/site-chrome.css, never emoji.

docs/FRONTEND.md ("Icons") has the rule and how to add an icon.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

LOCALES = {p.stem for p in (ROOT / "config" / "ui").glob("*.json")}
GENERATED_SHELLS = {"index.html", "subscribe.html", "offline.html", "map.html", "foundations.html"}

# Pictographs and the glyphs that stood in for icons (⋯ ‹ › ▾ ✕ ↩ ☆ ★ ✦).
PICTOGRAPH = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐⋯‹›▾↩]")
# 🫧 is the hype flag, a product device; ✓ is confirmation copy.
ALLOWED = {"🫧", "✓"}

ICON_USE = re.compile(r"\bico-([a-z0-9]+(?:-[a-z0-9]+)*)")
ICON_DEFINITION = re.compile(r"^\.ico-([a-z0-9-]+) \{ --ico: url\(\"data:image/svg\+xml,", re.M)


def sources() -> list[Path]:
    web = ROOT / "web"
    files = [
        *sorted((ROOT / "ui" / "templates").glob("*.html")),
        *sorted(p for p in web.glob("*.html") if p.name not in GENERATED_SHELLS),
        *sorted(p for p in web.glob("*/*.html") if p.name not in GENERATED_SHELLS and p.parent.name in LOCALES),
        *sorted(web.glob("*.js")),
        *sorted(web.glob("*.mjs")),
        *sorted(p for p in web.glob("*.css") if p.name != "ui.css"),
        web / "universe" / "universe.js",
        ROOT / "pipeline" / "render_static_pages.py",
        ROOT / "pipeline" / "render_home.py",
        ROOT / "pipeline" / "community.py",
        *sorted((ROOT / "config" / "ui").glob("*.json")),
    ]
    assert all(p.is_file() for p in files)
    return files


class IconSetTest(unittest.TestCase):
    def setUp(self) -> None:
        self.chrome = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")

    def test_no_emoji_or_glyph_icons_in_ui_sources(self) -> None:
        for path in sources():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                found = set(PICTOGRAPH.findall(line)) - ALLOWED
                with self.subTest(file=str(path.relative_to(ROOT)), line=number):
                    self.assertFalse(found, f"use an .ico-<name> span instead of {sorted(found)}: {line.strip()[:120]}")

    def test_every_used_icon_is_defined_and_every_defined_icon_is_used(self) -> None:
        defined = set(ICON_DEFINITION.findall(self.chrome))
        used: set[str] = set()
        for path in sources():
            if path.name != "site-chrome.css":
                used |= set(ICON_USE.findall(path.read_text(encoding="utf-8")))
        self.assertTrue(defined)
        self.assertEqual(sorted(used - defined), [], "icons used but not defined in web/site-chrome.css")
        self.assertEqual(sorted(defined - used), [], "icons defined in web/site-chrome.css but never used")

    def test_icons_follow_the_text_color_and_survive_forced_colors(self) -> None:
        base = self.chrome.split("\n.ico {", 1)[1].split("}", 1)[0]
        self.assertIn("background: currentColor;", base)
        self.assertIn("mask: var(--ico) center / contain no-repeat;", base)
        forced = self.chrome.split("@media (forced-colors: active) {", 1)[1].split("\n}", 1)[0]
        self.assertIn(".ico,", forced)
        self.assertIn("background: CanvasText;", forced)

    def test_icon_shapes_share_one_stroke(self) -> None:
        for name, rule in re.findall(r"^\.ico-([a-z0-9-]+) \{ (.*) \}$", self.chrome, re.M):
            with self.subTest(icon=name):
                self.assertIn("stroke-width='1.75'", rule)
                self.assertIn("viewBox='0 0 24 24'", rule)

    def test_saved_star_fills_in_css_not_by_swapping_text(self) -> None:
        self.assertRegex(self.chrome, r'\[aria-pressed="true"\] > \.ico-star \{ background: var\(--accent\); --ico: url\("data:image/svg\+xml,[^"]*fill=\'%23000\'')
        template = (ROOT / "ui" / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("saveBtn.textContent", template)


if __name__ == "__main__":
    unittest.main()
