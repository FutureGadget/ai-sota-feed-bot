"""What the recap agent sees: eligibility, late arrivals and the HN floor.

These tests run the real daily and weekly bundle builders over a small temp
tree of run snapshots and read the written bundle, so they assert the
articles an agent would be handed, not how the builders get there.
"""
from __future__ import annotations

import contextlib
import importlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import deck_bundle  # noqa: E402
import deck_candidates  # noqa: E402
import hn_signal  # noqa: E402


def load_builder(kind: str):
    scripts = ROOT / ".agents" / "skills" / f"{kind}-summary" / "scripts"
    names = (f"{kind}_common", f"build_{kind}_input")
    for name in names:
        sys.modules.pop(name, None)
    sys.path.insert(0, str(scripts))
    try:
        return importlib.import_module(names[1]), importlib.import_module(names[0])
    finally:
        sys.path.remove(str(scripts))


def item(source, slug, published, *, kind="news", role=None, title=None):
    return {
        "id": slug,
        "source": source,
        "title": title or f"Title {slug}",
        "url": f"https://example.com/{slug}",
        "summary": f"Summary of {slug}",
        "published": published,
        "type": kind,
        "source_role": role,
        "story_key": f"story|{slug}",
    }


SCENARIOS = {
    "daily": {
        "argv": ["--date", "2026-12-01", "--types", "news"],
        "bundle_id": "2026-12-01",
        "prev_id": "2026-11-30",
        "prev_generated": "2026-11-30T22:16:20+00:00",
        "now": datetime(2026, 12, 1, 22, 16, 22, tzinfo=timezone.utc),
        # (run_at, published) for each class of item
        "run_before_prev": "2026-11-30T20:00:00+00:00",
        "run_after_prev": "2026-11-30T23:30:00+00:00",
        "run_in_window": "2026-12-01T10:00:00+00:00",
        "run_late_in_window": "2026-12-01T20:00:00+00:00",
        "pub_in_window": "2026-12-01T09:00:00Z",
        "pub_old_hn": "2026-12-01T02:00:00Z",  # 20h before the build
        "pub_young_hn": "2026-12-01T17:00:00Z",  # 5h before the build
        "pub_late": "2026-11-30T22:40:00Z",  # after the previous bundle
        "pub_before_prev": "2026-11-30T10:00:00Z",
        "pub_too_old": "2026-11-26T10:00:00Z",
        "window": (date(2026, 12, 1), date(2026, 12, 1)),
    },
    "weekly": {
        "argv": ["--week", "2026-W49", "--types", "news"],
        "bundle_id": "2026-W49",
        "prev_id": "2026-W48",
        "prev_generated": "2026-11-27T21:08:33+00:00",
        "now": datetime(2026, 12, 4, 21, 8, 33, tzinfo=timezone.utc),
        "run_before_prev": "2026-11-27T10:00:00+00:00",
        "run_after_prev": "2026-11-28T10:00:00+00:00",
        "run_in_window": "2026-12-02T10:00:00+00:00",
        "run_late_in_window": "2026-12-04T20:00:00+00:00",
        "pub_in_window": "2026-12-02T09:00:00Z",
        "pub_old_hn": "2026-12-02T02:00:00Z",
        "pub_young_hn": "2026-12-04T17:00:00Z",
        "pub_late": "2026-11-28T09:00:00Z",
        "pub_before_prev": "2026-11-27T08:00:00Z",
        "pub_too_old": "2026-11-23T10:00:00Z",
        "window": (date(2026, 11, 30), date(2026, 12, 6)),
    },
}


