"""Recall additions for the recap input bundles.

The daily and weekly bundles are built from the ranked feed editions, so a
story the Jev gate kept but the feed layout never placed cannot reach a recap.
This module finds those stories in the judged candidate pool
(``pipeline/deck_candidates.py``) and returns them as feed-item-shaped dicts
for the bundle builders to clean and append. The agent still chooses what to
publish; nothing here ranks or selects.

It also tags articles that name the same model at the same version
(``kimi|3.1``) with a shared ``event_group``, so one launch reported under
several headlines reads as one event.

Owner grades on 2026-10-24..27 showed the Jev score has no ranking signal past
the gate, which is why this adds candidates instead of choosing them. See
``docs/exec-plans/active/2026-10-29-deck-candidate-selector.md``.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

try:
    import deck_candidates
    import deck_quality
    import deck_select
    import hn_signal
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {"deck_candidates", "deck_quality", "deck_select", "hn_signal"}:
        raise
    from pipeline import deck_candidates, deck_quality, deck_select, hn_signal

# An item published before the window can still be a late arrival when it was
# published at most this many days before the window start.
LATE_LOOKBACK_DAYS = 3
HN_MIN_AGE_HOURS = 12
HN_MIN_POINTS = 10
RECAP_DECKS = ("daily", "weekly")
_BUNDLE_ID_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}|\d{4}-W\d{2})$")


def bundle_config(deck: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = cfg or deck_select.load_config()
    spec = ((cfg.get("decks") or {}).get(deck) or {}).get("bundle") or {}
    return {
        "pool_additions": bool(spec.get("pool_additions", False)),
        "verdicts": set(spec.get("verdicts") or ["keep"]),
        "max_additions": int(spec.get("max_additions", 0) or 0),
        "max_by_type": {str(k): int(v) for k, v in (spec.get("max_by_type") or {}).items()},
        "pool_exclude_roles": {str(r) for r in (spec.get("pool_exclude_roles") or [])},
        "hn_min_points": int(spec.get("hn_min_points", HN_MIN_POINTS) or 0),
        "hn_min_age_hours": float(spec.get("hn_min_age_hours", HN_MIN_AGE_HOURS)),
    }


def recap_can_take(row: dict[str, Any], specs: list[dict[str, Any]]) -> bool:
    """True when a recap bundle can hold this judged pool row.

    A feed edition carried it (``edition_runs``; the bundles walk the editions),
    or a deck adds it from the pool: ``pool_additions`` is on, the verdict is
    one of its ``verdicts`` and the role is not in its ``pool_exclude_roles``.
    ``specs`` are ``bundle_config`` of the recap decks.
    """
    if int(row.get("edition_runs") or 0) > 0:
        return True
    return any(
        spec["pool_additions"]
        and row.get("judge_verdict") in spec["verdicts"]
        and deck_quality.resolve_role(row) not in spec["pool_exclude_roles"]
        for spec in specs
    )


def _as_item(row: dict[str, Any]) -> dict[str, Any]:
    """Pool row -> the feed-item fields the bundle builders' clean_article reads."""
    item = {
        "id": row.get("id") or row.get("url") or row.get("key"),
        "title": row.get("title"),
        "url": row.get("url") or row.get("key"),
        "source": row.get("source"),
        "type": row.get("type") or "news",
        "published": row.get("published"),
        "summary": row.get("summary") or "",
        "content_excerpt": row.get("excerpt") or "",
        "story_key": row.get("story_key"),
        "source_role": row.get("source_role"),
        "in_brief": bool(row.get("in_brief")),
        "brief_admitted_at": row.get("brief_admitted_at"),
    }
    for field in deck_candidates.JUDGE_FIELDS:
        if row.get(field) is not None:
            item[field] = row[field]
    return item


