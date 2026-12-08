"""The desk order of the five editor-desk input bundles.

Every desk builder (daily, weekly, Playbook, Foundations, wiki) makes one call,
``rank_bundle``, which runs these steps in order:

* **stamp**: each row's ``traction`` from the traction and HN stores
  (``traction.card_traction``), its judged pool row by URL (reader labels,
  desk fit, and the judge score and ``story_key`` where the row lacks them),
  ``reader`` and ``reader_score`` (``reader_rank.card_fields``, the Brief's
  function) and ``credible``, the site's vouch rule. Nothing here goes to the
  network: the hourly feed run fills the stores (``pipeline/traction.py``).
* **gate**: removes rows by judge category, filed status, verdict or judge
  score floor (``config/decks.yaml`` ``desk_order.desks.<desk>.gate``).
* **HN floor**: ``deck_bundle.apply_hn_floor`` with two exemptions, a known
  publisher's URL and a judge score at a bar.
* **order**: the mean of the within-bundle percentiles of the order's parts a
  row has, times the credibility factor for a row that is not credible.
* **must_consider**: the first ``k`` rows of the order that pass its filters,
  one per event.

Settled in ``data/quality/desk_benchmark/decisions-2026-12-08.md``; the
replay harness (``scripts/desk_replay.py``) checks it against what the agents
cited. The agent still chooses; the order is a reading order.
"""

from __future__ import annotations

import bisect
import time
from datetime import datetime, timedelta, timezone
from typing import Any

try:
    import deck_bundle
    import deck_candidates
    import deck_quality
    import deck_select
    import desk_fit
    import hn_signal
    import judged_pool
    import reader_rank
    import sources_config
    import traction
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {
        "deck_bundle", "deck_candidates", "deck_quality", "deck_select", "desk_fit", "hn_signal", "judged_pool",
        "reader_rank", "sources_config", "traction",
    }:
        raise
    from pipeline import (
        deck_bundle, deck_candidates, deck_quality, deck_select, desk_fit, hn_signal, judged_pool, reader_rank,
        sources_config, traction,
    )

DESKS = ("daily", "weekly", "playbook", "foundations", "wiki")