class BundleCase:
    kind = ""

    def setUp(self):
        self.s = SCENARIOS[self.kind]
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.processed = self.root / "processed"
        self.recaps = self.root / self.kind
        (self.processed / "runs").mkdir(parents=True)
        (self.recaps / "input").mkdir(parents=True)
        self.runs = []
        self.hn_store = {"version": 1, "items": {}}
        self.build, self.common = load_builder(self.kind)
        self.prior_recap_urls = []

    def add_run(self, run_at, items):
        name = f"run{len(self.runs)}.json"
        (self.processed / "runs" / name).write_text(json.dumps({"run_at": run_at, "items": items}))
        self.runs.append({"run_at": run_at, "path": name})

    def add_hn_points(self, url, points):
        key = str(100 + len(self.hn_store["items"]))
        self.hn_store["items"][key] = {"url": url, "points": points, "comments": 0}

    def write_previous_bundle(self, generated_at=None, runs_through=None):
        generated_at = generated_at or self.s["prev_generated"]
        bundle = {"generated_at": generated_at, "articles": []}
        if runs_through:
            bundle["runs_through"] = runs_through
        (self.recaps / "input" / f"{self.s['prev_id']}.json").write_text(json.dumps(bundle))

    def write_prior_recap(self, urls, cards=()):
        if self.kind == "daily":
            name, ident = f"{self.s['prev_id']}.json", {"date": self.s["prev_id"]}
        else:
            name, ident = f"{self.s['prev_id']}.json", {"week": self.s["prev_id"]}
        recap = {**ident, "categories": [{"articles": [{"url": u} for u in urls] + list(cards)}]}
        (self.recaps / name).write_text(json.dumps(recap))

    def run_builder(self, *extra_argv, pool=False):
        (self.processed / "runs_index.json").write_text(json.dumps(self.runs))
        common, build = self.common, self.build
        upper = self.kind.upper()
        patches = [
            patch.object(common, "PROCESSED_DIR", self.processed),
            patch.object(common, "PROCESSED_RUNS_DIR", self.processed / "runs"),
            patch.object(common, "PROCESSED_RUNS_INDEX", self.processed / "runs_index.json"),
            patch.object(common, f"{upper}_DIR", self.recaps),
            patch.object(common, f"{upper}_INPUT_DIR", self.recaps / "input"),
            patch.object(build, f"{upper}_DIR", self.recaps),
            patch.object(build, f"{upper}_INPUT_DIR", self.recaps / "input"),
            patch.object(hn_signal, "load_store", return_value=self.hn_store),
            patch.object(build, "datetime", _fixed_datetime(self.s["now"])),
        ]
        if self.kind == "weekly":
            patches.append(patch.object(build, "ROOT", self.root))
        argv = [f"build_{self.kind}_input.py", *self.s["argv"], *extra_argv]
        if not pool:
            argv.append("--no-pool")
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(patch.object(sys, "argv", argv))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            build.main()
        return json.loads((self.recaps / "input" / f"{self.s['bundle_id']}.json").read_text())

    def urls(self, bundle):
        return {a["url"] for a in bundle["articles"]}


def _fixed_datetime(now):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    return FixedDatetime


class EligibilityByRoleMixin:
    def test_first_party_posts_typed_research_or_release_are_admitted(self):
        s = self.s
        self.add_run(
            s["run_in_window"],
            [
                item("huggingface_blog", "hf-adapters", s["pub_in_window"], kind="research", role="first_party"),
                item("anthropic_research", "anthropic-rust", s["pub_in_window"], kind="research", role="first_party"),
                item("semianalysis", "semi-release", s["pub_in_window"], kind="release", role="practitioner",
                     title="Version 2 of the cluster report"),
                item("openai_blog", "plain-news", s["pub_in_window"], role="first_party"),
            ],
        )
        urls = self.urls(self.run_builder())
        for slug in ("hf-adapters", "anthropic-rust", "semi-release", "plain-news"):
            self.assertIn(f"https://example.com/{slug}", urls)

    def test_papers_releases_videos_and_aggregators_stay_out_of_the_news_deck(self):
        s = self.s
        self.add_run(
            s["run_in_window"],
            [
                item("arxiv_cs_cl", "arxiv-paper", s["pub_in_window"], kind="paper", role="research"),
                item("arxiv_cs_ai", "arxiv-typed-research", s["pub_in_window"], kind="research", role="research"),
                item("openai_codex_releases", "codex-release", s["pub_in_window"], kind="release", role="release"),
                item("ai_native_dev", "a-video", s["pub_in_window"], kind="video", role="practitioner"),
                item("huggingface_daily_papers", "pwc", s["pub_in_window"], role="aggregator"),
                item("openai_blog", "kept", s["pub_in_window"], role="first_party"),
            ],
        )
        urls = self.urls(self.run_builder())
        self.assertEqual(urls, {"https://example.com/kept"})

    def test_types_all_still_admits_everything(self):
        s = self.s
        self.add_run(
            s["run_in_window"],
            [
                item("arxiv_cs_cl", "arxiv-paper", s["pub_in_window"], kind="paper", role="research"),
                item("ai_native_dev", "a-video", s["pub_in_window"], kind="video", role="practitioner"),
            ],
        )
        everything = self.run_builder("--types", "all")
        self.assertEqual(len(everything["articles"]), 2)


