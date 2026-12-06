"""The reader order of the daily and weekly recap bundles.

The Brief ranks stories for one reader with the labels the quality judge gives
each judged story (``pipeline/reader_labels.py``) and ``reader_score``
(``pipeline/reader_rank.py``). The recap bundles follow the same order:

* ``stamp`` joins a bundle article to its row in the judged pool
  (``data/quality/pool/<date>.json``) by URL and sets ``reader`` and
  ``reader_score`` with ``reader_rank.card_fields``, the function the Brief
  ledger scores its cards with, from the same inputs: the labels, the judge
  score, the hours from ``published`` to the pool's first sighting, and the
  vouch factor from the article's ``source_role``, ``url`` and ``traction``. The
  article takes its ``traction`` from the same stores as a Brief card
  (``traction.card_traction``). With ``refresh_traction`` (the recap builders
  turn it on), ``rank_bundle`` first reads the due GitHub stars, Hugging Face
  upvotes and venue acceptance for the articles that need a vouch
  (``reader_rank.needs_vouch``), so an article the Brief never held is scored
  with them too. Hacker News points come from the ``hn_signal`` store only.
* ``order`` puts labelled articles first, by ``reader_score``, then the
  unlabelled ones, newest first.
* ``must_consider`` is the top of that order: labelled, ``job`` not ``noise``,
  judge score at least the composition's ``judge_floor`` or unjudged, one
  entry per event (``event_group`` or the feed's ``story_key``) and one per X
  account.

The numbers are in ``config/decks.yaml`` ``reader_order``. The recap agent
still chooses the cards; nothing here drops an article.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

try:
    import deck_bundle
    import deck_candidates
    import deck_select
    import judged_pool
    import hn_signal
    import reader_rank
    import sources_config
    import traction
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {
        "deck_bundle", "deck_candidates", "deck_select", "hn_signal", "judged_pool", "reader_rank", "sources_config",
        "traction",
    }:
        raise
    from pipeline import (
        deck_bundle, deck_candidates, deck_select, hn_signal, judged_pool, reader_rank, sources_config, traction,
    )

JOB_WORDS = {"changed": "changed", "proven": "proven", "new": "new, not yet proven"}
DISTANCE_WORDS = {"core": "close to agent work", "adjacent": "adjacent to agent work", "far": "far from agent work"}
MEASURED_WORDS = "with measured results"
ACTIONABLE_WORDS = "actionable this week"


def _published(article: dict[str, Any]) -> float:
    ts = deck_candidates.parse_ts(article.get("published"))
    return ts.timestamp() if ts else 0.0


def stamp(
    articles: list[dict[str, Any]],
    pool_rows: dict[str, dict[str, Any]],
    reader_cfg: dict[str, Any],
    traction_store: dict[str, Any],
    hn_store: dict[str, Any],
) -> int:
    """Set ``traction`` on each article the stores know, then ``reader`` and ``reader_score`` on each
    article whose pool row carries usable labels.

    A labelled article without a judge score or a ``story_key`` takes its pool
    row's. Returns the number of articles labelled.
    """
    count = 0
    for article in articles:
        known = traction.card_traction(article, traction_store, hn_store)
        if known:
            article["traction"] = known
        row = pool_rows.get(judged_pool.normalize_url(article.get("url"))) or {}
        labels = reader_rank.clean_labels(row.get("reader"), reader_cfg)
        if labels is None:
            continue
        if article.get("judge_score") is None and row.get("judge_score") is not None:
            article["judge_score"] = row["judge_score"]
        if row.get("story_key") and not article.get("story_key"):
            article["story_key"] = row["story_key"]
        seen = deck_candidates.parse_ts(row.get("first_seen_run"))
        published = deck_candidates.parse_ts(article.get("published") or row.get("published"))
        lag_hours = (seen - published).total_seconds() / 3600 if seen and published else None
        vouch = reader_rank.vouch_factor(article, reader_cfg)
        article.update(reader_rank.card_fields(labels, article.get("judge_score"), reader_cfg, lag_hours, vouch))
        count += 1
    return count


def order(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Labelled articles by ``reader_score``, then unlabelled ones; newest first within a tie."""
    return sorted(
        articles,
        key=lambda a: ("reader_score" not in a, -float(a.get("reader_score") or 0.0), -_published(a)),
    )


def _reasons(reader: dict[str, Any], reason_at: float) -> list[str]:
    reasons = [JOB_WORDS.get(reader["job"], reader["job"]), DISTANCE_WORDS.get(reader["distance"], reader["distance"])]
    if float(reader.get("measured") or 0.0) >= reason_at:
        reasons.append(MEASURED_WORDS)
    if float(reader.get("actionable") or 0.0) >= reason_at:
        reasons.append(ACTIONABLE_WORDS)
    return reasons


