"""Outside pickup for Brief cards: the URL parsers, the throttled reads, the join and the rescore."""
from __future__ import annotations

import dataclasses
import json
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import reader_rank  # noqa: E402
import traction  # noqa: E402

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
CFG = reader_rank.load_config()
LABELS = {"job": "new", "distance": "core", "measured": 0.9, "actionable": 0.6}
REPO = "https://github.com/someone/tool"
PAPER = "http://arxiv.org/abs/2612.05071v1"


class FakeFetch:
    """A signal read that records its calls and answers from a table; an Exception value is raised."""

    def __init__(self, answers: dict[str, object] | None = None):
        self.answers = answers or {}
        self.calls: list[str] = []

    def __call__(self, key: str):
        self.calls.append(key)
        answer = self.answers.get(key)
        if isinstance(answer, Exception):
            raise answer
        return answer


def signals(stars: FakeFetch, upvotes: FakeFetch) -> tuple[traction.Signal, ...]:
    by_field = {signal.field: signal for signal in traction.SIGNALS}
    return (
        dataclasses.replace(by_field["github_stars"], fetch=stars),
        dataclasses.replace(by_field["hf_upvotes"], fetch=upvotes),
    )


def ago(hours: float) -> str:
    return (NOW - timedelta(hours=hours)).isoformat()


class UrlTest(unittest.TestCase):
    def test_a_repository_url_names_owner_and_repo(self):
        for url in (REPO, f"{REPO}/", f"{REPO}/tree/main/docs", "https://www.github.com/someone/tool.git", f"{REPO}#readme"):
            with self.subTest(url=url):
                self.assertEqual(traction.github_repo(url), "someone/tool")

    def test_github_pages_that_are_not_a_repository_are_rejected(self):
        for url in (
            "https://github.com/someone",
            "https://github.com/topics/agents",
            "https://github.com/orgs/anthropics/repositories",
            "https://github.com/sponsors/someone",
            "https://github.com/features/copilot",
            "https://github.com/marketplace/actions/x",
            "https://github.com/collections/ml",
            "https://github.com/trending/python",
            "https://github.com/about/careers",
            "https://github.com/settings/profile",
            "https://gist.github.com/someone/abc123",
            "https://notgithub.com/someone/tool",
            "",
        ):
            with self.subTest(url=url):
                self.assertIsNone(traction.github_repo(url))

    def test_an_arxiv_abstract_or_pdf_url_names_the_paper_without_its_version(self):
        for url in (PAPER, "https://arxiv.org/abs/2612.05071", "https://arxiv.org/pdf/2612.05071v3", "https://arxiv.org/pdf/2612.05071v2.pdf", "https://arxiv.org/abs/2401.1234"):
            with self.subTest(url=url):
                self.assertIn(traction.arxiv_id(url), {"2612.05071", "2401.1234"})

    def test_other_arxiv_pages_and_hosts_are_rejected(self):
        for url in ("https://arxiv.org/list/cs.AI/recent", "https://arxiv.org/abs/cs/0101001", "https://arxiv.org.evil.com/abs/2612.05071", "https://huggingface.co/papers/2612.05071"):
            with self.subTest(url=url):
                self.assertIsNone(traction.arxiv_id(url))


