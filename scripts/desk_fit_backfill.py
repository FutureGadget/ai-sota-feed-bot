#!/usr/bin/env python3
"""Stamp production desk fit onto the retained judged pool days the hourly run no longer writes.

    python scripts/desk_fit_backfill.py estimate [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--name NAME]
    python scripts/desk_fit_backfill.py run --max-usd USD [--since ...] [--until ...] [--name NAME]
                                            [--workers 8] [--provider openrouter|fixture] [--no-fetch]

A one-off, run by the owner on a local checkout. It asks the production
desk-fit request (``desk_fit.apply`` with ``desk_fit.request_config``) about
every gate-scored row of the pool files ``data/quality/pool/<day>.json`` from
``--since`` to ``--until`` that has no ``desk_fit`` of the current
``config/desk_fit.yaml`` version, and writes the answer into that row's
``desk_fit`` and nothing else.

Rules:
- Only days from today-13 to today-1 (UTC) are written, checked again right
  before each file is written: today's file is the hourly run's, and the
  file at today-14 is the next prune's. The default range is today-12 to
  today-1.
- The answers are kept in this run's own store,
  ``data/quality/desk_fit_backfill/<name>/store.json`` (gitignored), never in
  the hourly store ``data/processed/desk_fit.json``. A run stops before any
  call when the two paths are the same. A run also reads the answers and the
  saved page text of every other run directory of the same provider, so a
  stopped run resumes with no repeated call under any ``--name`` or on any day.
  A row whose saved record has no page text and is under the floor (a failed
  or timed-out fetch) is fetched again.
- Each item is built the way the 2026-12-08 desk trial built its rows
  (``scripts/desk_jev_trial.py``): the raw item the collector stored, cut at
  the judge's state size, and the page text the gate's fetch reads, under the
  gate's evidence floor. The pool row's 400-character ``excerpt`` is never
  sent.
- ``--max-usd`` bounds the spend: each batch reserves every request's worst
  case (its estimate for every attempt) and meters the reported cost.

``estimate`` reads no network. ``--provider fixture`` asks a deterministic
fake and writes no pool file (its answers go to ``store-fixture.json``).
Runbook: docs/how-to/jev-quality-benchmark.md ("Desk-fit backfill").
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import re
import sys
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))

import content_fetch  # noqa: E402
import desk_fit  # noqa: E402
import desk_jev_trial  # noqa: E402
import editorial  # noqa: E402
import editorial_judge  # noqa: E402
import judge  # noqa: E402
import judged_pool  # noqa: E402
import judgment_store  # noqa: E402
import reader_labels  # noqa: E402
import reader_rank  # noqa: E402

STATE_ROOT = ROOT / "data" / "quality" / "desk_fit_backfill"
# Today's pool file is the hourly run's; the prune deletes files older than today-14.
FIRST_DAY_BACK = 13
DEFAULT_DAYS_BACK = 12
# The trial's raw lookup reads days before the pool day too: a row is published before it is first seen.
RAW_DAYS_BEFORE = 7
BATCH = 200
STORE_TTL_DAYS = 30
STORE_MAX_ENTRIES = 50000
TIME_BUDGET_SECONDS = 600
# No leading dot: "." would be the state root itself and ".." its parent, outside the gitignored directory.
NAME = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]*$")

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def today_of(now: Clock) -> date:
    return now().astimezone(timezone.utc).date()


def day_range(since: date, until: date) -> list[str]:
    return [(since + timedelta(days=n)).isoformat() for n in range((until - since).days + 1)]


def out_of_range(day: date, today: date) -> str | None:
    """Why the backfill must not write ``day`` on ``today``, or None when it may."""
    if day >= today:
        return "bot_owned"
    if day < today - timedelta(days=FIRST_DAY_BACK):
        return "prune_edge"
    return None


def resolve_range(since: str | None, until: str | None, today: date) -> tuple[date, date]:
    """The run's days, today-12 to today-1 by default. Exits 2 outside today-13 to today-1."""
    first = date.fromisoformat(since) if since else today - timedelta(days=DEFAULT_DAYS_BACK)
    last = date.fromisoformat(until) if until else today - timedelta(days=1)
    if first < today - timedelta(days=FIRST_DAY_BACK):
        print(f"--since {first} is before today-{FIRST_DAY_BACK} ({today - timedelta(days=FIRST_DAY_BACK)}): the next prune owns it",
              file=sys.stderr)
        raise SystemExit(2)
    if last > today - timedelta(days=1):
        print(f"--until {last} is today or later ({today}): the hourly run owns it", file=sys.stderr)
        raise SystemExit(2)
    if first > last:
        print(f"--since {first} is after --until {last}", file=sys.stderr)
        raise SystemExit(2)
    return first, last


