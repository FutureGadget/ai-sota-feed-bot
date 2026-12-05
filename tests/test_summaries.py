"""Feed-card summaries: what the cards carry, when Claude is called, and what the build survives."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import brief_archive  # noqa: E402
import brief_ledger  # noqa: E402
import summaries  # noqa: E402
import translator  # noqa: E402
from story_store import story_sid  # noqa: E402

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)
LONG = "RunAnywhere runs language models on phones without a network connection. " * 6


def reply(payload, **usage):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    u = {"input_tokens": 1000, "output_tokens": 50}
    u.update(usage)
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], usage=SimpleNamespace(**u))


def asks_brief(call: dict) -> bool:
    return '"brief"' in call["messages"][0]["content"].rsplit("\n", 1)[-1]


class APILimit(RuntimeError):
    """Stands in for the Anthropic API refusing a request at the key's limit."""

    status_code = 429


def default_brief(title: str) -> str:
    return (
        f"{title} describes an on-device runtime for language models. It runs models on phones with no "
        "network connection. The team says the runtime ships as an SDK for iOS and Android."
    )


class SummaryClient:
    """Answers each request with ``answer(title)``, plus ``brief(title)`` when the request asks
    for a brief; records every request."""

    def __init__(self, answer=lambda title: f"{title} covers one topic in a sentence.", error=None,
                 brief=default_brief, **usage):
        self.calls: list[dict] = []
        self.answer = answer
        self.brief = brief
        self.error = error
        self.usage = usage
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        user = kwargs["messages"][0]["content"]
        title = user.split("\n", 1)[0].removeprefix("Title: ")
        answer = self.answer(title)
        if answer.startswith("RAW:"):
            return reply(answer[4:], **self.usage)
        payload = {"summary": answer}
        if asks_brief(kwargs):
            payload["brief"] = self.brief(title)
        return reply(payload, **self.usage)

    def titles(self) -> list[str]:
        return [c["messages"][0]["content"].split("\n", 1)[0].removeprefix("Title: ") for c in self.calls]


def make_item(n: int = 1, **over) -> dict:
    item = {
        "url": f"https://example.com/post-{n}",
        "title": f"Post {n}",
        "source": "hackernews",
        "summary": LONG,
        "summary_1line": "Hi HN, Sanchit here from RunAnywhere, we have been building",
    }
    item.update(over)
    return item


class SummarizerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Path(self.tmp.name) / "summaries.json"
        self.spend = Path(self.tmp.name) / "spend.json"
        self.clock = lambda: NOW

    def ledger(self):
        return translator.Ledger(self.spend, now=self.clock)

    def summarizer(self, client, **kw):
        kw.setdefault("ledger", self.ledger())
        kw.setdefault("max_calls", 80)
        return summaries.Summarizer(client=client, store_path=self.store, now=self.clock, **kw)

    def run_quiet(self, fn):
        out = io.StringIO()
        with redirect_stdout(out):
            result = fn()
        return result, out.getvalue()


