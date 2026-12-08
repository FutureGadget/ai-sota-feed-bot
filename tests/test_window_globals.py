"""A script's window global must not share its name with an element id.

A browser answers window.<id> with the element of that id until a script
assigns the name. When the script that assigns it runs after one that reads
it, the reader gets the element: on 2026-12-08 the home page called
window.homeSections?.sync() on its <section id="homeSections"> before
web/home-sections.js ran, and the feed showed "failed to load" in Safari.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ASSIGNED = re.compile(r"\b(?:window|globalThis)\.([A-Za-z_$][\w$]*)\s*=(?!=)")
HTML_ID = re.compile(r'\bid="([A-Za-z_][\w-]*)"')
SCRIPT_ID = re.compile(r"\.id\s*=\s*['\"]([A-Za-z_][\w-]*)['\"]")


def scripts() -> list[Path]:
    return sorted((ROOT / "web").glob("*.js")) + sorted((ROOT / "web").glob("*/*.js"))


def pages() -> list[Path]:
    return (
        sorted((ROOT / "ui" / "templates").glob("*.html"))
        + sorted((ROOT / "web").glob("*.html"))
        + [ROOT / "pipeline" / "render_static_pages.py", ROOT / "pipeline" / "render_home.py"]
    )


def assigned_globals() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in scripts() + sorted((ROOT / "ui" / "templates").glob("*.html")) + sorted((ROOT / "web").glob("*.html")):
        for name in ASSIGNED.findall(path.read_text(encoding="utf-8")):
            found.setdefault(name, []).append(str(path.relative_to(ROOT)))
    return found


def element_ids() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in pages():
        for name in HTML_ID.findall(path.read_text(encoding="utf-8")):
            found.setdefault(name, []).append(str(path.relative_to(ROOT)))
    for path in scripts():
        for name in SCRIPT_ID.findall(path.read_text(encoding="utf-8")):
            found.setdefault(name, []).append(str(path.relative_to(ROOT)))
    return found


class WindowGlobalTest(unittest.TestCase):
    def test_no_global_is_named_like_an_element(self) -> None:
        globals_ = assigned_globals()
        ids = element_ids()
        self.assertIn("aiFeedInstall", globals_)
        self.assertIn("homeSections", ids)
        clashes = {name: (globals_[name], sorted(set(ids[name]))) for name in globals_ if name in ids}
        self.assertEqual(clashes, {})


if __name__ == "__main__":
    unittest.main()
