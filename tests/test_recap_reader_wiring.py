"""What the recap agent sees: daily and weekly bundles in the reader order.

Every test runs a real bundle builder over a temp tree and reads the bundle it
wrote. The fixture is a labelled launch (changed, core), a newer labelled Show
HN post the judge scored higher (new, core), and a newest post with no labels.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "pipeline", ROOT / "tests"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import deck_reader  # noqa: E402
from test_deck_bundle_plumbing import BundleCase  # noqa: E402

LAUNCH_URL = "https://openai.com/index/gpt-6-2"
HN_URL = "https://a.example/show"
NEWEST_URL = "https://b.example/unlabelled"


def story(url, title, source, published):
    return {"id": url, "url": url, "title": title, "source": source, "type": "news", "published": published,
            "summary": f"{title}. An evaluation write-up."}


def labels(job):
    return {"job": job, "distance": "core", "measured": 0.2, "actionable": 0.7, "rubric": "reader-v1"}


class RecapReaderCase(BundleCase):
    def scenario(self):
        day = self.s["pub_in_window"][:10]
        rows = [
            story(LAUNCH_URL, "Introducing GPT-6.2 Astra", "openai_blog", f"{day}T09:00:00Z"),
            story(HN_URL, "Show HN: a tiny agent harness", "hackernews_ai", f"{day}T12:00:00Z"),
            story(NEWEST_URL, "A harness note", "simon_willison", f"{day}T15:00:00Z"),
        ]
        self.add_run(self.s["run_late_in_window"], rows)
        scores = {LAUNCH_URL: 0.7, HN_URL: 0.99, NEWEST_URL: 0.8}
        (self.processed / "classified.json").write_text(json.dumps({"items": [
            {"id": url, "url": url, "judge_score": score, "judge_verdict": "keep"} for url, score in scores.items()
        ]}))
        pool = self.root / "data" / "quality" / "pool"
        pool.mkdir(parents=True)
        (pool / f"{day}.json").write_text(json.dumps({"date": day, "items": {
            LAUNCH_URL: {"url": LAUNCH_URL, "reader": labels("changed"), "first_seen_run": f"{day}T10:00:00+00:00"},
            HN_URL: {"url": HN_URL, "reader": labels("new"), "first_seen_run": f"{day}T13:00:00+00:00"},
        }}))

    def build_bundle(self):
        with patch.object(self.common, "ROOT", self.root):
            return self.run_builder()


class RecapReaderMixin:
    def test_a_changed_launch_leads_a_newer_higher_judge_score_new_post_and_unlabelled_comes_last(self):
        self.scenario()
        bundle = self.build_bundle()
        self.assertEqual([a["url"] for a in bundle["articles"]], [LAUNCH_URL, HN_URL, NEWEST_URL])
        by_url = {a["url"]: a for a in bundle["articles"]}
        self.assertEqual(by_url[LAUNCH_URL]["reader"]["job"], "changed")
        self.assertGreater(by_url[LAUNCH_URL]["reader_score"], by_url[HN_URL]["reader_score"])
        self.assertNotIn("reader", by_url[NEWEST_URL])
        # The Show HN post scores under the must-consider minimum, so only the launch is listed.
        self.assertEqual([p["url"] for p in bundle["must_consider"]], [LAUNCH_URL])
        self.assertEqual(bundle["must_consider"][0]["reasons"][:2], ["changed", "close to agent work"])

    def test_the_importance_packet_is_gone(self):
        self.scenario()
        bundle = self.build_bundle()
        self.assertNotIn("importance", bundle)
        self.assertFalse(any("importance" in a for a in bundle["articles"]))
        self.assertEqual(bundle["reader_order"]["labelled"], 2)
        self.assertEqual(bundle["reader_order"]["errors"], [])

    def test_a_pool_failure_still_yields_a_bundle_newest_first(self):
        self.scenario()
        with patch.object(deck_reader.judged_pool, "load_pool_days", side_effect=RuntimeError("pool down")):
            bundle = self.build_bundle()
        self.assertEqual([a["url"] for a in bundle["articles"]], [NEWEST_URL, HN_URL, LAUNCH_URL])
        self.assertEqual(bundle["must_consider"], [])
        self.assertIn("pool down", " ".join(bundle["reader_order"]["errors"]))


class DailyReaderTest(RecapReaderMixin, RecapReaderCase, unittest.TestCase):
    kind = "daily"


class WeeklyReaderTest(RecapReaderMixin, RecapReaderCase, unittest.TestCase):
    kind = "weekly"


if __name__ == "__main__":
    unittest.main()