# --- rows and items ---------------------------------------------------------


def has_current_fit(row: dict[str, Any], version: str) -> bool:
    fit = row.get("desk_fit")
    return isinstance(fit, dict) and fit.get("version") == version


def needs_fit(row: Any, version: str) -> bool:
    return isinstance(row, dict) and row.get("judge_score") is not None and bool(row.get("url")) and not has_current_fit(row, version)


@dataclass
class Targets:
    rows: int = 0  # gate-scored rows without a current-version desk_fit, over the days
    stamped_before: int = 0  # gate-scored rows that already carry one
    by_key: dict[str, dict[str, Any]] = field(default_factory=dict)  # one pool row per item key, the latest day's


def collect(pool_dir: Path, days: list[str], version: str) -> Targets:
    out = Targets()
    for day in days:
        for key, row in ((judged_pool._read(pool_dir / f"{day}.json").get("items")) or {}).items():
            if not isinstance(row, dict) or row.get("judge_score") is None:
                continue
            if has_current_fit(row, version):
                out.stamped_before += 1
            elif needs_fit(row, version):
                out.rows += 1
                out.by_key[key] = row
    return out


def article_of(row: dict[str, Any]) -> dict[str, Any]:
    return {name: row.get(name) for name in ("url", "title", "source", "type", "published", "summary") if row.get(name) not in (None, "")}


def trial_rows(targets: dict[str, dict[str, Any]], days: list[str], judge_cfg: dict[str, Any], repo: Path) -> dict[str, dict[str, Any]]:
    """The trial's row per item: its raw item's text cut at ``state_chars``, else the pool ``summary``."""
    first = date.fromisoformat(days[0]) - timedelta(days=RAW_DAYS_BEFORE)
    raw_days = day_range(first, date.fromisoformat(days[-1]))
    by_raw_key = {judged_pool.normalize_url(row["url"]): str(row.get("published") or "") for row in targets.values()}
    raw = desk_jev_trial.raw_items(by_raw_key, raw_days, repo)
    clip = int((judge_cfg.get("openrouter") or {}).get("state_chars") or 6000)
    roles = editorial.load_config()
    return {
        key: desk_jev_trial.make_row(article_of(row), raw.get(judged_pool.normalize_url(row["url"])), clip, roles)
        for key, row in targets.items()
    }


def judge_items(rows: dict[str, dict[str, Any]], evidence: dict[str, dict[str, Any]], targets: dict[str, dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], int]:
    """The items to ask, keyed like the pool, and the number under the gate's evidence floor."""
    items: dict[str, dict[str, Any]] = {}
    thin = 0
    for key, row in rows.items():
        record = evidence.get(key)
        if record is not None and not record["sufficient"]:
            thin += 1
            continue
        item = desk_jev_trial.judge_item(row, record)
        item["judge_score"] = targets[key]["judge_score"]
        items[key] = item
    return items, thin


# --- the request ------------------------------------------------------------


def store_path(directory: Path, provider: str) -> Path:
    return directory / ("store.json" if provider == "openrouter" else f"store-{provider}.json")


def check_store(path: Path) -> None:
    """Never let the backfill write the hourly store: the hourly run rewrites it every hour."""
    if path.resolve() == Path(desk_fit.STORE_PATH).resolve():
        raise RuntimeError(f"the backfill store {path} is the hourly desk-fit store; refusing to run")


def backfill_judge_config(judge_cfg: dict[str, Any], directory: Path, provider: str, workers: int) -> dict[str, Any]:
    """The production judge config with this run's store, response cache, workers and time budget.

    None of these is part of the request the judge receives or of the store key.
    """
    cfg = copy.deepcopy(judge_cfg)
    path = store_path(directory, provider)
    check_store(path)
    cfg["desk_fit"] = {
        **(cfg.get("desk_fit") or {}),
        "store": {"path": str(path), "ttl_days": STORE_TTL_DAYS, "max_entries": STORE_MAX_ENTRIES},
        "time_budget_seconds": TIME_BUDGET_SECONDS,
        "max_workers": workers,
    }
    cfg["openrouter"] = {**(cfg.get("openrouter") or {}), "cache_dir": str(directory / "cache" / f"responses-{provider}")}
    return cfg


