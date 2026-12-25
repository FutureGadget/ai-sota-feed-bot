#!/usr/bin/env python3
"""Checkpoint and publish paid static translations without translating again.

A run's checkpoint is one commit on the branch ``i18n-checkpoint/<run id>`` of
origin: its parent is the main commit the run started from, and its tree adds
the run's changes under data/i18n. ``prepare`` pushes it before any spending and
the translator pushes it again every few seconds as pages finish, so a runner
that dies loses at most that much work and the pages in progress. ``recover`` publishes every checkpoint branch it
finds, then deletes it.

Publication uses a disposable worktree on fresh main. The spend ledger
(translation_spend.json) receives the checkpoint's delta, and a receipt in
static_runs.json makes replay idempotent. Only the offline renderer runs here;
this module never calls a translation API.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Collection, Sequence

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import locales  # noqa: E402
import translator  # noqa: E402

LEDGER = "data/i18n/translation_spend.json"
RECEIPTS = "data/i18n/static_runs.json"
SURFACES = {"daily", "weekly", "story", "storyline", "topic", "foundations", "playbook"}
CHECKPOINT_VERSION = 3
CHECKPOINT_BRANCHES = "refs/heads/i18n-checkpoint/"
PUSH_ATTEMPTS = 3


class PersistenceError(RuntimeError):
    pass


def _git(
    root: Path, *args: str, check: bool = True, index: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    environment = None if index is None else {**os.environ, "GIT_INDEX_FILE": str(index)}
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, env=environment)
    if check and result.returncode:
        raise PersistenceError(result.stderr.strip())
    return result


def _push(root: Path, *refspecs: str) -> None:
    """Push to origin, trying again after a failure: a checkpoint is the only copy of paid work."""
    for attempt in range(1, PUSH_ATTEMPTS + 1):
        result = _git(root, "push", "--force", "origin", *refspecs, check=False)
        if result.returncode == 0:
            return
        if attempt < PUSH_ATTEMPTS:
            time.sleep(2 * attempt)
    raise PersistenceError(f"checkpoint push failed: {result.stderr.strip()}")


def _json(text: str | None) -> dict[str, Any]:
    if text is None:
        return {}
    try:
        value = json.loads(text)
    except (ValueError, TypeError) as exc:
        raise PersistenceError("invalid JSON in a checkpoint or ledger") from exc
    if not isinstance(value, dict):
        raise PersistenceError("checkpoint and ledger must be JSON objects")
    return value


def _at_commit(root: Path, commit: str, path: str) -> str | None:
    result = _git(root, "show", f"{commit}:{path}", check=False)
    if result.returncode == 0:
        return result.stdout
    # A missing file is expected; an unavailable base commit is not.
    _git(root, "cat-file", "-e", f"{commit}^{{commit}}")
    return None


def _allowed_path(path: str, bundle_locales: Collection[str]) -> bool:
    if path == LEDGER:
        return True
    parts = PurePosixPath(path).parts
    return (
        len(parts) == 5 and list(parts[:2]) == ["data", "i18n"] and parts[2] in bundle_locales
        and parts[3] in SURFACES and parts[4].endswith(".json")
        and ".." not in parts and "\\" not in path
    )


def validate_bundle(bundle: dict[str, Any]) -> None:
    if bundle.get("version") != CHECKPOINT_VERSION:
        raise PersistenceError("unsupported static i18n checkpoint version")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", str(bundle.get("run_id", ""))):
        raise PersistenceError("invalid checkpoint run_id")
    codes = bundle.get("locales")
    if not isinstance(codes, list) or not codes or len(set(codes)) != len(codes) or not all(
        isinstance(code, str) and re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", code) for code in codes
    ):
        raise PersistenceError("invalid checkpoint locale")
    if not re.fullmatch(r"[0-9a-f]{40}", str(bundle.get("base_commit", ""))):
        raise PersistenceError("invalid checkpoint base commit")
    if not isinstance(bundle.get("files"), dict):
        raise PersistenceError("checkpoint files must be an object")
    for path, change in bundle["files"].items():
        if not _allowed_path(path, codes):
            raise PersistenceError(f"unexpected checkpoint path: {path}")
        if not isinstance(change, dict) or set(change) != {"before", "after"}:
            raise PersistenceError(f"invalid checkpoint change: {path}")
        if not isinstance(change["after"], str):
            raise PersistenceError(f"missing output in checkpoint: {path}")
        if change["before"] is not None and not isinstance(change["before"], str):
            raise PersistenceError(f"invalid base content: {path}")
        try:
            json.loads(change["after"])
        except ValueError as exc:
            raise PersistenceError(f"invalid JSON output in checkpoint: {path}") from exc


def _branch(run_id: str) -> str:
    return CHECKPOINT_BRANCHES + run_id


def _save(root: Path, details: dict[str, Any], base: str) -> str:
    """Commit data/i18n as it is now on top of ``base`` and push it as the run's checkpoint."""
    with tempfile.TemporaryDirectory(prefix="static-i18n-index-") as tmp:
        # A private index: the checkout's own index and HEAD stay untouched.
        index = Path(tmp) / "index"
        _git(root, "read-tree", base, index=index)
        if (root / "data/i18n").is_dir():
            # A worker writes a page to <name>.json.tmp and renames it. Such a
            # file is not an output, and it can be gone before git reads it.
            _git(root, "add", "--all", "--", "data/i18n", ":(exclude,glob)data/i18n/**/*.tmp", index=index)
        tree = _git(root, "write-tree", index=index).stdout.strip()
    message = f"i18n: checkpoint {details['run_id']}\n\n{json.dumps(details, sort_keys=True)}\n"
    commit = _git(root, "commit-tree", tree, "-p", base, "-m", message).stdout.strip()
    branch = _branch(details["run_id"])
    _git(root, "update-ref", branch, commit)
    _push(root, f"{branch}:{branch}")
    return commit