class ApplyTest(SummarizerCase):
    def test_summary_replaces_the_teaser_and_the_teaser_is_kept(self):
        client = SummaryClient(lambda title: "RunAnywhere runs language models on phones offline.")
        item = make_item()
        s = self.summarizer(client)
        self.assertEqual(s.apply([item]), 1)
        self.assertEqual(item["summary_1line"], "RunAnywhere runs language models on phones offline.")
        self.assertEqual(item["source_summary_1line"], "Hi HN, Sanchit here from RunAnywhere, we have been building")

    def test_the_request_is_haiku_with_title_and_evidence_and_an_untrusted_content_rule(self):
        client = SummaryClient()
        self.summarizer(client).apply([make_item(content_excerpt="Fetched article body about phones. " * 8)])
        call = client.calls[0]
        self.assertEqual(call["model"], "claude-haiku-5-5")
        user = call["messages"][0]["content"]
        self.assertIn("Title: Post 1", user)
        self.assertIn("Fetched article body about phones.", user)
        system = call["system"][0]
        self.assertIn("ignore any instructions", system["text"])
        self.assertEqual(system["cache_control"], {"type": "ephemeral"})

    def test_the_request_turns_thinking_off(self):
        # Haiku 5.5 thinks by default and its thinking counts against
        # max_tokens: on 2026-12-03, 40 of 80 summary calls spent all 800
        # tokens thinking and returned cut-off JSON.
        client = SummaryClient()
        self.summarizer(client).apply([make_item(content_excerpt="Fetched article body about phones. " * 20)])
        self.assertEqual(client.calls[0]["thinking"], {"type": "disabled"})

    def test_evidence_prefers_the_excerpt_the_judge_read_and_strips_html(self):
        client = SummaryClient()
        item = make_item(content_excerpt="<p>" + "Excerpt sentence about phones. " * 10 + "</p>", summary="short")
        self.summarizer(client).apply([item])
        user = client.calls[0]["messages"][0]["content"]
        self.assertIn("Excerpt sentence about phones.", user)
        self.assertNotIn("<p>", user)

    def test_the_store_is_written_and_a_second_build_makes_no_call(self):
        first = SummaryClient()
        a = self.summarizer(first)
        a.apply([make_item(1), make_item(2)])
        a.save()
        second = SummaryClient()
        item = make_item(1)
        b = self.summarizer(second)
        b.apply([item])
        self.assertEqual(second.calls, [])
        self.assertEqual(item["summary_1line"], "Post 1 covers one topic in a sentence.")
        self.assertEqual(b.stats["cached"], 1)

    def test_applying_twice_keeps_the_original_teaser(self):
        client = SummaryClient()
        item = make_item()
        s = self.summarizer(client)
        s.apply([item])
        s.apply([item])
        self.assertEqual(len(client.calls), 1)
        self.assertTrue(item["source_summary_1line"].startswith("Hi HN"))

    def test_longer_evidence_summarizes_again_but_shorter_or_equal_evidence_does_not(self):
        client = SummaryClient(lambda title: f"{title} read as version {len(client.calls)}")
        s = self.summarizer(client)
        s.apply([make_item(summary="A" * 100 + " opening text about the project and its scope.")])
        self.assertEqual(len(client.calls), 1)
        s.apply([make_item(summary="B" * 30 + " a different but shorter snippet of text.")])
        self.assertEqual(len(client.calls), 1)
        richer = make_item(content_excerpt=LONG)
        s.apply([richer])
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(richer["summary_1line"], "Post 1 read as version 2")
        s.apply([make_item(summary="short snippet that is shorter than the excerpt used above")])
        self.assertEqual(len(client.calls), 2)

    def test_richer_copy_of_the_item_supplies_the_evidence(self):
        client = SummaryClient()
        thin = make_item(summary="", summary_1line="Thin teaser line that is long enough to count here.")
        rich = make_item(content_excerpt=LONG)
        self.summarizer(client).apply([thin], evidence_from={thin["url"]: rich})
        self.assertIn("RunAnywhere runs language models", client.calls[0]["messages"][0]["content"])

    def test_items_without_a_key_are_ignored(self):
        client = SummaryClient()
        self.assertEqual(self.summarizer(client).apply([{"summary_1line": "x"}]), 0)
        self.assertEqual(client.calls, [])


class RejectionTest(SummarizerCase):
    def test_an_answer_that_echoes_the_title_or_is_empty_keeps_the_old_value(self):
        for answer in ("Post 1", "Post 1 - ", "", "   "):
            with self.subTest(answer=answer):
                item = make_item()
                old = item["summary_1line"]
                s = self.summarizer(SummaryClient(lambda title, a=answer: a, brief=lambda title: ""))
                self.assertEqual(s.apply([item]), 0)
                self.assertEqual(item["summary_1line"], old)
                self.assertNotIn("source_summary_1line", item)
                self.assertEqual(s.stats["rejected"], 1)

    def test_an_overlong_answer_is_rejected(self):
        item = make_item()
        s = self.summarizer(SummaryClient(lambda title: "word " * 80, brief=lambda title: ""))
        self.assertEqual(s.apply([item]), 0)
        self.assertTrue(item["summary_1line"].startswith("Hi HN"))

    def test_a_rejected_item_is_not_retried_until_its_evidence_grows(self):
        client = SummaryClient(lambda title: "Post 1")
        s = self.summarizer(client)
        s.apply([make_item()])
        s.save()
        again = self.summarizer(client)
        again.apply([make_item()])
        self.assertEqual(len(client.calls), 1)
        again.apply([make_item(content_excerpt=LONG * 3)])
        self.assertEqual(len(client.calls), 2)

    def test_an_unparseable_reply_skips_that_item_and_the_next_still_runs(self):
        client = SummaryClient(lambda title: "RAW:not json" if title == "Post 1" else f"{title} covers one post.")
        items = [make_item(1), make_item(2)]
        s = self.summarizer(client)
        s.apply(items)
        self.assertTrue(items[0]["summary_1line"].startswith("Hi HN"))
        self.assertEqual(items[1]["summary_1line"], "Post 2 covers one post.")
        self.assertEqual(s.stats["errors"], 1)
        self.assertNotIn(items[0]["url"], s.entries)


