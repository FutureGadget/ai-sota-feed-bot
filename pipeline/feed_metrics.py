"""Stability, admission and rank scorecards for the served Brief.

Pure functions used by ``scripts/feed_replay.py``. No network, no writes.

The stability and admission scorecard answers three questions:

1. **Admission coverage:** how many of the day's judge keeps reached the served
   Brief, and why the rest did not.
2. **Stability:** across production run times, how much did the visible Brief
   change, and did any story leave while still inside its 24-hour window?
3. **Mix:** what roles, sources and admission lag does the served pool hold?

The ledger is append-only, so the only legitimate way for a story to leave the
visible window is age (its admission crossed 24 hours). Any removal before
that is an eviction and is reported as ``unexpected_removals``.

The rank scorecard (``rank_day``, ``pool_rank_days``, ``ship_gates``) answers
a fourth: do the Brief's top 5 and top 12 hold the stories that mattered?
Labels and their join to Brief cards come from ``pipeline/brief_labels.py``.
"""

from __future__ import annotations

import json
import random
import statistics
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

try:
    import deck_metrics
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name != "deck_metrics":
        raise
    from pipeline import deck_metrics

ROOT = Path(__file__).resolve().parents[1]
BRIEF_DIR = ROOT / "data" / "brief"
POOL_DIR = ROOT / "data" / "quality" / "pool"
PROCESSED_DIR = ROOT / "data" / "processed"

# The two sizes the home page shows: the front page and the whole Brief.
BRIEF_SIZES = (5, 12)
MIN_TOP10_JACCARD = 0.80


def parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        ts = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def utc_day(value: Any) -> str | None:
    ts = parse_ts(value)
    return ts.astimezone(timezone.utc).date().isoformat() if ts else None


def story_key(row: dict[str, Any]) -> str:
    key = str(row.get("story_key") or "").strip()
    if key:
        return key
    url = str(row.get("url") or "").strip()
    if url:
        return f"url:{url}"
    return str(row.get("title") or "").strip()