def other_runs(directory: Path) -> list[Path]:
    """The other run directories under the same state root, oldest name first."""
    parent = directory.parent
    return sorted(d for d in parent.iterdir() if d.is_dir() and d != directory) if parent.is_dir() else []


def store_paths(directory: Path, provider: str) -> list[Path]:
    """This run's store, then every other run's store of the same provider.

    A store entry's key holds the item, the model, the rubric, the prompt and the
    evidence bucket, so an answer another run paid for is the answer this run
    would get. Reading them makes a rerun free whatever its ``--name`` or day
    (the default name is the day the run starts). Only this run's store is written."""
    return [store_path(directory, provider)] + [store_path(d, provider) for d in other_runs(directory)]


def saved_evidence(directory: Path) -> dict[str, dict[str, Any]]:
    """The page text every run has saved, this run's last, so a rerun fetches nothing twice.

    A record under the evidence floor with no page text is left out: it is what a
    failed or timed-out fetch leaves, so its row is fetched again."""
    out: dict[str, dict[str, Any]] = {}
    for run_dir in [*other_runs(directory), directory]:
        out.update(desk_jev_trial.Trial(run_dir).load_evidence())
    return {key: record for key, record in out.items() if record.get("sufficient") or record.get("content_excerpt")}


def answers_from_store(items: dict[str, dict[str, Any]], paths: list[Path], request_cfg: dict[str, Any], fit_cfg: dict[str, Any]) -> dict[str, dict[str, float]]:
    stores = [judgment_store.load_store(path) for path in paths if path.exists()]
    out = {}
    for key, item in items.items():
        store_key = judgment_store.judgment_key(item, request_cfg)
        for store in stores:
            entry = judgment_store.get_entry(store, store_key, STORE_TTL_DAYS)
            fit = desk_fit.clean(entry.get("desk_fit"), fit_cfg) if entry else None
            if fit is not None:
                out[key] = fit
                break
    return out


def request_usd(item: dict[str, Any], request_cfg: dict[str, Any]) -> float:
    return desk_jev_trial.request_usd(judge.build_systemone_payload(item, request_cfg))


def attempts(judge_cfg: dict[str, Any]) -> int:
    return 1 + reader_labels.request_limits(reader_labels.settings(judge_cfg, desk_fit.SETTINGS_BLOCK))["max_retries"]


