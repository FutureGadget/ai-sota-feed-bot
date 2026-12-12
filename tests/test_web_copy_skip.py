"""public/web/ gets no second copy of the share images.

`scripts/build_site.py` stages `web/og/` at `/og/`, the only address pages use
for share images. Copying it into `public/web/og/` as well added about 1,500
files that nothing requested, against the Workers Free cap of 20,000 files per
deploy.

Run by `python -m unittest discover` in CI, so this file must not import pytest.
"""
from __future__ import annotations

import importlib.util
import re
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_build_site():
    spec = importlib.util.spec_from_file_location("build_site", ROOT / "scripts" / "build_site.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WebCopySkipTest(unittest.TestCase):
    def test_skips_top_level_og_and_lab_artifacts_only(self):
        build_site = load_build_site()
        with tempfile.TemporaryDirectory() as tmp:
            web = Path(tmp) / "web"
            for rel in ("og/daily-1.png", "lab-artifacts/a.html", "story/x.html", "ko/og/keep.png", "mascot/m.js"):
                (web / rel).parent.mkdir(parents=True, exist_ok=True)
                (web / rel).write_text("x", encoding="utf-8")
            out = Path(tmp) / "public" / "web"
            shutil.copytree(web, out, ignore=build_site.web_copy_ignore(web))
            self.assertFalse((out / "og").exists())
            self.assertFalse((out / "lab-artifacts").exists())
            self.assertTrue((out / "story" / "x.html").exists())
            self.assertTrue((out / "ko" / "og" / "keep.png").exists())
            self.assertTrue((out / "mascot" / "m.js").exists())

    def test_og_is_still_staged_at_the_site_root(self):
        build_site = load_build_site()
        self.assertIn("og", build_site.ROOT_ASSET_DIRS)

    def test_no_page_or_worker_points_at_web_og(self):
        hits = []
        for base in ("web", "worker/src", "pipeline"):
            for path in (ROOT / base).rglob("*"):
                if path.suffix not in {".html", ".js", ".mjs", ".py", ".json", ".xml"} or not path.is_file():
                    continue
                if re.search(r"/web/og/", path.read_text(encoding="utf-8", errors="ignore")):
                    hits.append(str(path.relative_to(ROOT)))
        self.assertEqual(hits, [], "these files request /web/og/, which is no longer deployed")


if __name__ == "__main__":
    unittest.main()
