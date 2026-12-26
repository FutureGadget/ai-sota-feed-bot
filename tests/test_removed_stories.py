"""A story listed in config/removed_stories.json leaves the store and stays out."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import story_store  # noqa: E402

GONE = "https://github.com/copy/litellm"
KEPT = "https://github.com/real/project"


class RemovedStoriesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.removed = root / "removed.json"
        for name, path in {"PROCESSED_DIR": root / "processed", "BRIEF_DIR": root / "brief",
                           "STORE_DIR": root / "stories", "REMOVED_PATH": self.removed}.items():
            patcher = patch.object(story_store, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)
        story_store.BRIEF_DIR.mkdir()
        items = {url: {"url": url, "title": url, "admitted_at": "2026-12-25T01:00:00+00:00"} for url in (GONE, KEPT)}
        (story_store.BRIEF_DIR / "2026-12-25.json").write_text(json.dumps({"items": items}))

    def stored(self):
        return {rec["url"] for rec in story_store.load_store().values()}

    def test_a_published_story_is_removed_and_the_next_sync_does_not_bring_it_back(self):
        story_store.sync()
        self.assertEqual(self.stored(), {GONE, KEPT})
        self.removed.write_text(json.dumps({"removals": [{"urls": [GONE + "/"]}]}))
        self.assertEqual(self.stored(), {KEPT}, "pages rendered before the next sync leave it out")
        story_store.sync()
        self.assertEqual(self.stored(), {KEPT})
        self.assertEqual(set(story_store.load_index()), {story_store.story_sid(KEPT)})

    def test_the_feed_api_gets_the_list_from_the_editorial_artifact(self):
        import editorial

        self.removed.write_text(json.dumps({"removals": [{"urls": [GONE + "/"]}]}))
        with patch.object(editorial, "EDITORIAL_ARTIFACT", self.removed.with_name("editorial.json")):
            payload = json.loads(editorial.write_editorial_artifact().read_text())
        self.assertEqual(payload["removed_urls"], [GONE])


if __name__ == "__main__":
    unittest.main()
