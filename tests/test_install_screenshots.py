"""The install dialog screenshots each web app manifest lists (Chrome on Android).

Chrome's criteria: https://web.dev/articles/add-manifest ("screenshots").
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import locales, og_cards, render_home

ROOT = render_home.ROOT


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def committed_shots(code: str) -> list[dict]:
    return json.loads(render_home.manifest_path(code).read_text(encoding="utf-8"))["screenshots"]


def shot_file(shot: dict) -> Path:
    return render_home.WEB_DIR / shot["src"].split("?", 1)[0].lstrip("/")


class ManifestScreenshotsTest(unittest.TestCase):
    def test_each_language_lists_one_screenshot_per_registry_row_from_its_file(self) -> None:
        for code in locales.LOCALES:
            with self.subTest(code=code):
                shots = committed_shots(code)
                self.assertEqual(len(shots), len(render_home.MANIFEST_SCREENSHOTS))
                for shot, (stem, key) in zip(shots, render_home.MANIFEST_SCREENSHOTS):
                    path = shot_file(shot)
                    self.assertEqual(path, render_home.screenshot_path(stem, code))
                    self.assertTrue(path.is_file(), path)
                    version = shot["src"].split("?v=", 1)[1]
                    self.assertEqual(version, hashlib.sha256(path.read_bytes()).hexdigest()[:8])
                    self.assertEqual(shot["label"], locales.ui(code)[key])
                    self.assertEqual(shot["type"], "image/png")

    @unittest.skipUnless(og_cards.HAVE_PIL, "Pillow not installed")
    def test_sizes_is_the_files_real_pixel_size(self) -> None:
        from PIL import Image

        for code in locales.LOCALES:
            for shot in committed_shots(code):
                with Image.open(shot_file(shot)) as image:
                    self.assertEqual(shot["sizes"], f"{image.width}x{image.height}", shot["src"])
                    self.assertEqual(image.format, "PNG")

    def test_every_set_meets_chromes_install_dialog_criteria(self) -> None:
        for code in locales.LOCALES:
            with self.subTest(code=code):
                shots = committed_shots(code)
                self.assertLessEqual(len(shots), 5)
                ratios = set()
                for shot in shots:
                    self.assertEqual(shot["form_factor"], "narrow")
                    width, height = map(int, shot["sizes"].split("x"))
                    for side in (width, height):
                        self.assertGreaterEqual(side, 320)
                        self.assertLessEqual(side, 3840)
                    self.assertLessEqual(max(width, height), 2.3 * min(width, height))
                    ratios.add(round(width / height, 4))
                self.assertEqual(len(ratios), 1, f"{code} screenshots differ in aspect ratio")

    def test_labels_are_translated(self) -> None:
        english = [shot["label"] for shot in committed_shots(locales.DEFAULT)]
        self.assertTrue(all(label.strip() for label in english))
        for code in locales.others(locales.DEFAULT):
            for label, en_label in zip((shot["label"] for shot in committed_shots(code)), english):
                self.assertTrue(label.strip())
                self.assertNotEqual(label, en_label, f"{code} label is untranslated")

    def test_a_redrawn_screenshot_makes_the_manifest_stale(self) -> None:
        path = render_home.screenshot_path("push", "ko")
        original = path.read_bytes()
        self.assertNotIn(render_home.manifest_path("ko"), render_home.stale_pages())
        try:
            path.write_bytes(original + b"\0")
            self.assertIn(render_home.manifest_path("ko"), render_home.stale_pages())
        finally:
            path.write_bytes(original)

    def test_a_missing_screenshot_names_the_script_to_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(render_home, "SCREENSHOT_DIR", Path(tmp)):
            with self.assertRaisesRegex(FileNotFoundError, r"home-ko\.png.*make_install_screenshots\.py"):
                render_home.manifest("ko")

    def test_the_deploy_stages_the_screenshots_at_the_site_root(self) -> None:
        self.assertIn("install", load_script("build_site").ROOT_ASSET_DIRS)


@unittest.skipUnless(og_cards.fonts_available(), "Pillow or the vendored fonts are missing")
class DrawScreenshotsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.script = load_script("make_install_screenshots")

    def test_every_language_draws_both_images_in_real_fonts(self) -> None:
        for code in locales.LOCALES:
            if code == "zh-tw" and not og_cards.zh_font_available():
                continue  # the script refuses; see the next test for that path
            for stem, _ in render_home.MANIFEST_SCREENSHOTS:
                with self.subTest(code=code, stem=stem):
                    self.assertEqual(self.script.draw(stem, code).size, (1080, 1920))

    def test_a_missing_font_stops_the_script_instead_of_drawing_boxes(self) -> None:
        with mock.patch.object(og_cards, "DISPLAY_FONT", ROOT / "no-such-font.ttf"):
            with self.assertRaisesRegex(SystemExit, "no font"):
                self.script.draw("home", "en")
        with self.assertRaisesRegex(SystemExit, "no glyph"):
            self.script.font("display", 40, "LLM ☃")


if __name__ == "__main__":
    unittest.main()
