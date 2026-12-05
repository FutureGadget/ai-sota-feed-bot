"""config/email/<code>.json: every language has the same keys as English, and
each key the same {placeholders}, so a new language or string cannot ship half
translated or with a placeholder the renderer does not fill."""

from __future__ import annotations

import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipeline"))

import locales  # noqa: E402
from publish import email_copy, email_editions  # noqa: E402

PLACEHOLDER = re.compile(r"\{(\w*)\}")
# English plural endings ("theme{s}", "{n} {items}"); a language that does not
# inflect that way leaves them out.
PLURAL_HELPERS = {"s", "items"}
OTHER_SCRIPT = re.compile(r"[Ѐ-ӿᄀ-ᇿ㄰-㆏가-힣㐀-䶿一-鿿豈-﫿]")
# Literals in other scripts that are data, not copy, named by the variable they
# are assigned to.
NON_COPY_LITERALS = {
    "_ABBREVIATIONS",  # Russian abbreviations a sentence never ends after
    "HAN",  # the Han character range reading_minutes counts
}


def string_literals(path: Path) -> list[tuple[str, str]]:
    """(assigned name or "", text) for every string literal outside docstrings."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef))
        and node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)
    }
    owner: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            for child in ast.walk(node.value):
                owner[id(child)] = node.targets[0].id
    return [
        (owner.get(id(node), ""), node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
    ]


def strings(node: object, path: str = "") -> dict[str, str]:
    """Every string in a dictionary, keyed by its dotted path."""
    if isinstance(node, dict):
        out: dict[str, str] = {}
        for key, value in node.items():
            out.update(strings(value, f"{path}.{key}" if path else key))
        return out
    assert isinstance(node, str), f"{path} is {type(node).__name__}, not a string"
    return {path: node}


class EmailCopyTest(unittest.TestCase):
    def test_one_file_per_language_and_nothing_else(self):
        files = {p.stem for p in email_copy.COPY_DIR.glob("*.json")}
        self.assertEqual(files, set(locales.LOCALES))

    def test_every_language_has_exactly_the_english_keys(self):
        base = email_copy.COPY[locales.DEFAULT]
        for group in email_copy.DEFAULT_ONLY:
            self.assertIn(group, base)
        shared = strings({g: v for g, v in base.items() if g not in email_copy.DEFAULT_ONLY})
        for code in locales.others(locales.DEFAULT):
            with self.subTest(locale=code):
                theirs = strings(email_copy.COPY[code])
                self.assertEqual(sorted(set(shared) - set(theirs)), [], f"config/email/{code}.json lacks keys")
                self.assertEqual(sorted(set(theirs) - set(shared)), [], f"config/email/{code}.json has extra keys")

    def test_every_key_has_the_english_placeholders(self):
        base = strings(email_copy.COPY[locales.DEFAULT])
        for code in locales.others(locales.DEFAULT):
            for path, text in strings(email_copy.COPY[code]).items():
                with self.subTest(locale=code, key=path):
                    english = set(PLACEHOLDER.findall(base[path]))
                    theirs = set(PLACEHOLDER.findall(text))
                    self.assertEqual(theirs - english, set(), "a placeholder the renderer does not fill")
                    self.assertLessEqual(english - theirs, PLURAL_HELPERS, "a dropped placeholder")

    def test_no_string_is_empty(self):
        for code in locales.LOCALES:
            for path, text in strings(email_copy.COPY[code]).items():
                self.assertTrue(text.strip(), f"{code}: {path}")

    def test_no_source_file_holds_non_english_copy(self):
        for path in sorted((ROOT / "publish").glob("*.py")):
            for name, text in string_literals(path):
                if name in NON_COPY_LITERALS:
                    continue
                with self.subTest(file=path.name, literal=text[:40]):
                    self.assertIsNone(OTHER_SCRIPT.search(text), "move it to config/email/<code>.json")
        for path in (ROOT / "api" / "subscribe.js", ROOT / "lib" / "email-copy.js"):
            self.assertEqual(OTHER_SCRIPT.findall(path.read_text(encoding="utf-8")), [], path.name)

    def test_only_the_default_language_has_a_us_morning_edition(self):
        # The us_morning group is DEFAULT_ONLY because of this.
        self.assertEqual({locale for locale, slot in email_editions.editions() if slot == "us"}, {locales.DEFAULT})


if __name__ == "__main__":
    unittest.main()
