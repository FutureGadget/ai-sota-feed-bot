"""Offline publication tests with a real local Git remote; no translation API."""

from __future__ import annotations

import copy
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
sys.path.insert(0, str(ROOT / "scripts"))
import persist_static_i18n as persistence  # noqa: E402

AT = "2026-10-09T03:08:29+00:00"
RUN = "actions-123-1"
ARTIFACT = "data/i18n/ko/storyline/claude-5-5.json"
FEED_CARDS = "data/i18n/ko/feed/cards.json"
LEDGER = persistence.LEDGER
RECEIPTS = persistence.RECEIPTS
# Dollar amounts are binary fractions so float sums compare exactly.
BASE = {"month": "2026-10", "usd": 4.0, "history": [{"at": AT, "key": "feed/0", "surface": "feed", "usd": 4.0}]}
# Git sets these for a hook or `git rebase --exec`. Inherited, they point every
# git call below at the developer's repository instead of the temporary ones:
# `git init --bare` then marked the shared repository bare and `git config`
# wrote the test identity into it.
GIT_LOCATION_VARIABLES = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX",
)
_ENVIRONMENT = patch.dict(os.environ)


def setUpModule():
    _ENVIRONMENT.start()
    for name in GIT_LOCATION_VARIABLES:
        os.environ.pop(name, None)


def tearDownModule():
    _ENVIRONMENT.stop()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def write(root, path, value):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(encoded(value), encoding="utf-8")


def ledger_plus(usd, key="static/x"):
    return {
        "month": BASE["month"], "usd": BASE["usd"] + usd,
        "history": BASE["history"] + [{"at": AT, "key": key, "surface": "static", "usd": usd}],
    }


def bundle(usd=0.25):
    return {
        "version": 3, "run_id": "actions-123-1", "locales": ["ko"], "started_at": AT,
        "base_commit": "0" * 40,
        "files": {
            LEDGER: {"before": encoded(BASE), "after": encoded(ledger_plus(usd))},
            ARTIFACT: {"before": None, "after": encoded({"source_hash": "a" * 64, "title": "클로드"})},
        },
    }


class LedgerMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def read(self, path):
        return json.loads((self.root / path).read_text(encoding="utf-8"))

    def test_delta_preserves_feed_spend_and_replays_once(self):
        # Main already holds a feed run's spend that the static checkpoint never saw.
        write(self.root, LEDGER, {
            "month": "2026-10", "usd": 4.125,
            "history": BASE["history"] + [{"at": AT, "key": "feed/1", "surface": "feed", "usd": 0.125}],
        })
        saved = bundle()
        self.assertTrue(persistence.apply_bundle(self.root, saved))
        ledger = self.read(LEDGER)
        self.assertEqual(ledger["usd"], 4.375)
        self.assertEqual([h["surface"] for h in ledger["history"]], ["feed", "feed", "static"])
        self.assertFalse(persistence.apply_bundle(self.root, saved))
        self.assertEqual(self.read(LEDGER), ledger)
        receipt = self.read(RECEIPTS)["static_runs"]["actions-123-1"]
        self.assertEqual(receipt["usage"], {"spend": {"period": "2026-10", "usd": 0.25}})
        changed = copy.deepcopy(saved)
        changed["files"][ARTIFACT]["after"] = encoded({"title": "different"})
        with self.assertRaisesRegex(persistence.PersistenceError, "different checkpoint"):
            persistence.apply_bundle(self.root, changed)

    def test_first_run_creates_the_ledger(self):
        saved = bundle()
        saved["files"][LEDGER]["before"] = None
        saved["files"][LEDGER]["after"] = encoded({
            "month": "2026-10", "usd": 0.25, "history": [{"at": AT, "key": "static/x", "surface": "static", "usd": 0.25}],
        })
        persistence.apply_bundle(self.root, saved)
        self.assertEqual(self.read(LEDGER)["usd"], 0.25)

    def test_old_recovery_does_not_roll_a_new_month_back(self):
        write(self.root, LEDGER, {"month": "2026-11", "usd": 0.5, "history": []})
        persistence.apply_bundle(self.root, bundle())
        self.assertEqual(self.read(LEDGER)["month"], "2026-11")
        self.assertEqual(self.read(LEDGER)["usd"], 0.5)
        self.assertEqual(self.read(LEDGER)["history"][0]["usd"], 0.25)
        self.assertEqual(self.read(RECEIPTS)["static_runs"]["actions-123-1"]["usage"]["spend"]["usd"], 0.25)

    def test_new_month_applies_its_full_usage_without_old_month_usage(self):
        saved = bundle(0.0625)
        saved["files"][LEDGER]["after"] = encoded({"month": "2026-11", "usd": 0.0625, "history": []})
        write(self.root, LEDGER, BASE)
        persistence.apply_bundle(self.root, saved)
        self.assertEqual((self.read(LEDGER)["month"], self.read(LEDGER)["usd"]), ("2026-11", 0.0625))

    def test_concurrent_artifact_change_fails_without_mutating_the_ledger(self):
        write(self.root, LEDGER, BASE)
        write(self.root, ARTIFACT, {"source_hash": "b" * 64, "title": "concurrent translation"})
        with self.assertRaisesRegex(persistence.PersistenceError, "concurrent source artifact"):
            persistence.apply_bundle(self.root, bundle())
        self.assertEqual(self.read(LEDGER), BASE)
        self.assertFalse((self.root / RECEIPTS).exists())

    def test_corrupt_and_negative_ledgers_fail_closed(self):
        for after in ["{bad", encoded(ledger_plus(-0.25)), encoded({**BASE, "usd": "0.25"}), encoded({**BASE, "month": "2026-13"})]:
            saved = bundle()
            saved["files"][LEDGER]["after"] = after
            write(self.root, LEDGER, BASE)
            with self.assertRaises(persistence.PersistenceError):
                persistence.apply_bundle(self.root, saved)
            self.assertEqual(self.read(LEDGER), BASE)

    def test_path_escape_and_non_static_files_are_refused(self):
        for path in [
            "../secret.json", "data/i18n/ko/../../secret.json", "data/i18n/ko/feed/cards.json", RECEIPTS,
        ]:
            saved = bundle()
            saved["files"][path] = {"before": None, "after": "{}"}
            with self.assertRaisesRegex(persistence.PersistenceError, "unexpected checkpoint path"):
                persistence.apply_bundle(self.root, saved)

    def test_one_checkpoint_carries_every_language_of_the_run(self):
        saved = bundle()
        saved["locales"] = ["ko", "ru", "zh-tw"]
        ru = "data/i18n/ru/topic/agent-memory.json"
        saved["files"][ru] = {"before": None, "after": encoded({"title": "Память агента"})}
        self.assertTrue(persistence.apply_bundle(self.root, saved))
        self.assertEqual(self.read(ru)["title"], "Память агента")
        self.assertEqual(self.read(ARTIFACT)["title"], "클로드")
        self.assertEqual(self.read(RECEIPTS)["static_runs"]["actions-123-1"]["locales"], ["ko", "ru", "zh-tw"])

        outside = copy.deepcopy(saved)
        outside["run_id"] = "actions-124-1"
        outside["locales"] = ["ko"]
        with self.assertRaisesRegex(persistence.PersistenceError, "unexpected checkpoint path: data/i18n/ru"):
            persistence.apply_bundle(self.root, outside)

    def test_playbook_array_indexes_are_checkpointable(self):
        saved = bundle()
        saved["files"]["data/i18n/ko/playbook/index.json"] = {"before": None, "after": "[]\n"}
        persistence.apply_bundle(self.root, saved)
        self.assertEqual(self.read("data/i18n/ko/playbook/index.json"), [])

    def test_ambiguous_charges_survive_without_an_output(self):
        saved = bundle(0.0625)
        del saved["files"][ARTIFACT]
        write(self.root, LEDGER, {**BASE, "usd": 4.125})
        persistence.apply_bundle(self.root, saved)
        self.assertEqual(self.read(LEDGER)["usd"], 4.1875)

    def test_lost_output_receipt_blocks_only_the_billed_source_version(self):
        write(self.root, RECEIPTS, {"static_runs": {"actions-123-1": {"lost_outputs": {ARTIFACT: "a" * 64}}}})
        self.assertEqual(persistence.lost_output_run(self.root, ARTIFACT, "a" * 64), "actions-123-1")
        self.assertIsNone(persistence.lost_output_run(self.root, ARTIFACT, "b" * 64))

    def test_lost_payload_receipt_survives_metadata_only_source_changes(self):
        write(self.root, RECEIPTS, {"static_runs": {"actions-123-1": {
            "lost_outputs": {ARTIFACT: "a" * 64}, "lost_payloads": {ARTIFACT: "c" * 64},
        }}})
        self.assertEqual(persistence.lost_output_run(self.root, ARTIFACT, "b" * 64, "c" * 64), "actions-123-1")
        self.assertIsNone(persistence.lost_output_run(self.root, ARTIFACT, "b" * 64, "d" * 64))

    def test_partial_manual_reconciliation_is_reported_not_charged_twice(self):
        saved = bundle()
        write(self.root, LEDGER, ledger_plus(0.25))
        with self.assertRaisesRegex(persistence.PersistenceError, "accounting is uncertain"):
            persistence.apply_bundle(self.root, saved)
        self.assertEqual(self.read(LEDGER), ledger_plus(0.25))

    def test_a_checkpoint_of_another_version_is_refused(self):
        saved = bundle()
        saved["version"] = 2
        with self.assertRaisesRegex(persistence.PersistenceError, "unsupported"):
            persistence.apply_bundle(self.root, saved)
        self.assertFalse((self.root / RECEIPTS).exists())