class LateArrivalMixin:
    def scenario(self):
        s = self.s
        self.write_previous_bundle()
        self.add_run(
            s["run_before_prev"],
            [item("openai_blog", "seen-before-prev", s["pub_before_prev"], role="first_party")],
        )
        self.add_run(
            s["run_after_prev"],
            [
                item("anthropic_newsroom", "late-arrival", s["pub_late"], role="first_party"),
                item("openai_blog", "late-but-recapped", s["pub_late"], role="first_party"),
                item("openai_blog", "too-old", s["pub_too_old"], role="first_party"),
                item("openai_blog", "seen-before-prev", s["pub_before_prev"], role="first_party"),
            ],
        )
        self.add_run(
            s["run_in_window"],
            [item("openai_blog", "in-window", s["pub_in_window"], role="first_party")],
        )
        self.write_prior_recap(["https://example.com/late-but-recapped"])

    def test_item_first_seen_after_the_previous_bundle_is_admitted(self):
        self.scenario()
        bundle = self.run_builder()
        urls = self.urls(bundle)
        self.assertIn("https://example.com/late-arrival", urls)
        self.assertIn("https://example.com/in-window", urls)
        self.assertEqual(bundle["late_arrivals"], 1)
        late = [a for a in bundle["articles"] if a.get("late_arrival")]
        self.assertEqual([a["url"] for a in late], ["https://example.com/late-arrival"])

    def test_already_recapped_seen_before_and_too_old_items_stay_out(self):
        self.scenario()
        urls = self.urls(self.run_builder())
        self.assertNotIn("https://example.com/late-but-recapped", urls)
        self.assertNotIn("https://example.com/seen-before-prev", urls)
        self.assertNotIn("https://example.com/too-old", urls)

    def test_a_run_still_in_flight_when_the_previous_bundle_was_built_counts_as_late(self):
        # The hourly run stamps run_at when it starts and reaches the checkout
        # minutes later, so the previous bundle never read this run.
        s = self.s
        built = datetime.fromisoformat(s["prev_generated"])
        in_flight = (built - timedelta(minutes=8)).isoformat()
        last_read = (built - timedelta(minutes=68)).isoformat()
        self.write_previous_bundle(runs_through=last_read)
        self.add_run(last_read, [item("openai_blog", "read-by-prev", s["pub_before_prev"], role="first_party")])
        self.add_run(
            in_flight,
            [
                item("anthropic_newsroom", "in-flight", s["pub_before_prev"], role="first_party"),
                item("openai_blog", "read-by-prev", s["pub_before_prev"], role="first_party"),
            ],
        )
        self.add_run(s["run_in_window"], [item("openai_blog", "in-window", s["pub_in_window"], role="first_party")])

        bundle = self.run_builder()

        self.assertEqual(self.urls(bundle), {"https://example.com/in-flight", "https://example.com/in-window"})
        self.assertEqual(bundle["late_arrival_cutoff"], last_read)

    def test_the_bundle_records_the_newest_run_it_read(self):
        self.scenario()
        self.add_run(self.s["run_late_in_window"], [])
        bundle = self.run_builder()
        self.assertEqual(bundle["runs_through"], self.s["run_late_in_window"])

    def test_an_article_a_recap_carried_under_another_url_stays_out(self):
        # One post, collected again under a second hostname after the recap
        # that carried it: same title, same publish time, new URL.
        s = self.s
        self.write_previous_bundle()
        again = item("github_blog", "moved-host", s["pub_late"], role="first_party", title="More agents, fewer blind spots")
        other = item("github_blog", "same-title-later", s["pub_in_window"], role="first_party", title="More agents, fewer blind spots")
        self.add_run(s["run_after_prev"], [again])
        self.add_run(s["run_in_window"], [other])
        self.write_prior_recap([], cards=[{
            "url": "https://old-host.example.com/moved-host", "title": "More agents,  fewer blind spots",
            "published": datetime.fromisoformat(s["pub_late"].replace("Z", "+00:00")).strftime("%a, %d %b %Y %H:%M:%S +0000"),
        }])

        urls = self.urls(self.run_builder())

        self.assertNotIn("https://example.com/moved-host", urls)
        self.assertIn("https://example.com/same-title-later", urls, "a later article that reuses a title is a new article")

    def test_without_a_previous_bundle_the_window_is_unchanged(self):
        self.scenario()
        (self.recaps / "input" / f"{self.s['prev_id']}.json").unlink()
        bundle = self.run_builder()
        self.assertEqual(self.urls(bundle), {"https://example.com/in-window"})
        self.assertEqual(bundle["late_arrivals"], 0)