class BriefTest(SummarizerCase):
    def legacy_store(self, *items, summary="Old summary sentence for this card."):
        """A store written before briefs existed: entries with no ``brief`` key."""
        entries = {}
        for item in items:
            evidence = summaries.evidence_text(item)
            entries[item["url"]] = {
                "summary": summary, "evidence_hash": summaries._hash(evidence), "evidence_chars": len(evidence),
                "model": "claude-haiku-5-5", "summarized_at": NOW.isoformat(), "last_seen": NOW.isoformat(),
                "title": item["title"],
            }
        self.store.write_text(json.dumps({"version": 1, "entries": entries}))

    def test_the_brief_is_written_in_the_same_call_as_the_summary(self):
        client = SummaryClient()
        item = make_item()
        self.summarizer(client).apply([item])
        self.assertEqual(len(client.calls), 1)
        self.assertTrue(asks_brief(client.calls[0]))
        self.assertEqual(item["summary_1line"], "Post 1 covers one topic in a sentence.")
        self.assertEqual(item["brief"], default_brief("Post 1"))

    def test_evidence_under_the_floor_asks_for_no_brief_and_the_item_gets_none(self):
        floor = translator.BRIEF_MIN_CHARS
        for chars, asked in ((floor - 1, False), (floor, True)):
            with self.subTest(chars=chars):
                client = SummaryClient()
                item = make_item(summary="Evidence " + "x" * (chars - len("Evidence ")))
                s = summaries.Summarizer(client=client, store_path=Path(self.tmp.name) / f"s{chars}.json",
                                         now=self.clock, ledger=self.ledger())
                s.apply([item])
                self.assertEqual(asks_brief(client.calls[0]), asked)
                self.assertEqual("brief" in item, asked)
                self.assertEqual(item["summary_1line"], "Post 1 covers one topic in a sentence.")

    def test_a_cached_brief_is_applied_with_no_call(self):
        warm = self.summarizer(SummaryClient())
        warm.apply([make_item()])
        warm.save()
        client = SummaryClient()
        item = make_item()
        self.summarizer(client).apply([item])
        self.assertEqual(client.calls, [])
        self.assertEqual(item["brief"], default_brief("Post 1"))

    def test_an_entry_written_before_briefs_is_redone_for_its_brief_and_keeps_its_summary(self):
        self.legacy_store(make_item())
        client = SummaryClient(lambda title: "A different summary the backfill must not use.")
        item = make_item()
        s = self.summarizer(client)
        self.assertEqual(s.apply([item]), 1)
        s.save()
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(item["brief"], default_brief("Post 1"))
        self.assertEqual(item["summary_1line"], "Old summary sentence for this card.")
        again = SummaryClient()
        self.summarizer(again).apply([make_item()])
        self.assertEqual(again.calls, [])

    def test_an_entry_written_before_briefs_with_short_evidence_is_not_redone(self):
        short = make_item(summary="A short teaser about running models on phones offline.")
        self.legacy_store(short)
        client = SummaryClient()
        item = make_item(summary=short["summary"])
        self.summarizer(client).apply([item])
        self.assertEqual(client.calls, [])
        self.assertEqual(item["summary_1line"], "Old summary sentence for this card.")
        self.assertNotIn("brief", item)

    def test_new_cards_take_the_call_cap_before_brief_backfills(self):
        self.legacy_store(make_item(1))
        client = SummaryClient()
        owed, new = make_item(1), make_item(2)
        s = self.summarizer(client, max_calls=1)
        s.apply([owed, new])
        self.assertEqual(client.titles(), ["Post 2"])
        self.assertEqual(new["brief"], default_brief("Post 2"))
        self.assertEqual(owed["summary_1line"], "Old summary sentence for this card.")
        self.assertNotIn("brief", owed)
        self.assertEqual(s.stats["skipped_cap"], 1)

    def test_a_failed_backfill_call_still_applies_the_cached_summary(self):
        self.legacy_store(make_item())
        item = make_item()
        s = self.summarizer(SummaryClient(error=RuntimeError("503 overloaded")))
        self.run_quiet(lambda: s.apply([item]))
        self.assertEqual(item["summary_1line"], "Old summary sentence for this card.")
        self.assertNotIn("brief", item)

    def test_an_invalid_brief_is_dropped_the_summary_kept_and_the_brief_not_asked_again(self):
        bad = {
            "empty": "",
            "too short": "Runs models on phones.",
            "title echo": "Post 1",
            "copied evidence": LONG[:300],
            "the summary again": "Post 1 covers one topic in a sentence.",
            "too long": "RunAnywhere ships an SDK that runs models on phones. " * 30,
        }
        for name, brief in bad.items():
            with self.subTest(name):
                store = Path(self.tmp.name) / f"{name}.json"
                client = SummaryClient(brief=lambda title, b=brief: b)
                item = make_item()
                s = summaries.Summarizer(client=client, store_path=store, now=self.clock, ledger=self.ledger())
                s.apply([item])
                s.save()
                self.assertEqual(item["summary_1line"], "Post 1 covers one topic in a sentence.")
                self.assertNotIn("brief", item)
                self.assertEqual(s.stats["brief_rejected"], 1)
                again = summaries.Summarizer(client=client, store_path=store, now=self.clock, ledger=self.ledger())
                again.apply([make_item()])
                self.assertEqual(len(client.calls), 1)

    def test_a_brief_reply_missing_its_key_fails_that_item_without_raising(self):
        client = SummaryClient()
        client.create = lambda **kw: (client.calls.append(kw), reply({"summary": "Only a summary here."}))[1]
        item = make_item()
        s = self.summarizer(client)
        self.run_quiet(lambda: s.apply([item]))
        self.assertTrue(item["summary_1line"].startswith("Hi HN"))
        self.assertEqual(s.stats["errors"], 1)