def must_consider(
    ordered: list[dict[str, Any]],
    deck: str,
    cfg: dict[str, Any],
    reader_cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    """The first eligible articles of ``ordered``, one per event and one per X account.

    Only an article scoring at least ``must_consider_min_score`` is listed, so a
    quiet day gives a short or empty list instead of promoting weak stories.

    Two articles are one event when they share an ``event_group`` or a
    ``story_key``. An article with neither is its own event.
    """
    spec = cfg["reader_order"]
    limit, reason_at = int(spec["must_consider"][deck]), float(spec["reason_at"])
    floor = float(reader_cfg["composition"]["judge_floor"])
    min_score = float(spec.get("must_consider_min_score", 0.0) or 0.0)
    picks: list[dict[str, Any]] = []
    taken: set[tuple[str, str]] = set()
    for article in ordered:
        if len(picks) >= limit:
            break
        reader, judge = article.get("reader"), article.get("judge_score")
        if "reader_score" not in article or reader.get("job") == "noise" or (judge is not None and judge < floor):
            continue
        if article["reader_score"] < min_score:
            continue
        keys = {(kind, str(article[kind])) for kind in ("event_group", "story_key") if article.get(kind)}
        keys = keys or {("url", str(article.get("url") or ""))}
        if sources_config.is_opinion(article):
            keys.add(("account", str(article.get("source") or "")))
        if keys & taken:
            continue
        taken |= keys
        picks.append(
            {
                "url": article.get("url"),
                "title": article.get("title"),
                "source": article.get("source"),
                "reader_score": article["reader_score"],
                "reasons": _reasons(reader, reason_at),
            }
        )
    return picks


def read_vouch_traction(articles: list[dict[str, Any]], store: dict[str, Any], reader_cfg: dict[str, Any]) -> dict[str, Any]:
    """Read the due traction signals into ``store`` for the articles that need a vouch.

    Returns ``traction.refresh``'s counts, or ``{"error": ...}`` with the store
    as far as it got. The store is never saved here: the hourly feed run is
    the single writer of ``data/processed/traction.json``, and a second writer
    on another machine would conflict with it in git.
    """
    urls = [str(a["url"]) for a in articles if a.get("url") and reader_rank.needs_vouch(a, reader_cfg)]
    try:
        return traction.refresh(store, urls, datetime.now(timezone.utc))
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def _pool_days(start: datetime, end: datetime) -> list[str]:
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
    deck: str,
    articles: list[dict[str, Any]],
    start: datetime,
    end: datetime,
    *,
    pool_dir: Any = None,
    cfg: dict[str, Any] | None = None,
    reader_cfg: dict[str, Any] | None = None,
    traction_store: dict[str, Any] | None = None,
    hn_store: dict[str, Any] | None = None,
    refresh_traction: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Event groups, the reader join, the order and ``must_consider`` for a recap bundle.

    With ``refresh_traction`` the traction store is refreshed in memory first
    (``read_vouch_traction``) and its counts are ``diag["traction"]``.
    Returns (ordered articles, ``must_consider``, diagnostics for the bundle).
    Fails open: any error but a missing module returns the articles newest
    first without reader fields, an empty list and the error.
    """
    started = time.perf_counter()
    days = _pool_days(start, end)
    diag: dict[str, Any] = {"pool_days": [days[0], days[-1]], "labelled": 0, "unlabelled": len(articles), "errors": []}
    try:
        cfg = cfg if cfg is not None else deck_select.load_config()
        reader_cfg = reader_cfg if reader_cfg is not None else reader_rank.load_config()
        diag["rubric"] = str(reader_cfg["version"])
        diag["event_groups"] = deck_bundle.annotate_event_groups(articles)
        traction_store = traction_store if traction_store is not None else traction.load_store()
        if refresh_traction:
            diag["traction"] = read_vouch_traction(articles, traction_store, reader_cfg)
        diag["labelled"] = stamp(
            articles,
            judged_pool.load_pool_days(days, pool_dir=pool_dir),
            reader_cfg,
            traction_store,
            hn_store if hn_store is not None else hn_signal.load_store(),
        )
        diag["unlabelled"] = len(articles) - diag["labelled"]
        ranked = order(articles)
        picks = must_consider(ranked, deck, cfg, reader_cfg)
    except ImportError:
        raise
    except Exception as exc:
        for article in articles:
            article.pop("reader", None)
            article.pop("reader_score", None)
            article.pop("traction", None)
        diag.update(labelled=0, unlabelled=len(articles))
        diag["errors"].append(f"{type(exc).__name__}: {exc}")
        ranked, picks = sorted(articles, key=lambda a: -_published(a)), []
    diag["build_seconds"] = round(time.perf_counter() - started, 2)
    return ranked, picks, diag