class HnFloorMixin:
    def scenario(self):
        s = self.s
        rows = [
            item("hackernews_ai", "hn-old-low", s["pub_old_hn"], role="community"),
            item("hackernews_ai", "hn-old-high", s["pub_old_hn"], role="community"),
            item("hackernews_ai", "hn-young-low", s["pub_young_hn"], role="community"),
            item("hackernews_ai", "hn-no-read", s["pub_old_hn"], role="community"),
            item("openai_blog", "first-party", s["pub_old_hn"], role="first_party"),
        ]
        self.add_run(s["run_late_in_window"], rows)
        for slug, points in (("hn-old-low", 3), ("hn-old-high", 25), ("hn-young-low", 3)):
            self.add_hn_points(f"https://example.com/{slug}", points)

    def test_the_desk_hn_floor_decides_on_old_low_vote_hn(self):
        # Daily keeps the floor; weekly turned it off (config/decks.yaml desk_order).
        self.scenario()
        bundle = self.run_builder()
        urls = self.urls(bundle)
        floored = self.kind == "daily"
        self.assertEqual("https://example.com/hn-old-low" in urls, not floored)
        self.assertIn("https://example.com/hn-old-high", urls)
        self.assertIn("https://example.com/hn-young-low", urls)  # too young to judge
        self.assertIn("https://example.com/hn-no-read", urls)  # no stored read
        self.assertIn("https://example.com/first-party", urls)
        self.assertEqual(bundle["deck_filters"]["hn_floor"]["dropped"], 1 if floored else 0)
        points = {a["url"]: a.get("hn_points") for a in bundle["articles"]}
        self.assertEqual(points["https://example.com/hn-old-high"], 25)


class DailyEligibilityTest(EligibilityByRoleMixin, BundleCase, unittest.TestCase):
    kind = "daily"


class WeeklyEligibilityTest(EligibilityByRoleMixin, BundleCase, unittest.TestCase):
    kind = "weekly"


class DailyLateArrivalTest(LateArrivalMixin, BundleCase, unittest.TestCase):
    kind = "daily"


class WeeklyLateArrivalTest(LateArrivalMixin, BundleCase, unittest.TestCase):
    kind = "weekly"


class DailyHnFloorTest(HnFloorMixin, BundleCase, unittest.TestCase):
    kind = "daily"


class WeeklyHnFloorTest(HnFloorMixin, BundleCase, unittest.TestCase):
    kind = "weekly"


class PoolAdditionsTest(unittest.TestCase):
    DAY = date(2026, 12, 1)

    def candidates(self):
        def row(slug, source, role, kind="news"):
            return {
                "key": f"https://example.com/{slug}", "url": f"https://example.com/{slug}", "title": slug,
                "source": source, "source_role": role, "type": kind, "published": "2026-12-01T10:00:00Z",
                "judge_verdict": "keep", "judge_score": 0.8, "excerpt": "body",
            }

        return [
            row("hn-1", "hackernews_ai", "community"),
            row("hn-2", "hackernews_ai", "community"),
            row("blog-typed-research", "huggingface_blog", "first_party", kind="research"),
            row("search-hit", "search_cn_open_weight_labs", "search"),
        ]

    def test_shipped_config_adds_no_community_items(self):
        rows = self.candidates()
        with patch.object(deck_bundle.deck_candidates, "load_candidates", return_value=(rows, {"candidates": len(rows)})):
            items, diag = deck_bundle.pool_additions(
                "daily", self.DAY, self.DAY, types={"news"}, exclude_urls=set(), existing_urls=set()
            )
        self.assertEqual({i["source_role"] for i in items}, {"first_party", "search"})
        self.assertEqual(diag["excluded_by_role"], {"community": 2})

    def test_candidate_pool_admits_first_party_typed_research_but_not_papers(self):
        def row(slug, source, role, kind):
            return {"published": "2026-12-01T10:00:00Z", "type": kind, "source": source, "source_role": role,
                    "url": f"https://example.com/{slug}"}

        rows = {
            f"https://example.com/{slug}": row(slug, source, role, kind)
            for slug, source, role, kind in (
                ("hf", "huggingface_blog", "first_party", "research"),
                ("paper", "arxiv_cs_cl", "research", "paper"),
                ("release", "openai_codex_releases", "release", "release"),
            )
        }
        kept, rejects = deck_candidates.filter_rows(rows, self.DAY, self.DAY, types={"news"})
        self.assertEqual([r["url"] for r in kept], ["https://example.com/hf"])
        self.assertEqual(rejects["type"], 2)


if __name__ == "__main__":
    unittest.main()
