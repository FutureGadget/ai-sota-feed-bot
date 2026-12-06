#!/usr/bin/env python3
"""Recap publish guard: before a digest email goes out, make sure the recap it
should carry is on ``main`` and deployed, and recover when it is not.

Run by ``.github/workflows/email-digest.yml`` ahead of the send. One pass:

1. Fast-forward the checkout to ``origin/main``.
2. Ask the recap routine's own rule which recap is due.
3. A due recap is missing. In order of preference:
   - adopt the routine's open pull request (``<kind> recap: <id>``) when it
     touches only recap paths, has no conflict and the required checks passed:
     mark it ready, rebase-merge it, start a deploy;
   - once ``fire_after_minutes`` have passed with no such pull request, start
     the recap routine again through its API trigger (when configured);
   - otherwise wait and look again.
4. Still missing after ``wait_minutes``: email the owner, exit 1. The workflow
   still runs the sender, whose own guards mail the newest recap only when it
   was never sent, then marks the run failed.
5. The recap is on ``main``: wait up to ``deploy_wait_minutes`` for a deploy
   that contains it, so the links in the email resolve. Exit 0.

``config/email.yaml`` ``recap_guard`` holds the numbers. The decision logic
(``missing_recap``, ``assess``, ``next_step``) is pure; GitHub, git, the clock
and the routine trigger are passed in.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Protocol

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline import locales  # noqa: E402

KINDS = ("daily", "weekly")
DEFAULTS = {
    "wait_minutes": 75,
    "fire_after_minutes": 15,
    "deploy_wait_minutes": 20,
    "poll_seconds": 60,
    "required_checks": ["quality"],
}
ATTEMPTS = 3  # merges of one pull request head, and routine starts, per run
COMMAND_TIMEOUT_SECONDS = 120
PASSING_CONCLUSIONS = {"success", "skipped", "neutral"}
FIRE_BETA = "experimental-cc-routine-2026-04-01"


def _load_script(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_daily_common = None


def daily_common():
    """The daily recap routine's own target-date rules."""
    global _daily_common
    if _daily_common is None:
        _daily_common = _load_script(
            "recap_guard_daily_common", ROOT / ".agents" / "skills" / "daily-summary" / "scripts" / "daily_common.py"
        )
    return _daily_common


# --------------------------------------------------------------------------- #
# Which recap is missing
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Recap:
    kind: str
    id: str

    @property
    def title(self) -> str:
        """The routine's commit message, and so its pull request title."""
        return f"{self.kind} recap: {self.id}"

    @property
    def path(self) -> str:
        return f"data/{self.kind}/{self.id}.json"


def due_week(now: datetime) -> str:
    """The latest ISO week whose recap is due: weekly recaps are written on
    Friday, due from the same hour of the day as a daily recap."""
    shifted = now - timedelta(hours=daily_common().DUE_UTC_HOUR)
    friday = shifted.date() - timedelta(days=(shifted.weekday() - 4) % 7)
    iso = friday.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def latest_recap(kind: str, root: Path = ROOT) -> Recap | None:
    """The newest recap in the checkout."""
    ids = sorted(p.stem for p in (root / "data" / kind).glob("20*.json"))
    return Recap(kind, ids[-1]) if ids else None


def routine_targets(recap: Recap, now: datetime) -> bool:
    """Whether a routine run started now would write this recap. The daily
    routine targets the same date the guard reports. The weekly routine targets
    the ISO week of today, which is the missing week only until Sunday."""
    if recap.kind == "daily":
        return True
    iso = now.date().isocalendar()
    return recap.id == f"{iso.year}-W{iso.week:02d}"


def missing_recap(kind: str, now: datetime, root: Path = ROOT) -> Recap | None:
    """The recap that is due and not in the checkout, or None."""
    if kind == "daily":
        dc = daily_common()
        target = dc.next_target_date(now.date())
        return Recap("daily", dc.date_id(target)) if dc.is_target_due(target, now) else None
    week = due_week(now)
    return None if (root / "data" / "weekly" / f"{week}.json").exists() else Recap("weekly", week)


# --------------------------------------------------------------------------- #
# Whether a pull request is the routine's recap, safe to merge
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Check:
    name: str
    status: str
    conclusion: str | None


@dataclass(frozen=True)
class PullRequest:
    number: int
    head_sha: str
    draft: bool
    cross_repo: bool
    mergeable: str  # MERGEABLE | CONFLICTING | UNKNOWN
    changed_files: int  # the count GitHub reports
    files: tuple[str, ...]  # every listed path, and the old path of a rename
    listed_files: int
    checks: tuple[Check, ...]


@dataclass(frozen=True)
class Verdict:
    action: str  # adopt | wait | reject
    reason: str