class FeedRecoveryGateTests(unittest.TestCase):
    def run_full(self, **gate) -> tuple[subprocess.CompletedProcess, list[str]]:
        """Run run_full.sh offline with every python call logged; return the result and the scripts called."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "skills/ai-feed-digest-local/scripts/run_full.sh"
            script.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / "skills/ai-feed-digest-local/scripts/run_full.sh", script)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            binary_dir = root / "bin"
            binary_dir.mkdir()
            stub = binary_dir / "python"
            stub.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys\n"
                "from pathlib import Path\n"
                "with open(os.environ['OFFLINE_CALL_LOG'], 'a') as log:\n"
                "    log.write(json.dumps(sys.argv[1:])+'\\n')\n"
            )
            stub.chmod(0o755)
            activate = root / ".venv/bin/activate"
            activate.parent.mkdir(parents=True)
            activate.write_text(f'export PATH="{binary_dir}:$PATH"\n')
            write(root, "data/processed/latest.json", {})
            calls = root / "calls.jsonl"
            environment = {**os.environ, "AUTO_PUSH_RUNTIME": "0", "OFFLINE_CALL_LOG": str(calls), **gate}
            result = subprocess.run(["bash", str(script)], env=environment, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("FULL_RUN_OK", result.stdout)
            return result, [json.loads(line)[0] for line in calls.read_text().splitlines()]

    def test_unrecovered_static_usage_skips_paid_step_and_completes_english_pipeline(self):
        result, commands = self.run_full(STATIC_I18N_RECOVERY_BLOCKED="1")
        self.assertIn("reason=unpersisted_static_usage_or_dry_run", result.stdout)
        self.assertIn("collectors/collect.py", commands)
        self.assertIn("pipeline/render_static_pages.py", commands)
        self.assertNotIn("pipeline/build_localized_feed.py", commands)
        self.assertNotIn("pipeline/build_localized_updates.py", commands)

    def test_the_desk_titles_are_built_after_the_feed_cards(self):
        _, commands = self.run_full()
        feed, desk = "pipeline/build_localized_feed.py", "pipeline/build_localized_updates.py"
        self.assertIn(desk, commands)
        self.assertLess(commands.index(feed), commands.index(desk))

    def test_the_kill_switch_skips_both_localized_builders(self):
        result, commands = self.run_full(LOCALIZED_FEED_ENABLED="0")
        self.assertIn("reason=disabled", result.stdout)
        self.assertNotIn("pipeline/build_localized_feed.py", commands)
        self.assertNotIn("pipeline/build_localized_updates.py", commands)


class GitPublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.remote = self.root / "origin.git"
        self.feed = self.root / "feed"
        self.static = self.root / "static"
        self.git(self.root, "init", "--bare", "--initial-branch=main", str(self.remote))
        self.git(self.root, "clone", str(self.remote), str(self.feed))
        self.identity(self.feed)
        write(self.feed, LEDGER, BASE)
        write(self.feed, FEED_CARDS, {"run": "base"})
        write(self.feed, "data/processed/latest.json", {"version": "base"})
        (self.feed / "web").mkdir()
        write(self.feed, "web/source.json", {"version": "base"})
        self.commit(self.feed, "base")
        self.git(self.feed, "push", "origin", "main")
        self.git(self.root, "clone", str(self.remote), str(self.static))
        self.identity(self.static)
        persistence.prepare(self.static, RUN, ["ko"])
        for path, change in bundle()["files"].items():
            target = self.static / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(change["after"], encoding="utf-8")
        self.saved = persistence.read_checkpoint(self.static, persistence.checkpoint(self.static, RUN))

    def clone(self, name):
        """A new checkout of the remote: another runner."""
        root = self.root / name
        self.git(self.root, "clone", str(self.remote), str(root))
        self.identity(root)
        return root

    def shallow_clone(self, name):
        """A runner's checkout of one commit, as actions/checkout makes it by default."""
        root = self.root / name
        self.git(self.root, "clone", "--quiet", "--depth=1", f"file://{self.remote}", str(root))
        self.identity(root)
        return root

    def commits(self, root):
        """The commits a checkout holds, reachable or not."""
        objects = self.git(root, "cat-file", "--batch-all-objects", "--batch-check=%(objecttype)").stdout.split()
        return objects.count("commit")

    def checkpoints(self):
        """The run ids with a checkpoint branch on the remote."""
        refs = self.git(self.remote, "for-each-ref", "--format=%(refname)", persistence.CHECKPOINT_BRANCHES).stdout
        return [ref.removeprefix(persistence.CHECKPOINT_BRANCHES) for ref in refs.split()]

    def recover(self, root):
        publish = persistence.publish
        with patch.object(persistence, "publish", side_effect=lambda at, saved: publish(at, saved, render=self.render)):
            persistence.recover_pending(root)

    def git(self, root, *args, check=True):
        result = subprocess.run(["git", "-C", str(root), *args], text=True, capture_output=True)
        if check and result.returncode:
            self.fail(result.stderr)
        return result

    def identity(self, root):
        self.git(root, "config", "user.name", "Offline Test")
        self.git(root, "config", "user.email", "test@example.invalid")

    def commit(self, root, message):
        self.git(root, "add", "data", "web")
        self.git(root, "commit", "-m", message)

    def latest(self, path):
        return json.loads(self.git(self.remote, "show", f"main:{path}").stdout)

    def advance_feed(self, extra=0.0):
        usd = 0.125 + extra
        write(self.feed, LEDGER, {
            "month": BASE["month"], "usd": BASE["usd"] + usd,
            "history": BASE["history"] + [{"at": AT, "key": "feed/1", "surface": "feed", "usd": usd}],
        })
        write(self.feed, FEED_CARDS, {"run": f"feed-{extra}"})
        write(self.feed, "data/processed/latest.json", {"version": "fresh-feed"})
        write(self.feed, "web/source.json", {"version": "fresh-feed"})
        self.commit(self.feed, f"feed usage {extra}")
        self.git(self.feed, "push", "origin", "main")

    def render(self, root):
        # The real renderer is deterministic/offline. This fixture proves it
        # sees current feed sources rather than the paid run's stale checkout.
        localized = json.loads((root / ARTIFACT).read_text())
        feed = json.loads((root / "data/processed/latest.json").read_text())
        write(root, "web/rendered.json", {"title": localized["title"], "feed": feed["version"]})

    def test_old_workflow_reproduces_conflict_and_leaves_remote_output_missing(self):
        self.commit(self.static, "static output")
        self.advance_feed()
        result = self.git(self.static, "pull", "--rebase", "origin", "main", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CONFLICT (content): Merge conflict in data/i18n/translation_spend.json", result.stdout)
        self.assertNotEqual(self.git(self.remote, "show", f"main:{ARTIFACT}", check=False).returncode, 0)
        self.assertEqual(self.checkpoints(), [RUN])

    def test_new_publisher_preserves_feed_and_output_and_charges_once(self):
        self.advance_feed()
        persistence.publish(self.static, self.saved, render=self.render)
        persistence.publish(self.static, self.saved, render=lambda _: self.fail("replay rendered twice"))
        self.assertEqual(self.latest(LEDGER)["usd"], 4.375)  # base + feed 0.125 + static 0.25
        self.assertEqual([h["surface"] for h in self.latest(LEDGER)["history"]], ["feed", "feed", "static"])
        self.assertEqual(self.latest(FEED_CARDS), {"run": "feed-0.0"})
        self.assertIn("actions-123-1", self.latest(RECEIPTS)["static_runs"])
        self.assertEqual(self.latest("web/rendered.json")["feed"], "fresh-feed")
        self.assertEqual(self.latest(ARTIFACT)["title"], "클로드")
        self.assertTrue((self.static / ARTIFACT).exists())
        self.assertEqual(self.checkpoints(), [])

    def test_push_race_rebuilds_on_fresh_main_without_new_translation(self):
        self.advance_feed()
        renders = []

        def render_with_race(root):
            renders.append(root)
            self.render(root)
            if len(renders) == 1:
                self.advance_feed(extra=0.0625)

        persistence.publish(self.static, self.saved, render=render_with_race)
        self.assertEqual(len(renders), 2)
        self.assertEqual(self.latest(LEDGER)["usd"], 4.4375)  # base + feed 0.1875 + static 0.25
        self.assertEqual(self.latest(FEED_CARDS), {"run": "feed-0.0625"})

    def test_render_failure_leaves_checkpoint_for_later_replay(self):
        self.advance_feed()
        with self.assertRaises(RuntimeError):
            persistence.publish(self.static, self.saved, render=lambda _: (_ for _ in ()).throw(RuntimeError("render failed")))
        self.assertEqual(self.checkpoints(), [RUN])
        self.assertEqual(self.latest(LEDGER)["usd"], 4.125)
        persistence.publish(self.static, self.saved, render=self.render)
        self.assertEqual(self.latest(LEDGER)["usd"], 4.375)

    def test_prepare_refuses_dirty_checkout_instead_of_discarding_outputs(self):
        with self.assertRaisesRegex(persistence.PersistenceError, "dirty checkout"):
            persistence.prepare(self.static, "actions-456-1", ["ko"])
        self.assertTrue((self.static / ARTIFACT).exists())

    def test_prepare_refreshes_a_stale_trigger_sha_before_spending(self):
        self.advance_feed()
        fresh = self.clone("fresh")
        self.git(fresh, "checkout", "--detach", self.saved["base_commit"])
        persistence.prepare(fresh, "actions-456-1", ["ko"])
        self.assertEqual(json.loads((fresh / LEDGER).read_text())["usd"], 4.125)

    def test_prepare_refuses_to_replace_another_runs_checkpoint(self):
        with self.assertRaisesRegex(persistence.PersistenceError, "already has a checkpoint"):
            persistence.prepare(self.clone("again"), RUN, ["ko"])
        self.assertEqual(self.git(self.remote, "rev-parse", persistence.CHECKPOINT_BRANCHES + RUN).stdout.strip(),
                         self.git(self.static, "rev-parse", persistence.CHECKPOINT_BRANCHES + RUN).stdout.strip())

    def test_a_run_over_several_languages_checkpoints_each_and_only_those(self):
        fresh = self.clone("languages")
        persistence.prepare(fresh, "actions-789-1", ["ko", "ru"])
        for path in ("data/i18n/ko/topic/a.json", "data/i18n/ru/topic/a.json"):
            write(fresh, path, {"title": path})
        saved = persistence.read_checkpoint(fresh, persistence.checkpoint(fresh, "actions-789-1"))
        self.assertEqual(sorted(saved["files"]), ["data/i18n/ko/topic/a.json", "data/i18n/ru/topic/a.json"])
        self.assertEqual(saved["locales"], ["ko", "ru"])

        write(fresh, "data/i18n/zh-tw/topic/a.json", {"title": "outside the run"})
        with self.assertRaisesRegex(persistence.PersistenceError, "unexpected static translation change"):
            persistence.checkpoint(fresh, "actions-789-1")

    def test_a_run_that_dies_after_a_page_is_published_by_the_next_run(self):
        # The runner is gone: no final checkpoint step, no publish step.
        shutil.rmtree(self.static)
        self.advance_feed()
        self.recover(self.clone("next"))
        self.assertEqual(self.latest(ARTIFACT)["title"], "클로드")
        self.assertEqual(self.latest(LEDGER)["usd"], 4.375)  # base + feed 0.125 + static 0.25
        self.assertIn(RUN, self.latest(RECEIPTS)["static_runs"])
        self.assertEqual(self.checkpoints(), [])

    def test_a_run_that_dies_before_its_first_page_does_not_block_the_next_run(self):
        persistence.publish(self.static, self.saved, render=self.render)
        dead = self.clone("dead")
        persistence.prepare(dead, "actions-124-1", ["ko"])
        shutil.rmtree(dead)
        self.assertEqual(self.checkpoints(), ["actions-124-1"])
        main = self.git(self.remote, "rev-parse", "main").stdout

        self.recover(self.clone("next"))

        self.assertEqual(self.git(self.remote, "rev-parse", "main").stdout, main)
        self.assertEqual(self.checkpoints(), [])

    def test_a_file_a_worker_is_still_writing_is_left_out_of_the_checkpoint(self):
        # A page is written to <name>.json.tmp and renamed, while the timer checkpoints.
        half_written = self.static / (ARTIFACT + ".tmp")
        half_written.write_text('{"title": "클로', encoding="utf-8")

        commit = persistence.checkpoint(self.static, RUN)

        names = self.git(self.static, "diff", "--name-only", f"{commit}^", commit).stdout.split()
        self.assertIn(ARTIFACT, names)
        self.assertNotIn(ARTIFACT + ".tmp", names)

    def test_one_commit_checkouts_recover_translate_and_publish_without_the_history(self):
        persistence.publish(self.static, self.saved, render=self.render)

        def advance(times):
            self.git(self.feed, "pull", "--quiet", "--ff-only", "origin", "main")
            for n in range(times):
                self.advance_feed(float(n))

        def translated(name, run, title):
            # A translate job on one commit of main, which then moves on.
            translate = self.shallow_clone(name)
            persistence.prepare(translate, run, ["ko"])
            write(translate, ARTIFACT, {"source_hash": "b" * 64, "title": title})
            persistence.checkpoint(translate, run)
            advance(6)
            return translate

        advance(6)
        # The recover job finds a checkpoint saved on a main commit far behind its own.
        first = translated("first", "actions-200-1", "첫째")
        recover = self.shallow_clone("recover")
        self.recover(recover)
        self.assertEqual(self.latest(ARTIFACT)["title"], "첫째")

        # The publish job of the next run.
        second = translated("second", "actions-201-1", "둘째")
        publisher = self.shallow_clone("publish")
        persistence._fetch_checkpoint(publisher, persistence._branch("actions-201-1"))
        saved = persistence.read_checkpoint(publisher, persistence._local_checkpoint(publisher, "actions-201-1"))
        persistence.publish(publisher, saved, render=self.render)

        self.assertEqual(self.latest(ARTIFACT)["title"], "둘째")
        self.assertEqual(self.latest("web/rendered.json"), {"title": "둘째", "feed": "fresh-feed"})
        self.assertEqual(self.checkpoints(), [])
        self.assertGreater(self.commits(self.remote), 20)
        for root in (first, recover, second, publisher):
            # Main's commit, the checkpoint, its base, and what the job pushed.
            self.assertLessEqual(self.commits(root), 5, root.name)

    def test_a_full_checkout_keeps_its_history_when_it_fetches_a_checkpoint(self):
        full = self.clone("full")
        persistence._fetch_checkpoint(full, persistence._branch(RUN))
        self.assertEqual(self.git(full, "rev-parse", "--is-shallow-repository").stdout.strip(), "false")

    def test_recovery_replays_oldest_first(self):
        # The later run's branch sorts first by name.
        persistence.prepare(self.clone("later"), "actions-100-1", ["ko"])
        with patch.object(persistence, "publish") as replay:
            persistence.recover_pending(self.clone("next"))
        self.assertEqual([call.args[1]["run_id"] for call in replay.call_args_list], [RUN, "actions-100-1"])

    def test_a_checkpoint_that_cannot_be_published_stops_recovery_before_any_publish(self):
        other = self.clone("other")
        persistence.prepare(other, "actions-789-1", ["ko"])
        write(other, "data/i18n/ko/feed/cards.json", {"run": "not a static page"})
        with self.assertRaises(persistence.PersistenceError):
            persistence.checkpoint(other, "actions-789-1")
        main = self.git(self.remote, "rev-parse", "main").stdout

        with self.assertRaisesRegex(persistence.PersistenceError, "unexpected checkpoint path"):
            self.recover(self.clone("next"))

        self.assertEqual(self.git(self.remote, "rev-parse", "main").stdout, main)
        self.assertEqual(sorted(self.checkpoints()), [RUN, "actions-789-1"])

    def test_recovery_leaves_the_checkpoint_of_a_run_that_is_still_going(self):
        main = self.git(self.remote, "rev-parse", "main").stdout

        persistence.recover_pending(self.clone("next"), in_progress=lambda run_id: run_id == RUN)

        self.assertEqual(self.git(self.remote, "rev-parse", "main").stdout, main)
        self.assertEqual(self.checkpoints(), [RUN])


class RunInProgressTests(unittest.TestCase):
    def ask(self, run_id, *, stdout="", stderr="", returncode=0):
        reply = subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)
        with patch.dict(os.environ, {"GITHUB_REPOSITORY": "owner/repo"}), \
                patch.object(persistence.subprocess, "run", return_value=reply) as call:
            answer = persistence.run_in_progress(run_id)
        return answer, call

    def test_a_run_github_reports_as_going_on_this_attempt_is_in_progress(self):
        answer, call = self.ask("actions-123-2", stdout=json.dumps({"status": "in_progress", "run_attempt": 2}))
        self.assertTrue(answer)
        self.assertEqual(call.call_args.args[0], ["gh", "api", "repos/owner/repo/actions/runs/123"])

    def test_a_finished_run_and_an_earlier_attempt_are_not_in_progress(self):
        self.assertFalse(self.ask(RUN, stdout=json.dumps({"status": "completed", "run_attempt": 1}))[0])
        self.assertFalse(self.ask(RUN, stdout=json.dumps({"status": "in_progress", "run_attempt": 2}))[0])

    def test_a_run_github_no_longer_knows_is_not_in_progress(self):
        self.assertFalse(self.ask(RUN, stderr="gh: Not Found (HTTP 404)", returncode=1)[0])

    def test_no_answer_counts_as_in_progress(self):
        self.assertTrue(self.ask(RUN, stderr="gh: Bad credentials (HTTP 401)", returncode=1)[0])
        self.assertTrue(self.ask(RUN, stdout="not json")[0])

    def test_a_run_outside_github_actions_is_never_in_progress(self):
        answer, call = self.ask("local-2026-12-07")
        self.assertFalse(answer)
        call.assert_not_called()


