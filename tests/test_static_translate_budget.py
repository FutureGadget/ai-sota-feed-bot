"""scripts/translate.py (static pages): one Claude job per page, shared USD ledger, partial progress kept."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import persist_static_i18n as persistence  # noqa: E402
import translate as static_translate  # noqa: E402
import translator  # noqa: E402
from claude_fakes import PREFIX, EchoClient, LimitedClient  # noqa: E402
from test_static_i18n_persistence import GIT_LOCATION_VARIABLES  # noqa: E402


def _candidate(ident: str, text: str, **extra) -> dict:
    return {
        "surface": "daily",
        "locale": "ko",
        "source_path": f"data/daily/{ident}.json",
        "source_hash": "h",
        "id": ident,
        "status": "missing",
        "title": ident,
        "source": {"title": text, **extra},
        "contract": {"translated_fields": ["title"]},
        "artifact_path": f"data/i18n/ko/daily/{ident}.json",
    }


class StaticTranslateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for stack in (
            patch.object(static_translate, "ROOT", self.root),
            patch.object(static_translate, "_rebuild_playbook_i18n_index"),
        ):
            stack.start()
            self.addCleanup(stack.stop)

    def run_translate(self, items, client, *, include_fresh=False) -> int:
        with patch.object(static_translate.exporter, "build_export", return_value={"items": items}):
            return static_translate.translate_candidates(
                locale="ko", surfaces=None, target_id=None, limit=10,
                dry_run=False, include_fresh=include_fresh, client=client,
            ).exit_code

    def artifact(self, candidate) -> dict:
        return json.loads((self.root / candidate["artifact_path"]).read_text())

    def ledger(self) -> dict:
        return json.loads((self.root / "data/i18n/translation_spend.json").read_text())

    def write_receipts(self, receipt: dict) -> None:
        path = self.root / persistence.RECEIPTS
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"static_runs": {"actions-123-1": receipt}}))

    def test_a_page_is_one_job_keyed_by_field_index_with_its_title_as_context(self):
        page = _candidate("2026-07-05", "Agents ship", categories=[
            {"name": "Tools", "articles": [{"title": "First"}, {"title": "Second"}]},
            {"name": "Models", "articles": []},
        ])
        page["title"] = "Daily brief for July 5"
        page["contract"]["translated_fields"] = ["title", "categories[].name", "categories[].articles[].title"]
        client = EchoClient()

        self.assertEqual(self.run_translate([page], client), 0)

        (call,) = client.calls
        self.assertEqual(
            client.requested_fields(call),
            {"0": "Agents ship", "1": "Tools", "2": "Models", "3": "First", "4": "Second"},  # contract path order
        )
        self.assertIn("Daily brief for July 5", call["messages"][0]["content"])
        self.assertEqual(call["model"], translator.model_for("static"))
        artifact = self.artifact(page)
        self.assertEqual(artifact["title"], PREFIX + "Agents ship")
        self.assertEqual(artifact["categories"][0]["name"], PREFIX + "Tools")
        self.assertEqual(
            [a["title"] for a in artifact["categories"][0]["articles"]], [PREFIX + "First", PREFIX + "Second"]
        )
        self.assertEqual(artifact["categories"][1]["name"], PREFIX + "Models")
        self.assertEqual(artifact["source_hash"], "h")
        self.assertEqual(artifact["model"], translator.model_for("static"))
        self.assertEqual(self.ledger()["history"][0]["surface"], "static")

    def test_reaching_the_api_limit_stops_cleanly_and_keeps_finished_pages(self):
        pages = [_candidate(name, f"Text {name}") for name in "abcd"]
        # The key allows two requests; the third is refused and the fourth never tried.
        client = LimitedClient(allowed=2, output_tokens=50_000)
        code = self.run_translate(pages, client)

        self.assertEqual(code, 0)
        self.assertEqual(len(client.calls), 3)
        self.assertEqual(self.artifact(pages[0])["title"], PREFIX + "Text a")
        self.assertEqual(self.artifact(pages[1])["title"], PREFIX + "Text b")
        self.assertFalse((self.root / pages[2]["artifact_path"]).exists())
        self.assertAlmostEqual(self.ledger()["usd"], 1.0, places=2)

    def test_a_failed_page_does_not_discard_the_others(self):
        pages = [_candidate(name, f"Text {name}") for name in "abc"]
        client = EchoClient(fail_when=lambda fields: fields["0"] == "Text b")

        code = self.run_translate(pages, client)

        self.assertEqual(code, 1)
        self.assertEqual(self.artifact(pages[0])["title"], PREFIX + "Text a")
        self.assertFalse((self.root / pages[1]["artifact_path"]).exists())
        self.assertEqual(self.artifact(pages[2])["title"], PREFIX + "Text c")
        # The bad page was still paid for twice; the ledger sees every call.
        self.assertEqual(len(self.ledger()["history"]), 4)

    def test_pages_without_latin_text_make_no_call(self):
        page = _candidate("numbers", "2026")
        client = EchoClient()

        self.assertEqual(self.run_translate([page], client), 0)

        self.assertEqual(client.calls, [])
        self.assertEqual(self.artifact(page)["title"], "2026")

    def test_metadata_only_rebuild_cannot_buy_a_lost_translation_again(self):
        candidate = _candidate("a", "already billed")
        candidate["source"]["generated_at"] = "before"
        original_hash = static_translate._candidate_payload_hash(candidate)
        self.write_receipts({
            "lost_outputs": {candidate["artifact_path"]: "original-source-hash"},
            "lost_payloads": {candidate["artifact_path"]: original_hash},
        })
        candidate["source"]["generated_at"] = "after"
        candidate["source_hash"] = "rebuilt-source-hash"
        self.assertEqual(static_translate._candidate_payload_hash(candidate), original_hash)
        client = EchoClient()

        self.assertEqual(self.run_translate([candidate], client, include_fresh=True), 0)

        self.assertEqual(client.calls, [])
        self.assertFalse((self.root / candidate["artifact_path"]).exists())
        candidate["source"]["title"] = "new translation text"
        self.assertNotEqual(static_translate._candidate_payload_hash(candidate), original_hash)

    def test_acknowledged_lost_output_is_not_bought_again(self):
        candidate = _candidate("a", "already billed")
        self.write_receipts({"lost_outputs": {candidate["artifact_path"]: candidate["source_hash"]}})
        client = EchoClient()

        self.assertEqual(self.run_translate([candidate], client, include_fresh=True), 0)

        self.assertEqual(client.calls, [])
        self.assertFalse((self.root / candidate["artifact_path"]).exists())
        self.assertFalse((self.root / "data/i18n/translation_spend.json").exists())


class RunnerDied(BaseException):
    """Ends the process the way a lost runner does: no handler, no later step."""


class DyingClient(EchoClient):
    """An EchoClient whose process dies when request number ``at`` is sent."""

    def __init__(self, at: int):
        super().__init__()
        self.at = at

    def create(self, **kwargs):
        if len(self.calls) + 1 == self.at:
            raise RunnerDied()
        return super().create(**kwargs)


class CheckpointedRunTests(unittest.TestCase):
    """--checkpoint: a real local Git remote stands in for GitHub."""

    RUN = "actions-123-1"

    def setUp(self):
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in GIT_LOCATION_VARIABLES:
            os.environ.pop(name, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.remote = self.root / "origin.git"
        self.git(self.root, "init", "--bare", "--initial-branch=main", str(self.remote))
        self.runner = self.clone("runner")
        for path in ("data/i18n/translation_spend.json", "web/index.json"):
            (self.runner / path).parent.mkdir(parents=True, exist_ok=True)
            (self.runner / path).write_text("{}\n")
        self.git(self.runner, "add", "data", "web")
        self.git(self.runner, "commit", "-m", "base")
        self.git(self.runner, "push", "origin", "HEAD:main")
        persistence.prepare(self.runner, self.RUN, ["ko"])
        for stack in (
            patch.object(static_translate, "ROOT", self.runner),
            patch.object(static_translate, "_rebuild_playbook_i18n_index"),
        ):
            stack.start()
            self.addCleanup(stack.stop)

    def git(self, root, *args):
        result = subprocess.run(["git", "-C", str(root), *args], text=True, capture_output=True)
        if result.returncode:
            self.fail(result.stderr)
        return result.stdout

    def clone(self, name):
        root = self.root / name
        self.git(self.root, "clone", str(self.remote), str(root))
        self.git(root, "config", "user.name", "Offline Test")
        self.git(root, "config", "user.email", "test@example.invalid")
        return root

    def translate(self, pages, client, *, checkpoint_seconds=0, workers=1):
        with patch.object(static_translate.exporter, "build_export", return_value={"items": pages}):
            return static_translate.translate_candidates(
                locale="ko", surfaces=None, target_id=None, limit=10, dry_run=False,
                include_fresh=False, checkpoint_run=self.RUN, checkpoint_seconds=checkpoint_seconds,
                workers=workers, client=client,
            )

    def checkpointed(self) -> list[str]:
        """The pages on the run's checkpoint branch of the remote."""
        saved = persistence.read_checkpoint(
            self.runner, self.git(self.remote, "rev-parse", persistence.CHECKPOINT_BRANCHES + self.RUN).strip()
        )
        return sorted(path for path in saved["files"] if "/daily/" in path)

    def on_main(self, path):
        return json.loads(self.git(self.remote, "show", f"main:{path}"))

    def test_a_runner_that_dies_mid_run_loses_only_the_page_in_progress(self):
        pages = [_candidate(name, f"Text {name}") for name in "abc"]
        with self.assertRaises(RunnerDied):
            self.translate(pages, DyingClient(at=3))
        shutil.rmtree(self.runner)

        publish = persistence.publish
        with patch.object(persistence, "publish", side_effect=lambda at, saved: publish(at, saved, render=lambda _: None)):
            persistence.recover_pending(self.clone("next"))

        self.assertEqual(self.on_main(pages[0]["artifact_path"])["title"], PREFIX + "Text a")
        self.assertEqual(self.on_main(pages[1]["artifact_path"])["title"], PREFIX + "Text b")
        self.assertEqual(len(self.on_main("data/i18n/translation_spend.json")["history"]), 2)
        self.assertIn(self.RUN, self.on_main(persistence.RECEIPTS)["static_runs"])
        listed = self.git(self.remote, "ls-tree", "-r", "--name-only", "main")
        self.assertNotIn(pages[2]["artifact_path"], listed)

    def test_a_failed_page_still_checkpoints_what_it_spent(self):
        page = _candidate("a", "Text a")
        report = self.translate([page], EchoClient(fail_when=lambda fields: True))
        self.assertEqual(report.failed, 1)
        saved = persistence.read_checkpoint(
            self.runner, self.git(self.remote, "rev-parse", persistence.CHECKPOINT_BRANCHES + self.RUN).strip()
        )
        spent = json.loads(saved["files"]["data/i18n/translation_spend.json"]["after"])
        self.assertEqual(len(spent["history"]), 2)  # the request and its one retry

    def test_pages_wait_for_the_checkpoint_interval_and_the_language_end_pushes_the_rest(self):
        pages = [_candidate(name, f"Text {name}") for name in "abc"]
        pushes = []
        push = persistence.checkpoint
        with patch.object(persistence, "checkpoint", side_effect=lambda *a: pushes.append(1) or push(*a)):
            self.translate(pages, EchoClient(), checkpoint_seconds=3600)
        self.assertEqual(len(pushes), 1)
        self.assertEqual(self.checkpointed(), [page["artifact_path"] for page in pages])

    def test_workers_translate_pages_at_once_and_every_call_is_metered(self):
        workers = 4
        together = threading.Barrier(workers, timeout=10)

        class Meeting(EchoClient):
            """Each request waits until ``workers`` requests are in flight; alone, it times out."""

            def create(self, **kwargs):
                together.wait()
                return super().create(**kwargs)

        pages = [_candidate(f"p{n}", f"Text {n}") for n in range(workers * 3)]
        report = self.translate(pages, Meeting(), workers=workers)

        self.assertEqual((report.translated, report.failed), (len(pages), 0))
        self.assertEqual(self.checkpointed(), sorted(page["artifact_path"] for page in pages))
        spend = json.loads((self.runner / "data/i18n/translation_spend.json").read_text())
        self.assertEqual(len(spend["history"]), len(pages))
        self.assertAlmostEqual(spend["usd"], sum(entry["usd"] for entry in spend["history"]), places=6)

    def test_the_api_limit_stops_new_pages_with_several_workers(self):
        pages = [_candidate(f"p{n}", f"Text {n}") for n in range(12)]
        client = LimitedClient(allowed=2, output_tokens=50_000)
        report = self.translate(pages, client, workers=3)
        self.assertEqual((report.stopped, report.exit_code), ("api_limit", 0))
        self.assertLess(len(client.calls), len(pages))
        self.assertEqual(report.failed, 0)

    def test_a_checkpoint_that_cannot_be_saved_stops_the_run(self):
        pages = [_candidate(name, f"Text {name}") for name in "abc"]
        client = EchoClient()
        with patch.object(persistence, "checkpoint", side_effect=persistence.PersistenceError("push refused")):
            report = self.translate(pages, client)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual((report.stopped, report.exit_code), ("checkpoint", 1))


if __name__ == "__main__":
    unittest.main()
