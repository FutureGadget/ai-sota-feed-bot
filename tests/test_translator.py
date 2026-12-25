"""Claude translator: parsing, retry, cost, budget ledger, prompt shape."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import translator as tr  # noqa: E402


def reply(payload, **usage):
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    u = {"input_tokens": 1000, "output_tokens": 100}
    u.update(usage)
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], usage=SimpleNamespace(**u))


class FakeClient:
    """Plays back queued replies and records every request."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.replies.pop(0)

    @property
    def user_text(self) -> str:
        return self.calls[-1]["messages"][0]["content"]


class OutputLimitedModel:
    """Translates every field it is sent, and stops at ``max_tokens`` like the API.

    The reply's length is modelled at 0.5 output tokens per source character. That
    is inside what the Korean topic runs of 2026-11-29 to 12-01 measured: a
    24,355-character page fit in 16,000 tokens and a 48,006-character page did not.
    """

    TOKENS_PER_SOURCE_CHAR = 0.5

    def __init__(self):
        self.calls: list[dict] = []
        self.stop_reasons: list[str] = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        user = kwargs["messages"][0]["content"]
        fields = json.loads(user.rsplit("exactly these keys:\n", 1)[1])
        text = json.dumps({k: "번역문" for k in fields}, ensure_ascii=False)
        needed = int(sum(len(v) for v in fields.values()) * self.TOKENS_PER_SOURCE_CHAR)
        limit = kwargs["max_tokens"]
        if needed > limit:
            self.stop_reasons.append("max_tokens")
            cut = reply(text[: len(text) * limit // needed], output_tokens=limit)
            cut.stop_reason = "max_tokens"
            return cut
        self.stop_reasons.append("end_turn")
        whole = reply(text, output_tokens=needed)
        whole.stop_reason = "end_turn"
        return whole


def clock(year: int, month: int):
    return lambda: datetime(year, month, 15, 12, 0, tzinfo=timezone.utc)


class TranslateTest(unittest.TestCase):
    def test_output_budget_grows_with_the_job_and_stays_within_the_sdk_limit(self):
        small = FakeClient(reply({"title": "제목"}))
        tr.translate([tr.Job("k", {"title": "Title"})], "ko", "feed", client=small)
        self.assertEqual(small.calls[0]["max_tokens"], tr.MIN_OUTPUT_TOKENS)
        page = FakeClient(reply({"0": "본문"}))
        tr.translate([tr.Job("k", {"0": "word " * 1000})], "ko", "static", client=page)
        self.assertGreater(page.calls[0]["max_tokens"], tr.MIN_OUTPUT_TOKENS)
        largest = FakeClient(reply({"0": "본문"}))
        tr.translate([tr.Job("k", {"0": "x" * tr.MAX_PART_CHARS})], "ko", "static", client=largest)
        self.assertEqual(largest.calls[0]["max_tokens"], tr.MAX_OUTPUT_TOKENS)

    def test_a_failed_part_reports_the_parts_that_worked_and_what_every_attempt_cost(self):
        job = tr.Job("topic/long", {"0": "a" * 20, "1": "b" * 20, "2": "c" * 20})
        client = FakeClient(reply({"0": "가"}), reply("nope"), reply("still nope"), reply({"2": "다"}))
        with patch.object(tr, "MAX_PART_CHARS", 20), self.assertRaises(tr.PartialTranslation) as raised:
            tr.translate([job], "ko", "static", client=client)
        self.assertEqual(raised.exception.fields, {"0": "가", "2": "다"})
        self.assertEqual(len(client.calls), 4, "the part after the failed one is still asked for")
        self.assertAlmostEqual(raised.exception.cost_usd, 4 * tr.cost_usd(tr.model_for("static"), reply({}).usage), places=6)
        self.assertIsInstance(raised.exception, tr.TranslationError, "a caller that keeps nothing still sees a failed job")

    def test_a_job_with_no_part_that_worked_fails_as_before(self):
        client = FakeClient(reply("nope"), reply("still nope"))
        with self.assertRaises(tr.TranslationError) as raised:
            tr.translate([tr.Job("k", {"0": "word"})], "ko", "static", client=client)
        self.assertNotIsInstance(raised.exception, tr.PartialTranslation)

    def test_a_page_too_long_for_one_reply_is_translated_in_parts_that_each_fit(self):
        model = OutputLimitedModel()
        fields = {str(i): "word " * 63 for i in range(151)}  # 47,565 chars, like topic/agent-latency
        job = tr.Job("topic/agent-latency", fields, context="Agent latency")
        [res] = tr.translate([job], "ko", "static", client=model)
        self.assertEqual(list(res.fields), list(fields))
        self.assertGreater(len(model.calls), 1)
        self.assertEqual(set(model.stop_reasons), {"end_turn"})

    def test_every_part_of_a_large_page_has_twice_its_expected_reply_as_its_limit(self):
        # 79,920 characters in 281 fields, like topic/agent-evaluation, which hit
        # a 15,626-token limit in one 15,626-character part on 2026-12-04.
        sizes = [100 + (i * 37) % 450 for i in range(281)]
        fields = {str(i): "x" * n for i, n in enumerate(sizes)}
        sent = []

        def spy(**kwargs):
            sent.append(kwargs)
            return {k: "번역" for k in kwargs["keys"]}, 0.0

        with patch.object(tr, "request_json", spy):
            [res] = tr.translate([tr.Job("topic/agent-evaluation", fields)], "ko", "static", client=FakeClient())
        self.assertEqual(len(res.fields), 281)
        self.assertGreater(len(sent), 1)
        for call in sent:
            expected_reply = call["field_chars"] * tr.OUTPUT_TOKENS_PER_CHAR
            self.assertLessEqual(2 * expected_reply, tr._max_tokens(call["field_chars"]))
            self.assertLessEqual(tr._max_tokens(call["field_chars"]), tr.MAX_OUTPUT_TOKENS)

    def test_a_field_too_long_to_ever_fit_fails_its_job_before_any_call(self):
        client = FakeClient()
        job = tr.Job("topic/huge", {"0": "short", "1": "x" * (tr.MAX_PART_CHARS + 1)})
        with self.assertRaisesRegex(tr.TranslationError, r"topic/huge: field 1 has \d+ characters"):
            tr.translate([job], "ko", "static", client=client)
        self.assertEqual(client.calls, [])

    def test_a_job_split_into_parts_asks_for_its_brief_once(self):
        model = OutputLimitedModel()
        fields = {str(i): "word " * 63 for i in range(151)}
        [res] = tr.translate([tr.Job("k", fields, context="Body.", brief=True)], "ko", "static", client=model)
        asked = [c for c in model.calls if tr.BRIEF_REQUEST in c["messages"][0]["content"]]
        self.assertEqual(len(asked), 1)
        self.assertEqual(res.fields[tr.BRIEF], "번역문")

    def test_returns_parsed_fields_in_job_order(self):
        client = FakeClient(reply({"title": "에이전트 공개", "summary": "요약"}))
        job = tr.Job("k1", {"title": "Agents ship", "summary": "A summary"})
        [res] = tr.translate([job], "ko", "feed", client=client)
        self.assertEqual(res.key, "k1")
        self.assertEqual(res.fields, {"title": "에이전트 공개", "summary": "요약"})
        self.assertEqual(len(client.calls), 1)
        # Sonnet 5.5 rejects a disabled-thinking request; the feed surface sets none.
        self.assertNotIn("thinking", client.calls[0])

    def test_a_brief_job_asks_for_the_brief_and_returns_it(self):
        client = FakeClient(reply({"title": "제목", tr.BRIEF: "기사 요약입니다."}))
        job = tr.Job("k", {"title": "Title"}, "The article body.", brief=True)
        [res] = tr.translate([job], "ko", "feed", client=client)
        self.assertEqual(res.fields, {"title": "제목", tr.BRIEF: "기사 요약입니다."})
        self.assertIn(tr.BRIEF_REQUEST, client.user_text)
        self.assertIn('"brief"', client.calls[0]["system"][0]["text"])

    def test_a_brief_needs_context_and_is_written_even_when_no_field_needs_translating(self):
        nothing = FakeClient()
        [res] = tr.translate([tr.Job("k", {"title": "제목"}, "", brief=True)], "ko", "feed", client=nothing)
        self.assertEqual(nothing.calls, [])
        self.assertEqual(res.fields, {"title": "제목"})

        client = FakeClient(reply({tr.BRIEF: "요약."}))
        [res] = tr.translate([tr.Job("k", {"title": "제목"}, "Body.", brief=True)], "ko", "feed", client=client)
        self.assertEqual(res.fields, {"title": "제목", tr.BRIEF: "요약."})

    def test_accepts_a_fenced_json_reply(self):
        client = FakeClient(reply('```json\n{"title": "제목"}\n```'))
        [res] = tr.translate([tr.Job("k", {"title": "Title"})], "ko", "feed", client=client)
        self.assertEqual(res.fields, {"title": "제목"})

    def test_strings_without_latin_letters_skip_the_call(self):
        client = FakeClient()
        job = tr.Job("k", {"title": "이미 한국어", "n": "2026", "empty": ""})
        [res] = tr.translate([job], "ko", "feed", client=client)
        self.assertEqual(client.calls, [])
        self.assertEqual(res.fields, job.fields)
        self.assertEqual(res.cost_usd, 0.0)

    def test_only_latin_fields_are_sent_and_the_rest_kept(self):
        client = FakeClient(reply({"title": "제목"}))
        job = tr.Job("k", {"title": "Title", "note": "이미 한국어"})
        [res] = tr.translate([job], "ko", "feed", client=client)
        self.assertEqual(res.fields, {"title": "제목", "note": "이미 한국어"})
        self.assertNotIn("이미 한국어", client.user_text)

    def test_bad_json_retries_once_then_succeeds(self):
        client = FakeClient(reply("not json"), reply({"title": "제목"}))
        [res] = tr.translate([tr.Job("k", {"title": "Title"})], "ko", "feed", client=client)
        self.assertEqual(res.fields, {"title": "제목"})
        self.assertEqual(len(client.calls), 2)

    def test_bad_json_twice_raises(self):
        client = FakeClient(reply("nope"), reply("still nope"))
        with self.assertRaises(tr.TranslationError):
            tr.translate([tr.Job("k", {"title": "Title"})], "ko", "feed", client=client)
        self.assertEqual(len(client.calls), 2)

    def test_wrong_keys_are_rejected(self):
        for bad in ({"titel": "x"}, {"title": "x", "extra": "y"}, {}, {"title": 3}, ["title"]):
            with self.subTest(bad=bad):
                client = FakeClient(reply(bad), reply(bad))
                with self.assertRaises(tr.TranslationError):
                    tr.translate([tr.Job("k", {"title": "Title"})], "ko", "feed", client=client)

    def test_cost_comes_from_usage_including_cache_tokens(self):
        usage = dict(
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            cache_read_input_tokens=1_000_000,
            cache_creation_input_tokens=1_000_000,
        )
        client = FakeClient(reply({"title": "제목"}, **usage))
        [res] = tr.translate([tr.Job("k", {"title": "Title"})], "ko", "feed", client=client)
        self.assertAlmostEqual(res.cost_usd, 2.00 + 10.00 + 0.10 + 2.50)

    def test_cost_sums_a_retry(self):
        client = FakeClient(reply("bad", input_tokens=1_000_000, output_tokens=0),
                            reply({"title": "제목"}, input_tokens=1_000_000, output_tokens=0))
        [res] = tr.translate([tr.Job("k", {"title": "Title"})], "ko", "feed", client=client)
        self.assertAlmostEqual(res.cost_usd, 4.00)

    def test_system_prompt_is_cached_and_carries_glossary_and_style(self):
        client = FakeClient(reply({"title": "제목"}))
        tr.translate([tr.Job("k", {"title": "Title"})], "ko", "feed", client=client)
        [block] = client.calls[0]["system"]
        self.assertEqual(block["cache_control"], {"type": "ephemeral"})
        for term in ("Claude Opus", "MCP", "Hugging Face"):
            self.assertIn(term, block["text"])
        self.assertIn("Korean", block["text"])
        self.assertIn("-다", block["text"])
        self.assertEqual(client.calls[0]["model"], "claude-sonnet-5-5")

    def test_context_is_truncated_to_the_policy_limit(self):
        client = FakeClient(reply({"title": "제목"}))
        limit = json.loads((ROOT / "config" / "translation.json").read_text())["max_context_chars"]
        job = tr.Job("k", {"title": "Title"}, context="a" * limit + "TAILMARK")
        tr.translate([job], "ko", "feed", client=client)
        self.assertIn("a" * limit, client.user_text)
        self.assertNotIn("TAILMARK", client.user_text)

    def test_context_comes_before_the_fields(self):
        client = FakeClient(reply({"title": "제목"}))
        tr.translate([tr.Job("k", {"title": "Title"}, context="CTXMARK")], "ko", "feed", client=client)
        text = client.user_text
        self.assertLess(text.index("CTXMARK"), text.index('"title"'))


class LedgerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "spend.json"

    def ledger(self, month=(2026, 11)):
        return tr.Ledger(self.path, now=clock(*month))

    def test_spend_is_recorded_without_any_cap(self):
        ledger = self.ledger()
        ledger.record(1_000_000.0)
        big = dict(input_tokens=1_000_000, output_tokens=0)
        client = FakeClient(reply({"title": "a"}, **big), reply({"title": "b"}, **big))
        jobs = [tr.Job("k1", {"title": "One"}), tr.Job("k2", {"title": "Two"})]
        tr.translate(jobs, "ko", "feed", client=client, ledger=ledger)
        self.assertEqual(len(client.calls), 2)
        self.assertFalse(hasattr(ledger, "reserve"))

    def test_translate_records_actual_cost(self):
        ledger = self.ledger()
        client = FakeClient(reply({"title": "제목"}, input_tokens=1_000_000, output_tokens=0))
        tr.translate([tr.Job("k", {"title": "Title"})], "ko", "feed", client=client, ledger=ledger)
        state = json.loads(self.path.read_text())
        self.assertEqual(state["month"], "2026-11")
        self.assertAlmostEqual(state["usd"], 2.0)
        self.assertEqual(state["history"][0]["key"], "k")

    def test_a_new_month_resets_spend_and_keeps_history(self):
        self.ledger(month=(2026, 10)).record(0.9, key="old")
        november = self.ledger(month=(2026, 11))
        self.assertEqual(november.spent, 0.0)
        november.record(0.1, key="new")
        state = json.loads(self.path.read_text())
        self.assertEqual(state["month"], "2026-11")
        self.assertAlmostEqual(state["usd"], 0.1)
        self.assertEqual([h["key"] for h in state["history"]], ["old", "new"])

    def test_history_is_capped(self):
        ledger = self.ledger()
        for i in range(tr.LEDGER_HISTORY_CAP + 5):
            ledger.record(0.001, key=str(i))
        history = json.loads(self.path.read_text())["history"]
        self.assertEqual(len(history), tr.LEDGER_HISTORY_CAP)
        self.assertEqual(history[-1]["key"], str(tr.LEDGER_HISTORY_CAP + 4))

    def test_write_leaves_no_temp_files(self):
        self.ledger().record(0.1)
        self.assertEqual([p.name for p in self.path.parent.iterdir()], [self.path.name])



class ParseTest(unittest.TestCase):
    """A reply with one of two slips in its JSON is read; anything less certain is refused."""

    def test_a_line_break_written_inside_a_string_is_read(self):
        text = '{"107": "<p>첫 문단.</p>\n<p>둘째 문단.</p>"}'
        self.assertEqual(tr._parse(text, {"107"}), {"107": "<p>첫 문단.</p>\n<p>둘째 문단.</p>"})

    def test_bare_double_quotes_inside_values_are_read(self):
        text = '{"0": "<a href="/topic/mcp">MCP</a>는 "도구"를 잇는다.", "1": "이미 \\"이스케이프\\"된 값",\n "2": "끝"}'
        self.assertEqual(tr._parse(text, {"0", "1", "2"}), {
            "0": '<a href="/topic/mcp">MCP</a>는 "도구"를 잇는다.', "1": '이미 "이스케이프"된 값', "2": "끝",
        })
        fenced = '```json\n{"title": "그는 "아니"라고 했다"}\n```'
        self.assertEqual(tr._parse(fenced, {"title"}), {"title": '그는 "아니"라고 했다'})

    def test_a_remark_after_the_object_is_dropped(self):
        # The reply of topic/agent-benchmarks that failed two runs, 2026-12-07.
        text = '{"1": "요약", "107": "<p>직접 테스트하는 것이 좋다.</p>"}\n\nWait — I must output only JSON; the above is the JSON object.'
        self.assertEqual(tr._parse(text, {"1", "107"}), {"1": "요약", "107": "<p>직접 테스트하는 것이 좋다.</p>"})
        self.assertIsNone(tr._parse('{"1": "하나"}\n{"1": "둘"}', {"1"}), "two answers")
        self.assertIsNone(tr._parse('{"1": "초안"}\n\nCorrection: field 1 should read "최종".', {"1"}), "a correction")
        self.assertIsNone(tr._parse('{"1": "초안"}\n\nActually, the corrected version is:', {"1"}, cut_off=True))
        # A bare quote before a brace ends the object early: the rest is the value, not a remark.
        self.assertEqual(tr._parse('{"1": "하나", "2": "템플릿은 "}"로 닫는다"}', {"1", "2"}), {"1": "하나", "2": '템플릿은 "}"로 닫는다'})
        self.assertIsNone(tr._parse('{"1": "템플릿은 "}"로 닫는다. 그리고 이어서 길게', {"1"}, cut_off=True))
        self.assertIsNone(tr._parse(text, {"1", "107", "108"}), "the object still needs every key")
        self.assertEqual(tr._unparsed(text, {"1", "107", "108"}), "its keys were ['1', '107']")

    def test_a_reply_whose_values_cannot_be_told_apart_is_refused(self):
        for text in (
            '{"0": "값 "하나"", "1": "둘", "0": "셋"}',  # a key twice
            '{"0": "값 "하나""}',  # a key missing
            '{"0": "값 "하나"", "1": "잘린',  # cut off
            '설명: {"0": "값 "하나"", "1": "둘"}',  # not an object alone
            '{"0": "값 "하나"", "1": 2}',  # a value that is no string
            '{"0": "값 "하나"", "1": "둘" "2": "셋"}',  # a key nobody asked for
            '{"note": "1은 영어로 둠", "0": "값 "하나"", "1": "둘"}',  # one before the first key
            '{ 번역할 수 없음. "0": "값 "하나"", "1": "둘"}',  # prose before the first key
        ):
            with self.subTest(text=text):
                self.assertIsNone(tr._parse(text, {"0", "1"}))

    def test_a_refused_reply_is_reported_with_the_text_around_the_place_it_broke(self):
        client = FakeClient(reply('{"0": "하나", "1": "둘" "2": "셋"}'), reply('{"0": "하나"}'))
        self.assertIsNone(tr._parse('{"0": "하나", "1": "둘" "2": "셋"}', {"0", "1"}))
        with self.assertRaises(tr.TranslationError) as raised:
            tr.request_json(model="claude-haiku-5-5", system_text="s", user="u", keys={"0", "1"}, field_chars=10,
                            key="topic/x", surface="static", client=client)
        self.assertIn("topic/x: reply was not a JSON object with keys ['0', '1']: its keys were ['0']", str(raised.exception))
        self.assertIn("near", tr._unparsed('{"0": "하나", "1": "둘" "2": "셋"}', {"0", "1"}))
        self.assertIn('"둘" "2"', tr._unparsed('{"0": "하나", "1": "둘" "2": "셋"}', {"0", "1"}))


    def test_a_reply_cut_off_at_the_output_limit_is_not_repaired(self):
        # Cut right after `"}`, so the repair would take the half value as whole.
        text = '{"0": "<a href="/topic/mcp">MCP</a>", "1": "<p>Pass <code>{"strict"}'
        self.assertEqual(tr._parse(text, {"0", "1"})["1"], '<p>Pass <code>{"strict')
        cut = reply(text)
        cut.stop_reason = "max_tokens"
        client = FakeClient(cut)
        with self.assertRaisesRegex(tr.TranslationError, "output limit"):
            tr.request_json(model="claude-haiku-5-5", system_text="s", user="u", keys={"0", "1"}, field_chars=10,
                            key="topic/x", surface="static", client=client)
        self.assertEqual(len(client.calls), 1)


class RetiredTranslatorsTest(unittest.TestCase):
    def test_the_policy_names_translators_and_none_of_them_is_in_use(self):
        retired = tr.retired_translators()
        self.assertIn("google-translate-v2", retired)
        for surface in ("static", "feed", "summary"):
            self.assertNotIn(tr.model_for(surface), retired)


class RequestJsonTest(unittest.TestCase):
    def _call(self, client, **extra):
        return tr.request_json(
            model="claude-haiku-5-5",
            system_text="sys",
            user="user",
            keys={"summary"},
            field_chars=100,
            key="k",
            surface="summary",
            client=client,
            **extra,
        )

    def test_returns_parsed_fields_and_cost_and_records_the_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = tr.Ledger(Path(tmp) / "spend.json", now=clock(2026, 11))
            fields, cost = self._call(FakeClient(reply({"summary": "One sentence."})), ledger=ledger)
            self.assertEqual(fields, {"summary": "One sentence."})
            self.assertGreater(cost, 0)
            entry = json.loads((Path(tmp) / "spend.json").read_text())["history"][0]
            self.assertEqual((entry["key"], entry["surface"]), ("k", "summary"))
            self.assertAlmostEqual(ledger.spent, cost, places=6)

    def test_retries_once_then_raises_and_both_attempts_are_charged(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = tr.Ledger(Path(tmp) / "spend.json", now=clock(2026, 11))
            client = FakeClient(reply("nope"), reply("still nope"))
            with self.assertRaises(tr.TranslationError):
                self._call(client, ledger=ledger)
            self.assertEqual(len(client.calls), 2)
            self.assertGreater(ledger.spent, 0)

    def test_max_tokens_override(self):
        client = FakeClient(reply({"summary": "x"}))
        self._call(client, max_tokens=300)
        self.assertEqual(client.calls[0]["max_tokens"], 300)

    def test_a_reply_cut_off_at_the_output_limit_is_not_sent_again(self):
        cut = reply('{"summary": "One sen', output_tokens=300)
        cut.stop_reason = "max_tokens"
        client = FakeClient(cut, cut)
        with self.assertRaisesRegex(tr.TranslationError, "300-token output limit"):
            self._call(client, max_tokens=300)
        self.assertEqual(len(client.calls), 1)

    def test_an_unreadable_reply_is_quoted_in_the_error(self):
        # The run's log is the only place the cause can be read afterwards.
        client = FakeClient(reply("nope"), reply('{"summary": "half " quoted"}' + "x" * 400))
        with self.assertRaises(tr.TranslationError) as raised:
            self._call(client)
        message = str(raised.exception)
        self.assertIn('{"summary": "half " quoted"}', message, "the last reply, from its start")
        self.assertLess(len(message), 400, "a long reply is cut")


class IsConfiguredTest(unittest.TestCase):
    def _env(self, **env):
        keep = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
        return patch.dict(os.environ, {**keep, **env}, clear=True)

    def test_false_without_any_credential(self):
        with self._env():
            self.assertFalse(tr.is_configured())

    def test_api_key_or_auth_token(self):
        with self._env(ANTHROPIC_API_KEY="k"):
            self.assertTrue(tr.is_configured())
        with self._env(ANTHROPIC_AUTH_TOKEN="t"):
            self.assertTrue(tr.is_configured())

    def test_identity_token_file_must_exist_and_have_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            token = Path(tmp) / "jwt"
            with self._env(ANTHROPIC_IDENTITY_TOKEN_FILE=str(token)):
                self.assertFalse(tr.is_configured())
                token.write_text("\n")
                self.assertFalse(tr.is_configured())
                token.write_text("eyJ...")
                self.assertTrue(tr.is_configured())


    def test_a_github_actions_job_counts_as_configured(self):
        with self._env(**GITHUB_OIDC_ENV):
            self.assertTrue(tr.is_configured())


GITHUB_OIDC_ENV = {
    "ACTIONS_ID_TOKEN_REQUEST_URL": "set-per-test",
    "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "runner-request-token",
    "ANTHROPIC_FEDERATION_RULE_ID": "fdrl_test",
    "ANTHROPIC_ORGANIZATION_ID": "org-test",
    "ANTHROPIC_SERVICE_ACCOUNT_ID": "svac_test",
    "ANTHROPIC_WORKSPACE_ID": "wrkspc_test",
}


class GithubWorkloadIdentityTest(unittest.TestCase):
    """make_client in a GitHub Actions job, against a local fake of GitHub's OIDC
    endpoint and Anthropic's token exchange, which accepts each identity token
    once like the real one (a repeated ``jti`` gets HTTP 401)."""

    def setUp(self):
        import http.server
        import threading

        self.issued = 0
        self.assertions: list[str] = []
        test = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, status, payload):
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                assert "audience=https%3A%2F%2Fapi.anthropic.com" in self.path, self.path
                assert self.headers["Authorization"] == "Bearer runner-request-token"
                test.issued += 1
                self.reply(200, {"value": f"jwt-{test.issued}"})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path.startswith("/v1/oauth/token"):
                    if body["assertion"] in test.assertions:
                        return self.reply(401, {"error": {"type": "authentication_error", "message": "Authentication failed"}})
                    test.assertions.append(body["assertion"])
                    return self.reply(200, {"access_token": f"at-{len(test.assertions)}", "expires_in": 3600, "token_type": "Bearer"})
                self.reply(200, {
                    "id": "msg_1", "type": "message", "role": "assistant", "model": "m",
                    "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                })

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://localhost:{self.server.server_address[1]}"
        keep = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
        env = {**keep, **GITHUB_OIDC_ENV, "ANTHROPIC_BASE_URL": self.base,
               "ACTIONS_ID_TOKEN_REQUEST_URL": f"{self.base}/oidc?api-version=2.0"}
        self._env = patch.dict(os.environ, env, clear=True)
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self.server.shutdown()
        self.server.server_close()

    def call(self, client):
        client.messages.create(model="m", max_tokens=1, messages=[{"role": "user", "content": "hi"}])

    def test_each_client_in_a_job_exchanges_its_own_identity_token(self):
        # Two builders in one job (summaries, then the Korean feed) each build a client.
        for _ in range(2):
            self.call(tr.make_client())
        self.assertEqual(self.assertions, ["jwt-1", "jwt-2"])

    def test_one_client_exchanges_once_for_many_calls(self):
        client = tr.make_client()
        for _ in range(3):
            self.call(client)
        self.assertEqual(self.assertions, ["jwt-1"])


if __name__ == "__main__":
    unittest.main()


class ApiLimitTest(unittest.TestCase):
    def err(self, status, message):
        e = RuntimeError(message)
        e.status_code = status
        return e

    def test_rate_and_spend_limits_count_and_other_errors_do_not(self):
        self.assertTrue(tr.is_api_limit(self.err(429, "rate_limit_error")))
        self.assertTrue(tr.is_api_limit(self.err(400, "You have reached your specified API usage limits")))
        self.assertTrue(tr.is_api_limit(self.err(400, "Your credit balance is too low")))
        self.assertFalse(tr.is_api_limit(self.err(400, "messages: field required")))
        self.assertFalse(tr.is_api_limit(self.err(500, "overloaded")))
        self.assertFalse(tr.is_api_limit(RuntimeError("reply was not JSON")))
