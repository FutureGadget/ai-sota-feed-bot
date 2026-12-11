"""The story store and the JS share link must agree on a story's sid.

pipeline/story_store.py names /story/<sid> pages; lib/story-sid.js names the
feed's /s/<sid> share links and finds the page to redirect to. A disagreement
sends every shared story to the generic card.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

from story_store import story_sid  # noqa: E402

URLS = [
    "https://openai.com/index/introducing-gpt-5/",
    "https://openai.com/index/introducing-gpt-5",
    "  https://example.com/padded  ",
    "https://github.com/anthropics/claude-code/releases/tag/v2.1.0",
    "https://arxiv.org/abs/2512.01234v2",
    "https://youtu.be/dQw4w9WgXcQ",
    "https://example.com/%E2%80%94encoded?q=1&b=%20",
    "https://例え.jp/記事/一",
    "/",
    "",
]


class StorySidParityTest(unittest.TestCase):
    def test_js_and_python_give_the_same_sid(self) -> None:
        script = (
            "import { storySid } from './lib/story-sid.js';"
            "const urls = JSON.parse(process.argv[1]);"
            "console.log(JSON.stringify(urls.map(storySid)));"
        )
        out = subprocess.run(
            ["node", "--input-type=module", "-e", script, json.dumps(URLS)],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        self.assertEqual(json.loads(out), [story_sid(url) for url in URLS])


if __name__ == "__main__":
    unittest.main()