class RefreshTest(unittest.TestCase):
    def setUp(self):
        self.stars = FakeFetch({"someone/tool": 894, "other/thing": 3})
        self.upvotes = FakeFetch({"2612.05071": 37})
        self.signals = signals(self.stars, self.upvotes)

    def refresh(self, store: dict, urls: list[str], **kwargs) -> dict:
        return traction.refresh(store, urls, NOW, signals=self.signals, **kwargs)

    def test_each_url_is_read_by_the_signal_that_applies_to_it(self):
        store = {"version": 1, "items": {}}
        stats = self.refresh(store, [REPO, PAPER, "https://example.com/post", f"{REPO}/"])
        self.assertEqual(store["items"], {
            REPO: {"github_stars": 894, "checked_at": NOW.isoformat()},
            PAPER: {"hf_upvotes": 37, "checked_at": NOW.isoformat()},
        })
        self.assertEqual((self.stars.calls, self.upvotes.calls), (["someone/tool"], ["2612.05071"]))
        self.assertEqual(stats, {"due": 2, "read": 2, "failed": 0, "stored": 2})

    def test_a_read_younger_than_the_refresh_interval_is_not_repeated(self):
        store = {"version": 1, "items": {
            REPO: {"github_stars": 10, "checked_at": ago(traction.REFRESH_HOURS - 0.1)},
            PAPER: {"checked_at": ago(traction.REFRESH_HOURS)},
        }}
        stats = self.refresh(store, [REPO, PAPER])
        self.assertEqual(self.stars.calls, [])
        self.assertEqual(self.upvotes.calls, ["2612.05071"])
        self.assertEqual(store["items"][REPO]["github_stars"], 10)
        self.assertEqual(stats["due"], 1)

    def test_a_paper_with_no_hugging_face_page_is_a_read_of_nothing(self):
        self.upvotes.answers = {}
        store = {"version": 1, "items": {}}
        self.refresh(store, [PAPER])
        self.assertEqual(store["items"][PAPER], {"checked_at": NOW.isoformat()})
        self.upvotes.calls.clear()
        self.refresh(store, [PAPER])
        self.assertEqual(self.upvotes.calls, [], "nothing known is not asked again within the interval")

    def test_a_failed_read_leaves_the_entry_for_the_next_run_and_the_rest_continue(self):
        old = {"github_stars": 12, "checked_at": ago(5)}
        self.stars.answers["someone/tool"] = urllib.error.HTTPError(REPO, 403, "rate limited", {}, None)
        store = {"version": 1, "items": {REPO: dict(old)}}
        stats = self.refresh(store, [REPO, PAPER, "https://github.com/other/thing"])
        self.assertEqual(store["items"][REPO], old)
        self.assertEqual(store["items"][PAPER]["hf_upvotes"], 37)
        self.assertEqual(store["items"]["https://github.com/other/thing"]["github_stars"], 3)
        self.assertEqual((stats["read"], stats["failed"]), (2, 1))

    def test_the_request_cap_takes_the_oldest_reads_first(self):
        urls = [f"https://github.com/someone/r{n}" for n in range(5)]
        store = {"version": 1, "items": {url: {"checked_at": ago(4 + n)} for n, url in enumerate(urls)}}
        store["items"].pop(urls[2])
        stats = self.refresh(store, urls, max_requests=3)
        self.assertEqual(self.stars.calls, ["someone/r2", "someone/r4", "someone/r3"])
        self.assertEqual((stats["due"], stats["read"]), (5, 3))

    def test_entries_read_more_than_ten_days_ago_are_dropped(self):
        store = {"version": 1, "items": {
            "https://github.com/a/old": {"github_stars": 5, "checked_at": ago(24 * traction.KEEP_DAYS + 1)},
            "https://github.com/a/kept": {"github_stars": 5, "checked_at": ago(24 * traction.KEEP_DAYS - 1)},
        }}
        stats = self.refresh(store, [])
        self.assertEqual(list(store["items"]), ["https://github.com/a/kept"])
        self.assertEqual(stats["stored"], 1)


class FetchTest(unittest.TestCase):
    def test_a_404_is_nothing_known_and_any_other_http_error_is_a_failure(self):
        missing = urllib.error.HTTPError("u", 404, "not found", {}, None)
        with patch.object(traction.urllib.request, "urlopen", side_effect=missing):
            self.assertIsNone(traction.fetch_hf_upvotes("2612.05071"))
        for code in (403, 500, 503):
            with self.subTest(code=code), patch.object(
                traction.urllib.request, "urlopen", side_effect=urllib.error.HTTPError("u", code, "x", {}, None)
            ), self.assertRaises(urllib.error.HTTPError):
                traction.fetch_github_stars("someone/tool")


class CardTractionTest(unittest.TestCase):
    def test_a_card_takes_every_known_count_and_hacker_news_points_by_url_from_any_source(self):
        store = {"items": {REPO: {"github_stars": 894, "checked_at": NOW.isoformat()}}}
        hn = {"items": {
            "4601": {"url": f"{REPO}/", "points": 152, "comments": 50},
            "4602": {"url": "https://example.com/unread"},
        }}
        card = {"url": REPO, "source": "skill_radar_launches"}
        self.assertEqual(traction.card_traction(card, store, hn), {"github_stars": 894, "hn_comments": 50, "hn_points": 152})
        self.assertEqual(traction.card_traction({"url": "https://example.com/unread"}, store, hn), {})

    def test_a_hacker_news_discussion_url_joins_by_its_id(self):
        hn = {"items": {"4601": {"url": "https://example.com/a", "points": 12, "comments": 1}}}
        card = {"url": "https://news.ycombinator.com/item?id=4601"}
        self.assertEqual(traction.card_traction(card, {"items": {}}, hn), {"hn_comments": 1, "hn_points": 12})


class StampTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.brief = self.root / "brief"
        self.brief.mkdir()
        self.today, self.yesterday = traction.ledger_days(NOW)

    def card(self, n: int, url: str, *, role: str = "community", vouch: float | None = None, **extra) -> dict:
        factor = reader_rank.vouch_factor({"source_role": role}, CFG) if vouch is None else vouch
        fields = reader_rank.card_fields(LABELS, 0.8, CFG, vouch=factor)
        return {
            "story_key": f"story:{n}", "url": url, "source": "hackernews_ai", "source_role": role, "type": "news",
            "judge_score": 0.8, "utility": fields["reader_score"], "score_at_first_seen": fields["reader_score"],
            "utility_basis": "reader", **fields, **extra,
        }

    def write(self, day: str, cards: list[dict]) -> Path:
        path = self.brief / f"{day}.json"
        path.write_text(json.dumps({"date": day, "items": {c["story_key"]: c for c in cards}}), encoding="utf-8")
        return path

    def cards(self, day: str) -> dict[str, dict]:
        items = json.loads((self.brief / f"{day}.json").read_text(encoding="utf-8"))["items"]
        return {card["story_key"]: card for card in items.values()}

    def run_once(self, stars: FakeFetch, hn_items: dict | None = None, now: datetime = NOW) -> dict:
        hn_path = self.root / "hn_signal.json"
        hn_path.write_text(json.dumps({"version": 1, "items": hn_items or {}}), encoding="utf-8")
        return traction.run(
            now, store_path=self.root / "traction.json", hn_store_path=hn_path, brief_dir=self.brief,
            signals=signals(stars, FakeFetch()),
        )

    def test_a_card_whose_pickup_reaches_a_threshold_is_rescored_up_and_one_that_falls_under_is_rescored_down(self):
        full = reader_rank.card_fields(LABELS, 0.8, CFG)["reader_score"]
        half = reader_rank.card_fields(LABELS, 0.8, CFG, vouch=0.5)["reader_score"]
        self.write(self.today, [
            self.card(1, "https://github.com/a/popular"),
            self.card(2, "https://github.com/a/quiet", vouch=1.0),
            self.card(3, "https://example.com/blog", role="practitioner"),
        ])
        stats = self.run_once(FakeFetch({"a/popular": 100, "a/quiet": 99}))
        cards = self.cards(self.today)
        self.assertEqual(cards["story:1"]["traction"], {"github_stars": 100})
        self.assertEqual((cards["story:1"]["reader_score"], cards["story:1"]["utility"], cards["story:1"]["score_at_first_seen"]), (full, full, full))
        self.assertNotIn("vouch", cards["story:1"]["reader"])
        self.assertEqual((cards["story:2"]["reader_score"], cards["story:2"]["utility"]), (half, half))
        self.assertEqual(cards["story:2"]["reader"]["vouch"], 0.5)
        self.assertNotIn("traction", cards["story:3"])
        self.assertEqual(cards["story:3"]["reader_score"], full)
        self.assertEqual((stats["stamped"], stats["rescored"]), (2, 2))

    def test_hacker_news_points_vouch_for_a_card_on_yesterdays_ledger_too(self):
        self.write(self.yesterday, [self.card(1, "https://example.com/launch")])
        self.run_once(FakeFetch(), {"77": {"url": "https://example.com/launch", "points": 10, "comments": 4}})
        card = self.cards(self.yesterday)["story:1"]
        self.assertEqual(card["traction"], {"hn_comments": 4, "hn_points": 10})
        self.assertEqual(card["reader_score"], reader_rank.card_fields(LABELS, 0.8, CFG)["reader_score"])

    def test_a_release_and_an_unlabelled_card_take_traction_but_keep_their_utility(self):
        release = {
            "story_key": "story:1", "url": "https://github.com/a/tool/releases/tag/v2", "source": "a_releases",
            "source_role": "community", "type": "release", "utility": 1.55, "utility_basis": "release:major",
        }
        unlabelled = {"story_key": "story:2", "url": "https://github.com/a/new", "source_role": "community", "utility": 0.0, "utility_basis": "unlabelled"}
        self.write(self.today, [release, unlabelled])
        self.run_once(FakeFetch({"a/tool": 5000, "a/new": 3}))
        cards = self.cards(self.today)
        self.assertEqual(cards["story:1"], {**release, "traction": {"github_stars": 5000}})
        self.assertEqual(cards["story:2"], {**unlabelled, "traction": {"github_stars": 3}})

    def test_a_second_run_with_nothing_due_rewrites_no_file(self):
        self.write(self.today, [self.card(1, "https://github.com/a/popular")])
        self.run_once(FakeFetch({"a/popular": 500}))
        paths = [self.brief / f"{self.today}.json", self.root / "traction.json"]
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths]
        stars = FakeFetch({"a/popular": 500})
        stats = self.run_once(stars, now=NOW + timedelta(hours=1))
        self.assertEqual(stars.calls, [])
        self.assertEqual([(p.read_bytes(), p.stat().st_mtime_ns) for p in paths], before)
        self.assertEqual((stats["due"], stats["stamped"], stats["rescored"]), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
