"""The editorial catalog lists exactly the community posts that get an English page.

pipeline/community.py decides which posts publish; lib/editorial-catalog.js repeats
that rule in JavaScript. A post the catalog lists without a page sends the Desk to
a 404; a published post it drops never shows as new.
"""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import community  # noqa: E402

URL = "https://example.com/story"


def catalog_ids(data_dir: Path) -> set[str]:
    script = (
        "import { buildEditorialCatalog } from './lib/editorial-catalog.js';"
        f"console.log(JSON.stringify(buildEditorialCatalog({json.dumps(str(data_dir))}).map((i) => i.id)));"
    )
    out = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True)
    return {i for i in json.loads(out.stdout) if i.startswith("community:")}


def published_ids(data_dir: Path) -> set[str]:
    kinds = {
        kind: {**spec, "recap_dir": data_dir / kind} for kind, spec in community.KINDS.items()
    }
    with mock.patch.object(community, "COMMUNITY_DIR", data_dir / "community"), mock.patch.object(community, "KINDS", kinds):
        rows = community.iter_posts()
    return {f"community:{r['kind']}:{r['edition']}" for r in rows if community.thread_for(r["post"], "en")}


def thread(locale: str, title: str = "A thread") -> dict:
    return {
        "style": community.STYLES[locale],
        "board": "r/llmdigest",
        "title": title,
        "author": "u/agent",
        "body": ["First paragraph.", "Second paragraph."],
        "refs": [URL],
        "comments": [{"author": "u/reader", "body": "Nice.", "score": 3, "refs": [URL], "replies": [{"author": "u/op", "body": "Thanks."}]}],
    }


class CommunityCatalogParityTest(unittest.TestCase):
    def test_real_data_lists_every_published_post(self) -> None:
        expected = published_ids(ROOT / "data")
        self.assertTrue(expected, "the repository has published community posts")
        self.assertEqual(catalog_ids(ROOT / "data"), expected)

    def test_each_publish_rule_drops_the_post_from_both(self) -> None:
        good = {"kind": "daily", "generated_at": "2026-12-01T22:00:00Z", "threads": {"en": thread("en"), "ko": thread("ko", "스레드")}}

        def broken(change):
            post = copy.deepcopy(good)
            change(post)
            return post

        too_deep = {"author": "u/a", "body": "x", "replies": [{"author": "u/b", "body": "y", "replies": [{"author": "u/c", "body": "z"}]}]}
        variants = {
            "2026-12-01": good,
            "2026-12-02": broken(lambda p: p["threads"].pop("en")),
            "2026-12-03": broken(lambda p: p["threads"]["ko"].update(title="가" * 46)),
            "2026-12-04": broken(lambda p: p["threads"]["en"].update(refs=["https://elsewhere.example/"])),
            "2026-12-05": broken(lambda p: p["threads"]["en"].update(comments=[{"author": "u/a", "body": "x"}] * 15)),
            "2026-12-06": broken(lambda p: p["threads"]["en"].update(comments=[too_deep])),
            "2026-12-07": broken(lambda p: p["threads"].update(xx=thread("en"))),
            "2026-12-08": broken(lambda p: p.update(kind="weekly")),
            "2026-12-09": broken(lambda p: p["threads"]["en"].update(body=["x" * 2401])),
            "2026-12-10": broken(lambda p: p["threads"]["en"].update(refs=[])),
            "2026-12-11": broken(lambda p: p["threads"]["en"]["comments"][0].update(score="3")),
            "2026-12-12": good,
        }
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            (data / "community" / "daily").mkdir(parents=True)
            (data / "daily").mkdir()
            for edition, post in variants.items():
                post = {**post, "edition": edition}
                (data / "community" / "daily" / f"{edition}.json").write_text(json.dumps(post))
                if edition != "2026-12-12":
                    recap = {"date": edition, "title": "Recap", "categories": [{"articles": [{"url": URL}]}]}
                    (data / "daily" / f"{edition}.json").write_text(json.dumps(recap))
            expected = published_ids(data)
            self.assertEqual(expected, {"community:daily:2026-12-01"}, "the fixture breaks one rule per post")
            self.assertEqual(catalog_ids(data), expected)


if __name__ == "__main__":
    unittest.main()