def pool_additions(
    deck: str,
    start: date,
    end: date,
    *,
    types: set[str] | None,
    exclude_urls: set[str] | None,
    existing_urls: set[str],
    cfg: dict[str, Any] | None = None,
    enabled: bool | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Judged keeps for the window that the bundle does not already hold.

    Returns (feed-item dicts, diagnostics). Never raises: a failure returns no
    additions and the reason, so the bundle builds exactly as before.
    """
    spec = bundle_config(deck, cfg)
    on = spec["pool_additions"] if enabled is None else enabled
    diag: dict[str, Any] = {"enabled": bool(on), "added": 0}
    if not on:
        return [], diag
    try:
        candidates, cand_diag = deck_candidates.load_candidates(
            start, end, types=types, exclude_urls=exclude_urls
        )
        existing = {deck_candidates.normalize_url(u) for u in existing_urls}
        missing = []
        excluded_by_role: dict[str, int] = {}
        for row in candidates:
            if row.get("judge_verdict") not in spec["verdicts"] or row["key"] in existing:
                continue
            role = deck_quality.resolve_role(row)
            if role in spec["pool_exclude_roles"]:
                excluded_by_role[role] = excluded_by_role.get(role, 0) + 1
                continue
            missing.append(row)
        # The caps bound the agent's reading material. When they bind, the
        # higher Jev score wins, then the newer item. Past the gate the score
        # is a weak signal (owner grades, 2026-10-24..27), so keep caps loose
        # enough that they rarely bind on news.
        def order(row: dict[str, Any]) -> tuple:
            published = deck_candidates.parse_ts(row.get("published"))
            return (
                float(row.get("judge_score") or 0.0),
                published.timestamp() if published else 0.0,
                row["key"],
            )

        missing.sort(key=order, reverse=True)
        kept: list[dict[str, Any]] = []
        per_type: dict[str, int] = {}
        capped_by_type: dict[str, int] = {}
        for row in missing:
            kind = str(row.get("type") or "news")
            limit = spec["max_by_type"].get(kind)
            if limit is not None and per_type.get(kind, 0) >= limit:
                capped_by_type[kind] = capped_by_type.get(kind, 0) + 1
                continue
            per_type[kind] = per_type.get(kind, 0) + 1
            kept.append(row)
        capped = 0
        if spec["max_additions"] and len(kept) > spec["max_additions"]:
            capped = len(kept) - spec["max_additions"]
            kept = kept[: spec["max_additions"]]
        missing = kept
        diag.update(
            {
                "added": len(missing),
                "capped": capped,
                "capped_by_type": capped_by_type,
                "excluded_by_role": excluded_by_role,
                "verdicts": sorted(spec["verdicts"]),
                "pool_candidates": cand_diag.get("candidates", 0),
                "from_pool_files": cand_diag.get("from_pool", 0),
                "by_type": _count(missing, "type"),
                "by_role": _count(missing, "source_role"),
            }
        )
        return [_as_item(row) for row in missing], diag
    except Exception as exc:
        diag.update({"added": 0, "error": str(exc)})
        return [], diag


def prepare_articles(
    deck: str,
    articles: list[dict[str, Any]],
    types: set[str] | None,
    now: datetime,
    *,
    cfg: dict[str, Any] | None = None,
    hn_store: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Deck eligibility, source role and the Hacker News floor for a bundle.

    Order matters: the floor reads ``hn_points``, so HN reads are joined first.
    Returns (articles, diagnostics for the bundle).
    """
    articles, types_dropped = deck_quality.filter_deck_types(articles, types)
    for article in articles:
        if not article.get("source_role"):
            role = deck_quality.resolve_role(article)
            if role != "default":
                article["source_role"] = role
    articles, hn_diag = floor_hn(deck, articles, now, cfg=cfg, hn_store=hn_store)
    return articles, {"types_dropped": types_dropped, **hn_diag}


def floor_hn(
    deck: str,
    articles: list[dict[str, Any]],
    now: datetime,
    *,
    cfg: dict[str, Any] | None = None,
    hn_store: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Join Hacker News votes onto ``articles``, then apply the vote floor.

    Every desk calls this (the recap builders through ``prepare_articles``).
    A deck with no entry in ``config/decks.yaml`` reads the defaults.
    Returns (articles, ``{"hn_annotated", "hn_floor"}`` for the bundle).
    """
    spec = bundle_config(deck, cfg)
    annotated = hn_signal.annotate(articles, hn_store)
    kept, dropped = apply_hn_floor(articles, spec["hn_min_points"], spec["hn_min_age_hours"], now)
    return kept, {
        "hn_annotated": annotated,
        "hn_floor": {
            "min_points": spec["hn_min_points"],
            "min_age_hours": spec["hn_min_age_hours"],
            "dropped": dropped,
        },
    }


def apply_hn_floor(
    articles: list[dict[str, Any]], min_points: int, min_age_hours: float, now: datetime
) -> tuple[list[dict[str, Any]], int]:
    """Drop community stories with a known vote count under the floor.

    A story younger than ``min_age_hours`` keeps its place (its count is still
    climbing), and so does one with no stored read.
    """
    if min_points <= 0:
        return articles, 0
    kept = []
    for article in articles:
        points = article.get("hn_points")
        if points is not None and points < min_points and deck_quality.resolve_role(article) == "community":
            published = deck_candidates.parse_ts(article.get("published"))
            if published is not None and now - published >= timedelta(hours=min_age_hours):
                continue
        kept.append(article)
    return kept, len(articles) - len(kept)


def previous_bundle_cutoff(input_dir: Path, bundle_id: str) -> datetime | None:
    """The newest run the latest bundle of this desk before ``bundle_id`` read.

    A feed run stamps ``run_at`` when it starts and reaches the checkout
    minutes later, so a bundle's build time is later than the runs it read. A
    story first carried by a run in between was in neither bundle when the
    cutoff was the build time. A bundle written before ``runs_through``
    existed falls back to its ``generated_at``.

    ``input_dir`` is ``data/daily/input`` or ``data/weekly/input``; ids sort
    chronologically (``2026-12-01``, ``2026-W48``). None when there is none.
    """
    try:
        stems = sorted(
            (p.stem for p in Path(input_dir).glob("*.json") if _BUNDLE_ID_RE.match(p.stem) and p.stem < bundle_id),
            reverse=True,
        )
    except OSError:
        return None
    for stem in stems:
        try:
            data = json.loads((Path(input_dir) / f"{stem}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        cutoff = deck_candidates.parse_ts(data.get("runs_through")) or deck_candidates.parse_ts(data.get("generated_at"))
        if cutoff is not None:
            return cutoff
    return None


def runs_through(index: Any, end: datetime, parse_ts: Callable[[Any], datetime | None]) -> datetime | None:
    """``run_at`` of the newest run snapshot a bundle ending at ``end`` reads, or None."""
    if not isinstance(index, list):
        return None
    read = [run_at for run_at in (parse_ts(row.get("run_at")) for row in index if isinstance(row, dict)) if run_at and run_at <= end]
    return max(read, default=None)


def article_mark(article: dict[str, Any]) -> tuple[str, datetime] | None:
    """An article's title and publish time: what stays the same when one article is collected under two URLs."""
    title = " ".join(str(article.get("title") or "").split()).casefold()
    published = deck_candidates.parse_ts(article.get("published"))
    return (title, published) if title and published else None


def collect_window_articles(
    index: Any,
    runs_dir: Path,
    start: datetime,
    end: datetime,
    *,
    clean: Callable[[dict[str, Any], Any], dict[str, Any]],
    quality: Any,
    parse_ts: Callable[[Any], datetime | None],
    norm_url: Callable[[Any], str],
    load_json: Callable[[Path, Any], Any],
    require_published_in_window: bool,
    exclude_urls: set[str] | None,
    include_dropped: bool,
    late_after: datetime | None = None,
    exclude_marks: set[tuple[str, datetime]] | None = None,
) -> list[dict[str, Any]]:
    """Unique articles from the run snapshots that belong to [start, end].

    An article belongs when a run inside the window carried it and (unless
    ``require_published_in_window`` is off) it was published inside the window.
    With ``late_after`` (``previous_bundle_cutoff``) an article also
    belongs when no run saw it until after ``late_after`` and it was published
    at most ``LATE_LOOKBACK_DAYS`` before ``start``: the previous bundle read
    no run that carried it, and the window excludes it by date.
    Those carry ``late_arrival: True``. An article is left out when a published
    recap carried its URL (``exclude_urls``) or its ``article_mark``
    (``exclude_marks``). Newest published first.
    """
    if not isinstance(index, list):
        return []
    exclude_urls = exclude_urls or set()
    late_floor = start - timedelta(days=LATE_LOOKBACK_DAYS)
    scan_start = min(start, late_floor) if late_after is not None else start
    runs = []
    for row in index:
        run_at = parse_ts(row.get("run_at"))
        if run_at and scan_start <= run_at <= end:
            runs.append((run_at, row))
    runs.sort(key=lambda pair: pair[0])

    first_seen: dict[str, datetime] = {}
    by_key: dict[str, dict[str, Any]] = {}
    in_window: set[str] = set()
    for run_at, row in runs:
        rel = row.get("path") or row.get("file")
        if not rel:
            continue
        run = load_json(runs_dir / rel, None)
        items = run.get("items") if isinstance(run, dict) else run
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            cleaned = clean(it, quality)
            key = cleaned["url"] or cleaned["id"] or cleaned["title"]
            if not key:
                continue
            first_seen.setdefault(key, run_at)
            pub = parse_ts(cleaned.get("published"))
            by_window = run_at >= start and (
                not require_published_in_window or (pub is not None and start <= pub <= end)
            )
            by_late = (
                late_after is not None
                and pub is not None
                and late_floor <= pub < start
                and first_seen[key] > late_after
            )
            if not (by_window or by_late):
                continue
            if not include_dropped and quality.is_dropped(cleaned):
                continue
            if exclude_urls and norm_url(cleaned["url"]) in exclude_urls:
                continue
            if exclude_marks and article_mark(cleaned) in exclude_marks:
                continue
            if by_window:
                in_window.add(key)
            prev = by_key.get(key)
            # Runs are walked oldest first, so on equal length the newest copy wins.
            if prev is None or len(cleaned["summary"]) >= len(prev["summary"]):
                by_key[key] = cleaned

    for key, article in by_key.items():
        if key not in in_window:
            article["late_arrival"] = True
    epoch = datetime.min.replace(tzinfo=start.tzinfo)
    return sorted(by_key.values(), key=lambda a: parse_ts(a.get("published")) or epoch, reverse=True)


def _count(rows: list[dict[str, Any]], field: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in rows:
        key = str(row.get(field) or "unknown")
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def annotate_event_groups(articles: list[dict[str, Any]]) -> int:
    """Set ``event_group`` on articles whose titles carry the same single
    ``model|version`` anchor (``deck_select.event_tokens``).

    Each article has at most one anchor, so groups never chain across
    models. A group can hold a launch and a later follow-up; the recap skill
    asks the agent not to repeat one announcement, not to merge distinct
    news. Returns the number of groups with more than one article.
    """
    by_token: dict[str, list[dict[str, Any]]] = {}
    for article in articles:
        tokens = deck_select.event_tokens(article)
        if len(tokens) == 1:
            by_token.setdefault(next(iter(tokens)), []).append(article)
    count = 0
    for token, members in by_token.items():
        if len(members) < 2:
            continue
        for article in members:
            article["event_group"] = token
        count += 1
    return count
