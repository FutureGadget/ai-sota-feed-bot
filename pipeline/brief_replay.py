"""Counterfactual replay of the served Brief.

Rebuilds the admission ledger for each retained pool day under a config
variant and asks the real feed handler for the order a reader would see.
Used by ``scripts/feed_replay.py``. No network. Ledgers are written only to
the directory the caller names, never to ``data/brief``.

Limits of the replay, measured in ``docs/how-to/feed-replay.md``:

- A pool file holds each row as it stood at the end of its day. Production
  scored a story from the row as it stood at admission, so the frozen part of
  a replayed utility already knows the day's later coverage and edition seats.
- Importance is rebuilt as of each run, from the rows that had reached disk by
  then. The Hacker News store keeps only its latest read of a story, so a
  replay either drops reads taken after the run (the default, a lower bound)
  or keeps them (``hn_latest``, an upper bound).

A card's utility can rise after admission, so the order at a past time is not
in the finished ledgers. ``replay_ledgers`` writes one ledger snapshot per run
(``snapshot_dir``) and ``snapshot_at`` picks the one a reader saw.
"""

from __future__ import annotations

import bisect
import copy
import functools
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

try:
    import brief_ledger
    import editorial
    import judged_pool
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {"brief_ledger", "editorial", "judged_pool"}:
        raise
    from pipeline import brief_ledger, editorial, judged_pool

ROOT = Path(__file__).resolve().parents[1]
ORDER_SCRIPT = ROOT / "scripts" / "brief_order.mjs"
UNCOVERED = "ledger_does_not_cover_window"
SNAPSHOT_INDEX = "index.json"
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_assignment(text: str) -> tuple[list[str], Any]:
    """``weights.coverage=0.5`` -> (["weights", "coverage"], 0.5). The value is YAML."""
    path, sep, value = str(text).partition("=")
    keys = [key.strip() for key in path.split(".")]
    if not sep or not all(keys):
        raise ValueError(f"expected key.path=value, got {text!r}")
    return keys, yaml.safe_load(value)


def _merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def variant_overrides(override_path: Path | None = None, assignments: Iterable[str] = ()) -> dict[str, Any]:
    """The variant as a nested dict: an override file, then ``key.path=value`` pairs."""
    overrides: dict[str, Any] = {}
    if override_path is not None:
        loaded = yaml.safe_load(Path(override_path).read_text(encoding="utf-8")) or {}
        if not isinstance(loaded, dict):
            raise ValueError(f"{override_path} is not a mapping")
        overrides = loaded
    for text in assignments:
        keys, value = parse_assignment(text)
        nested: Any = value
        for key in reversed(keys):
            nested = {key: nested}
        overrides = _merge(overrides, nested)
    return overrides


def variant_config(overrides: dict[str, Any], base_path: Path | None = None) -> dict[str, Any]:
    """``config/brief.yaml`` with ``overrides`` laid over it key by key."""
    return _merge(copy.deepcopy(brief_ledger.load_config(base_path)), overrides)


def pool_days(pool_dir: Path | None = None) -> list[str]:
    directory = pool_dir or brief_ledger.POOL_DIR
    return sorted(path.stem for path in directory.glob("*.json") if DAY_RE.fullmatch(path.stem))


def run_stamps(rows: Iterable[dict[str, Any]]) -> list[str]:
    """The day's production run times, oldest first, as the pool recorded them."""
    stamps: dict[datetime, str] = {}
    for row in rows:
        for field in ("first_seen_run", "last_seen_run"):
            stamp = row.get(field)
            ts = brief_ledger.parse_ts(stamp)
            if ts is not None:
                stamps.setdefault(ts, str(stamp))
    return [stamps[ts] for ts in sorted(stamps)]


def replay_day(
    day: str,
    rows: dict[str, dict[str, Any]],
    prior_ledgers: list[dict[str, dict[str, Any]]],
    config: dict[str, Any],
    editorial_cfg: dict[str, Any],
    display: dict[str, dict[str, Any]],
    sightings: dict[str, str],
    *,
    importance_at: Callable[[str], brief_ledger.ImportanceOf | None] | None = None,
    on_run: Callable[[str, dict[str, dict[str, Any]]], None] | None = None,
) -> dict[str, Any]:
    """One day's ledger, admitted run by run the way production appends it.

    Each run sees the rows the pool had first seen by then, so a story that
    arrived early keeps its seat when a stronger one arrives after the quota
    filled. ``importance_at`` gives a run's importance lookup, which promotes
    the cards still served, the ``prior_ledgers``' in place. ``on_run`` sees
    the day's cards after each run, before a later run can promote them.
    Returns the ledger payload.
    """
    first_seen = {key: brief_ledger.parse_ts(row.get("first_seen_run")) for key, row in rows.items()}
    items: dict[str, dict[str, Any]] = {}
    diag: dict[str, Any] = {}
    stamps = run_stamps(rows.values())
    for stamp in stamps:
        at = brief_ledger.parse_ts(stamp)
        seen = {key: row for key, row in rows.items() if first_seen[key] is not None and first_seen[key] <= at}
        items, _, diag, _, _ = brief_ledger.admit_run(
            seen,
            items,
            prior_ledgers,
            stamp,
            config,
            editorial_cfg,
            display,
            sightings,
            importance_of=importance_at(stamp) if importance_at else None,
        )
        if on_run:
            on_run(stamp, items)
    return {
        "schema_version": brief_ledger.SCHEMA_VERSION,
        "date": day,
        "timezone": "UTC",
        "updated_at": stamps[-1] if stamps else None,
        "items": items,
        "diagnostics": {**diag, "items": len(items), "runs": len(stamps)},
    }


