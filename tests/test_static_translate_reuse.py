"""scripts/translate.py field reuse: only English that changed is sent to the model."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import re
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import translate as static_translate  # noqa: E402
from claude_fakes import PREFIX, EchoClient, LimitedClient, reply  # noqa: E402

LEDGER = "data/i18n/translation_spend.json"
TOPIC_FIELDS = ["title", "summary", "entries[].title", "entries[].html"]


def entry(n: int) -> dict:
    return {"date": f"2026-12-{n:02d}", "title": f"Entry {n}", "html": f"<p>Body of entry {n}.</p>", "url": f"https://x/{n}"}


def topic(entries: list[dict], *, locale: str = "ko", source_hash: str = "h1", evidence: str = "e") -> dict:
    return {
        "surface": "topic",
        "locale": locale,
        "id": "agent-memory",
        "source_path": "/topic/agent-memory",
        "source_hash": source_hash,
        "status": "missing",
        "title": "Agent memory",
        "source": {
            "slug": "agent-memory", "title": "Agent memory", "summary": "How agents remember.",
            "evidence": evidence, "entries": entries,
        },
        "contract": {"translated_fields": TOPIC_FIELDS},
        "artifact_path": f"data/i18n/{locale}/topic/agent-memory.json",
    }


def english(candidate: dict) -> list[str]:
    return [text for _, text in static_translate._candidate_entries(candidate)]


class PlanPageTests(unittest.TestCase):
    """The pure reuse decision."""

    def setUp(self):
        self.page = topic([entry(1), entry(2)])
        self.entries = static_translate._candidate_entries(self.page)
        self.old = {
            "title": "번역 제목", "summary": "번역 요약",
            "entries": [{"title": "번역 1", "html": "<p>번역 1</p>"}, {"title": "번역 2", "html": "<p>번역 2</p>"}],
            static_translate.i18n_fields.FIELD_RECORD_KEY: static_translate.i18n_fields.field_record(self.entries, 1),
        }

    def test_a_retired_translators_artifact_queues_every_field(self):
        retired = {**self.old, "model": "google-translate-v2"}
        plan = static_translate.plan_page(retired, self.entries, 1)
        self.assertEqual((plan.reused, plan.queued), ({}, list(range(len(self.entries)))))

    def test_no_old_artifact_queues_every_field(self):
        plan = static_translate.plan_page(None, self.entries, 1)
        self.assertEqual((plan.reused, plan.queued), ({}, list(range(6))))

    def test_an_artifact_without_the_record_queues_every_field(self):
        del self.old[static_translate.i18n_fields.FIELD_RECORD_KEY]
        plan = static_translate.plan_page(self.old, self.entries, 1)
        self.assertEqual((plan.reused, plan.queued), ({}, list(range(6))))

    def test_another_version_queues_every_field(self):
        plan = static_translate.plan_page(self.old, self.entries, 2)
        self.assertEqual((plan.reused, plan.queued), ({}, list(range(6))))

    def test_reuse_is_by_english_content_not_by_address(self):
        reordered = static_translate._candidate_entries(topic([entry(2), entry(1)]))
        plan = static_translate.plan_page(self.old, reordered, 1)
        self.assertEqual(plan.queued, [])
        self.assertEqual(
            [plan.reused[i] for i in range(6)],
            ["번역 제목", "번역 요약", "번역 2", "번역 1", "<p>번역 2</p>", "<p>번역 1</p>"],
        )

    def test_the_record_holds_a_hash_per_address_and_no_text(self):
        record = self.old[static_translate.i18n_fields.FIELD_RECORD_KEY]
        self.assertEqual(record["version"], 1)
        self.assertEqual(
            list(record["fields"]),
            ["title", "summary", "entries[0].title", "entries[1].title", "entries[0].html", "entries[1].html"],
        )
        self.assertEqual(record["fields"]["title"], static_translate.i18n_fields.field_hash("Agent memory"))
        self.assertEqual(len(record["fields"]["title"]), static_translate.i18n_fields.HASH_CHARS)
        self.assertEqual(static_translate.i18n_fields.parse_address("entries[1].html"), ["entries", 1, "html"])


class EmphasisClient(EchoClient):
    """Translates like EchoClient, and wraps the body of each ``html`` field ``adds_emphasis``
    picks in a tag the English does not have, as the model sometimes does."""

    def __init__(self, adds_emphasis):
        super().__init__()
        self.adds_emphasis = adds_emphasis

    def create(self, **kwargs):
        self.calls.append(kwargs)
        fields = self.requested_fields(kwargs)
        return reply({
            key: PREFIX + (text.replace("<p>", "<p><em>").replace("</p>", "</em></p>") if self.adds_emphasis(text) else text)
            for key, text in fields.items()
        })


class ReuseRunBase(unittest.TestCase):
    """A scratch repository root and an offline client for whole runs."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for stack in (
            patch.object(static_translate, "ROOT", self.root),
            patch.object(static_translate, "_rebuild_playbook_i18n_index"),
        ):
            stack.start()
            self.addCleanup(stack.stop)

    def run_translate(self, items, client, *, include_fresh=False) -> int:
        with patch.object(static_translate.exporter, "build_export", return_value={"items": copy.deepcopy(items)}):
            return static_translate.translate_candidates(
                locale=items[0]["locale"], surfaces=None, target_id=None, limit=10,
                dry_run=False, include_fresh=include_fresh, client=client,
            ).exit_code

    def artifact(self, candidate) -> dict:
        return json.loads((self.root / candidate["artifact_path"]).read_text())

    def sent(self, client) -> list[str]:
        return [text for fields in client.requested for text in fields.values()]

    def ledger_bytes(self) -> bytes | None:
        path = self.root / LEDGER
        return path.read_bytes() if path.exists() else None

    def first_translation(self, page) -> None:
        client = EchoClient()
        self.assertEqual(self.run_translate([page], client), 0)
        self.assertEqual(self.sent(client), english(page))