def current_fit_version() -> str | None:
    """The desk-fit question version in ``config/desk_fit.yaml``, or None when it cannot be read."""
    try:
        return str(desk_fit.load_config()["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def fit_for(row_fit: Any, desk: str, version: str | None) -> float | None:
    """A pool row's desk-fit answer for ``desk``, only when it was asked with question ``version``.

    Pool days of one window can hold answers to two question versions after the
    questions change, and their probabilities do not share a scale.
    """
    if version is None or not isinstance(row_fit, dict) or row_fit.get("version") != version:
        return None
    fit = row_fit.get(desk)
    return float(fit) if isinstance(fit, (int, float)) and not isinstance(fit, bool) else None
PARTS = ("judge_score", "reader_score", "desk_fit", "newest")
BLOCKS = ("gate", "hn_floor", "order", "must_consider")
GATE_KEYS = ("exclude_categories", "drop_verdicts", "release_exempt", "min_judge_score", "exclude_filed")
# Fields rank_bundle adds; the fail-open path removes them again.
STAMPED = ("reader", "reader_score", "traction", "credible", "_desk_fit")

JOB_WORDS = {"changed": "changed", "proven": "proven", "new": "new, not yet proven"}
DISTANCE_WORDS = {"core": "close to agent work", "adjacent": "adjacent to agent work", "far": "far from agent work"}
MEASURED_WORDS = "with measured results"
ACTIONABLE_WORDS = "actionable this week"


# --- config -----------------------------------------------------------------


def load_config(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """``config/decks.yaml`` ``desk_order``, checked. Raises ValueError on a missing desk or block."""
    cfg = cfg if cfg is not None else deck_select.load_config()
    spec = cfg.get("desk_order")
    if not isinstance(spec, dict) or not isinstance(spec.get("desks"), dict):
        raise ValueError("config/decks.yaml needs desk_order.desks")
    problems = []
    for desk in DESKS:
        entry = spec["desks"].get(desk)
        if not isinstance(entry, dict):
            problems.append(f"{desk}: missing")
            continue
        missing = [block for block in BLOCKS if not isinstance(entry.get(block), dict)]
        if missing:
            problems.append(f"{desk}: missing {missing}")
            continue
        parts = entry["order"].get("parts") or []
        if not parts or set(parts) - set(PARTS):
            problems.append(f"{desk}: order.parts must be a non-empty subset of {PARTS}")
        factor = entry["order"].get("credibility")
        if factor is not None and not 0 < float(factor) <= 1:
            problems.append(f"{desk}: order.credibility must be null or in (0, 1]")
        if set(GATE_KEYS) - set(entry["gate"]):
            problems.append(f"{desk}: gate needs {GATE_KEYS}")
        floor = entry["hn_floor"]
        if "min_points" not in floor or (floor["min_points"] and "min_age_hours" not in floor):
            problems.append(f"{desk}: hn_floor needs min_points, and min_age_hours when min_points is not 0")
        if entry.get("rows", "story") != "story":
            problems.append(f"{desk}: rows must be story")
    if problems:
        raise ValueError("desk_order: " + "; ".join(problems))
    return spec


# --- stamp ------------------------------------------------------------------


def _ts(row: dict[str, Any]) -> float | None:
    stamp = deck_candidates.parse_ts(row.get("published") or row.get("first_seen"))
    return stamp.timestamp() if stamp else None


def _card(row: dict[str, Any]) -> dict[str, Any]:
    return {"source_role": deck_quality.resolve_role(row), "url": row.get("url"), "traction": row.get("traction")}


def is_credible(card: dict[str, Any], reader_cfg: dict[str, Any]) -> bool:
    """The site's vouch rule: a source role that needs no vouch, a known publisher's own site, or a
    ``traction`` signal at its threshold (``reader_rank.vouch_factor`` is 1)."""
    return not reader_rank.needs_vouch(card, reader_cfg) or reader_rank.traction_vouches(card.get("traction"), reader_cfg)


def stamp(
    articles: list[dict[str, Any]],
    desk: str,
    pool_rows: dict[str, dict[str, Any]],
    reader_cfg: dict[str, Any],
    traction_store: dict[str, Any],
    hn_store: dict[str, Any],
    fit_version: str | None,
) -> dict[str, int]:
    """Set ``traction``, the pool row's fields, ``reader``/``reader_score`` and ``credible`` on each row.

    Desk fit asked with ``fit_version`` goes to the internal ``_desk_fit``. Returns counts for the diagnostics.
    """
    counts = {"labelled": 0, "desk_fit": 0, "credible": 0}
    for article in articles:
        known = traction.card_traction(article, traction_store, hn_store)
        if known:
            article["traction"] = known
        row = pool_rows.get(judged_pool.normalize_url(article.get("url"))) or {}
        if article.get("judge_score") is None and row.get("judge_score") is not None:
            article["judge_score"] = row["judge_score"]
        if row.get("story_key") and not article.get("story_key"):
            article["story_key"] = row["story_key"]
        card = _card(article)
        labels = reader_rank.clean_labels(row.get("reader"), reader_cfg)
        if labels is not None:
            seen = deck_candidates.parse_ts(row.get("first_seen_run"))
            published = deck_candidates.parse_ts(article.get("published") or row.get("published"))
            lag_hours = (seen - published).total_seconds() / 3600 if seen and published else None
            vouch = reader_rank.vouch_factor(card, reader_cfg)
            article.update(reader_rank.card_fields(labels, article.get("judge_score"), reader_cfg, lag_hours, vouch))
            counts["labelled"] += 1
        fit = fit_for(row.get("desk_fit"), desk, fit_version)
        if fit is not None:
            article["_desk_fit"] = fit
            counts["desk_fit"] += 1
        article["credible"] = is_credible(card, reader_cfg)
        counts["credible"] += article["credible"]
    return counts


# --- gate and HN floor ------------------------------------------------------


def is_release(row: dict[str, Any]) -> bool:
    return (
        str(row.get("type") or "").lower() == "release"
        or str(row.get("source_role") or "").lower() in deck_quality.EXEMPT_SOURCE_ROLES
        or str(row.get("judge_category") or "").lower() in deck_quality.EXEMPT_CATEGORIES
    )


def is_filed(row: dict[str, Any]) -> bool:
    """Already used by the desk: a wiki story with ``filed_in``, a Foundations story with ``cited_in``."""
    return bool(row.get("filed_in") or row.get("cited_in"))


def gate_reason(row: dict[str, Any], gate: dict[str, Any]) -> str | None:
    """Why the gate removes ``row`` (the first rule that matches), or None when it stays."""
    category = str(row.get("judge_category") or "").strip().lower()
    if category and category in gate["exclude_categories"]:
        return f"category:{category}"
    if gate["exclude_filed"] and is_filed(row):
        return "filed"
    exempt = bool(gate["release_exempt"]) and is_release(row)
    verdict = str(row.get("judge_verdict") or "").strip().lower()
    if verdict and verdict in gate["drop_verdicts"] and not exempt:
        return f"verdict:{verdict}"
    score = row.get("judge_score")
    if score is not None and gate["min_judge_score"] is not None and float(score) < float(gate["min_judge_score"]) and not exempt:
        return "floor"
    return None


def apply_gate(rows: list[dict[str, Any]], gate: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    kept, removed_by = [], {}
    for row in rows:
        reason = gate_reason(row, gate)
        if reason:
            removed_by[reason] = removed_by.get(reason, 0) + 1
        else:
            kept.append(row)
    return kept, dict(sorted(removed_by.items()))


def hn_floor_exempt(row: dict[str, Any], floor: dict[str, Any], reader_cfg: dict[str, Any]) -> bool:
    if floor.get("exempt_publisher") and reader_rank.known_publisher(row.get("url"), reader_cfg["score"]["vouch"]["publishers"]):
        return True
    bar, score = floor.get("exempt_judge"), row.get("judge_score")
    return bar is not None and isinstance(score, (int, float)) and float(score) >= float(bar)


def apply_hn_floor(
    rows: list[dict[str, Any]], floor: dict[str, Any], now: datetime, reader_cfg: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """``deck_bundle.apply_hn_floor`` on the rows that are not exempt; ``min_points`` 0 turns it off.

    The points are the stamped ``traction`` ones: ``hn_signal.annotate`` joins the HN store by raw
    URL only, so a story-store row whose URL differs by a trailing slash would keep no points.
    """
    min_points = int(floor.get("min_points") or 0)
    min_age = float(floor.get("min_age_hours") or 0)
    diag = {
        "min_points": min_points,
        "min_age_hours": min_age,
        "exempt_publisher": bool(floor.get("exempt_publisher")),
        "exempt_judge": floor.get("exempt_judge"),
        "dropped": 0,
        "exempted": 0,
    }
    if min_points <= 0:
        return rows, diag
    proxies = [
        {
            "_i": i,
            "hn_points": (row.get("traction") or {}).get("hn_points"),
            "source_role": deck_quality.resolve_role(row),
            "published": row.get("published"),
        }
        for i, row in enumerate(rows)
    ]
    survivors, _ = deck_bundle.apply_hn_floor(proxies, min_points, min_age, now)
    stay = {proxy["_i"] for proxy in survivors}
    kept = []
    for i, row in enumerate(rows):
        if i in stay:
            kept.append(row)
        elif hn_floor_exempt(row, floor, reader_cfg):
            kept.append(row)
            diag["exempted"] += 1
        else:
            diag["dropped"] += 1
    return kept, diag


# --- order ------------------------------------------------------------------


def percentiles(values: list[float | None]) -> list[float | None]:
    """Each value's mid-rank percentile among the values present (0 to 1); None stays None.

    ``(lo + (hi - lo - 1) / 2) / (n - 1)`` with ``lo`` the values strictly lower
    and ``hi`` the values lower or equal. With fewer than two values present a
    present value is 1.0.
    """
    present = sorted(v for v in values if v is not None)
    if len(present) < 2:
        return [None if v is None else 1.0 for v in values]
    out: list[float | None] = []
    for v in values:
        if v is None:
            out.append(None)
            continue
        lo, hi = bisect.bisect_left(present, v), bisect.bisect_right(present, v)
        out.append((lo + (hi - lo - 1) / 2) / (len(present) - 1))
    return out


def part_value(row: dict[str, Any], part: str) -> float | None:
    if part == "newest":
        return _ts(row)
    value = row.get({"judge_score": "judge_score", "reader_score": "reader_score", "desk_fit": "_desk_fit"}[part])
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def scores(rows: list[dict[str, Any]], parts: list[str], credibility: float | None) -> list[float | None]:
    """The mean of the percentiles of the parts each row has (a missing part is skipped, never 0),
    times ``credibility`` for a row that is not credible. None for a row with no part."""
    columns = [percentiles([part_value(row, part) for row in rows]) for part in parts]
    out: list[float | None] = []
    for i, row in enumerate(rows):
        present = [column[i] for column in columns if column[i] is not None]
        if not present:
            out.append(None)
            continue
        score = sum(present) / len(present)
        if credibility is not None and not row.get("credible"):
            score *= float(credibility)
        out.append(score)
    return out


def order(rows: list[dict[str, Any]], parts: list[str], credibility: float | None) -> tuple[list[dict[str, Any]], list[float | None]]:
    """The rows by score, ties newest first then by URL; rows with no score last, newest first."""
    values = scores(rows, parts, credibility)
    keyed = sorted(
        range(len(rows)),
        key=lambda i: (values[i] is None, -(values[i] or 0.0), -(_ts(rows[i]) or 0.0), str(rows[i].get("url") or "")),
    )
    return [rows[i] for i in keyed], [values[i] for i in keyed]


# --- must_consider ----------------------------------------------------------


def event_keys(row: dict[str, Any]) -> set[tuple[str, str]]:
    """The same URL, ``event_group`` or ``story_key`` is one event; an X post adds its account."""
    keys = {("url", judged_pool.normalize_url(row.get("url")) or str(row.get("sid") or id(row)))}
    for kind in ("event_group", "story_key"):
        if row.get(kind):
            keys.add((kind, str(row[kind])))
    if sources_config.is_opinion(row):
        keys.add(("account", str(row.get("source") or "")))
    return keys


def _reasons(reader: dict[str, Any], reason_at: float) -> list[str]:
    reasons = [JOB_WORDS.get(reader["job"], reader["job"]), DISTANCE_WORDS.get(reader["distance"], reader["distance"])]
    if float(reader.get("measured") or 0.0) >= reason_at:
        reasons.append(MEASURED_WORDS)
    if float(reader.get("actionable") or 0.0) >= reason_at:
        reasons.append(ACTIONABLE_WORDS)
    return reasons


def must_consider(
    ordered: list[dict[str, Any]],
    values: list[float | None],
    spec: dict[str, Any],
    judge_floor: float,
    reasons_at: float | None = None,
) -> list[dict[str, Any]]:
    """The first ``spec["k"]`` rows of the order with a score, a judge score at the floor or none,
    credible when ``require_credible``, not filed when ``exclude_filed``, one per event.

    With ``reasons_at`` an entry of a labelled row lists its reader reasons.
    """
    picks: list[dict[str, Any]] = []
    taken: set[tuple[str, str]] = set()
    for row, value in zip(ordered, values):
        if len(picks) >= int(spec["k"]):
            break
        judge = row.get("judge_score")
        if value is None or (judge is not None and float(judge) < judge_floor):
            continue
        if (spec.get("require_credible") and not row.get("credible")) or (spec.get("exclude_filed") and is_filed(row)):
            continue
        keys = event_keys(row)
        if keys & taken:
            continue
        taken |= keys
        entry = {k: row.get(k) for k in ("url", "title", "source", "judge_category")}
        entry["credible"] = bool(row.get("credible"))
        if reasons_at is not None and isinstance(row.get("reader"), dict):
            entry["reasons"] = _reasons(row["reader"], reasons_at)
        picks.append(entry)
    return picks


# --- the one call -----------------------------------------------------------


def pool_days(start: datetime, end: datetime) -> list[str]:
    """Late arrivals are published up to ``LATE_LOOKBACK_DAYS`` before the window, and
    the pool first sees an item up to ``RUN_LAG_DAYS`` after it is published."""
    day = (start - timedelta(days=deck_bundle.LATE_LOOKBACK_DAYS)).date()
    last = (end + timedelta(days=deck_candidates.RUN_LAG_DAYS)).date()
    days = []
    while day <= last:
        days.append(day.isoformat())
        day += timedelta(days=1)
    return days


def rank_bundle(
    desk: str,
    articles: list[dict[str, Any]],
    start: datetime,
    end: datetime,
    *,
    now: datetime | None = None,
    pool_dir: Any = None,
    cfg: dict[str, Any] | None = None,
    reader_cfg: dict[str, Any] | None = None,
    traction_store: dict[str, Any] | None = None,
    hn_store: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Stamp, gate, HN floor, order and ``must_consider`` for one desk's bundle.

    ``now`` is the build time the HN floor ages rows against (default: now).
    Returns (ordered rows, ``must_consider``, diagnostics). Every row carries
    ``credible``; ``reader`` and ``reader_score`` stay only on the desks whose
    order reads them. Fails open: any error but a missing module returns the
    rows newest first without the stamped fields, an empty list and the error.
    """
    started = time.perf_counter()
    now = now or datetime.now(timezone.utc)
    days = pool_days(start, end)
    diag: dict[str, Any] = {
        "desk": desk,
        "pool_days": [days[0], days[-1]],
        "rows_in": len(articles),
        # A builder merges these into its bundle's ``deck_filters``.
        "deck_filters": {"hn_annotated": 0, "gate": {"removed_by": {}}, "hn_floor": {}},
        "errors": [],
    }
    filters = diag["deck_filters"]
    try:
        spec = load_config(cfg)
        desk_spec = spec["desks"][desk]
        reader_cfg = reader_cfg if reader_cfg is not None else reader_rank.load_config()
        hn_store = hn_store if hn_store is not None else hn_signal.load_store()
        diag["rubric"] = str(reader_cfg["version"])
        diag["desk_fit_version"] = fit_version = current_fit_version()
        filters["hn_annotated"] = hn_signal.annotate(articles, hn_store)
        diag["event_groups"] = deck_bundle.annotate_event_groups(articles)
        diag.update(
            stamp(
                articles,
                desk,
                judged_pool.load_pool_days(days, pool_dir=pool_dir),
                reader_cfg,
                traction_store if traction_store is not None else traction.load_store(),
                hn_store,
                fit_version,
            )
        )
        rows, removed_by = apply_gate(articles, desk_spec["gate"])
        filters["gate"] = {"removed_by": removed_by}
        rows, filters["hn_floor"] = apply_hn_floor(rows, desk_spec["hn_floor"], now, reader_cfg)
        parts, credibility = list(desk_spec["order"]["parts"]), desk_spec["order"].get("credibility")
        diag["order"] = {"parts": parts, "credibility": credibility}
        ranked, values = order(rows, parts, credibility)
        with_reader = "reader_score" in parts
        picks = must_consider(
            ranked, values, desk_spec["must_consider"], float(spec["judge_floor"]),
            float(spec["reason_at"]) if with_reader else None,
        )
        for row in ranked:
            row.pop("_desk_fit", None)
            if not with_reader:
                row.pop("reader", None)
                row.pop("reader_score", None)
        diag["rows_out"] = len(ranked)
    except ImportError:
        raise
    except Exception as exc:
        for article in articles:
            for field in STAMPED:
                article.pop(field, None)
        diag["errors"].append(f"{type(exc).__name__}: {exc}")
        ranked, picks = sorted(articles, key=lambda a: -(_ts(a) or 0.0)), []
        diag["rows_out"] = len(ranked)
    diag["build_seconds"] = round(time.perf_counter() - started, 2)
    return ranked, picks, diag