def replay_ledgers(
    config: dict[str, Any],
    out_dir: Path,
    *,
    days: list[str] | None = None,
    pool_dir: Path | None = None,
    processed_dir: Path | None = None,
    raw_dir: Path | None = None,
    importance_root: Path | None = None,
    hn_latest: bool = False,
    snapshot_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Write ``<out_dir>/<day>.json`` for each pool day under ``config``.

    Days are replayed oldest first so each one reads the replayed ledgers
    before it, as the once-per-story guard does in production. The first
    ``retention_days`` days have no such history; score the days after them.

    ``importance_root`` is the repository root the importance index reads;
    without it the replay runs with no importance term. The index is rebuilt
    as of each run, and a failed build raises. ``snapshot_dir`` receives the
    ledgers as they stood after every run (``load_snapshots``).
    """
    out_dir = Path(out_dir)
    if out_dir.resolve() == brief_ledger.BRIEF_DIR.resolve():
        raise ValueError("a replay must not write to the committed data/brief ledgers")
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("*.json"):
        if DAY_RE.fullmatch(stale.stem):
            stale.unlink()
    editorial_cfg = editorial.load_config()
    payloads: dict[str, dict[str, Any]] = {}
    snapshots: list[dict[str, str]] = []
    summaries = []

    def importance_at(stamp: str) -> brief_ledger.ImportanceOf | None:
        lookup, diag = brief_ledger.importance_lookup(
            stamp, config, root=importance_root, as_of=brief_ledger.parse_ts(stamp), hn_latest=hn_latest
        )
        if diag["status"] == "error":
            raise RuntimeError(f"importance index failed at {stamp}: {diag['error']}")
        return lookup

    def snapshot(day: str, yesterday: str, stamp: str, items: dict[str, dict[str, Any]]) -> None:
        # The handler's 24 hours reach into yesterday's file at most.
        name = f"{len(snapshots):05d}"
        files = {day: {"date": day, "updated_at": stamp, "items": items}}
        if yesterday in payloads:
            files[yesterday] = payloads[yesterday]
        for file_day, payload in files.items():
            _write_ledger(Path(snapshot_dir) / name / f"{file_day}.json", payload, indent=None)
        snapshots.append({"at": stamp, "dir": name})

    for day in sorted(days or pool_days(pool_dir)):
        rows = judged_pool.load_pool_days([day], pool_dir=pool_dir)
        prior_days = brief_ledger.prior_ledger_days(day, config)
        payload = replay_day(
            day,
            rows,
            [payloads[prior]["items"] if prior in payloads else {} for prior in prior_days],
            config,
            editorial_cfg,
            brief_ledger.load_display(day, processed_dir=processed_dir, raw_dir=raw_dir),
            brief_ledger.first_sightings(day, config, pool_dir=pool_dir),
            importance_at=importance_at if importance_root is not None else None,
            on_run=functools.partial(snapshot, day, prior_days[0]) if snapshot_dir is not None else None,
        )
        payloads[day] = payload
        # The day's runs promoted yesterday's cards that were still served.
        for written in (day, prior_days[0]):
            if written in payloads:
                _write_ledger(out_dir / f"{written}.json", payloads[written], indent=1)
        summaries.append({"date": day, "candidates": len(rows), **payload["diagnostics"]})
    if snapshot_dir is not None:
        (Path(snapshot_dir) / SNAPSHOT_INDEX).write_text(json.dumps(snapshots) + "\n", encoding="utf-8")
    return summaries


def _write_ledger(path: Path, payload: dict[str, Any], *, indent: int | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=indent, sort_keys=True) + "\n", encoding="utf-8")


def load_snapshots(snapshot_dir: Path) -> list[tuple[datetime, Path]]:
    """(run time, ledger directory as it stood after that run), oldest first."""
    entries = json.loads((Path(snapshot_dir) / SNAPSHOT_INDEX).read_text(encoding="utf-8"))
    return sorted((brief_ledger.parse_ts(entry["at"]), Path(snapshot_dir) / entry["dir"]) for entry in entries)


def snapshot_at(snapshots: list[tuple[datetime, Path]], at: datetime) -> Path | None:
    """The ledgers a reader saw at ``at``: the last run's at or before it."""
    index = bisect.bisect_right([run_at for run_at, _ in snapshots], at)
    return snapshots[index - 1][1] if index else None


def served_orders(jobs: Iterable[tuple[datetime, Path]]) -> list[list[dict[str, Any]] | None]:
    """The Brief as ``api/feed.js`` serves it at each (time, ledger directory).

    One list of cards per job, top first, over-cap cards last with
    ``beyond_cap``. None when the ledgers do not hold the whole 24-hour
    window before that time.
    """
    payload = {"jobs": [{"at": at.isoformat(), "brief_dir": str(brief_dir)} for at, brief_dir in jobs]}
    if not payload["jobs"]:
        return []
    try:
        done = subprocess.run(
            ["node", str(ORDER_SCRIPT)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("node is required: the Brief order comes from api/feed.js") from exc
    if done.returncode != 0:
        raise RuntimeError(f"brief_order.mjs failed: {done.stderr.strip()[-2000:]}")
    orders: list[list[dict[str, Any]] | None] = []
    for row in json.loads(done.stdout)["orders"]:
        error = row.get("error")
        if error == UNCOVERED:
            orders.append(None)
        elif error:
            raise RuntimeError(f"feed handler failed at {row.get('at')}: {error}")
        else:
            orders.append(row["items"])
    return orders
