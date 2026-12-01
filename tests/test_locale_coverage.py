"""Every language in config/locales.json has every piece of copy the site and
email need. Adding a language without one fails here, naming what is missing,
instead of silently falling back to English on a live page."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "publish"))
sys.path.insert(0, str(ROOT))

import community  # noqa: E402
import locales  # noqa: E402
import publish_email  # noqa: E402
import render_static_pages  # noqa: E402

COPY_TABLES = {
    "pipeline/render_static_pages.py RECAP_COPY": render_static_pages.RECAP_COPY,
    "pipeline/render_static_pages.py FOOTER_COPY": render_static_pages.FOOTER_COPY,
    "pipeline/community.py COPY": community.COPY,
    "publish/publish_email.py EMAIL_COPY": publish_email.EMAIL_COPY,
}


class LocaleCoverageTest(unittest.TestCase):
    def test_every_copy_table_has_every_language(self):
        for name, table in COPY_TABLES.items():
            for code in locales.LOCALES:
                with self.subTest(table=name, locale=code):
                    self.assertIn(code, table, f"add a {code!r} entry to {name}")

    def test_dict_copy_has_the_default_language_keys(self):
        # Korean and Russian may add keys English lacks (en_suffix), never drop one.
        for name, table in COPY_TABLES.items():
            base = table[locales.DEFAULT]
            if not isinstance(base, dict):
                continue
            for code in locales.others(locales.DEFAULT):
                with self.subTest(table=name, locale=code):
                    missing = sorted(set(base) - set(table[code]))
                    # Email copy for the default language holds its own send-time links.
                    missing = [k for k in missing if not k.startswith("switch_time_")]
                    self.assertEqual(missing, [], f"{name}[{code!r}] lacks keys")

    def test_every_localized_language_has_ui_text_and_a_translation_guide(self):
        for code in locales.LOCALES:
            with self.subTest(locale=code):
                self.assertTrue((ROOT / "config" / "ui" / f"{code}.json").is_file())
        for code in locales.others(locales.DEFAULT):
            with self.subTest(locale=code):
                self.assertTrue((ROOT / "config" / "translation" / f"{code}.md").is_file())

    def test_every_localized_language_has_worker_routes(self):
        worker = (ROOT / "worker" / "src" / "index.js").read_text(encoding="utf-8")
        for code in locales.others(locales.DEFAULT):
            prefix = locales.get(code).path_prefix.strip("/")
            with self.subTest(locale=code):
                self.assertIn(f"'/web/{prefix}/index.html'", worker)
                self.assertIn(f"/web/{prefix}/daily/", worker)


if __name__ == "__main__":
    unittest.main()

    def test_only_the_default_language_has_an_email_segment(self):
        # Other editions are topic pairs inside the default segment (decision
        # log 2026-12-01); a segment of their own would win over the topics.
        for code in locales.LOCALES:
            names = locales.get(code).email.get("segment_env")
            if code == locales.DEFAULT:
                self.assertTrue(names)
            else:
                self.assertFalse(names, code)
                self.assertTrue(locales.get(code).email.get("topic_env"), code)

