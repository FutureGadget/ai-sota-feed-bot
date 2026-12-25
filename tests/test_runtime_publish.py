"""The hourly feed run publishes over whatever a routine pushed while it worked."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN_FULL = "skills/ai-feed-digest-local/scripts/run_full.sh"
COMMIT_RUNTIME = "scripts/git_commit_runtime.sh"

# Stands in for every pipeline step. The render step rewrites the generated
# files, and before it returns the storyline routine pushes its own commit.
FAKE_PYTHON = """#!/bin/sh
[ "$1" = pipeline/render_static_pages.py ] || exit 0
sh "$FEED_CHANGES"
cd "$ROUTINE_CLONE" && sh "$ROUTINE_CHANGES" && git add -A && git commit -qm routine && git push -q origin main
"""


class RuntimePublishTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        (self.tmp / "gitconfig").write_text(
            "[user]\n name = bot\n email = bot@example.com\n[init]\n defaultBranch = main\n", encoding="utf-8"
        )
        self.env = {
            **os.environ,
            "HOME": str(self.tmp),
            "GIT_CONFIG_GLOBAL": str(self.tmp / "gitconfig"),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.remote = self.tmp / "remote.git"
        self.git(self.tmp, "init", "-q", "--bare", str(self.remote))
        self.feed = self.tmp / "feed"
        self.git(self.tmp, "clone", "-q", str(self.remote), str(self.feed))
        for script in (RUN_FULL, COMMIT_RUNTIME):
            (self.feed / script).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / script, self.feed / script)
        for path, text in {
            ".gitignore": ".venv/\n",
            "data/processed/latest.json": "{}\n",
            "data/storylines/index.json": "old\n",
            "web/models-data.json": "old\n",
            "web/storyline/a.html": "old\n",
            "web/storyline/gone.html": "old\n",
        }.items():
            (self.feed / path).parent.mkdir(parents=True, exist_ok=True)
            (self.feed / path).write_text(text, encoding="utf-8")
        self.git(self.feed, "checkout", "-qB", "main")
        self.git(self.feed, "add", "-A")
        self.git(self.feed, "commit", "-qm", "base")
        self.git(self.feed, "push", "-q", "-u", "origin", "main")
        self.routine = self.tmp / "routine"
        self.git(self.tmp, "clone", "-q", str(self.remote), str(self.routine))
        bin_dir = self.feed / ".venv" / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "activate").write_text(f'export PATH="{bin_dir}:$PATH"\n', encoding="utf-8")
        (bin_dir / "python").write_text(FAKE_PYTHON, encoding="utf-8")
        (bin_dir / "python").chmod(0o755)
        (bin_dir / "sleep").write_text("#!/bin/sh\n", encoding="utf-8")
        (bin_dir / "sleep").chmod(0o755)

    def git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, env=self.env, check=True, capture_output=True, text=True).stdout

    def run_full(self, feed: str, routine: str) -> subprocess.CompletedProcess:
        for name, body in (("feed.sh", feed), ("routine.sh", routine)):
            (self.tmp / name).write_text("set -e\n" + body, encoding="utf-8")
        env = {
            **self.env,
            "AUTO_PUSH_RUNTIME": "1",
            "FEED_CHANGES": str(self.tmp / "feed.sh"),
            "ROUTINE_CHANGES": str(self.tmp / "routine.sh"),
            "ROUTINE_CLONE": str(self.routine),
        }
        return subprocess.run(["bash", str(self.feed / RUN_FULL)], env=env, capture_output=True, text=True)

    def published(self, path: str) -> str:
        return self.git(self.remote, "show", f"main:{path}")

    def test_a_generated_page_both_writers_rebuilt_does_not_fail_the_run(self) -> None:
        result = self.run_full(
            feed="echo feed > web/models-data.json; echo feed > web/storyline/a.html\n"
            "echo feed > web/storyline/gone.html\n"
            "echo '{\"feed\": 1}' > data/processed/latest.json\n",
            routine="echo routine > web/models-data.json; echo routine > web/storyline/a.html\n"
            "git rm -q web/storyline/gone.html; echo routine > data/storylines/index.json\n",
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("runtime_commit_done=true", result.stdout)
        self.assertIn("FULL_RUN_OK", result.stdout)
        self.assertEqual(self.published("data/processed/latest.json"), '{"feed": 1}\n')
        self.assertEqual(self.published("data/storylines/index.json"), "routine\n")
        self.assertEqual(self.published("web/storyline/a.html"), "routine\n")
        self.assertEqual(self.published("web/models-data.json"), "routine\n")
        self.assertNotIn("gone.html", self.git(self.remote, "ls-tree", "-r", "--name-only", "main"))

    def test_a_run_whose_only_change_was_published_meanwhile_succeeds(self) -> None:
        result = self.run_full(feed="echo feed > web/models-data.json\n", routine="echo routine > web/models-data.json\n")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.published("web/models-data.json"), "routine\n")

    def test_a_conflict_in_data_still_fails_the_run_and_leaves_main_alone(self) -> None:
        result = self.run_full(
            feed="echo feed > data/storylines/index.json\n", routine="echo routine > data/storylines/index.json\n"
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("runtime_push_failed=true", result.stderr)
        self.assertIn("file=data/storylines/index.json", result.stderr)
        self.assertNotIn("FULL_RUN_OK", result.stdout)
        self.assertEqual(self.published("data/storylines/index.json"), "routine\n")

    def test_the_sitemap_is_built_by_the_deploy_not_committed(self) -> None:
        # Every writer rebuilt all of it, so any two that overlapped conflicted:
        # the feed runs of 2026-12-23, 12-24 and 12-25 00:01 UTC failed on it.
        tracked = subprocess.run(
            ["git", "ls-files", "web/sitemap.xml"], cwd=ROOT, capture_output=True, text=True
        ).stdout
        self.assertEqual(tracked, "")
        self.assertIn("web/sitemap.xml", (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines())
        for prompt in (ROOT / ".agents").rglob("*.md"):
            self.assertNotIn("web/sitemap.xml", prompt.read_text(encoding="utf-8"), prompt.relative_to(ROOT))


if __name__ == "__main__":
    unittest.main()
