"""Half-price batches: what is sent, what is collected, and what survives a run that dies.

Each test uses a real git remote, because the records of pending batches live
on its branches, and the fake client of ``claude_fakes``; none calls the API.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
for folder in ("pipeline", "scripts", "tests"):
    sys.path.insert(0, str(ROOT / folder))

import build_localized_feed as feed  # noqa: E402
import build_localized_updates as updates  # noqa: E402
import persist_static_i18n as persistence  # noqa: E402
import translate as static_translate  # noqa: E402
import translation_batches as batches  # noqa: E402
import translator  # noqa: E402
from claude_fakes import PREFIX, BatchClient  # noqa: E402

LEDGER = "data/i18n/translation_spend.json"


class RemoteCase(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {
            "TRANSLATION_BATCHES": "1",
            **{f"GIT_{who}_{what}": "t@example.com" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")},
        })
        environment.start()
        self.addCleanup(environment.stop)
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            os.environ.pop(name, None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.remote = self.tmp / "origin.git"
        self.git(self.tmp, "init", "-q", "--bare", "--initial-branch=main", str(self.remote))
        self.root = self.clone()
        (self.root / "data/i18n").mkdir(parents=True)
        (self.root / LEDGER).write_text("{}\n")
        self.publish()

    def git(self, where, *args) -> str:
        return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True).stdout

    def clone(self) -> Path:
        path = self.tmp / "runner"
        shutil.rmtree(path, ignore_errors=True)
        self.git(self.tmp, "clone", "-q", str(self.remote), str(path))
        return path

    def publish(self) -> None:
        """What the end of a run does: its data reaches main."""
        self.git(self.root, "add", "data")
        self.git(self.root, "commit", "-q", "--allow-empty", "-m", "data")
        self.git(self.root, "push", "-q", "origin", "HEAD:main")

    def runner_dies(self) -> None:
        """Nothing the run wrote locally is left; the next run starts from main."""
        self.clone()

    def branches(self) -> list[str]:
        return self.git(self.remote, "for-each-ref", "--format=%(refname:lstrip=3)", batches.BRANCHES).split()

    def ledger(self) -> dict:
        return json.loads((self.root / LEDGER).read_text())


def card(name: str, seat: str = "ranked", **fields) -> dict:
    return {"url": f"https://example.com/{name}", "title": f"Title {name}", "summary_1line": f"Summary {name}.",
            "reader_seat": seat, **fields}


class FeedBatchTests(RemoteCase):
    def run_feed(self, brief: list[dict], client, releases: list[dict] = ()) -> str:
        def fetch(params):
            return {"items": brief if params["label"] == feed.HOME_LABEL else list(releases)}

        out = io.StringIO()
        with patch.object(feed, "ROOT", self.root), patch.object(feed, "fetch_english_feed", side_effect=fetch), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            feed.run("ko", client=client)
        return out.getvalue()

    def stored(self) -> dict[str, str]:
        cards = json.loads((self.root / "data/i18n/ko/feed/cards.json").read_text())["cards"]
        return {key.rsplit("/", 1)[1]: entry["title"] for key, entry in cards.items()}

    def immediate(self, client) -> list[str]:
        return [fields["title"] for fields in client.requested]

    def test_front_page_stories_are_translated_now_and_the_rest_by_the_next_run(self):
        client = BatchClient()
        page = [card("lead", "changed"), card("fresh", "unlabelled"), card("lower"), card("later", "unlabelled")]
        self.run_feed(page, client, releases=[card("release")])
        self.assertEqual(self.immediate(client), ["Title lead", "Title fresh"])
        self.assertEqual([f["title"] for f in client.batched[0]], ["Title lower", "Title later", "Title release"])
        self.assertEqual(set(self.stored()), {"lead", "fresh"})
        self.publish()

        client.finish()
        self.run_feed(page, client, releases=[card("release")])
        self.assertEqual(self.stored()["lower"], f"{PREFIX}Title lower")
        self.assertEqual(set(self.stored()), {"lead", "fresh", "lower", "later", "release"})
        self.assertEqual((len(client.calls), len(client.sent)), (2, 1))

    def test_a_card_in_a_pending_batch_is_not_sent_again(self):
        client = BatchClient()
        for _ in range(3):
            self.run_feed([card("lower")], client)
            self.publish()
        self.assertEqual((len(client.calls), len(client.sent)), (0, 1))

    def test_a_pending_card_that_reaches_the_front_page_is_translated_now(self):
        client = BatchClient()
        self.run_feed([card("rising")], client)
        self.run_feed([card("rising", "new")], client)
        self.assertEqual(self.immediate(client), ["Title rising"])

    def test_batched_text_costs_half_and_is_counted_once(self):
        client = BatchClient(instant=True)
        self.run_feed([card("lower")], client)
        self.run_feed([card("lower")], client)
        self.run_feed([card("lower")], client)
        model = translator.model_for("feed")
        full = translator.cost_usd(model, next(client._results("msgbatch_1")).result.message.usage)
        self.assertAlmostEqual(self.ledger()["usd"], full / 2, places=6)
        self.assertEqual(self.ledger()["settled_batches"], ["msgbatch_1"])

    def test_a_run_that_dies_after_sending_does_not_pay_twice(self):
        client = BatchClient()
        self.run_feed([card("lower")], client)
        self.runner_dies()
        client.finish()
        self.run_feed([card("lower")], client)
        self.assertEqual(self.stored(), {"lower": f"{PREFIX}Title lower"})
        self.assertEqual((len(client.calls), len(client.sent)), (0, 1))

    def test_a_run_that_dies_after_collecting_collects_again(self):
        client = BatchClient(instant=True)
        self.run_feed([card("lower")], client)
        self.run_feed([card("lower")], client)
        self.runner_dies()
        self.assertEqual(batches.prune(self.root), 0)
        self.run_feed([card("lower")], client)
        self.assertEqual(self.stored(), {"lower": f"{PREFIX}Title lower"})
        self.assertEqual(len(self.ledger()["history"]), 1)

    def test_the_record_goes_once_its_result_is_on_main(self):
        client = BatchClient(instant=True)
        self.run_feed([card("lower")], client)
        self.run_feed([card("lower")], client)
        self.assertEqual((batches.prune(self.root), self.branches()), (0, ["msgbatch_1"]))
        self.publish()
        self.assertEqual((batches.prune(self.root), self.branches()), (1, []))

    def test_expired_and_unreadable_answers_are_translated_at_once(self):
        client = BatchClient(
            instant=True, unanswered=lambda f: f["title"] == "Title gone", fail_when=lambda f: f["title"] == "Title odd",
        )
        page = [card("gone"), card("odd"), card("fine")]
        self.run_feed(page, client)
        client.fail_when = None
        self.run_feed(page, client)
        self.assertEqual(sorted(self.immediate(client)), ["Title gone", "Title odd"])
        self.assertEqual(set(self.stored()), {"gone", "odd", "fine"})
        self.assertEqual(len(client.sent), 1)

    def test_an_answer_for_english_that_has_changed_is_not_stored(self):
        client = BatchClient(instant=True)
        self.run_feed([card("lower")], client)
        self.run_feed([card("lower", title="Corrected title")], client)
        self.assertEqual(self.stored(), {})
        self.assertEqual(client.batched[1][0]["title"], "Corrected title")

    def test_a_batch_whose_record_cannot_be_saved_is_canceled(self):
        client = BatchClient()
        with patch.object(batches, "_save", side_effect=subprocess.CalledProcessError(1, "git push")):
            log = self.run_feed([card("lead", "new"), card("lower")], client)
        self.assertEqual(client.canceled, ["msgbatch_1"])
        self.assertIn("Batch step FAILED", log)
        self.assertEqual(set(self.stored()), {"lead"})

    def test_without_the_switch_everything_is_translated_now(self):
        client = BatchClient()
        with patch.dict(os.environ, {"TRANSLATION_BATCHES": "0"}):
            self.run_feed([card("lead", "new"), card("lower")], client)
        self.assertEqual((len(client.calls), client.sent, self.branches()), (2, {}, []))


class UpdatesBatchTests(RemoteCase):
    def test_desk_items_are_batched_and_stored_by_the_next_run(self):
        item = {"id": "storylines:x", "section": "storylines", "href": "/storyline/x", "title": "A title", "summary": "123"}
        client = BatchClient(instant=True)
        for _ in range(2):
            with patch.object(updates, "ROOT", self.root), patch.object(updates, "_fetch_catalog", return_value=[item]), \
                    contextlib.redirect_stdout(io.StringIO()):
                updates.run("ko", client=client)
        [entry] = json.loads((self.root / "data/i18n/ko/updates/titles.json").read_text())["items"].values()
        self.assertEqual((entry["title"], entry["summary"]), (f"{PREFIX}A title", "123"))
        self.assertEqual((len(client.calls), len(client.sent)), (0, 1))
        self.assertEqual(self.ledger()["settled_batches"], ["msgbatch_1"])


def topic(ident: str, *texts: str) -> dict:
    return {
        "surface": "topic", "locale": "ko", "id": ident, "source_path": f"/topic/{ident}",
        "source_hash": "-".join(texts), "status": "missing", "title": ident,
        "source": {"title": f"Topic {ident}", "entries": [{"title": text} for text in texts]},
        "contract": {"translated_fields": ["title", "entries[].title"]},
        "artifact_path": f"data/i18n/ko/topic/{ident}.json",
    }


class StaticBatchTests(RemoteCase):
    def run_static(self, pages: list[dict], client, *, surfaces=None, wait=0) -> tuple[int, str]:
        out = io.StringIO()
        with patch.object(static_translate, "ROOT", self.root), \
                patch.object(static_translate, "_rebuild_playbook_i18n_index"), \
                patch.object(static_translate.exporter, "build_export", return_value={"items": pages}), \
                patch.object(static_translate.time, "sleep", side_effect=lambda _: client.finish()), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = static_translate.translate_locales(
                ["ko"], client=client, batch_wait_minutes=wait, surfaces=surfaces, target_id=None, limit=10,
                dry_run=False, include_fresh=False,
            )
        return code, out.getvalue()

    def titles(self, ident: str) -> list[str]:
        page = json.loads((self.root / f"data/i18n/ko/topic/{ident}.json").read_text())
        return [entry["title"] for entry in page["entries"]]

    def test_a_run_waits_for_its_batch_and_writes_the_pages(self):
        client = BatchClient()
        code, log = self.run_static([topic("a", "One"), topic("b", "Two")], client, wait=1)
        self.assertEqual((code, self.titles("a"), self.titles("b")), (0, [f"{PREFIX}One"], [f"{PREFIX}Two"]))
        self.assertEqual((len(client.calls), len(client.sent)), (0, 1))
        self.assertIn("translated=2 failed=0 skipped=0 waiting=0", log)
        self.assertEqual(self.ledger()["settled_batches"], ["msgbatch_1"])

    def test_a_batch_that_outlasts_the_run_is_collected_by_the_next_though_entries_moved(self):
        client = BatchClient()
        code, log = self.run_static([topic("a", "One", "Two")], client)
        self.assertEqual(code, 0)
        self.assertIn("waiting=1", log)
        self.assertFalse((self.root / "data/i18n/ko/topic/a.json").exists())
        self.runner_dies()
        client.finish()
        self.run_static([topic("a", "New", "One", "Two")], client)
        self.assertEqual(self.titles("a"), [f"{PREFIX}New", f"{PREFIX}One", f"{PREFIX}Two"])
        # Only the entry the batch never held was sent, once.
        self.assertEqual([list(fields.values()) for fields in client.requested], [["New"]])
        self.assertEqual(len(client.sent), 1)

    def test_a_field_the_batch_did_not_answer_is_translated_in_the_same_run(self):
        client = BatchClient(instant=True, unanswered=lambda fields: "Topic b" in fields.values())
        code, _ = self.run_static([topic("a", "One"), topic("b", "Two")], client)
        self.assertEqual((code, self.titles("b"), len(client.calls)), (0, [f"{PREFIX}Two"], 1))

    def test_answers_are_kept_when_translating_the_leftover_fails(self):
        client = BatchClient()
        self.run_static([topic("a", "One")], client)
        client.finish()
        client.fail_when = lambda fields: "New" in fields.values()
        code, _ = self.run_static([topic("a", "One", "New")], client)
        self.assertEqual((code, self.titles("a")), (1, [f"{PREFIX}One", "New"]))

    def test_a_run_for_other_pages_leaves_the_batch_alone(self):
        client = BatchClient(instant=False)
        self.run_static([topic("a", "One")], client)
        client.finish()
        self.run_static([], client, surfaces={"storyline"})
        self.assertNotIn("settled_batches", self.ledger())
        self.run_static([topic("a", "One")], client)
        self.assertEqual((self.titles("a"), len(client.calls)), ([f"{PREFIX}One"], 0))

    def test_publishing_a_checkpoint_keeps_the_batches_both_runs_settled(self):
        entry = {"at": "2026-12-25T00:00:00+00:00", "key": "topic/a", "surface": "static", "usd": 1.0, "batch": True}
        current = {"month": "2026-12", "usd": 5.0, "history": [], "settled_batches": ["feed_1"]}
        after = {"month": "2026-12", "usd": 1.0, "history": [entry], "settled_batches": ["static_1"]}
        persistence._merge_spend({}, after, current)
        self.assertEqual((current["usd"], current["settled_batches"]), (6.0, ["feed_1", "static_1"]))


if __name__ == "__main__":
    unittest.main()