class ReuseRunTests(ReuseRunBase):
    """Whole runs with an offline client: what is sent, what is written, what is paid."""

    def test_a_first_translation_writes_the_record(self):
        page = topic([entry(1), entry(2)])
        self.first_translation(page)

        artifact = self.artifact(page)
        record = artifact[static_translate.i18n_fields.FIELD_RECORD_KEY]
        self.assertEqual(record["version"], 1)
        for path, digest in record["fields"].items():
            address = static_translate.i18n_fields.parse_address(path)
            source_text = static_translate.i18n_fields.value_at(page["source"], address)
            self.assertEqual(digest, static_translate.i18n_fields.field_hash(source_text))
            self.assertEqual(static_translate.i18n_fields.value_at(artifact, address), PREFIX + source_text)
        self.assertEqual(len(record["fields"]), 6)

    def test_an_appended_entry_sends_only_its_strings(self):
        self.first_translation(topic([entry(1), entry(2)]))
        # The wiki adds the newest entry first, so every older entry moves down one index.
        grown = topic([entry(3), entry(1), entry(2)], source_hash="h2")
        client = EchoClient()

        self.assertEqual(self.run_translate([grown], client), 0)

        self.assertEqual(sorted(self.sent(client)), sorted(["Entry 3", "<p>Body of entry 3.</p>"]))
        artifact = self.artifact(grown)
        self.assertEqual([e["title"] for e in artifact["entries"]], [PREFIX + f"Entry {n}" for n in (3, 1, 2)])
        self.assertEqual(artifact["entries"][1]["html"], PREFIX + "<p>Body of entry 1.</p>")
        self.assertEqual(artifact["entries"][2]["url"], "https://x/2")
        self.assertEqual(artifact["source_hash"], "h2")

    def test_unchanged_english_refreshes_the_artifact_without_a_call_or_a_charge(self):
        self.first_translation(topic([entry(1), entry(2)]))
        ledger_before = self.ledger_bytes()
        refreshed = topic([entry(1), entry(2)], source_hash="h2", evidence="new evidence list")
        client = EchoClient()

        self.assertEqual(self.run_translate([refreshed], client), 0)

        self.assertEqual(client.calls, [])
        self.assertEqual(self.ledger_bytes(), ledger_before)
        artifact = self.artifact(refreshed)
        self.assertEqual(artifact["source_hash"], "h2")
        self.assertEqual(artifact["evidence"], "new evidence list")
        self.assertEqual(artifact["summary"], PREFIX + "How agents remember.")

    def test_a_reordered_or_shortened_page_is_fully_reused(self):
        self.first_translation(topic([entry(1), entry(2), entry(3)]))
        client = EchoClient()

        self.assertEqual(self.run_translate([topic([entry(3), entry(1)], source_hash="h2")], client), 0)

        self.assertEqual(client.calls, [])
        titles = [e["title"] for e in self.artifact(topic([]))["entries"]]
        self.assertEqual(titles, [PREFIX + "Entry 3", PREFIX + "Entry 1"])

    def test_an_edited_entry_is_sent_again(self):
        self.first_translation(topic([entry(1), entry(2)]))
        edited = entry(2) | {"html": "<p>Body of entry 2, corrected.</p>"}
        client = EchoClient()

        self.assertEqual(self.run_translate([topic([entry(1), edited], source_hash="h2")], client), 0)

        self.assertEqual(self.sent(client), ["<p>Body of entry 2, corrected.</p>"])
        self.assertEqual(self.artifact(topic([]))["entries"][1]["html"], PREFIX + "<p>Body of entry 2, corrected.</p>")

    def test_a_version_bump_sends_every_field_again(self):
        page = topic([entry(1), entry(2)])
        self.first_translation(page)
        client = EchoClient()

        with patch.object(static_translate.translator, "field_version", return_value=2):
            self.assertEqual(self.run_translate([topic([entry(1), entry(2)], source_hash="h2")], client), 0)

        self.assertEqual(self.sent(client), english(page))
        self.assertEqual(self.artifact(page)[static_translate.i18n_fields.FIELD_RECORD_KEY]["version"], 2)

    def test_include_fresh_sends_every_field_again(self):
        page = topic([entry(1), entry(2)])
        self.first_translation(page)
        client = EchoClient()

        self.assertEqual(self.run_translate([page], client, include_fresh=True), 0)

        self.assertEqual(self.sent(client), english(page))

    def test_an_artifact_written_before_the_record_is_translated_whole_once(self):
        page = topic([entry(1), entry(2)])
        legacy = {"locale": "ko", "source_hash": "h0", "title": "옛 제목", "entries": [{"title": "옛 1"}]}
        path = self.root / page["artifact_path"]
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(legacy, ensure_ascii=False))
        client = EchoClient()

        self.assertEqual(self.run_translate([page], client), 0)

        self.assertEqual(self.sent(client), english(page))
        self.assertIn(static_translate.i18n_fields.FIELD_RECORD_KEY, self.artifact(page))
        again = EchoClient()
        self.assertEqual(self.run_translate([topic([entry(1), entry(2)], source_hash="h2")], again), 0)
        self.assertEqual(again.calls, [])

    # An ``html`` translation whose tags differ from the English is never shown,
    # so it must be asked for again.
    def test_a_translation_that_changed_the_markup_is_not_kept_and_is_asked_for_again(self):
        fields = static_translate.i18n_fields
        page = topic([entry(1), entry(2)])
        self.assertEqual(self.run_translate([page], EmphasisClient(lambda text: "entry 2" in text)), 0)

        artifact = self.artifact(page)
        self.assertEqual(artifact["entries"][0]["html"], PREFIX + "<p>Body of entry 1.</p>")
        self.assertEqual(artifact["entries"][1]["html"], "<p>Body of entry 2.</p>", "the English stands in")
        self.assertNotIn("entries[1].html", artifact[fields.FIELD_RECORD_KEY]["fields"])
        self.assertFalse(fields.is_complete(artifact, page["source"], TOPIC_FIELDS, 1), "the exporter lists the page again")

        again = EchoClient()
        self.assertEqual(self.run_translate([page], again), 0)
        self.assertEqual(self.sent(again), ["<p>Body of entry 2.</p>"])
        self.assertEqual(self.artifact(page)["entries"][1]["html"], PREFIX + "<p>Body of entry 2.</p>")

    def test_the_run_logs_what_a_refused_translation_changed_and_what_the_run_cost(self):
        ledger = self.root / LEDGER
        ledger.parent.mkdir(parents=True, exist_ok=True)
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        ledger.write_text(json.dumps({"month": month, "usd": 40.0, "history": []}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.run_translate([topic([entry(1), entry(2)])], EmphasisClient(lambda text: "entry 2" in text))
        log = out.getvalue()
        self.assertIn("kept English: entries[1].html (added <em>, which the English does not use)", log)
        done = re.search(r"translate_static_locale_done .* usd=([0-9.]+) usd_month=([0-9.]+)", log)
        spent = json.loads(ledger.read_text())["usd"] - 40.0
        self.assertGreater(spent, 0)
        self.assertEqual((float(done.group(1)), float(done.group(2))), (round(spent, 4), round(40.0 + spent, 4)))

    def test_a_recorded_translation_that_changed_the_markup_is_asked_for_again(self):
        # Artifacts written before this check hold such translations with a record.
        fields = static_translate.i18n_fields
        page = topic([entry(1), entry(2)])
        self.first_translation(page)
        path = self.root / page["artifact_path"]
        artifact = json.loads(path.read_text())
        artifact["entries"][1]["html"] = "<p><em>번역 2</em></p>"
        path.write_text(json.dumps(artifact, ensure_ascii=False))
        self.assertFalse(fields.is_complete(artifact, page["source"], TOPIC_FIELDS, 1))

        again = EchoClient()
        self.assertEqual(self.run_translate([page], again), 0)
        self.assertEqual(self.sent(again), ["<p>Body of entry 2.</p>"])


    def test_a_page_named_by_id_is_looked_for_among_every_candidate(self):
        page = topic([entry(1)])
        with patch.object(static_translate.exporter, "build_export", return_value={"items": [copy.deepcopy(page)]}) as export:
            static_translate.translate_candidates(
                locale="ko", surfaces=None, target_id="agent-memory", limit=10,
                dry_run=False, include_fresh=False, client=EchoClient(),
            )
        self.assertIsNone(export.call_args.kwargs["limit"], "no cap may hide the named page")


class UnrecordedArtifactTests(unittest.TestCase):
    """An artifact with no field record was translated whole, before records. It is done
    unless it still holds English where the page shows a sentence."""

    SENTENCE = "Agents remember across sessions by writing notes they read back later."

    def setUp(self):
        self.source = {"title": "Agent memory", "summary": self.SENTENCE, "entries": [{"title": "MCP", "html": "<p>Body.</p>"}]}

    def complete(self, **translated) -> bool:
        artifact = {"title": "에이전트 메모리", "summary": "번역된 요약.", "entries": [{"title": "MCP", "html": "<p>본문.</p>"}], **translated}
        return static_translate.i18n_fields.is_complete(artifact, self.source, TOPIC_FIELDS, 1)

    def test_a_whole_translation_is_complete(self):
        self.assertTrue(self.complete())

    def test_a_name_that_is_the_same_in_both_languages_does_not_reopen_the_page(self):
        self.assertTrue(self.complete(title="Agent memory"), "a short field may be a name")

    def test_an_english_sentence_left_in_the_artifact_reopens_the_page(self):
        self.assertFalse(self.complete(summary=self.SENTENCE))


class PartialPageTests(ReuseRunBase):
    """A long page goes to the model in parts. A part that fails must not cost the parts that worked."""

    def setUp(self):
        super().setUp()
        # Each entry's body is its own request.
        limit = patch.object(static_translate.translator, "MAX_PART_CHARS", 30)
        limit.start()
        self.addCleanup(limit.stop)
        self.page = topic([entry(1), entry(2), entry(3)])

    def test_the_parts_that_worked_are_written_and_only_the_failed_part_is_asked_for_again(self):
        fields = static_translate.i18n_fields
        failing = EchoClient(fail_when=lambda part: any("entry 2" in text for text in part.values()))
        self.assertNotEqual(self.run_translate([self.page], failing), 0, "the page still counts as failed")

        artifact = self.artifact(self.page)
        self.assertEqual(artifact["entries"][0]["html"], PREFIX + "<p>Body of entry 1.</p>")
        self.assertEqual(artifact["entries"][2]["html"], PREFIX + "<p>Body of entry 3.</p>", "a part after the failed one is still asked for")
        self.assertEqual(artifact["entries"][1]["html"], "<p>Body of entry 2.</p>", "the English stands in")
        self.assertNotIn("entries[1].html", artifact[fields.FIELD_RECORD_KEY]["fields"])

        again = EchoClient()
        self.assertEqual(self.run_translate([self.page], again), 0)
        self.assertEqual(self.sent(again), ["<p>Body of entry 2.</p>"])
        self.assertTrue(fields.is_complete(self.artifact(self.page), self.page["source"], TOPIC_FIELDS, 1))

    def test_a_page_whose_every_part_failed_writes_nothing(self):
        self.assertNotEqual(self.run_translate([self.page], EchoClient(fail_when=lambda part: True)), 0)
        self.assertFalse((self.root / self.page["artifact_path"]).exists())

    def test_the_parts_finished_before_the_api_limit_are_written(self):
        limited = LimitedClient(allowed=2)
        self.run_translate([self.page], limited)
        record = self.artifact(self.page)[static_translate.i18n_fields.FIELD_RECORD_KEY]["fields"]
        self.assertEqual(sorted(record), ["entries[0].title", "summary", "title"], "the two requests that were answered")
        self.assertEqual(len(limited.calls), 3, "the run stops at the refused request")


class LanguageLoopTests(unittest.TestCase):
    """translate_locales: one language's failure never blocks the next."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for stack in (
            patch.object(static_translate, "ROOT", self.root),
            patch.object(static_translate, "_rebuild_playbook_i18n_index"),
        ):
            stack.start()
            self.addCleanup(stack.stop)

    def run_locales(self, export, client, locales=("ko", "ru", "zh-tw")) -> int:
        with patch.object(static_translate.exporter, "build_export", side_effect=export):
            return static_translate.translate_locales(
                list(locales), surfaces=None, target_id=None, limit=10,
                dry_run=False, include_fresh=False, client=client,
            )

    def written(self) -> set[str]:
        return {p.relative_to(self.root).parts[2] for p in (self.root / "data/i18n").glob("*/topic/*.json")}

    def test_a_failing_page_in_one_language_does_not_stop_the_next(self):
        def export(*, locale, **_):
            return {"items": [topic([entry(99 if locale == "ko" else 1)], locale=locale)]}

        client = EchoClient(fail_when=lambda fields: "Entry 99" in fields.values())

        self.assertEqual(self.run_locales(export, client), 1)
        self.assertEqual(self.written(), {"ru", "zh-tw"})

    def test_an_unexpected_error_in_one_language_does_not_stop_the_next(self):
        def export(*, locale, **_):
            if locale == "ru":
                raise ValueError("broken source file")
            return {"items": [topic([entry(1)], locale=locale)]}

        self.assertEqual(self.run_locales(export, EchoClient()), 1)
        self.assertEqual(self.written(), {"ko", "zh-tw"})

    def test_the_api_limit_stops_the_run_and_is_not_a_failure(self):
        def export(*, locale, **_):
            return {"items": [topic([entry(1)], locale=locale)]}

        client = LimitedClient(allowed=1)

        self.assertEqual(self.run_locales(export, client), 0)
        self.assertEqual(self.written(), {"ko"})
        self.assertEqual(len(client.calls), 2)

    def test_a_used_time_budget_stops_the_language_without_failing_it(self):
        with patch.object(static_translate.exporter, "build_export", return_value={"items": [topic([entry(1)])] * 2}):
            ko = static_translate.translate_candidates(
                locale="ko", surfaces=None, target_id=None, limit=10, dry_run=False,
                include_fresh=False, client=EchoClient(), max_minutes=0,
            )
        self.assertEqual((ko.stopped, ko.translated, ko.not_tried, ko.exit_code), ("time_budget", 0, 2, 0))



class DefaultSurfacesTest(unittest.TestCase):
    def test_a_run_that_names_no_surface_leaves_story_pages_out(self) -> None:
        # About 140 new stories a day would be most of the spend; the owner
        # opts in by adding "story" to config/translation.json.
        configured = static_translate.translator.default_surfaces("static")
        self.assertIsNotNone(configured)
        self.assertNotIn("story", configured)
        self.assertTrue({"storyline", "foundations", "topic"} <= set(configured))

if __name__ == "__main__":
    unittest.main()