class WorkflowQueueTests(unittest.TestCase):
    """Which queue each job waits in: translating must not hold the hourly feed's."""

    def workflow(self, name):
        import yaml

        return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))

    def commands(self, job):
        return "\n".join(str(step.get("run", "")) for step in job["steps"])

    def test_only_the_jobs_that_push_to_main_wait_in_the_feed_queue(self):
        workflow = self.workflow("i18n-translate.yml")
        feed_queue = self.workflow("feed-full-publish.yml")["concurrency"]["group"]
        jobs = workflow["jobs"]

        self.assertNotEqual(workflow["concurrency"]["group"], feed_queue)
        self.assertNotIn("concurrency", jobs["translate"])
        self.assertIn("translate.py", self.commands(jobs["translate"]))
        for name, job in jobs.items():
            pushes_main = any(word in self.commands(job) for word in ("persist_static_i18n.py recover", "persist_static_i18n.py publish"))
            with self.subTest(job=name):
                self.assertEqual(pushes_main, job.get("concurrency", {}).get("group") == feed_queue)
                if pushes_main:
                    self.assertFalse(job["concurrency"]["cancel-in-progress"])

    def test_a_push_of_a_translated_surface_starts_a_run(self):
        import fnmatch
        import re

        paths = self.workflow("i18n-translate.yml")[True]["push"]["paths"]

        def matches(path):
            # GitHub's `*` stops at a slash; fnmatch's does not.
            return any(re.fullmatch(fnmatch.translate(glob).replace(".*", "[^/]*"), path) for glob in paths)

        policy = json.loads((ROOT / "config/translation.json").read_text(encoding="utf-8"))
        default_surfaces = set(policy["surfaces"]["static"]["default_surfaces"])
        # The English a run reads for each surface it translates by default.
        sources = {
            "topic": "data/wiki/index.json",
            "foundations": "data/foundations/index.json",
            "storyline": "data/storylines/claude-5-5.json",
            "playbook": "data/playbook/2026-12-01.json",
        }
        self.assertEqual(set(sources), default_surfaces)
        for surface, path in sources.items():
            with self.subTest(surface=surface):
                self.assertTrue(matches(path), path)
        for path in ("data/storylines/narratives/x.json", "data/i18n/ko/topic/x.json", "web/index.html", "data/processed/latest.json"):
            with self.subTest(path=path):
                self.assertFalse(matches(path), path)

    def test_jobs_check_out_one_commit_and_deploy_only_what_they_published(self):
        workflow = self.workflow("i18n-translate.yml")
        for name, job in workflow["jobs"].items():
            for step in job["steps"]:
                if str(step.get("uses", "")).startswith("actions/checkout"):
                    with self.subTest(job=name):
                        self.assertNotIn("fetch-depth", step.get("with", {}))
        deploy = next(step for step in workflow["jobs"]["publish"]["steps"] if "deploy-cloudflare.yml" in str(step.get("run", "")))
        self.assertEqual(
            deploy["if"], "${{ steps.publish.outputs.published == 'true' || needs.recover.outputs.published == 'true' }}"
        )
        self.assertIn("recover", workflow["jobs"]["publish"]["needs"])
        self.assertEqual(workflow["jobs"]["recover"]["outputs"]["published"], "${{ steps.recover.outputs.published }}")
        for job, step_id in (("publish", "publish"), ("recover", "recover")):
            with self.subTest(job=job):
                run = next(step["run"] for step in workflow["jobs"][job]["steps"] if step.get("id") == step_id)
                self.assertIn("set -o pipefail", run)
                self.assertIn("i18n_publish_done=true", run)

    def test_every_recovery_step_can_ask_github_whether_a_run_is_still_going(self):
        for name in ("i18n-translate.yml", "feed-full-publish.yml"):
            for job in self.workflow(name)["jobs"].values():
                for step in job["steps"]:
                    if "persist_static_i18n.py recover" in str(step.get("run", "")):
                        with self.subTest(workflow=name, step=step.get("name")):
                            self.assertIn("GH_TOKEN", step.get("env", {}))


if __name__ == "__main__":
    unittest.main()