def read_checkpoint(root: Path, commit: str) -> dict[str, Any]:
    """The run a checkpoint commit holds: its details, its base and each file before and after."""
    details = _json(_git(root, "show", "--no-patch", "--format=%b", commit).stdout)
    base = _git(root, "rev-parse", f"{commit}^").stdout.strip()
    names = _git(root, "diff", "--name-only", "-z", base, commit).stdout
    return {
        **details, "base_commit": base,
        "files": {
            name: {"before": _at_commit(root, base, name), "after": _at_commit(root, commit, name)}
            for name in sorted(set(names.split("\0")) - {""})
        },
    }


def _fetch_checkpoint(root: Path, branch: str, *, check: bool = True) -> None:
    """Fetch a checkpoint branch: its commit and the main commit it was saved on.

    A checkpoint is one commit on that base. The workflow's jobs check out one
    commit (a full history took 6 of every job's 7 minutes), and in such a
    shallow checkout a plain fetch brings the branch's whole history. A depth
    of 2 brings the two commits. In a full checkout it would cut the history,
    so there the fetch stays plain.
    """
    shallow = _git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"
    _git(root, "fetch", *(["--depth=2"] if shallow else []), "origin", f"+{branch}:{branch}", check=check)


def _local_checkpoint(root: Path, run_id: str) -> str:
    found = _git(root, "rev-parse", "--verify", "--quiet", f"{_branch(run_id)}^{{commit}}", check=False)
    if found.returncode:
        raise PersistenceError(f"no checkpoint for run {run_id} in this checkout; run prepare first")
    return found.stdout.strip()