def _read(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def load_ledger_files(brief_dir: Path | None = None) -> list[dict[str, Any]]:
    directory = brief_dir or BRIEF_DIR
    out: list[dict[str, Any]] = []
    if not directory.is_dir():
        return out
    for path in sorted(directory.glob("*.json")):
        data = _read(path, {})
        if not isinstance(data, dict) or not data.get("items"):
            continue
        rows = data.get("items")
        items = list(rows.values()) if isinstance(rows, dict) else list(rows)
        out.append(
            {
                "date": data.get("date") or path.stem,
                "updated_at": data.get("updated_at"),
                "items": [item for item in items if isinstance(item, dict)],
                "diagnostics": data.get("diagnostics") or {},
            }
        )
    return out


def flatten_entries(files: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for file in files for item in file.get("items") or []]


def load_pool_day(day: str, pool_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    data = _read((pool_dir or POOL_DIR) / f"{day}.json", {})
    rows = data.get("items") if isinstance(data, dict) else None
    if isinstance(rows, dict):
        return {str(key): row for key, row in rows.items() if isinstance(row, dict)}
    return {}


def load_run_times(
    *,
    processed_dir: Path | None = None,
    days: int = 3,
    end: datetime | None = None,
) -> list[datetime]:
    directory = processed_dir or PROCESSED_DIR
    index = _read(directory / "runs_index.json", [])
    if not isinstance(index, list):
        return []
    end = end or datetime.now(timezone.utc)
    cutoff = end - timedelta(days=max(1, days))
    times = []
    for row in index:
        if not isinstance(row, dict):
            continue
        ts = parse_ts(row.get("run_at"))
        if ts is not None and cutoff <= ts <= end + timedelta(hours=1):
            times.append(ts.astimezone(timezone.utc))
    return sorted(set(times))


def active_window(entries: Iterable[dict[str, Any]], at: datetime, hours: int = 24) -> list[dict[str, Any]]:
    """The stories in the Brief window at ``at``: admissions in the last 24h, latest per story.

    A story re-admitted after its previous admission aged out is represented by
    the latest active admission, matching ``api/feed.js``. This is window
    membership, sorted by utility. It is not the order a reader sees: that
    comes from the feed handler (``brief_replay.served_orders``).
    """
    lo = at - timedelta(hours=hours)
    by_story: dict[str, tuple[datetime, dict[str, Any]]] = {}
    for row in entries:
        admitted = parse_ts(row.get("admitted_at") or row.get("first_seen"))
        if admitted is None or admitted > at or admitted < lo:
            continue
        sid = story_key(row)
        if not sid:
            continue
        previous = by_story.get(sid)
        if previous is None or admitted > previous[0]:
            by_story[sid] = (admitted, row)
    return sorted(
        [row for _, row in by_story.values()],
        key=lambda row: (
            -float(row.get("utility") or 0.0),
            str(row.get("admitted_at") or row.get("first_seen") or ""),
            str(row.get("url") or ""),
        ),
    )


def top_keys(items: Iterable[dict[str, Any]], n: int = 10) -> list[str]:
    return [story_key(item) for item in list(items)[: max(0, n)]]


def jaccard(a: Iterable[str], b: Iterable[str]) -> float | None:
    left = {value for value in a if value}
    right = {value for value in b if value}
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0
    return round(len(left & right) / len(left | right), 4)


def rank_displacement(a: Iterable[str], b: Iterable[str]) -> float | None:
    left = {value: index for index, value in enumerate(a) if value}
    right = {value: index for index, value in enumerate(b) if value}
    common = set(left) & set(right)
    if not common:
        return None
    return round(statistics.mean(abs(left[key] - right[key]) for key in common), 2)


def window_removals(
    previous: Iterable[dict[str, Any]],
    current: Iterable[dict[str, Any]],
    at_next: datetime,
    *,
    hours: int = 24,
) -> dict[str, Any]:
    """Removed story keys, splitting age expiry from unexpected eviction."""
    previous_by_key = {story_key(item): item for item in previous if story_key(item)}
    current_keys = {story_key(item) for item in current if story_key(item)}
    removed = set(previous_by_key) - current_keys
    lo = at_next - timedelta(hours=hours)
    unexpected = []
    expired = 0
    for key in sorted(removed):
        admitted = parse_ts(previous_by_key[key].get("admitted_at") or previous_by_key[key].get("first_seen"))
        if admitted is not None and admitted >= lo:
            unexpected.append(key)
        else:
            expired += 1
    return {
        "removed": len(removed),
        "expired": expired,
        "unexpected_removals": len(unexpected),
        "unexpected_keys": unexpected,
    }


def day_summary(
    day: str,
    ledger_file: dict[str, Any],
    pool_rows: dict[str, dict[str, Any]],
    served_ids: set[str] | None = None,
) -> dict[str, Any]:
    items = ledger_file.get("items") or []
    admitted_ids = {story_key(item) for item in items if story_key(item)}
    served_ids = set(served_ids) if served_ids is not None else set(admitted_ids)
    keeps: set[str] = set()
    for row in pool_rows.values():
        if utc_day(row.get("first_seen_run")) != day:
            continue
        if str(row.get("judge_verdict") or "") == "keep":
            keeps.add(story_key(row))
    keeps_admitted = len(keeps & admitted_ids)
    keeps_served = len(keeps & served_ids)
    roles = Counter(str(item.get("source_role") or "default") for item in items)
    sources = Counter(str(item.get("source") or "unknown") for item in items)
    lags = []
    for item in items:
        admitted = parse_ts(item.get("admitted_at") or item.get("first_seen"))
        published = parse_ts(item.get("published"))
        if admitted is not None and published is not None and admitted >= published:
            lags.append((admitted - published).total_seconds() / 3600.0)
    diagnostics = ledger_file.get("diagnostics") or {}
    return {
        "date": day,
        "admitted": len(items),
        "admitted_keeps": sum(1 for item in items if str(item.get("judge_verdict") or "") == "keep"),
        "admitted_reviews": sum(1 for item in items if str(item.get("judge_verdict") or "") == "review"),
        "admitted_releases": sum(1 for item in items if str(item.get("type") or "") == "release"),
        "served": len(served_ids),
        "keeps_total": len(keeps),
        "keeps_admitted": keeps_admitted,
        "keeps_served": keeps_served,
        "keeps_admission_rate": round(keeps_served / len(keeps), 4) if keeps else None,
        "rejected_gate": diagnostics.get("rejected_gate") or {},
        "rejected_quota": diagnostics.get("rejected_quota") or {},
        "prior_story": int(diagnostics.get("prior_story") or 0),
        "stale_story": int(diagnostics.get("stale_story") or 0),
        "duplicate_url": int(diagnostics.get("duplicate_url") or 0),
        "role_counts": dict(sorted(roles.items(), key=lambda kv: (-kv[1], kv[0]))),
        "top_sources": dict(sources.most_common(8)),
        "published_lag_median_hours": round(statistics.median(lags), 2) if lags else None,
    }


def stability(
    snapshots: Iterable[tuple[datetime, list[dict[str, Any]]]],
    *,
    top_n: int = 10,
    min_visible: int = 5,
) -> dict[str, Any]:
    """How much the served Brief moves between consecutive runs.

    ``snapshots`` are (run time, Brief as served then) pairs, in the order a
    reader sees (``brief_replay.served_orders``).
    """
    ordered = sorted(snapshots, key=lambda pair: pair[0])
    pairs = []
    for (previous_at, previous), (current_at, current) in zip(ordered, ordered[1:]):
        if not previous and not current:
            continue
        previous_top = top_keys(previous, top_n)
        current_top = top_keys(current, top_n)
        removals = window_removals(previous, current, current_at)
        pairs.append(
            {
                "from": previous_at.isoformat(),
                "to": current_at.isoformat(),
                "visible_previous": len(previous),
                "visible_current": len(current),
                "added": len({story_key(item) for item in current} - {story_key(item) for item in previous}),
                "top_jaccard": jaccard(previous_top, current_top),
                "rank_displacement": rank_displacement(previous_top, current_top),
                **removals,
            }
        )
    if not pairs:
        return {
            "pairs": 0,
            "rated_pairs": 0,
            "min_visible": min_visible,
            "top10_jaccard_mean": None,
            "top10_jaccard_min": None,
            "rank_displacement_mean": None,
            "unexpected_removals": 0,
            "removed_total": 0,
            "expired_total": 0,
            "per_pair": [],
        }
    rated = [
        pair
        for pair in pairs
        if pair["visible_previous"] >= min_visible and pair["visible_current"] >= min_visible
    ]
    jaccards = [p["top_jaccard"] for p in rated if p["top_jaccard"] is not None]
    displacements = [p["rank_displacement"] for p in rated if p["rank_displacement"] is not None]
    return {
        "pairs": len(pairs),
        "rated_pairs": len(rated),
        "min_visible": min_visible,
        "top10_jaccard_mean": round(statistics.mean(jaccards), 4) if jaccards else None,
        "top10_jaccard_min": min(jaccards) if jaccards else None,
        "rank_displacement_mean": round(statistics.mean(displacements), 2) if displacements else None,
        "unexpected_removals": sum(p["unexpected_removals"] for p in pairs),
        "removed_total": sum(p["removed"] for p in pairs),
        "expired_total": sum(p["expired"] for p in pairs),
        "per_pair": pairs,
    }


def scorecard(
    snapshots: Iterable[tuple[datetime, list[dict[str, Any]]]],
    *,
    runs: int,
    days: int = 3,
    brief_dir: Path | None = None,
    pool_dir: Path | None = None,
    end: datetime | None = None,
) -> dict[str, Any]:
    """Admission coverage from the ledgers, stability from the served ``snapshots``.

    ``runs`` is how many production runs the window held; a run whose 24-hour
    window reaches before the first retained ledger has no snapshot.
    """
    files = load_ledger_files(brief_dir)
    if end is not None:
        cutoff = end.astimezone(timezone.utc).date().isoformat()
        files = [file for file in files if str(file.get("date") or "") <= cutoff]
    entries = flatten_entries(files)
    summaries = []
    for file in files:
        day_end = datetime.combine(
            date.fromisoformat(str(file["date"])), time(23, 59, 59), tzinfo=timezone.utc
        )
        served_ids = {story_key(item) for item in active_window(entries, day_end)}
        summaries.append(day_summary(file["date"], file, load_pool_day(file["date"], pool_dir), served_ids=served_ids))
    stability_block = stability(snapshots)
    # A story is admitted once. One that holds a card in more than one retained
    # ledger was re-admitted, which is the repeat the reader sees.
    days_per_story: dict[str, set[str]] = {}
    for file in files:
        for item in file.get("items") or []:
            key = story_key(item)
            if key:
                days_per_story.setdefault(key, set()).add(str(file.get("date") or ""))
    repeat_stories = sum(1 for seen_days in days_per_story.values() if len(seen_days) > 1)
    total_keeps = sum(row["keeps_total"] for row in summaries)
    total_keeps_admitted = sum(row["keeps_served"] for row in summaries)
    return {
        "days": days,
        "ledgers": len(files),
        "runs": runs,
        "admitted": sum(row["admitted"] for row in summaries),
        "served": sum(row["served"] for row in summaries),
        "keeps_total": total_keeps,
        "keeps_admitted": total_keeps_admitted,
        "keeps_admission_rate": round(total_keeps_admitted / total_keeps, 4) if total_keeps else None,
        "stories": len(days_per_story),
        "repeat_stories": repeat_stories,
        "day_summaries": summaries,
        "stability": stability_block,
    }


def visible_top(order: Iterable[dict[str, Any]], n: int) -> list[str]:
    """Story keys in the first ``n`` seats a reader sees.

    The home page fills the front page and the Brief from the cap-compliant
    cards only, so an over-cap card inside the first ``n`` is skipped, not
    replaced.
    """
    return [story_key(card) for card in list(order)[: max(0, n)] if not card.get("beyond_cap")]


def rank_day(
    order: list[dict[str, Any]],
    stories: list[dict[str, Any]],
    *,
    sizes: tuple[int, ...] = BRIEF_SIZES,
) -> dict[str, Any]:
    """Score one served Brief against one day's labeled stories.

    ``order`` is the Brief as served. ``stories`` are ``brief_labels.join_labels``
    rows. A labeled story is one with grade 1 or 2; recall is over all of them,
    served or not, so the denominator does not move between variants. nDCG is
    over the whole served order with graded gain, and its ideal list may hold
    labeled stories the Brief did not serve.
    """
    ranked = [story_key(card) for card in order]
    visible = [story_key(card) for card in order if not card.get("beyond_cap")]
    grades = {story["key"]: float(story["grade"]) for story in stories}
    groups = {story["key"]: story.get("group") or story["key"] for story in stories}
    labeled = {key for key, grade in grades.items() if grade >= 1}
    must = {key for key, grade in grades.items() if grade >= 2}
    largest = max(sizes)
    top = visible_top(order, largest)
    reachable = len(labeled & set(visible))
    out: dict[str, Any] = {
        "labeled": len(labeled),
        "must": len(must),
        "served": len(ranked),
        "visible": len(visible),
        "reachable": reachable,
        "ndcg": deck_metrics.alpha_ndcg(ranked, grades, groups, alpha=0.5),
        "unlabeled_in_top": sum(1 for key in top if key not in grades),
        "drops_in_top": sum(1 for key in top if key in grades and grades[key] < 1),
    }
    for n in sizes:
        seats = visible_top(order, n)
        out[f"hits_at_{n}"] = len(labeled & set(seats))
        out[f"recall_at_{n}"] = deck_metrics.must_cover_recall(seats, labeled)
        out[f"must_recall_at_{n}"] = deck_metrics.must_cover_recall(seats, must)
    if labeled:
        seats = min(largest, len(visible))
        # Every reachable labeled story on top, and a random order of the
        # visible list: the two ends a ranking change can move recall between.
        out[f"ceiling_at_{largest}"] = round(min(largest, reachable) / len(labeled), 4)
        out[f"chance_at_{largest}"] = (
            round(seats * reachable / len(visible) / len(labeled), 4) if visible else 0.0
        )
    placement: Counter[str] = Counter()
    top_set, front, visible_set = set(top), set(visible_top(order, min(sizes))), set(visible)
    for story in stories:
        key = story["key"]
        if key not in labeled:
            continue
        if key in front:
            placement[f"top_{min(sizes)}"] += 1
        elif key in top_set:
            placement[f"top_{largest}"] += 1
        elif key in visible_set:
            placement[f"below_top_{largest}"] += 1
        else:
            placement[str(story.get("status") or "unknown")] += 1
    out["placement"] = dict(sorted(placement.items()))
    return out


def pool_rank_days(rows: Iterable[dict[str, Any]], *, sizes: tuple[int, ...] = BRIEF_SIZES) -> dict[str, Any]:
    """Pool ``rank_day`` rows: hits and labeled stories are summed before dividing."""
    rows = [row for row in rows if row.get("labeled")]
    labeled = sum(row["labeled"] for row in rows)
    largest = max(sizes)
    out: dict[str, Any] = {"days": len(rows), "labeled": labeled, "reachable": sum(row["reachable"] for row in rows)}
    for n in sizes:
        hits = sum(row[f"hits_at_{n}"] for row in rows)
        out[f"hits_at_{n}"] = hits
        out[f"recall_at_{n}"] = round(hits / labeled, 4) if labeled else None
    ndcgs = [row["ndcg"] for row in rows if row.get("ndcg") is not None]
    out["ndcg_mean"] = round(statistics.mean(ndcgs), 4) if ndcgs else None
    for bound in (f"ceiling_at_{largest}", f"chance_at_{largest}"):
        out[bound] = round(sum(row[bound] * row["labeled"] for row in rows) / labeled, 4) if labeled else None
    placement: Counter[str] = Counter()
    for row in rows:
        placement.update(row.get("placement") or {})
    out["placement"] = dict(sorted(placement.items()))
    return out


def ship_gates(
    baseline_days: dict[str, dict[str, Any]],
    variant_days: dict[str, dict[str, Any]],
    variant_stability: dict[str, Any],
    *,
    size: int = max(BRIEF_SIZES),
) -> list[dict[str, Any]]:
    """The four ship gates of the feed value score plan, variant against baseline.

    ``baseline_days`` and ``variant_days`` map a date to its ``rank_day`` row
    for one label set. Only days both runs scored are compared. A gate with
    nothing to compare fails.
    """
    days = sorted(
        day
        for day in set(baseline_days) & set(variant_days)
        if baseline_days[day].get("labeled") and variant_days[day].get("labeled")
    )
    base = pool_rank_days(baseline_days[day] for day in days)
    new = pool_rank_days(variant_days[day] for day in days)
    recall = f"recall_at_{size}"
    held = sum(1 for day in days if variant_days[day][recall] >= baseline_days[day][recall])
    removals = variant_stability.get("unexpected_removals")
    jaccard_mean = variant_stability.get("top10_jaccard_mean")
    return [
        {
            "gate": f"pooled_top{size}_recall_higher",
            "pass": bool(days) and new[recall] > base[recall],
            "baseline": base[recall],
            "variant": new[recall],
        },
        {
            "gate": "equal_or_higher_on_two_thirds_of_days",
            "pass": bool(days) and 3 * held >= 2 * len(days),
            "baseline": len(days),
            "variant": held,
        },
        {
            "gate": "unexpected_removals_zero",
            "pass": removals == 0 and bool(variant_stability.get("pairs")),
            "baseline": 0,
            "variant": removals,
        },
        {
            "gate": f"top10_jaccard_mean_at_least_{MIN_TOP10_JACCARD}",
            "pass": jaccard_mean is not None and jaccard_mean >= MIN_TOP10_JACCARD,
            "baseline": MIN_TOP10_JACCARD,
            "variant": jaccard_mean,
        },
    ]


def random_order_null(
    days: Iterable[tuple[list[str], set[str], int]],
    *,
    size: int = max(BRIEF_SIZES),
    draws: int = 2000,
    seed: int = 0,
) -> dict[str, Any]:
    """What a ranking with no signal scores, and how often it clears gates 1 and 2.

    Each day is (visible story keys, labeled keys, the baseline's hits in the
    top ``size``). A draw shuffles every day's visible list. The band is the
    noise a real variant has to beat, and ``false_pass_rate`` is the share of
    draws that beat the baseline on pooled recall and hold two thirds of the
    days. Seeded, so the same inputs give the same numbers.
    """
    days = [(sorted(visible), set(labeled), int(hits)) for visible, labeled, hits in days if labeled]
    labeled_total = sum(len(labeled) for _, labeled, _ in days)
    if not days or not labeled_total:
        return {"draws": 0, "recall_mean": None, "recall_p05": None, "recall_p95": None, "false_pass_rate": None}
    rng = random.Random(seed)
    baseline_total = sum(hits for _, _, hits in days)
    totals: list[int] = []
    passes = 0
    for _ in range(draws):
        total = held = 0
        for visible, labeled, hits in days:
            drawn = len(labeled.intersection(rng.sample(visible, min(size, len(visible)))))
            total += drawn
            held += drawn >= hits
        totals.append(total)
        passes += total > baseline_total and 3 * held >= 2 * len(days)
    totals.sort()
    return {
        "draws": draws,
        "recall_mean": round(statistics.mean(totals) / labeled_total, 4),
        "recall_p05": round(totals[int(0.05 * (draws - 1))] / labeled_total, 4),
        "recall_p95": round(totals[int(0.95 * (draws - 1))] / labeled_total, 4),
        "false_pass_rate": round(passes / draws, 4),
    }
