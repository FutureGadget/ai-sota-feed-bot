"""data/community/index.json lists exactly the community posts that get a page.

pipeline/community.py writes the index from the posts validate() accepts;
lib/editorial-catalog.js reads only that index. A post the catalog lists without
a page sends the Desk to a 404; a published post it drops never shows as new.
"""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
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


@contextmanager
def data_root(data_dir: Path):
    kinds = {kind: {**spec, "recap_dir": data_dir / kind} for kind, spec in community.KINDS.items()}
    with mock.patch.object(community, "COMMUNITY_DIR", data_dir / "community"), mock.patch.object(community, "KINDS", kinds):
        yield


def thread(locale: str, title: str = "A thread") -> dict:
    return {
        "style": community.STYLES[locale],
        "board": "r/llmdigest",
        "title": title,
        "author": "u/agent",
        "body": ["First paragraph.", "Second paragraph."],
        "refs": [URL],
        "comments": [{"author": "u/reader", "body": "Nice.", "score": 3, "refs": [URL]}],
    }


class CommunityIndexTest(unittest.TestCase):
    def test_committed_index_lists_every_published_post_on_real_data(self) -> None:
        """Catches a stale committed index and a builder that drops or adds a post."""
        published = set()
        for kind in community.KINDS:
            for path in sorted((community.COMMUNITY_DIR / kind).glob("*.json")):
                post = json.loads(path.read_text(encoding="utf-8"))
                recap = community.load_recap(kind, path.stem)
                if not community.validate(post, recap, kind, path.stem) and community.thread_for(post, "en"):
                    published.add((kind, path.stem))
        self.assertTrue(published, "the repository has published community posts")
        committed = json.loads((community.COMMUNITY_DIR / "index.json").read_text(encoding="utf-8"))
        self.assertEqual({(r["kind"], r["edition"]) for r in committed}, published)
        self.assertEqual(committed, community.index_rows(community.iter_posts()))
        self.assertEqual(catalog_ids(ROOT / "data"), {f"community:{k}:{e}" for k, e in published})

    def test_a_post_that_fails_validation_is_absent_from_index_and_catalog(self) -> None:
        good = {"kind": "daily", "generated_at": "2026-12-01T22:00:00Z", "threads": {"en": thread("en"), "ko": thread("ko", "스레드")}}

        def broken(change):
            post = copy.deepcopy(good)
            change(post)
            return post

        variants = {
            "2026-12-01": good,
            "2026-12-02": broken(lambda p: p["threads"].pop("en")),
            "2026-12-03": broken(lambda p: p["threads"]["en"].update(refs=["https://elsewhere.example/"])),
            "2026-12-04": broken(lambda p: p["threads"]["en"].update(comments=[{"author": "u/a", "body": "x"}] * 15)),
            "2026-12-05": good,
        }
        with tempfile.TemporaryDirectory() as tmp, data_root(Path(tmp)):
            data = Path(tmp)
            (data / "community" / "daily").mkdir(parents=True)
            (data / "daily").mkdir()
            for edition, post in variants.items():
                (data / "community" / "daily" / f"{edition}.json").write_text(json.dumps({**post, "edition": edition}))
                if edition != "2026-12-05":
                    recap = {"date": edition, "title": "Recap", "categories": [{"articles": [{"url": URL}]}]}
                    (data / "daily" / f"{edition}.json").write_text(json.dumps(recap))
            community.write_index(community.iter_posts())
            rows = json.loads((data / "community" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(
                rows,
                [{"kind": "daily", "edition": "2026-12-01", "period": "2026-12-01", "generated_at": "2026-12-01T22:00:00Z"}],
                "only the valid post with a recap is listed",
            )
            self.assertEqual(catalog_ids(data), {"community:daily:2026-12-01"})

    def test_rewriting_an_unchanged_tree_changes_no_bytes(self) -> None:
        """Catches an index that depends on input order or the clock, which would
        dirty every routine and deploy checkout."""
        rows = community.iter_posts()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(community, "COMMUNITY_DIR", Path(tmp)):
            path = community.write_index(rows)
            first = path.read_bytes()
            mtime = path.stat().st_mtime_ns
            community.write_index(list(reversed(rows)))
            self.assertEqual(path.read_bytes(), first)
            self.assertEqual(path.stat().st_mtime_ns, mtime, "an unchanged index is not rewritten")
        self.assertEqual(first, (ROOT / "data" / "community" / "index.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