def prepare(root: Path, run_id: str, run_locales: Sequence[str]) -> None:
    if _git(root, "status", "--porcelain").stdout:
        raise PersistenceError("refusing to refresh a dirty checkout before translation")
    _git(root, "fetch", "origin", "main")
    # A workflow's triggering SHA can be stale even with a shared concurrency
    # group. This checkout is still clean and has no paid outputs to discard.
    _git(root, "checkout", "--detach", "origin/main")
    details = {
        "version": CHECKPOINT_VERSION, "run_id": run_id, "locales": list(run_locales),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    base = _git(root, "rev-parse", "HEAD").stdout.strip()
    validate_bundle({**details, "base_commit": base, "files": {}})
    if _git(root, "ls-remote", "origin", _branch(run_id)).stdout.strip():
        raise PersistenceError(f"run {run_id} already has a checkpoint; refusing to replace it")
    # The branch exists before the first paid call, so no paid attempt is without one.
    _save(root, details, base)


def checkpoint(root: Path, run_id: str) -> str:
    """Push the run's translation outputs and ledger as they are now. Returns the commit."""
    previous = _local_checkpoint(root, run_id)
    details = _json(_git(root, "show", "--no-patch", "--format=%b", previous).stdout)
    base = _git(root, "rev-parse", f"{previous}^").stdout.strip()
    commit = _save(root, details, base)
    names = sorted(set(_git(root, "diff", "--name-only", "-z", base, commit).stdout.split("\0")) - {""})
    # Checked after the push: an unexpected file is saved for review, never published.
    for name in names:
        if not _allowed_path(name, details.get("locales", [])):
            raise PersistenceError(f"unexpected static translation change: {name}")
    print(f"i18n_checkpoint_saved=true files={len(names)} run={run_id}")
    return commit


def _usd(state: dict[str, Any], key: str = "usd") -> float:
    value = state.get(key, 0)
    if type(value) not in (int, float) or value < 0:
        raise PersistenceError(f"invalid ledger counter: {key}")
    return float(value)


def _month(state: dict[str, Any]) -> str | None:
    value = state.get("month")
    if value is None:
        return None
    try:
        datetime.strptime(value, "%Y-%m")
    except (ValueError, TypeError) as exc:
        raise PersistenceError("invalid ledger period: month") from exc
    if not re.fullmatch(r"\d{4}-\d{2}", value):
        raise PersistenceError("invalid ledger period: month")
    return value


def _merge_spend(
    before: dict[str, Any], after: dict[str, Any], current: dict[str, Any]
) -> tuple[float, str | None]:
    """Add the run's spend to the current ledger. Returns (delta, month of the run)."""
    month = _month(after)
    if month is None:
        if after or before:
            raise PersistenceError("missing ledger period: month")
        return 0.0, current.get("month")
    if "usd" not in after:
        raise PersistenceError("missing ledger counter: usd")
    base_month = _month(before)
    if base_month == month and "usd" not in before:
        raise PersistenceError("missing base ledger counter: usd")
    delta = _usd(after) - (_usd(before) if base_month == month else 0.0)
    if delta < 0:
        raise PersistenceError("negative usage delta: usd")
    current_month = _month(current)
    if current_month is None or current_month < month:
        current["month"], current["usd"] = month, _usd(after)
    elif current_month == month:
        current["usd"] = round(_usd(current) + delta, 6)
    settled = [*current.get("settled_batches", [])]
    settled += [batch for batch in after.get("settled_batches", []) if batch not in settled]
    if settled:
        current["settled_batches"] = settled[-translator.SETTLED_BATCHES_CAP:]
    # A recovered old month belongs in its receipt and history, not this
    # month's counter. Never move the active month backwards.
    return delta, month


def _new_history(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(before.get("history", []), list) or not isinstance(after.get("history", []), list):
        raise PersistenceError("invalid ledger history")
    prior = Counter(json.dumps(entry, sort_keys=True) for entry in before.get("history", []))
    added = []
    for entry in after.get("history", []):
        key = json.dumps(entry, sort_keys=True)
        if prior[key]:
            prior[key] -= 1
        else:
            added.append(entry)
    return added


def bundle_digest(bundle: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(bundle, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def apply_bundle(root: Path, bundle: dict[str, Any]) -> bool:
    """Apply a saved delta to a clean, current checkout; return False on replay."""
    validate_bundle(bundle)
    receipts_path = root / RECEIPTS
    receipts_file = _json(receipts_path.read_text(encoding="utf-8") if receipts_path.exists() else None)
    digest = bundle_digest(bundle)
    receipts = receipts_file.setdefault("static_runs", {})
    if not isinstance(receipts, dict):
        raise PersistenceError("invalid static run receipts")
    prior = receipts.get(bundle["run_id"])
    if prior is not None:
        if not isinstance(prior, dict) or prior.get("sha256") != digest:
            raise PersistenceError("run already accounted with a different checkpoint")
        return False

    writes: dict[str, str] = {}
    usage = {}
    for path, change in bundle["files"].items():
        target = root / path
        raw = target.read_text(encoding="utf-8") if target.exists() else None
        if path == LEDGER:
            before, after = _json(change["before"]), _json(change["after"])
            ledger = _json(raw)
            added = _new_history(before, after)
            if not isinstance(ledger.get("history", []), list):
                raise PersistenceError("invalid current ledger history")
            current_entries = {json.dumps(entry, sort_keys=True) for entry in ledger.get("history", [])}
            if any(json.dumps(entry, sort_keys=True) in current_entries for entry in added):
                raise PersistenceError("static usage already present without a receipt; accounting is uncertain")
            delta, month = _merge_spend(before, after, ledger)
            history = ledger.setdefault("history", [])
            history.extend(added)
            del history[:-translator.LEDGER_HISTORY_CAP]
            usage["spend"] = {"period": month, "usd": round(delta, 6)}
            writes[path] = json.dumps(ledger, ensure_ascii=False, indent=2) + "\n"
        else:
            if raw not in (change["before"], change["after"]):
                raise PersistenceError(f"concurrent source artifact change: {path}; checkpoint preserved")
            writes[path] = change["after"]

    receipts[bundle["run_id"]] = {
        "sha256": digest, "locales": bundle["locales"],
        "at": bundle["started_at"], "usage": usage,
    }
    writes[RECEIPTS] = json.dumps(receipts_file, ensure_ascii=False, indent=2) + "\n"
    # Validate every change before writing any of them.
    for path, content in writes.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        temporary.replace(target)
    return True


def lost_output_run(
    root: Path, path: str, source_hash: str, payload_hash: str | None = None,
) -> str | None:
    receipts_path = root / RECEIPTS
    receipts_file = _json(receipts_path.read_text(encoding="utf-8") if receipts_path.exists() else None)
    receipts = receipts_file.get("static_runs", {})
    if not isinstance(receipts, dict):
        raise PersistenceError("invalid static run receipts")
    for run, receipt in receipts.items():
        if not isinstance(receipt, dict) or any(
            not isinstance(receipt.get(key, {}), dict) for key in ("lost_outputs", "lost_payloads")
        ):
            raise PersistenceError("invalid lost output receipt")
        if receipt.get("lost_outputs", {}).get(path) == source_hash:
            return run
        if payload_hash and receipt.get("lost_payloads", {}).get(path) == payload_hash:
            return run
    return None


def _render(root: Path) -> None:
    subprocess.run([sys.executable, str(root / "pipeline/render_static_pages.py")], cwd=root, check=True)


def _drop(root: Path, run_id: str) -> None:
    """Delete a published checkpoint. One that survives is published again as a no-op, then deleted."""
    branch = _branch(run_id)
    _git(root, "push", "origin", "--delete", branch, check=False)
    _git(root, "update-ref", "-d", branch, check=False)


def publish(
    root: Path, bundle: dict[str, Any], *, render: Callable[[Path], None] = _render,
    attempts: int = 4,
) -> None:
    """Retry only offline materialization/push, using a fresh main each time."""
    validate_bundle(bundle)
    if not bundle["files"]:
        print(f"i18n_publish_skipped=true reason=nothing_saved run={bundle['run_id']}")
        _drop(root, bundle["run_id"])
        return
    for attempt in range(1, attempts + 1):
        _git(root, "fetch", "origin", "main")
        base = _git(root, "rev-parse", "origin/main").stdout.strip()
        with tempfile.TemporaryDirectory(prefix="static-i18n-publish-") as tmp:
            worktree = Path(tmp) / "tree"
            _git(root, "worktree", "add", "--detach", str(worktree), base)
            try:
                if not apply_bundle(worktree, bundle):
                    print(f"i18n_publish_skipped=true reason=already_accounted run={bundle['run_id']}")
                    _drop(root, bundle["run_id"])
                    return
                render(worktree)
                _git(worktree, "add", "data/i18n", "web")
                _git(worktree, "diff", "--cached", "--check")
                _git(worktree, "commit", "-m", f"i18n: persist static run {bundle['run_id']}")
                pushed = _git(worktree, "push", "origin", "HEAD:main", check=False)
                if pushed.returncode == 0:
                    print(f"i18n_publish_done=true run={bundle['run_id']} attempt={attempt}")
                    _drop(root, bundle["run_id"])
                    return
                _git(root, "fetch", "origin", "main")
                if _git(root, "rev-parse", "origin/main").stdout.strip() == base:
                    raise PersistenceError(f"push failed; paid checkpoint preserved: {pushed.stderr.strip()}")
                print(f"i18n_publish_retry=true reason=main_advanced attempt={attempt}")
            finally:
                _git(root, "worktree", "remove", "--force", str(worktree))
    raise PersistenceError("main kept advancing; paid checkpoint preserved for recovery")


def run_in_progress(run_id: str) -> bool:
    """Whether the GitHub Actions run that wrote a checkpoint is still going.

    No answer counts as yes. A checkpoint left alone is published by a later
    recovery; a live run's checkpoint published early cannot be published again
    once the run adds to it. A run GitHub no longer knows is over, and so is an
    earlier attempt of a run that was started again.
    """
    match = re.fullmatch(r"actions-(\d+)-(\d+)", run_id)
    repository = os.environ.get("GITHUB_REPOSITORY")
    if not match or not repository:
        return False
    reply = subprocess.run(
        ["gh", "api", f"repos/{repository}/actions/runs/{match[1]}"], capture_output=True, text=True,
    )
    if reply.returncode:
        return "HTTP 404" not in reply.stderr
    try:
        run = json.loads(reply.stdout)
        return run["status"] != "completed" and run["run_attempt"] == int(match[2])
    except (ValueError, KeyError, TypeError):
        return True


def recover_pending(root: Path, *, in_progress: Callable[[str], bool] = lambda run_id: False) -> None:
    """Publish every checkpoint left on origin, oldest first, before any new translation work.

    A checkpoint is left when its run died or could not publish. The hourly
    feed run recovers too, while a translation run may be writing its own
    checkpoint, so a run ``in_progress`` keeps its checkpoint for itself.
    """
    listed = _git(root, "ls-remote", "origin", CHECKPOINT_BRANCHES + "*").stdout.splitlines()
    pending = []
    for line in listed:
        commit, branch = line.split()
        run_id = branch.removeprefix(CHECKPOINT_BRANCHES)
        if in_progress(run_id):
            print(f"i18n_recover_skipped=true reason=run_in_progress run={run_id}")
            continue
        _fetch_checkpoint(root, branch)
        saved = read_checkpoint(root, commit)
        if _branch(str(saved.get("run_id", ""))) != branch:
            raise PersistenceError(f"checkpoint identity mismatch: {branch}")
        # Validate the backlog first and replay oldest first.
        validate_bundle(saved)
        pending.append(saved)
    for saved in sorted(pending, key=lambda saved: str(saved.get("started_at", ""))):
        print(f"i18n_recover=true run={saved['run_id']} files={len(saved['files'])}")
        publish(root, saved)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "checkpoint", "publish", "recover"])
    parser.add_argument("--run-id")
    parser.add_argument(
        "--locale", action="append", choices=locales.others(locales.DEFAULT),
        help="A language the run may write; repeat for several (default: every non-English language)",
    )
    args = parser.parse_args()
    try:
        if args.command == "recover":
            recover_pending(ROOT, in_progress=run_in_progress)
        elif args.run_id is None:
            parser.error("command needs --run-id")
        elif args.command == "prepare":
            prepare(ROOT, args.run_id, args.locale or locales.others(locales.DEFAULT))
        elif args.command == "checkpoint":
            checkpoint(ROOT, args.run_id)
        else:
            # The publish job is a new checkout: its checkpoint is on origin only.
            branch = _branch(args.run_id)
            _fetch_checkpoint(ROOT, branch, check=False)
            publish(ROOT, read_checkpoint(ROOT, _local_checkpoint(ROOT, args.run_id)))
    except (PersistenceError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"i18n_persistence_failed=true reason={exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
