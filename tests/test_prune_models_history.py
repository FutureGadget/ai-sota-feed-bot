import sys, tempfile, json, unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta
sys.path.insert(0, str(Path.cwd() / "pipeline"))
import prune_runtime_data as pr

def test_prune_dated_dir_deletes_only_old_snapshots():
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        today = datetime.now(timezone.utc).date()
        old = (today - timedelta(days=120)).isoformat()
        recent = (today - timedelta(days=5)).isoformat()
        for name in (f"{old}.json", f"{recent}.json", "latest.json", "notes.txt"):
            (d / name).write_text("{}")
        out = pr.prune_dated_dir(d, max_age_days=90)
        assert out["files_deleted"] == 1, out
        assert not (d / f"{old}.json").exists()
        assert (d / f"{recent}.json").exists()
        # non-dated files are never touched
        assert (d / "latest.json").exists() and (d / "notes.txt").exists()

def test_prune_dated_dir_disabled_and_missing_dir_are_noops():
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        (d / "2000-01-01.json").write_text("{}")
        assert pr.prune_dated_dir(d, max_age_days=0)["files_deleted"] == 0
        assert (d / "2000-01-01.json").exists()
    assert pr.prune_dated_dir(Path("/nonexistent-dir-xyz"), max_age_days=30)["files_deleted"] == 0

def test_prune_dated_dir_dry_run_reports_without_deleting():
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        old = (datetime.now(timezone.utc).date() - timedelta(days=200)).isoformat()
        (d / f"{old}.json").write_text("{}")
        out = pr.prune_dated_dir(d, max_age_days=90, dry_run=True)
        assert out["files_deleted"] == 1
        assert (d / f"{old}.json").exists()

def test_prune_dated_dir_keeps_named_days_up_to_their_own_limit():
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        today = datetime.now(timezone.utc).date()
        graded = (today - timedelta(days=20)).isoformat()
        ungraded = (today - timedelta(days=21)).isoformat()
        graded_too_old = (today - timedelta(days=60)).isoformat()
        for day in (graded, ungraded, graded_too_old):
            (d / f"{day}.json").write_text("{}")
        out = pr.prune_dated_dir(d, max_age_days=14, keep_stems={graded, graded_too_old}, keep_max_age_days=45)
        assert (d / f"{graded}.json").exists()
        assert not (d / f"{ungraded}.json").exists()
        assert not (d / f"{graded_too_old}.json").exists()
        assert out["files_deleted"] == 2 and out["kept"] == 1, out

def test_labeled_days_reads_daily_label_files():
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        (d / "daily-2026-11-25.json").write_text("{}")
        (d / "weekly-2026-W44.json").write_text("{}")
        (d / "daily-notadate.json").write_text("{}")
        assert pr.labeled_days(d) == {"2026-11-25"}
    assert pr.labeled_days(Path("/nonexistent-dir-xyz")) == set()


def load_tests(loader, tests, pattern):
    """Run the plain-function tests under `unittest discover` (the CI runner)."""
    suite = unittest.TestSuite()
    for name, obj in sorted(globals().items()):
        if name.startswith("test_") and callable(obj):
            suite.addTest(unittest.FunctionTestCase(obj, description=name))
    return suite
