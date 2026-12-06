"""scripts/translate.py field reuse: only English that changed is sent to the model."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import translate as static_translate  # noqa: E402
from claude_fakes import PREFIX, EchoClient, LimitedClient  # noqa: E402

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


class ReuseRunTests(unittest.TestCase):
    """Whole runs with an offline client: what is sent, what is written, what is paid."""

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
