"""The subscribe page exists in every reader language, and its sample Brief
is that language's newest fresh daily recap."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import locales  # noqa: E402
import recap_i18n  # noqa: E402
import render_home  # noqa: E402


class SubscribePageTest(unittest.TestCase):
    def test_each_language_has_its_own_subscribe_page(self) -> None:
        for code in locales.LOCALES:
            with self.subTest(code=code):
                html = render_home.output_path(code, "subscribe").read_text(encoding="utf-8")
                ui = locales.ui(code)
                self.assertIn(f'<html lang="{code}"', html)
                self.assertIn(f"<title>{ui['subscribe.metaTitle']}</title>", html)
                self.assertIn(f'<link rel="canonical" href="{render_home.page_url(code, "subscribe")}" />', html)
                self.assertIn(f'"locale": "{code}"', html)
                query = "" if code == locales.DEFAULT else f"?locale={code}"
                self.assertIn(f"fetch('/api/daily{query}'", html)
                for other in locales.others(code):
                    self.assertIn(f'href="{render_home.page_path(other, "subscribe")}"', html)

    def test_localized_pages_link_their_own_subscribe_page(self) -> None:
        for code in locales.others(locales.DEFAULT):
            with self.subTest(code=code):
                home = render_home.output_path(code).read_text(encoding="utf-8")
                self.assertIn(f'href="/{code}/subscribe"', home)
                self.assertNotIn("/subscribe?lang=", home)

    def test_the_worker_routes_every_localized_subscribe_page(self) -> None:
        worker = (ROOT / "worker" / "src" / "index.js").read_text(encoding="utf-8")
        route = next(line for line in worker.splitlines() if "\\/subscribe\\/?$/, (m)" in line)
        for code in locales.others(locales.DEFAULT):
            self.assertIn(code, route)


class LatestRecapTest(unittest.TestCase):
    def test_latest_is_written_only_for_a_fresh_translation_of_the_newest_day(self) -> None:
        with TemporaryDirectory() as tmp:
            i18n = Path(tmp)
            fresh = {"date": "2026-11-30", "highlights": ["번역"]}

            def localized(kind, ident, locale):
                return fresh if (ident, locale) == ("2026-11-30", "ko") else None

            with mock.patch.object(recap_i18n, "I18N_DIR", i18n), \
                 mock.patch.object(recap_i18n, "load_localized", side_effect=localized), \
                 mock.patch.object(recap_i18n.render, "load_json", return_value={"date": "2026-11-30"}):
                stale = recap_i18n.latest_path("ru")
                stale.parent.mkdir(parents=True)
                stale.write_text("{}", encoding="utf-8")
                changed = recap_i18n.write_latest()
                self.assertIn(recap_i18n.latest_path("ko"), changed)
                self.assertEqual(json.loads(recap_i18n.latest_path("ko").read_text(encoding="utf-8")), fresh)
                self.assertFalse(stale.exists(), "an older Russian day is removed, not served")
                self.assertEqual(recap_i18n.write_latest(), [], "an unchanged run writes nothing")


if __name__ == "__main__":
    unittest.main()