class Meter:
    """A provider that adds each answer's reported cost to ``spent``: 0 for a cached answer, the
    estimate when no cost is reported, and every attempt's estimate for a call that raised."""

    def __init__(self, inner: Any, attempts: int) -> None:
        self.inner = inner
        self.attempts = attempts
        self.spent = 0.0
        self.calls = 0
        self._lock = threading.Lock()

    def configured(self) -> bool:
        return self.inner.configured()

    def score(self, item: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
        estimate = request_usd(item, cfg)
        try:
            result = self.inner.score(item, cfg)
        except Exception:
            self._add(estimate * self.attempts)
            raise
        reported = ((result.get("raw") or {}).get("usage") or {}).get("cost")
        if result.get("cached"):
            cost = 0.0
        elif isinstance(reported, (int, float)) and not isinstance(reported, bool):
            cost = float(reported)
        else:
            cost = estimate
        self._add(cost)
        return result

    def _add(self, usd: float) -> None:
        with self._lock:
            self.spent += usd
            self.calls += 1


@dataclass
class AskResult:
    labelled: int = 0
    failed: int = 0
    skipped: int = 0
    usd: float = 0.0
    budget_stop: bool = False


def ask(
    pending: list[dict[str, Any]],
    judge_cfg: dict[str, Any],
    request_cfg: dict[str, Any],
    max_usd: float,
    meter: Meter,
    log_path: Path,
) -> AskResult:
    """Ask ``pending`` in batches of up to ``BATCH`` that fit under ``max_usd`` at their worst case."""
    result = AskResult()
    tries = attempts(judge_cfg)
    held = 0.0  # worst case of requests a time budget left running: they may still be billed
    queue = list(pending)
    while queue:
        room = max_usd - meter.spent - held
        batch, reserved = [], 0.0
        for item in queue[:BATCH]:
            worst = request_usd(item, request_cfg) * tries
            if reserved + worst > room:
                break
            batch.append(item)
            reserved += worst
        if not batch:
            result.budget_stop = True
            result.skipped += len(queue)
            break
        queue = queue[len(batch):]
        before = meter.spent
        _, diag = desk_fit.apply(batch, judge_cfg=judge_cfg, provider=meter)
        if diag["reason"] not in ("ok", "time_budget"):
            raise SystemExit(f"desk_fit_backfill_stop reason={diag['reason']}")
        if diag["reason"] == "time_budget":
            held += reserved * diag["skipped"] / len(batch)
        result.labelled += diag["labelled"]
        result.failed += diag["failed"]
        result.skipped += diag["skipped"]
        _append(log_path, {
            "labelled": diag["labelled"], "cached": diag["cached"], "failed": diag["failed"], "skipped": diag["skipped"],
            "usd": round(meter.spent - before, 8), "at": utc_now().isoformat(),
        })
    result.usd = meter.spent
    return result


def _append(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


# --- stamping ---------------------------------------------------------------


def stamp(
    pool_dir: Path,
    days: list[str],
    answers: dict[str, dict[str, float]],
    fit_cfg: dict[str, Any],
    now: Clock,
    *,
    write: bool,
) -> tuple[int, list[Path]]:
    """Write each answer into its rows' ``desk_fit``; nothing else in a file changes. Returns (rows, files)."""
    version = str(fit_cfg["version"])
    stamped, files = 0, []
    for day in days:
        reason = out_of_range(date.fromisoformat(day), today_of(now))
        if reason:
            print(f"desk_fit_backfill_skip day={day} reason={reason}", flush=True)
            continue
        path = pool_dir / f"{day}.json"
        pool = judged_pool._read(path)
        changed = 0
        for key, row in (pool.get("items") or {}).items():
            if key in answers and needs_fit(row, version):
                row["desk_fit"] = {**answers[key], "version": version}
                changed += 1
        if changed:
            stamped += changed
            files.append(path)
            if write:
                judged_pool.write_pool_file(path, pool)
    return stamped, files


def next_midnight(moment: datetime) -> datetime:
    day = moment.astimezone(timezone.utc).date() + timedelta(days=1)
    return datetime.combine(day, time(0, 0), tzinfo=timezone.utc)


# --- commands ---------------------------------------------------------------


PROVIDERS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "openrouter": judge.OpenRouterSystemOneProvider,
    "fixture": desk_jev_trial.FixtureProvider,
}
FetchMap = Callable[..., dict[str, str]]


def _relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def estimate_usd(
    rows: dict[str, dict[str, Any]],
    evidence: dict[str, dict[str, Any]],
    saved: set[str],
    targets: dict[str, dict[str, Any]],
    answered: dict[str, Any],
    request_cfg: dict[str, Any],
    judge_cfg: dict[str, Any],
    pad_chars: int,
) -> tuple[float, float]:
    """Low and high cost of the items with no answer. Low asks an item whose page is not fetched yet
    on its own text and skips it under the evidence floor; high asks it with a ``pad_chars`` page
    excerpt (the most a fetch can add), as ``desk_jev_trial.estimate_lines`` does."""
    low = high = 0.0
    for key, row in rows.items():
        if key in answered:
            continue
        record = evidence[key]
        item = {**desk_jev_trial.judge_item(row, record), "judge_score": targets[key]["judge_score"]}
        if record["sufficient"]:
            low += request_usd(item, request_cfg)
        own = str(item.get("content_excerpt") or item.get("summary") or "")
        if key in saved or item.get("evidence_complete") or len(own) >= pad_chars:
            high += request_usd(item, request_cfg) if record["sufficient"] else 0.0
            continue
        padded = {**item, "content_excerpt": own.ljust(pad_chars, "x")}
        if editorial_judge.has_sufficient_evidence(padded, judge_cfg):
            high += request_usd(padded, request_cfg)
    return low, high


def max_usd(text: str) -> float:
    """A positive, finite dollar amount: nan and inf would turn off the budget check."""
    try:
        value = float(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from error
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"must be a positive finite amount, got {text!r}")
    return value


def main(
    argv: list[str] | None = None,
    *,
    now: Clock = utc_now,
    pool_dir: Path = judged_pool.POOL_DIR,
    root: Path = STATE_ROOT,
    repo: Path = ROOT,
    providers: dict[str, Callable[[dict[str, Any]], Any]] | None = None,
    fetch_map: FetchMap = content_fetch.build_paragraph_map,
) -> None:
    providers = providers or PROVIDERS
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def common(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--since", help="first pool day (default today-12, at least today-13)")
        sub.add_argument("--until", help="last pool day (default and at most today-1)")
        sub.add_argument("--name", help="state directory under data/quality/desk_fit_backfill/ (default the start date); "
                                        "every other run directory's answers and page text are read too")

    common(commands.add_parser("estimate", help="count rows and estimate the cost (no network call)"))
    run = commands.add_parser("run", help="ask Jev and stamp the pool files")
    common(run)
    run.add_argument("--max-usd", type=max_usd, required=True, help="stop before the worst case would pass this")
    run.add_argument("--workers", type=int, default=8)
    run.add_argument("--provider", choices=sorted(providers), default="openrouter")
    run.add_argument("--no-fetch", action="store_true", help="fetch nothing: items with no saved page text are asked on their own text")
    args = parser.parse_args(argv)

    today = today_of(now)
    since, until = resolve_range(args.since, args.until, today)
    name = args.name or today.isoformat()
    if not NAME.fullmatch(name):
        raise SystemExit("--name takes letters, digits, '.', '_' and '-' only, and does not start with '.'")
    directory = root / name
    provider_name = getattr(args, "provider", "openrouter")
    days = day_range(since, until)

    production = judge.load_judge_config()
    fit_cfg = desk_fit.load_config()
    judge_cfg = backfill_judge_config(production, directory, provider_name, int(getattr(args, "workers", 8)))
    request_cfg = desk_fit.request_config(judge_cfg, reader_rank.load_config(), fit_cfg)
    version = str(fit_cfg["version"])

    targets = collect(pool_dir, days, version)
    rows = trial_rows(targets.by_key, days, production, repo)
    trial = desk_jev_trial.Trial(directory)
    saved = saved_evidence(directory)
    if args.command == "estimate" or args.no_fetch:
        evidence = desk_jev_trial.offline_evidence(saved, rows, production)
    else:
        if saved != trial.load_evidence():
            trial.save_evidence(saved)  # gather_evidence reads this run's file: another run's pages are not fetched again, a failed fetch is
        evidence = desk_jev_trial.gather_evidence(trial, rows, production, fetch_map=fetch_map)
    items, thin = judge_items(rows, evidence, targets.by_key)
    paths = store_paths(directory, provider_name)
    answered = answers_from_store(items, paths, request_cfg, fit_cfg)
    head = f"days={since}..{until} rows={targets.rows} unique={len(targets.by_key)} thin={thin} cached={len(answered)}"

    if args.command == "estimate":
        pad = int((production.get("content_fetch") or {}).get("max_chars", 2500) or 2500)
        low, high = estimate_usd(rows, evidence, set(saved), targets.by_key, answered, request_cfg, production, pad)
        pending = len(items) - len(answered)
        print(f"desk_fit_backfill_estimate {head} already_stamped={targets.stamped_before} requests={pending} "
              f"estimated_usd={low:.6f}..{high:.6f} worst_case_usd={high * attempts(judge_cfg):.6f}")
        print("Estimate, not a quote: payload JSON characters / 3.5 a token x $0.042 per million input tokens. "
              "Low asks unfetched items on their own text, high with a full page excerpt each; the thin count "
              "is on own text until `run` fetches.")
        return

    pending = [items[key] for key in items if key not in answered]
    meter = Meter(providers[provider_name](request_cfg), attempts(judge_cfg))
    if pending and not meter.configured():
        raise SystemExit("OPENROUTER_API_KEY is not set")
    outcome = ask(pending, judge_cfg, request_cfg, float(args.max_usd), meter, directory / "log.jsonl")
    answers = answers_from_store(items, paths, request_cfg, fit_cfg)
    write = provider_name == "openrouter"
    stamped, files = stamp(pool_dir, days, answers, fit_cfg, now, write=write)
    print(
        f"desk_fit_backfill {head} labelled={outcome.labelled} failed={outcome.failed} skipped={outcome.skipped} "
        f"stamped={stamped} files={len(files)} usd={outcome.usd:.4f} budget_stop={str(outcome.budget_stop).lower()}"
        + ("" if write else " dry_run=true")
    )
    for written in files:
        print(_relative(written))
    print(f"push_before={next_midnight(now()).isoformat().replace('+00:00', 'Z')}")


if __name__ == "__main__":
    main()