def recap_path_pattern(kind: str) -> re.Pattern[str]:
    """The paths a recap commit stages (the routine prompts' lists)."""
    codes = "|".join(re.escape(code) for code in locales.others("en"))
    return re.compile(
        rf"^(?:data/{kind}/|data/i18n/(?:{codes})/{kind}/|data/community/"
        rf"|web/(?:(?:{codes})/)?(?:{kind}|community)/|web/sitemap\.xml$|web/robots\.txt$)"
    )


def assess(pr: PullRequest, recap: Recap, required_checks: Iterable[str] = DEFAULTS["required_checks"]) -> Verdict:
    allowed = recap_path_pattern(recap.kind)
    if pr.cross_repo:
        return Verdict("reject", "fork")
    if pr.listed_files != pr.changed_files:
        return Verdict("reject", "file_list_incomplete")
    if recap.path not in pr.files:
        return Verdict("reject", "recap_file_missing")
    if not all(allowed.match(path) for path in pr.files):
        return Verdict("reject", "paths_outside_recap")
    if pr.mergeable == "CONFLICTING":
        return Verdict("reject", "conflict")
    if any(c.status == "completed" and c.conclusion not in PASSING_CONCLUSIONS for c in pr.checks):
        return Verdict("reject", "checks_failed")
    ran = {c.name for c in pr.checks}
    if not set(required_checks) <= ran or any(c.status != "completed" for c in pr.checks):
        return Verdict("wait", "checks_pending")
    if pr.mergeable != "MERGEABLE":
        return Verdict("wait", "mergeable_unknown")
    return Verdict("adopt", "ok")


@dataclass(frozen=True)
class Step:
    action: str  # merge | fire | wait
    reason: str
    pr: PullRequest | None = None


def next_step(
    assessed: Iterable[tuple[PullRequest, Verdict]],
    *,
    elapsed_minutes: float,
    fire_after_minutes: float,
    can_fire: bool,
    fired: bool,
) -> Step:
    """What to do about a missing recap, given its open pull requests."""
    assessed = list(assessed)
    for pr, verdict in assessed:
        if verdict.action == "adopt":
            return Step("merge", f"pr_{pr.number}", pr)
    for pr, verdict in assessed:
        if verdict.action == "wait":
            return Step("wait", f"pr_{pr.number}_{verdict.reason}")
    rejected = ",".join(f"pr_{pr.number}_{verdict.reason}" for pr, verdict in assessed)
    if can_fire and not fired and elapsed_minutes >= fire_after_minutes:
        return Step("fire", rejected or "no_pull_request")
    if fired:
        return Step("wait", rejected or "routine_fired")
    return Step("wait", rejected or "no_pull_request")


# --------------------------------------------------------------------------- #
# Effects
# --------------------------------------------------------------------------- #
class Hub(Protocol):
    def open_recap_prs(self, recap: Recap) -> list[PullRequest]: ...

    def merge(self, pr: PullRequest) -> None: ...

    def deploy(self) -> None: ...

    def deployed(self, recap: Recap) -> bool: ...


def _run(cmd: list[str]) -> str:
    return subprocess.run(
        cmd, cwd=ROOT, check=True, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SECONDS
    ).stdout


class GitHubCli:
    """GitHub through the ``gh`` CLI (``GH_TOKEN`` and ``GH_REPO`` from the workflow)."""

    def __init__(self, repo: str) -> None:
        self.repo = repo

    def _api(self, path: str, jq: str) -> list[dict]:
        """One JSON object per output line of ``jq``, across every page."""
        out = _run(["gh", "api", "--paginate", f"repos/{self.repo}/{path}", "--jq", jq])
        return [json.loads(line) for line in out.splitlines() if line.strip()]

    def open_recap_prs(self, recap: Recap, state: str = "open") -> list[PullRequest]:
        rows = json.loads(
            _run(
                [
                    "gh", "pr", "list", "--repo", self.repo, "--state", state, "--base", "main",
                    "--search", f'in:title "{recap.title}"', "--limit", "20",
                    "--json", "number,title,isDraft,isCrossRepository,headRefOid,mergeable,changedFiles",
                ]
            )
        )
        prs = []
        for row in rows:
            if row["title"].strip() != recap.title:
                continue
            listed = self._api(f"pulls/{row['number']}/files", ".[] | {filename, previous_filename}")
            files = [f[key] for f in listed for key in ("filename", "previous_filename") if f.get(key)]
            checks = self._api(
                f"commits/{row['headRefOid']}/check-runs", ".check_runs[] | {name, status, conclusion}"
            )
            prs.append(
                PullRequest(
                    number=row["number"],
                    head_sha=row["headRefOid"],
                    draft=bool(row["isDraft"]),
                    cross_repo=bool(row["isCrossRepository"]),
                    mergeable=row.get("mergeable") or "UNKNOWN",
                    changed_files=int(row["changedFiles"]),
                    files=tuple(files),
                    listed_files=len(listed),
                    checks=tuple(Check(c["name"], c["status"], c.get("conclusion")) for c in checks),
                )
            )
        return prs

    def merge(self, pr: PullRequest) -> None:
        if pr.draft:
            _run(["gh", "pr", "ready", str(pr.number), "--repo", self.repo])
        _run(
            ["gh", "pr", "merge", str(pr.number), "--repo", self.repo, "--rebase", "--match-head-commit", pr.head_sha]
        )

    def deploy(self) -> None:
        # A merge made with the workflow token starts no other workflow.
        _run(["gh", "workflow", "run", "deploy-cloudflare.yml", "--repo", self.repo, "--ref", "main"])


    def deployed(self, recap: Recap) -> bool:
        """Whether a successful deploy ran on a commit that holds the recap."""
        commit = _run(["git", "log", "-1", "--format=%H", "origin/main", "--", recap.path]).strip()
        if not commit:
            return False
        runs = json.loads(
            _run(
                [
                    "gh", "run", "list", "--repo", self.repo, "--workflow", "deploy-cloudflare.yml",
                    "--branch", "main", "--status", "success", "--limit", "30", "--json", "headSha",
                ]
            )
        )
        for run in runs:
            held = subprocess.run(
                ["git", "merge-base", "--is-ancestor", commit, run["headSha"]], cwd=ROOT, capture_output=True
            )
            if held.returncode == 0:
                return True
        return False