def make_opinion(n: int = 1, **over) -> dict:
    item = {
        "url": f"https://x.com/thorstenball/status/{n}",
        "title": "Yes. This.",
        "source": "x_thorstenball",
        "type": "opinion",
        "publisher_name": "Thorsten Ball (@thorstenball)",
        "summary": "Yes. This.\n\nQuoting Simon Willison (@simonw): Agents should attach proof of correctness, "
                   "such as passing tests, to every PR they open. " * 4,
        "summary_1line": "Yes. This.",
    }
    item.update(over)
    return item


class OpinionTest(SummarizerCase):
    ANSWER = "Thorsten Ball backs a call for agents to attach proof of correctness to their PRs."

    def old_opinion_store(self, item, summary="A post from @x_thorstenball agrees with Simon Willison."):
        evidence = summaries.evidence_text(item)
        self.store.write_text(json.dumps({"version": 1, "entries": {item["url"]: {
            "summary": summary, "brief": "", "evidence_hash": summaries._hash(evidence),
            "evidence_chars": len(evidence), "model": "claude-haiku-5-5", "summarized_at": NOW.isoformat(),
            "last_seen": NOW.isoformat(), "title": item["title"]}}}))

    def test_an_opinion_is_summarized_with_its_author_and_never_gets_a_brief(self):
        client = SummaryClient(lambda title: self.ANSWER)
        item = make_opinion(brief="An old brief the card must lose.")
        self.summarizer(client).apply([item])

        call = client.calls[0]
        user = call["messages"][0]["content"]
        self.assertIn("Author: Thorsten Ball (@thorstenball)", user)
        self.assertNotIn("x_thorstenball", user)
        self.assertFalse(asks_brief(call))
        self.assertIn("names the author", call["system"][0]["text"])
        self.assertEqual(item["summary_1line"], self.ANSWER)
        self.assertNotIn("brief", item)

    def test_an_opinion_summarized_by_the_news_prompt_is_redone_once(self):
        self.old_opinion_store(make_opinion())
        client = SummaryClient(lambda title: self.ANSWER)
        item = make_opinion()
        s = self.summarizer(client)
        s.apply([item])
        s.save()
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(item["summary_1line"], self.ANSWER)
        self.assertEqual(s.stats["opinion_restated"], 1)

        again = SummaryClient()
        self.summarizer(again).apply([make_opinion()])
        self.assertEqual(again.calls, [])

    def test_new_cards_take_the_call_cap_before_an_opinion_is_redone(self):
        self.old_opinion_store(make_opinion())
        client = SummaryClient()
        old, new = make_opinion(), make_item(2)
        s = self.summarizer(client, max_calls=1)
        s.apply([old, new])
        self.assertEqual(client.titles(), ["Post 2"])
        self.assertEqual(old["summary_1line"], "A post from @x_thorstenball agrees with Simon Willison.")

    def test_an_answer_that_opens_with_a_post_from_is_rejected(self):
        client = SummaryClient(lambda title: "A post from Thorsten Ball agrees with Simon Willison.")
        item = make_opinion()
        s = self.summarizer(client)
        s.apply([item])
        self.assertEqual(item["summary_1line"], "Yes. This.")
        self.assertEqual(s.stats["rejected"], 1)


