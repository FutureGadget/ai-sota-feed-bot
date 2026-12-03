"""The Home Screen install UI is wired through the generated pages.

The state lives in web/site-chrome.js (tests/test_install.mjs); these tests pin
the parts that only the build connects: the lazy sheet's text keys reaching each
language's page and the home card's slot.
"""

from __future__ import annotations

import json
import re
import unittest

from pipeline import locales, render_home

ROOT = render_home.ROOT
SHEET_KEYS = (
    "install.title",
    "install.stepMenu",
    "install.stepShareViewMore",
    "install.stepAddWebApp",
    "install.stepShareCompact",
    "install.stepViewMoreAdd",
    "install.stepShareSafari",
    "install.stepShareChromium",
    "install.stepAdd",
    "install.loadFailed",
    "install.glyphMenu",
    "install.glyphMore",
)
CARD_KEYS = ("install.cardLabel", "install.cardLead", "install.cardBody", "install.cardSkip", "install.button", "install.buttonIos", "install.hint")


def page_strings(code: str) -> dict[str, str]:
    html = render_home.output_path(code).read_text(encoding="utf-8")
    match = re.search(r"window\.UI\s*=\s*(\{.*?\n    \});", html, re.S)
    assert match, f"{code} home page has no window.UI"
    return json.loads(match.group(1))["strings"]


class InstallUiTest(unittest.TestCase):
    def test_every_language_page_carries_the_sheet_and_card_text(self) -> None:
        for code in locales.LOCALES:
            strings = page_strings(code)
            for key in (*SHEET_KEYS, *CARD_KEYS):
                self.assertIn(key, strings, f"{code} home page lacks {key}")


    def test_translations_differ_from_english(self) -> None:
        english = locales.ui(locales.DEFAULT)
        for code in locales.LOCALES:
            if code == locales.DEFAULT:
                continue
            for key in ("install.title", "install.stepAdd", "install.cardLead"):
                self.assertNotEqual(locales.ui(code)[key], english[key], f"{code} {key} is untranslated")

    def test_the_card_is_the_third_promo(self) -> None:
        template = render_home.TEMPLATE_PATH.read_text(encoding="utf-8")
        self.assertIn("onboardingHtml() || subscribeNudgeHtml() || installCardHtml()", template)

    def test_the_sheet_is_a_lazy_script_of_the_chrome(self) -> None:
        self.assertIn("install.js", render_home.LAZY_SCRIPTS["/site-chrome.js"])



if __name__ == "__main__":
    unittest.main()