def sync_main() -> None:
    _run(["git", "pull", "--ff-only", "--quiet", "origin", "main"])


def fire_routine(recap: Recap) -> bool:
    """Start the recap routine through its API trigger. True when accepted; never raises."""
    url, token = _fire_credentials(recap.kind)
    try:
        r = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "anthropic-beta": FIRE_BETA,
                "anthropic-version": "2023-06-01",
            },
            json={"text": f"Recap guard: {recap.title} is not on main. Run the routine now."},
            timeout=30,
        )
        status = r.status_code
    except requests.RequestException as exc:
        status = type(exc).__name__
    if not isinstance(status, int) or status >= 400:
        print(f"recap_guard_fire_failed=true kind={recap.kind} recap={recap.id} status={status}")
        return False
    print(f"recap_guard_fired=true kind={recap.kind} recap={recap.id}")
    return True


def _fire_credentials(kind: str) -> tuple[str, str]:
    suffix = kind.upper()
    return (
        os.getenv(f"RECAP_ROUTINE_FIRE_URL_{suffix}", "").strip(),
        os.getenv(f"RECAP_ROUTINE_FIRE_TOKEN_{suffix}", "").strip(),
    )


def can_fire(kind: str) -> bool:
    return all(_fire_credentials(kind))


def alert_owner(recap: Recap, reason: str, waited_minutes: float) -> bool:
    """Email the owner that a digest was held. Never raises."""
    api_key = os.getenv("EMAIL_API_KEY", "").strip()
    from_addr = os.getenv("EMAIL_FROM", "").strip()
    to = os.getenv("EMAIL_TEST_TO", "").strip()
    if not (api_key and from_addr and to):
        print("recap_guard_alert_skipped=true reason=not_configured")
        return False
    run_url = "{}/{}/actions/runs/{}".format(
        os.getenv("GITHUB_SERVER_URL", "https://github.com"),
        os.getenv("GITHUB_REPOSITORY", ""),
        os.getenv("GITHUB_RUN_ID", ""),
    )
    lines = [
        f"The {recap.kind} recap {recap.id} was not on main after {waited_minutes:.0f} minutes ({reason}).",
        "The digest run went on without it: it mails the newest recap only if that recap was never sent.",
        f"Publish {recap.path}, then run the 'AI Feed Email Digest' workflow with kind={recap.kind}.",
        f"Run: {run_url}",
    ]
    try:
        r = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "from": from_addr,
                "to": [to],
                "subject": f"Recap missing at send time: {recap.title}",
                "text": "\n".join(lines),
                "html": "".join(f"<p>{html.escape(line)}</p>" for line in lines),
            },
            timeout=30,
        )
        r.raise_for_status()
    except Exception as exc:
        print(f"recap_guard_alert_failed=true error={str(exc)[:200]}")
        return False
    print("recap_guard_alert_sent=true")
    return True


# --------------------------------------------------------------------------- #
# The loop
# --------------------------------------------------------------------------- #
def load_config() -> dict:
    cfg = yaml.safe_load((ROOT / "config" / "email.yaml").read_text(encoding="utf-8")) or {}
    return {**DEFAULTS, **(cfg.get("recap_guard") or {})}