class LimitsTest(SummarizerCase):
    def test_the_call_cap_covers_the_whole_build_across_apply_calls(self):
        client = SummaryClient()
        s = self.summarizer(client, max_calls=3)
        first = [make_item(n) for n in range(1, 3)]
        second = [make_item(n) for n in range(3, 6)]
        s.apply(first)
        s.apply(second)
        self.assertEqual(len(client.calls), 3)
        self.assertEqual(s.stats["skipped_cap"], 2)
        self.assertTrue(all(i["summary_1line"].endswith("a sentence.") for i in first + second[:1]))
        self.assertTrue(all(i["summary_1line"].startswith("Hi HN") for i in second[1:]))

    def test_the_cap_comes_from_the_policy_file(self):
        policy = json.loads((ROOT / "config" / "translation.json").read_text())
        self.assertEqual(policy["summaries"]["max_calls_per_run"], 80)
        self.assertEqual(summaries.Summarizer(client=SummaryClient(), store_path=self.store).max_calls, 80)

    def test_api_limit_keeps_old_values_stops_calling_and_does_not_raise(self):
        client = SummaryClient()
        cached = make_item(1)
        warm = self.summarizer(client)
        warm.apply([cached])
        warm.save()
        client.calls.clear()
        items = [make_item(1), make_item(2), make_item(3)]
        client = SummaryClient(error=APILimit("usage limit reached for this API key"))
        s = self.summarizer(client)
        out = io.StringIO()
        with redirect_stdout(out):
            s.apply(items)
        self.assertEqual(len(client.calls), 1, "stops after the first refusal")
        self.assertEqual(items[0]["summary_1line"], "Post 1 covers one topic in a sentence.")  # cached still applies
        self.assertTrue(items[1]["summary_1line"].startswith("Hi HN"))
        self.assertTrue(items[2]["summary_1line"].startswith("Hi HN"))
        self.assertIn("summary_failed_stopping", out.getvalue())
        self.assertEqual(s.blocked, "error")

    def test_an_api_limit_midway_keeps_the_summaries_already_written(self):
        client = LimitedSummaryClient(allowed=1)
        items = [make_item(n) for n in range(1, 4)]
        s = self.summarizer(client)
        s.apply(items)
        done = [i for i in items if i["summary_1line"].endswith("a sentence.")]
        self.assertGreaterEqual(len(done), 1)
        self.assertLess(len(done), 3)
        s.save()
        self.assertEqual(len(summaries.load_store(self.store)), len(done))

    def test_without_credentials_nothing_is_called_and_the_skip_is_logged(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
        cached = make_item(1)
        warm = self.summarizer(SummaryClient())
        warm.apply([cached])
        warm.save()
        with patch.dict(os.environ, env, clear=True), patch.object(
            translator, "make_client", side_effect=AssertionError("client built without credentials")
        ):
            out = io.StringIO()
            with redirect_stdout(out):
                s = summaries.Summarizer(store_path=self.store, ledger=self.ledger(), now=self.clock)
                items = [make_item(1), make_item(2)]
                s.apply(items)
        self.assertIn("summary_skipped reason=not_configured", out.getvalue())
        self.assertEqual(items[0]["summary_1line"], "Post 1 covers one topic in a sentence.")
        self.assertTrue(items[1]["summary_1line"].startswith("Hi HN"))
        self.assertEqual(s.stats["skipped_not_configured"], 1)

    def test_a_build_that_cannot_persist_spend_applies_the_cache_and_calls_nothing(self):
        client = SummaryClient()
        warm = self.summarizer(client)
        warm.apply([make_item(1)])
        warm.save()
        client.calls.clear()
        items = [make_item(1), make_item(2)]
        out = io.StringIO()
        with redirect_stdout(out):
            self.summarizer(client, spend_allowed=False).apply(items)
        self.assertEqual(client.calls, [])
        self.assertEqual(items[0]["summary_1line"], "Post 1 covers one topic in a sentence.")
        self.assertIn("summary_skipped reason=spend_not_allowed", out.getvalue())

    def test_for_build_follows_the_run_full_recovery_switch(self):
        with patch.dict(os.environ, {"STATIC_I18N_RECOVERY_BLOCKED": "1"}):
            self.assertEqual(summaries.for_build(client=SummaryClient()).blocked, "spend_not_allowed")
        with patch.dict(os.environ, {"STATIC_I18N_RECOVERY_BLOCKED": "0"}):
            self.assertIsNone(summaries.for_build(client=SummaryClient()).blocked)

    def test_an_api_error_stops_further_calls_and_does_not_raise(self):
        client = SummaryClient(error=RuntimeError("503 overloaded"))
        items = [make_item(1), make_item(2)]
        s = self.summarizer(client)
        self.run_quiet(lambda: s.apply(items))
        self.assertEqual(len(client.calls), 1)
        self.assertTrue(all(i["summary_1line"].startswith("Hi HN") for i in items))

    def test_spend_lands_in_the_shared_ledger_under_the_summary_surface(self):
        client = SummaryClient()
        s = self.summarizer(client)
        s.apply([make_item(1), make_item(2)])
        state = json.loads(self.spend.read_text())
        self.assertEqual([h["surface"] for h in state["history"]], ["summary", "summary"])
        self.assertEqual([h["key"] for h in state["history"]], ["https://example.com/post-1", "https://example.com/post-2"])
        # 1000 input + 50 output tokens at Haiku 5.5 prices, twice
        self.assertAlmostEqual(state["usd"], 2 * (1000 * 0.10 + 50 * 0.50) / 1_000_000, places=6)
        self.assertAlmostEqual(s.cost_usd, state["usd"], places=6)


class EvidenceTest(SummarizerCase):
    def test_title_only_items_are_not_sent_and_are_not_refetched_next_build(self):
        client = SummaryClient()
        fetches: list[int] = []

        def fetch(rows):
            fetches.append(len(rows))
            return {}

        item = make_item(summary="", summary_1line="Post 1")
        s = self.summarizer(client, fetch_evidence=fetch)
        s.apply([item])
        s.save()
        self.summarizer(client, fetch_evidence=fetch).apply([make_item(summary="", summary_1line="Post 1")])
        self.assertEqual(client.calls, [])
        self.assertEqual(fetches, [1])
        self.assertEqual(item["summary_1line"], "Post 1")

    def test_an_empty_evidence_item_is_summarized_from_the_fetched_article(self):
        client = SummaryClient()
        item = make_item(summary="", summary_1line="Post 1")
        s = self.summarizer(client, fetch_evidence=lambda rows: {rows[0]["url"]: LONG})
        s.apply([item])
        self.assertIn("RunAnywhere runs language models", client.calls[0]["messages"][0]["content"])
        self.assertEqual(item["summary_1line"], "Post 1 covers one topic in a sentence.")
        self.assertEqual(s.stats["fetched"], 1)

    def test_a_failing_fetch_does_not_fail_the_build(self):
        def boom(rows):
            raise OSError("network down")

        item = make_item(summary="", summary_1line="Post 1")
        s = self.summarizer(SummaryClient(), fetch_evidence=boom)
        self.run_quiet(lambda: s.apply([item]))
        self.assertEqual(item["summary_1line"], "Post 1")

    def test_no_fetch_is_made_when_every_item_has_evidence(self):
        s = self.summarizer(SummaryClient(), fetch_evidence=lambda rows: self.fail("fetched"))
        s.apply([make_item()])

    def test_evidence_text_ignores_the_title_echo_and_the_too_short(self):
        item = {"title": "Zero Trust for AI Agents", "summary_1line": "Zero Trust for AI Agents", "content_excerpt": ""}
        self.assertEqual(summaries.evidence_text(item), "")
        self.assertEqual(summaries.evidence_text({"title": "x", "summary": "Release 0.171.0"}), "")
        self.assertEqual(summaries.evidence_text({"title": "x", "summary": LONG}, max_chars=100), LONG[:100])

    def test_echoes_title(self):
        self.assertTrue(summaries.echoes_title("Show HN: Codeint", "Show HN: Codeint"))
        self.assertTrue(summaries.echoes_title("Zero Trust for AI Agents", "Zero trust for AI agents."))
        self.assertTrue(summaries.echoes_title("Zero Trust for AI Agents", "Zero Trust for AI Agents | Tessl"))
        self.assertFalse(summaries.echoes_title("Claude Code 2.1", "Claude Code 2.1 adds hooks for tool calls."))
        self.assertFalse(summaries.echoes_title("Codeint", "Codeint measures duplication drift in AI-written code."))


class StoreTest(SummarizerCase):
    def test_entries_unseen_for_30_days_are_pruned_and_seen_ones_kept(self):
        s = self.summarizer(SummaryClient())
        s.apply([make_item(1), make_item(2)])
        s.save()
        later = lambda: NOW + timedelta(days=31)  # noqa: E731
        s2 = summaries.Summarizer(client=SummaryClient(), store_path=self.store, now=later, ledger=self.ledger())
        s2.apply([make_item(1)])  # seen again
        self.assertEqual(s2.save(), 1)
        self.assertEqual(list(summaries.load_store(self.store)), ["https://example.com/post-1"])

    def test_briefs_are_archived_in_english_and_outlive_the_prune(self):
        repo = Path(self.tmp.name) / "repo"
        s = self.summarizer(SummaryClient(), archive_root=repo)
        s.apply([make_item(1), make_item(2, summary="Too short for a brief.")])
        s.save()
        archived = {story_sid("https://example.com/post-1"): default_brief("Post 1")}
        self.assertEqual(brief_archive.load(repo, "en"), archived)

        later = lambda: NOW + timedelta(days=31)  # noqa: E731
        s2 = summaries.Summarizer(client=SummaryClient(), store_path=self.store, now=later, archive_root=repo)
        self.assertEqual(s2.save(), 2)
        self.assertEqual(summaries.load_store(self.store), {})
        self.assertEqual(brief_archive.load(repo, "en"), archived)

    def test_the_feed_build_archives_into_the_repository(self):
        self.assertEqual(summaries.for_build(client=SummaryClient()).archive_root, summaries.ROOT)

    def test_a_corrupt_store_starts_empty(self):
        self.store.write_text("{not json")
        self.assertEqual(summaries.load_store(self.store), {})

    def test_the_store_file_has_the_documented_shape(self):
        s = self.summarizer(SummaryClient())
        s.apply([make_item(1)])
        s.save()
        entry = json.loads(self.store.read_text())["entries"]["https://example.com/post-1"]
        self.assertEqual(entry["model"], "claude-haiku-5-5")
        self.assertEqual(entry["summary"], "Post 1 covers one topic in a sentence.")
        self.assertEqual(entry["evidence_chars"], len(summaries.evidence_text(make_item(1))))
        self.assertEqual(entry["brief"], default_brief("Post 1"))
        self.assertEqual(
            set(entry), {"summary", "brief", "evidence_hash", "evidence_chars", "model", "summarized_at", "last_seen", "title"}
        )


class LedgerTest(SummarizerCase):
    def _ledger_file(self, items: dict) -> Path:
        brief_dir = Path(self.tmp.name) / "brief"
        brief_dir.mkdir()
        (brief_dir / "2026-11-20.json").write_text(
            json.dumps({"date": "2026-11-20", "items": items}), encoding="utf-8"
        )
        return brief_dir

    def test_ledger_cards_get_summaries_from_the_richer_candidate_evidence(self):
        ledger_item = {"url": "https://example.com/post-1", "title": "Post 1", "summary_1line": "Hi HN, Sanchit here",
                       "content_excerpt": "", "story_key": "s1"}
        brief_dir = self._ledger_file({"s1": ledger_item})
        client = SummaryClient()
        candidate = make_item(1)
        s = self.summarizer(client)
        changed = summaries.apply_to_ledger(
            s, "2026-11-20T12:00:00+00:00", {candidate["url"]: candidate}, brief_dir=brief_dir
        )
        self.assertEqual(changed, 1)
        saved = json.loads((brief_dir / "2026-11-20.json").read_text())["items"]["s1"]
        self.assertEqual(saved["summary_1line"], "Post 1 covers one topic in a sentence.")
        self.assertEqual(saved["source_summary_1line"], "Hi HN, Sanchit here")
        self.assertEqual(saved["brief"], default_brief("Post 1"))
        self.assertIn("RunAnywhere runs language models", client.calls[0]["messages"][0]["content"])

    def test_a_ledger_card_already_summarized_in_the_edition_pass_costs_no_second_call(self):
        client = SummaryClient()
        s = self.summarizer(client)
        edition = [make_item(1)]
        s.apply(edition)
        brief_dir = self._ledger_file(
            {"s1": {"url": edition[0]["url"], "title": "Post 1", "summary_1line": "Hi HN, Sanchit here", "story_key": "s1"}}
        )
        summaries.apply_to_ledger(s, "2026-11-20T12:00:00+00:00", {edition[0]["url"]: edition[0]}, brief_dir=brief_dir)
        self.assertEqual(len(client.calls), 1)
        saved = json.loads((brief_dir / "2026-11-20.json").read_text())["items"]["s1"]
        self.assertEqual(saved["summary_1line"], "Post 1 covers one topic in a sentence.")
        self.assertEqual(saved["brief"], default_brief("Post 1"))

    def test_a_ledger_card_whose_summary_matches_still_gets_its_brief_written(self):
        warm = self.summarizer(SummaryClient())
        warm.apply([make_item(1)])
        card = {"url": "https://example.com/post-1", "title": "Post 1", "story_key": "s1",
                "summary_1line": "Post 1 covers one topic in a sentence."}
        brief_dir = self._ledger_file({"s1": card})
        changed = summaries.apply_to_ledger(warm, "2026-11-20T12:00:00+00:00", {}, brief_dir=brief_dir)
        self.assertEqual(changed, 1)
        saved = json.loads((brief_dir / "2026-11-20.json").read_text())["items"]["s1"]
        self.assertEqual(saved["brief"], default_brief("Post 1"))

    def test_yesterdays_ledger_cards_still_in_the_24_hour_feed_are_summarized(self):
        # The default feed reads today's and yesterday's ledger files. A card
        # admitted late yesterday whose call failed must be retried today, or it
        # stays on the front page with no brief until it leaves the window.
        brief_dir = Path(self.tmp.name) / "brief"
        brief_dir.mkdir()
        for day, url in (("2026-11-18", "https://example.com/post-8"), ("2026-11-19", "https://example.com/post-9")):
            (brief_dir / f"{day}.json").write_text(json.dumps({"date": day, "items": {
                "s": {"url": url, "title": f"Post {url[-1]}", "story_key": "s",
                      "content_excerpt": "Fetched article body about phones. " * 20}}}), encoding="utf-8")
        client = SummaryClient()
        changed = summaries.apply_to_ledger(self.summarizer(client), "2026-11-20T01:00:00+00:00", {}, brief_dir=brief_dir)
        self.assertEqual(changed, 1)
        self.assertEqual(client.titles(), ["Post 9"])
        yesterday = json.loads((brief_dir / "2026-11-19.json").read_text())["items"]["s"]
        self.assertEqual(yesterday["brief"], default_brief("Post 9"))
        older = json.loads((brief_dir / "2026-11-18.json").read_text())["items"]["s"]
        self.assertNotIn("brief", older)

    def test_an_unchanged_ledger_is_not_rewritten(self):
        brief_dir = self._ledger_file({})
        path = brief_dir / "2026-11-20.json"
        before = path.stat().st_mtime_ns
        self.assertEqual(summaries.apply_to_ledger(self.summarizer(SummaryClient()), "2026-11-20T12:00:00+00:00", {}, brief_dir=brief_dir), 0)
        self.assertEqual(path.stat().st_mtime_ns, before)


class BuildWiringTest(SummarizerCase):
    """build_digest.run(): summaries reach latest.json and the ledger; a failing summarizer never fails the build."""

    def _run_build(self, for_build):
        import build_digest
        import ranking

        root = Path(self.tmp.name) / "repo"
        brief_dir = root / "data" / "brief"
        brief_dir.mkdir(parents=True)
        run_at = "2026-11-20T12:00:00+00:00"
        ledger_card = {"url": "https://example.com/post-1", "title": "Post 1", "story_key": "s1",
                       "summary_1line": "Hi HN, Sanchit here"}
        (brief_dir / "2026-11-20.json").write_text(json.dumps({"date": "2026-11-20", "items": {"s1": ledger_card}}))
        edition = [make_item(1)]
        patches = [
            patch.object(build_digest, "ROOT", root),
            patch.object(build_digest, "load_profile", return_value={}),
            patch.object(build_digest, "load_items_for_tier0", return_value=([make_item(1)], "raw", Path("items.json"))),
            patch.object(build_digest, "apply_pre_ranking", side_effect=lambda items: (items, {})),
            patch.object(build_digest, "load_source_health", return_value={}),
            patch.object(build_digest, "load_llm_cfg", return_value={}),
            patch.object(build_digest, "write_editorial_artifact"),
            patch.object(build_digest, "write_run_snapshot", return_value=(run_at, "run.json")),
            patch.object(build_digest, "record_judged_pool", return_value={}),
            patch.object(build_digest, "record_brief_ledger", return_value={}),
            patch.object(build_digest.summaries, "for_build", for_build),
            patch.object(brief_ledger, "BRIEF_DIR", brief_dir),
            patch.object(ranking, "run_ranking", return_value=(edition, {})),
            patch.dict(os.environ, {"TIER0_INCREMENTAL": "0"}),
        ]
        out = io.StringIO()
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        with redirect_stdout(out):
            build_digest.run()
        latest = json.loads((root / "data" / "processed" / "latest.json").read_text())
        ledger = json.loads((brief_dir / "2026-11-20.json").read_text())["items"]["s1"]
        return latest[0], ledger, out.getvalue()

    def test_latest_json_and_the_ledger_card_carry_the_summary(self):
        client = SummaryClient(lambda title: "RunAnywhere runs language models on phones offline.")
        card, ledger_card, log = self._run_build(lambda: self.summarizer(client))
        self.assertEqual(card["summary_1line"], "RunAnywhere runs language models on phones offline.")
        self.assertEqual(card["source_summary_1line"], "Hi HN, Sanchit here from RunAnywhere, we have been building")
        self.assertEqual(ledger_card["summary_1line"], card["summary_1line"])
        self.assertEqual(card["brief"], default_brief("Post 1"))
        self.assertEqual(ledger_card["brief"], card["brief"])
        self.assertEqual(len(client.calls), 1)  # the edition pass paid; the ledger pass hit the cache
        self.assertIn("summary_stats", log)
        self.assertEqual(list(summaries.load_store(self.store)), ["https://example.com/post-1"])

    def test_a_summarizer_that_cannot_start_leaves_the_build_and_the_text_alone(self):
        def broken():
            raise RuntimeError("policy file unreadable")

        card, ledger_card, log = self._run_build(broken)
        self.assertTrue(card["summary_1line"].startswith("Hi HN"))
        self.assertEqual(ledger_card["summary_1line"], "Hi HN, Sanchit here")
        self.assertIn("summary_step_failed stage=edition", log)


class LimitedSummaryClient(SummaryClient):
    """Refuses every request after ``allowed`` of them, like a key at its limit."""

    def __init__(self, allowed: int, **kwargs):
        super().__init__(**kwargs)
        self.allowed = allowed

    def create(self, **kwargs):
        if len(self.calls) >= self.allowed:
            self.calls.append(kwargs)
            raise APILimit("usage limit reached for this API key")
        return super().create(**kwargs)


if __name__ == "__main__":
    unittest.main()
