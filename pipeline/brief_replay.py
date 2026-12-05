"""Counterfactual replay of the served Brief.

Rebuilds the admission ledger for each retained pool day under a config
variant and asks the real feed handler for the order a reader would see.
Used by ``scripts/feed_replay.py``. No network. Ledgers are written only to
the directory the caller names, never to ``data/brief``.

Two limits of the replay, both measured in ``docs/how-to/feed-replay.md``:

- A pool file holds each row as it stood at the end of its day. Production
  scored a story from the row as it stood at admission, so a replayed card
  already has the reader labels and judge score its row gained later that
  day. Production may have admitted it unlabelled (utility 0, admitted after
  the labelled stories) and scored it on a later build.
- The order at a past time is read from the finished ledgers with the
  handler's ``to`` bound. That is exact while a card's score is fixed from
  admission on, which a replayed card is. A variant that changes a card after
  admission needs one ledger snapshot per run; ``served_orders`` takes a
  ledger directory per job for that.
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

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
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_assignment(text: str) -> tuple[list[str], Any]:
    """``quotas.per_source_per_6h=8`` -> (["quotas", "per_source_per_6h"], 8). The value is YAML."""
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
) -> dict[str, Any]:
    """One day's ledger, admitted run by run the way production appends it.

    Each run sees the rows the pool had first seen by then, so a story that
    arrived early keeps its seat when a stronger one arrives after the quota
    filled. Returns the ledger payload. Its diagnostics are the last run's,
    except the exempted counts, which sum every run's admissions.
    """
    first_seen = {key: brief_ledger.parse_ts(row.get("first_seen_run")) for key, row in rows.items()}
    items: dict[str, dict[str, Any]] = {}
    diag: dict[str, Any] = {}
    exempted = dict.fromkeys(brief_ledger.EXEMPTED_DIAG_KEYS, 0)
    stamps = run_stamps(rows.values())
    for stamp in stamps:
        at = brief_ledger.parse_ts(stamp)
        seen = {key: row for key, row in rows.items() if first_seen[key] is not None and first_seen[key] <= at}
        items, _, diag, _ = brief_ledger.admit_run(
            seen, items, prior_ledgers, stamp, config, editorial_cfg, display, sightings
        )
        for key in exempted:
            exempted[key] += int(diag.get(key) or 0)
    diag = {**diag, **exempted}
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
) -> list[dict[str, Any]]:
    """Write ``<out_dir>/<day>.json`` for each pool day under ``config``.

    Days are replayed oldest first so each one reads the replayed ledgers
    before it, as the once-per-story guard does in production. The first
    ``retention_days`` days have no such history; score the days after them.
    """
    out_dir = Path(out_dir)
    if out_dir.resolve() == brief_ledger.BRIEF_DIR.resolve():
        raise ValueError("a replay must not write to the committed data/brief ledgers")
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("*.json"):
        if DAY_RE.fullmatch(stale.stem):
            stale.unlink()
    editorial_cfg = editorial.load_config()
    ledgers: dict[str, dict[str, dict[str, Any]]] = {}
    summaries = []
    for day in sorted(days or pool_days(pool_dir)):
        rows = judged_pool.load_pool_days([day], pool_dir=pool_dir)
        payload = replay_day(
            day,
            rows,
            [ledgers.get(prior, {}) for prior in brief_ledger.prior_ledger_days(day, config)],
            config,
            editorial_cfg,
            brief_ledger.load_display(day, processed_dir=processed_dir, raw_dir=raw_dir),
            brief_ledger.first_sightings(day, config, pool_dir=pool_dir),
        )
        ledgers[day] = payload["items"]
        (out_dir / f"{day}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
        summaries.append({"date": day, "candidates": len(rows), **payload["diagnostics"]})
    return summaries


def served_orders(jobs: Iterable[tuple[datetime, Path]]) -> list[list[dict[str, Any]] | None]:
    """The Brief as ``api/feed.js`` serves it at each (time, ledger directory).

    One list of cards per job, top first, every card visible (the home page
    folds by position, after the first 12). Each card carries its
    ``reader_seat`` and ``reader_score``. None when the ledgers do not hold
    the whole 24-hour window before that time.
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