def ensure(
    kind: str,
    hub: Hub,
    cfg: dict,
    *,
    sync: Callable[[], None] = sync_main,
    missing: Callable[[str, datetime], Recap | None] = missing_recap,
    latest: Callable[[str], Recap | None] = latest_recap,
    fire: Callable[[Recap], bool] = fire_routine,
    fire_ready: Callable[[str], bool] = can_fire,
    alert: Callable[[Recap, str, float], bool] = alert_owner,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    started = now()
    fired = False
    fire_failures = 0
    merged = False
    merge_failures: dict[str, int] = {}
    recap: Recap | None = None

    def minutes() -> float:
        return (now() - started).total_seconds() / 60.0

    while True:
        elapsed = minutes()
        try:
            sync()
            recap = missing(kind, now())
            if recap is None:
                break
            assessed = [
                (
                    pr,
                    Verdict("reject", "merge_failed")
                    if merge_failures.get(pr.head_sha, 0) >= ATTEMPTS
                    else assess(pr, recap, cfg["required_checks"]),
                )
                for pr in hub.open_recap_prs(recap)
            ]
            step = next_step(
                assessed,
                elapsed_minutes=elapsed,
                fire_after_minutes=float(cfg["fire_after_minutes"]),
                can_fire=fire_ready(kind) and routine_targets(recap, now()) and fire_failures < ATTEMPTS,
                fired=fired,
            )
        except Exception as exc:
            # git or GitHub did not answer as expected: look again, do not give up.
            step = Step("wait", "github_unreachable")
            print(f"recap_guard_error=true error={_describe(exc)}")
        recap_id = recap.id if recap else "unknown"
        print(f"recap_guard_step={step.action} kind={kind} recap={recap_id} reason={step.reason} elapsed_min={elapsed:.0f}")
        if step.action == "merge" and step.pr is not None:
            try:
                hub.merge(step.pr)
                merged = True
                continue
            except Exception as exc:
                merge_failures[step.pr.head_sha] = merge_failures.get(step.pr.head_sha, 0) + 1
                print(f"recap_guard_merge_failed=true pr={step.pr.number} error={_describe(exc)}")
        if step.action == "fire" and recap is not None:
            fired = fire(recap)
            fire_failures += 0 if fired else 1
        if elapsed >= float(cfg["wait_minutes"]):
            print(f"recap_guard_failed=true kind={kind} recap={recap_id} reason={step.reason} waited_min={elapsed:.0f}")
            alert(recap or Recap(kind, "unknown"), step.reason, elapsed)
            return 1
        sleep(float(cfg["poll_seconds"]))

    recovered = "pr" if merged else "routine" if fired else "none"
    if merged:
        _start_deploy(hub)
    live = _wait_for_deploy(hub, latest(kind), float(cfg["deploy_wait_minutes"]), float(cfg["poll_seconds"]), now, sleep)
    print(f"recap_guard_ok=true kind={kind} recovered={recovered} deployed={str(live).lower()} waited_min={minutes():.0f}")
    return 0


def _describe(exc: Exception) -> str:
    return (getattr(exc, "stderr", None) or str(exc) or type(exc).__name__).strip()[:200]


def _start_deploy(hub: Hub) -> None:
    try:
        hub.deploy()
    except Exception as exc:
        # The next push to main deploys the recap.
        print(f"recap_guard_deploy_failed=true error={_describe(exc)}")


def _wait_for_deploy(hub: Hub, recap: Recap | None, wait_minutes: float, poll_seconds: float, now, sleep) -> bool:
    """Wait for a deploy that holds the newest recap. A deploy that does not
    come delays the send by ``wait_minutes`` and never blocks it."""
    if recap is None:
        return False
    started = now()
    while True:
        try:
            if hub.deployed(recap):
                return True
        except Exception as exc:
            print(f"recap_guard_error=true error={_describe(exc)}")
        if (now() - started).total_seconds() / 60.0 >= wait_minutes:
            print(f"recap_guard_deploy_wait_timeout=true kind={recap.kind} recap={recap.id}")
            return False
        sleep(poll_seconds)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kind", choices=KINDS, required=True)
    ap.add_argument("--check", action="store_true", help="report the missing recap and exit; change nothing")
    args = ap.parse_args()
    if args.check:
        recap = missing_recap(args.kind, datetime.now(timezone.utc))
        print(f"recap_guard_check kind={args.kind} missing={recap.id if recap else 'none'}")
        return 1 if recap else 0
    repo = os.getenv("GH_REPO") or os.getenv("GITHUB_REPOSITORY") or ""
    if not repo:
        print("recap_guard_failed=true reason=no_repository")
        return 1
    return ensure(args.kind, GitHubCli(repo), load_config())


if __name__ == "__main__":
    raise SystemExit(main())
