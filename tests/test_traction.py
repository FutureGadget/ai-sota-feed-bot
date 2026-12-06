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
        dataclasses.replace(by_field["github_stars"], fetch=traction.one_per_request(stars)),
        dataclasses.replace(by_field["hf_upvotes"], fetch=traction.one_per_request(upvotes)),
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

    def test_a_page_anyone_can_write_in_a_repository_is_not_vouched_by_its_stars(self):
        for page in ("issues/4821", "pull/12614", "pulls", "discussions/77", "Issues/1"):
            with self.subTest(page=page):
                self.assertIsNone(traction.github_repo(f"{REPO}/{page}"))
        for page in ("releases/tag/v1.0.0", "blob/main/docs/findings.md", "wiki"):
            with self.subTest(page=page):
                self.assertEqual(traction.github_repo(f"{REPO}/{page}"), "someone/tool")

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
            REPO: {"github_stars": 894, "checked_at": {"github_stars": NOW.isoformat()}},
            PAPER: {"hf_upvotes": 37, "checked_at": {"hf_upvotes": NOW.isoformat()}},
        })
        self.assertEqual((self.stars.calls, self.upvotes.calls), (["someone/tool"], ["2612.05071"]))
        self.assertEqual(stats, {"due": 2, "read": 2, "failed": 0, "requests": 2, "stored": 2})

    def test_a_read_younger_than_the_refresh_interval_is_not_repeated(self):
        store = {"version": 1, "items": {
            REPO: {"github_stars": 10, "checked_at": {"github_stars": ago(traction.REFRESH_HOURS - 0.1)}},
            PAPER: {"checked_at": {"hf_upvotes": ago(traction.REFRESH_HOURS)}},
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
        self.assertEqual(store["items"][PAPER], {"checked_at": {"hf_upvotes": NOW.isoformat()}})
        self.upvotes.calls.clear()
        self.refresh(store, [PAPER])
        self.assertEqual(self.upvotes.calls, [], "nothing known is not asked again within the interval")

    def test_a_failed_read_leaves_the_entry_for_the_next_run_and_the_rest_continue(self):
        old = {"github_stars": 12, "checked_at": {"github_stars": ago(5)}}
        self.stars.answers["someone/tool"] = urllib.error.HTTPError(REPO, 403, "rate limited", {}, None)
        store = {"version": 1, "items": {REPO: dict(old)}}
        stats = self.refresh(store, [REPO, PAPER, "https://github.com/other/thing"])
        self.assertEqual(store["items"][REPO], old)
        self.assertEqual(store["items"][PAPER]["hf_upvotes"], 37)
        self.assertEqual(store["items"]["https://github.com/other/thing"]["github_stars"], 3)
        self.assertEqual((stats["read"], stats["failed"]), (2, 1))

    def test_the_request_cap_takes_the_oldest_reads_first(self):
        urls = [f"https://github.com/someone/r{n}" for n in range(5)]
        store = {"version": 1, "items": {url: {"checked_at": {"github_stars": ago(4 + n)}} for n, url in enumerate(urls)}}
        store["items"].pop(urls[2])
        stats = self.refresh(store, urls, max_requests=3)
        self.assertEqual(self.stars.calls, ["someone/r2", "someone/r4", "someone/r3"])
        self.assertEqual((stats["due"], stats["read"], stats["requests"]), (5, 3, 3))

    def test_entries_read_more_than_ten_days_ago_are_dropped(self):
        store = {"version": 1, "items": {
            "https://github.com/a/old": {"github_stars": 5, "checked_at": {"github_stars": ago(24 * traction.KEEP_DAYS + 1)}},
            "https://github.com/a/kept": {"github_stars": 5, "checked_at": {
                "github_stars": ago(24 * traction.KEEP_DAYS + 1), "hf_upvotes": ago(24 * traction.KEEP_DAYS - 1),
            }},
        }}
        stats = self.refresh(store, [])
        self.assertEqual(list(store["items"]), ["https://github.com/a/kept"])
        self.assertEqual(stats["stored"], 1)


def atom(*entries: tuple[str, str | None, str | None]) -> bytes:
    body = "".join(
        f"<entry><id>http://arxiv.org/abs/{paper}</id>"
        + (f"<arxiv:comment>{comment}</arxiv:comment>" if comment is not None else "")
        + (f"<arxiv:journal_ref>{ref}</arxiv:journal_ref>" if ref is not None else "")
        + "</entry>"
        for paper, comment, ref in entries
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom" '
        f'xmlns:arxiv="http://arxiv.org/schemas/atom">{body}</feed>'
    ).encode()


class VenueTest(unittest.TestCase):
    def test_comments_that_report_an_acceptance_count_as_one(self):
        for comment in (
            "Accepted to AAAI-27 (AI Alignment Track)",
            "Accepted at the AAAI 2027 Workshop on Agentic Software Engineering",
            "IAAI2027 Accepted",
            "Published at the 43rd International Conference on Machine Learning",
            "7 pages, 3 figures. Accepted for publication at the 2026 China Automation Congress",
            "To appear in EMNLP 2026",
            "Presented at IEEE ICE 2026",
            "Will be published in Nature Machine Intelligence",
        ):
            with self.subTest(comment=comment):
                self.assertEqual(traction.venue_accepted(comment, None), 1)

    def test_comments_without_an_acceptance_count_as_zero(self):
        for comment in (
            "Preprint, to be update when accepted",
            "Submitted to ICML 2027",
            "Under review",
            "15 pages, 11 figures, 7 tables. Project page: https://example.org",
            # "published" about the paper's code or data, or with no venue.
            "Code will be published at https://github.com/x/y",
            "Code and data are published at our project page",
            "Published as a preprint",
            "Work in progress. To be published.",
            "Under review at NeurIPS; the benchmark is published on HuggingFace",
            "",
            None,
        ):
            with self.subTest(comment=comment):
                self.assertEqual(traction.venue_accepted(comment, None), 0)

    def test_a_journal_reference_is_an_acceptance(self):
        self.assertEqual(traction.venue_accepted("Under review", "Proc. ICML 2026, pp. 1-12"), 1)
        self.assertEqual(traction.venue_accepted(None, "  "), 0)

    def test_the_feed_answers_for_the_papers_it_returns_only(self):
        body = atom(
            ("2612.05071v2", "Accepted to AAAI-27", None),
            ("2612.06298v1", "Under review", None),
            ("2612.00001v1", None, "J. Mach. Learn. Res. 27 (2026)"),
            ("2612.99999v1", "Accepted to X", None),
        )
        self.assertEqual(
            traction.parse_arxiv_feed(body, ["2612.05071", "2612.06298", "2612.00001", "2612.12345"]),
            {"2612.05071": 1, "2612.06298": 0, "2612.00001": 1},
        )

    def test_papers_are_read_fifty_to_a_request_three_seconds_apart_and_a_paper_left_out_is_retried(self):
        papers = [f"2612.{n:05d}" for n in range(120)]
        urls = [f"https://arxiv.org/abs/{paper}v1" for paper in papers]
        calls: list[list[str]] = []
        waits: list[float] = []

        def fetch(keys: list[str]) -> dict[str, int]:
            calls.append(list(keys))
            return {key: 1 for key in keys if key != "2612.00007"}

        venue = dataclasses.replace(next(s for s in traction.SIGNALS if s.field == "arxiv_accepted"), fetch=fetch)
        store = {"version": 1, "items": {}}
        stats = traction.refresh(store, urls, NOW, signals=(venue,), sleep=waits.append, clock=lambda: 0.0)
        self.assertEqual([len(c) for c in calls], [50, 50, 20])
        self.assertEqual(waits, [3.0, 3.0])
        self.assertEqual((stats["requests"], stats["read"], stats["failed"]), (3, 119, 1))
        self.assertNotIn(urls[7], store["items"])
        self.assertEqual(store["items"][urls[8]], {"arxiv_accepted": 1, "checked_at": {"arxiv_accepted": NOW.isoformat()}})
        calls.clear()
        traction.refresh(store, urls, NOW + timedelta(hours=23), signals=(venue,), sleep=waits.append, clock=lambda: 0.0)
        self.assertEqual(calls, [["2612.00007"]], "only the paper left out is asked again within a day")
        calls.clear()
        traction.refresh(store, urls, NOW + timedelta(hours=24), signals=(venue,), sleep=waits.append, clock=lambda: 0.0)
        self.assertEqual(sum(len(c) for c in calls), 120)

    def test_one_paper_url_is_read_for_upvotes_and_for_venue_on_their_own_intervals(self):
        upvotes = FakeFetch({"2612.05071": 37})
        venue_calls: list[list[str]] = []
        venue = dataclasses.replace(
            next(s for s in traction.SIGNALS if s.field == "arxiv_accepted"),
            fetch=lambda keys: venue_calls.append(list(keys)) or {k: 1 for k in keys},
        )
        both = (signals(FakeFetch(), upvotes)[1], venue)
        store = {"version": 1, "items": {}}
        traction.refresh(store, [PAPER], NOW, signals=both, sleep=lambda _: None)
        self.assertEqual({k: v for k, v in store["items"][PAPER].items() if k != "checked_at"}, {"hf_upvotes": 37, "arxiv_accepted": 1})
        traction.refresh(store, [PAPER], NOW + timedelta(hours=4), signals=both, sleep=lambda _: None)
        self.assertEqual((len(upvotes.calls), len(venue_calls)), (2, 1))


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
        store = {"items": {REPO: {"github_stars": 894, "checked_at": {"github_stars": NOW.isoformat()}}}}
        hn = {"items": {
            "4601": {"url": f"{REPO}/", "points": 152, "comments": 50},
            "4602": {"url": "https://example.com/unread"},
        }}
        card = {"url": REPO, "source": "skill_radar_launches"}
        self.assertEqual(traction.card_traction(card, store, hn), {"github_stars": 894, "hn_comments": 50, "hn_points": 152})
        self.assertEqual(traction.card_traction({"url": "https://example.com/unread"}, store, hn), {})

    def test_a_url_submitted_more_than_once_takes_its_best_submission(self):
        # A later submission that got no votes must not hide the one that did.
        for order in (("4601", "4602", "4603"), ("4603", "4602", "4601")):
            points = {"4601": 11, "4602": 130, "4603": 1}
            hn = {"items": {key: {"url": "https://example.com/a", "points": points[key], "comments": points[key] // 10} for key in order}}
            with self.subTest(order=order):
                self.assertEqual(
                    traction.card_traction({"url": "https://example.com/a"}, {"items": {}}, hn),
                    {"hn_comments": 13, "hn_points": 130},
                )

    def test_a_hacker_news_discussion_url_joins_by_its_id(self):
        hn = {"items": {"4601": {"url": "https://example.com/a", "points": 12, "comments": 1}}}
        card = {"url": "https://news.ycombinator.com/item?id=4601"}
        self.assertEqual(traction.card_traction(card, {"items": {}}, hn), {"hn_comments": 1, "hn_points": 12})


class LedgerCase(unittest.TestCase):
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

    def run_once(self, stars: FakeFetch, hn_items: dict | None = None, now: datetime = NOW, upvotes: FakeFetch | None = None) -> dict:
        hn_path = self.root / "hn_signal.json"
        hn_path.write_text(json.dumps({"version": 1, "items": hn_items or {}}), encoding="utf-8")
        return traction.run(
            now, store_path=self.root / "traction.json", hn_store_path=hn_path, brief_dir=self.brief,
            pool_dir=self.root / "pool", signals=signals(stars, upvotes or FakeFetch()),
        )


class StampTest(LedgerCase):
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


def pool_row(url: str, *, role: str = "research", verdict: str = "review", editions: int = 0) -> dict:
    return {"key": url, "url": url, "source": "src", "source_role": role, "judge_verdict": verdict, "edition_runs": editions}


class RecapLookupTest(LedgerCase):
    """The hourly run also looks up the pool rows a recap bundle can take, so a recap build needs no network."""

    def write_pool(self, day: str, rows: list[dict]) -> Path:
        path = self.root / "pool" / f"{day}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"date": day, "items": {row["key"]: row for row in rows}}), encoding="utf-8")
        return path

    def test_an_edition_row_that_needs_a_vouch_is_looked_up_without_becoming_a_ledger_card(self):
        self.write(self.today, [self.card(1, "https://github.com/a/card")])
        pool = self.write_pool(self.yesterday, [pool_row("https://github.com/a/edition", role="community", editions=2)])
        pool_before = pool.read_bytes()
        stars = FakeFetch({"a/card": 5, "a/edition": 300})
        stats = self.run_once(stars)
        self.assertEqual(sorted(stars.calls), ["a/card", "a/edition"])
        self.assertEqual(traction.load_store(self.root / "traction.json")["items"]["https://github.com/a/edition"]["github_stars"], 300)
        self.assertEqual(pool.read_bytes(), pool_before)
        self.assertEqual(list(self.cards(self.today)), ["story:1"])
        self.assertFalse((self.brief / f"{self.yesterday}.json").exists())
        self.assertEqual((stats["cards"], stats["recap"], stats["stamped"]), (1, 1, 1))

    def test_a_keep_row_outside_every_edition_is_looked_up(self):
        upvotes = FakeFetch({"2612.05071": 12})
        self.write_pool(self.today, [pool_row(PAPER, verdict="keep")])
        stats = self.run_once(FakeFetch(), upvotes=upvotes)
        self.assertEqual(upvotes.calls, ["2612.05071"])
        self.assertEqual(stats["recap"], 1)

    def test_rows_no_recap_can_take_or_whose_score_a_lookup_cannot_change_are_not_looked_up(self):
        self.write_pool(self.today, [
            pool_row("https://github.com/a/review", verdict="review"),
            pool_row("https://github.com/a/excluded", role="community", verdict="keep"),
            pool_row("https://github.com/a/curated", role="first_party", editions=3),
            pool_row("https://www.anthropic.com/engineering/post", role="community", editions=3),
        ])
        stars = FakeFetch()
        stats = self.run_once(stars)
        self.assertEqual(stars.calls, [])
        self.assertEqual((stats["cards"], stats["recap"], stats["due"]), (0, 0, 0))

    def test_a_url_that_is_a_ledger_card_and_a_pool_row_is_read_once(self):
        self.write(self.today, [self.card(1, "https://github.com/a/both")])
        self.write_pool(self.today, [pool_row("https://github.com/a/both", role="community", editions=1)])
        self.write_pool(self.yesterday, [pool_row("https://github.com/a/both/", role="community", verdict="keep", editions=1)])
        stars = FakeFetch({"a/both": 150})
        stats = self.run_once(stars)
        self.assertEqual(stars.calls, ["a/both"])
        self.assertEqual((stats["cards"], stats["recap"], stats["requests"]), (1, 0, 1))

    def test_an_unreadable_pool_still_refreshes_and_stamps_the_ledger_cards(self):
        self.write(self.today, [self.card(1, "https://github.com/a/popular")])
        (self.root / "pool").mkdir()
        (self.root / "pool" / f"{self.today}.json").write_text("{not json", encoding="utf-8")
        stats = self.run_once(FakeFetch({"a/popular": 100}))
        self.assertEqual(self.cards(self.today)["story:1"]["traction"], {"github_stars": 100})
        self.assertEqual((stats["cards"], stats["recap"], stats["stamped"]), (1, 0, 1))

    def test_a_broken_deck_config_still_refreshes_and_stamps_the_ledger_cards(self):
        self.write(self.today, [self.card(1, "https://github.com/a/popular")])
        self.write_pool(self.today, [pool_row("https://github.com/a/edition", role="community", editions=1)])
        stars = FakeFetch({"a/popular": 100})
        with patch.object(traction.deck_bundle, "bundle_config", side_effect=OSError("no config")):
            stats = self.run_once(stars)
        self.assertEqual(stars.calls, ["a/popular"])
        self.assertEqual(self.cards(self.today)["story:1"]["traction"], {"github_stars": 100})
        self.assertEqual((stats["cards"], stats["recap"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
