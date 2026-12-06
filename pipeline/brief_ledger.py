"""Daily admission ledger for the served Brief.

The feed build already captures the whole post-judge Stage A pool in
``data/quality/pool/<day>.json``. That pool is the right recall set for the
editor decks, but it is offline and much larger than a reader can finish. This
module decides which of those stories are admitted to the reader-facing
24-hour Brief and writes the durable result to ``data/brief/<day>.json``.

Rules:

1. **Admission is once per story.** A story is admitted on the UTC day it first
   appears in the pool. Later builds can add new stories and update coverage,
   but they never remove an admitted one.
2. **A card's utility is its reader score.** A non-release card with clean
   reader labels (``pipeline/reader_rank.py``) carries ``reader``,
   ``reader_score`` and ``utility == reader_score == score_at_first_seen``,
   computed once from the lag between publication and the pool's first
   sighting, and again only when its vouch factor moves (``set_traction``,
   called by ``pipeline/traction.py``). A card without labels has utility 0
   (``utility_basis: unlabelled``) and takes its reader score the first time
   labels reach it.
   A release card's utility comes from its tier (``release:<tier>``).
   Candidates are admitted in utility order, then first sighting.
3. **Quotas are flood guards.** The global and opinion quotas count every
   card. The per-source six-hour guard and the role caps bound unproven
   stories only: they hold and count releases, unlabelled cards and cards
   whose reader job is ``new`` or ``noise``, never a ``changed`` or ``proven``
   one.

The ledger is committed by ``run_full.sh`` and bundled into ``/api/feed`` via
``served/brief_ledger.json`` (see scripts/build_served_data.mjs). It is not
read by the static build.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

try:
    import deck_select
    import editorial
    import judged_pool
    import reader_rank
    import story_store
    from content_fetch import strip_leading_code
    from sources_config import OPINION_TYPE, is_opinion
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {
        "deck_select", "editorial", "judged_pool", "reader_rank", "story_store", "content_fetch", "sources_config",
    }:
        raise
    from pipeline import deck_select, editorial, judged_pool, reader_rank, story_store
    from pipeline.content_fetch import strip_leading_code
    from pipeline.sources_config import OPINION_TYPE, is_opinion

ROOT = Path(__file__).resolve().parents[1]
BRIEF_DIR = ROOT / "data" / "brief"
POOL_DIR = ROOT / "data" / "quality" / "pool"
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
CONFIG_PATH = ROOT / "config" / "brief.yaml"
SCHEMA_VERSION = 1
READER_BASIS = "reader"
UNLABELLED = "unlabelled"
# Reader jobs the per-source guard and the role caps neither hold nor count.
FLOOD_EXEMPT_JOBS = frozenset({"changed", "proven"})
# Counted per admission, so a day's total sums every run's.
EXEMPTED_DIAG_KEYS = ("source_quota_exempted", "role_quota_exempted")

# Diagnostics that describe the current pool composition. They are the useful
# signal when nothing new was admitted (all candidates were rejected), so a
# change in these counters still rewrites the file while `items` stays intact.
STABLE_DIAG_KEYS = (
    "candidates",
    "stories",
    "keeps",
    "reviews",
    "unjudged",
    "releases",
    "off_topic",
    "rejected_gate",
    "rejected_quota",
    "prior_story",
)

DISPLAY_FIELDS = (
    "title",
    "published",
    "source",
    "source_role",
    "type",
    "story_key",
    "story_cluster_id",
    "summary_1line",
    "why_it_matters",
    "llm_category",
    "matched_topics",
    "content_excerpt",
    "image_url",
    "time_decay_factor",
    "slot",
    "also_covered",
    "publisher_name",
)

EMPTY = (None, "", [], {})

# An arXiv abstract and a release's notes are the item's own text. Nothing
# fetches those pages, so the feed's text is the card's excerpt.
OWN_TEXT_TYPES = {"paper", "release"}
OWN_TEXT_CHARS = 2500


def load_config(path: Path | None = None) -> dict[str, Any]:
    data = yaml.safe_load((path or CONFIG_PATH).read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        ts = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        try:
            from dateutil import parser as dt_parser

            ts = dt_parser.parse(str(value))
        except Exception:
            return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def utc_day(value: Any) -> date | None:
    ts = parse_ts(value)
    return ts.astimezone(timezone.utc).date() if ts else None


def normalize_url(value: Any) -> str:
    return judged_pool.normalize_url(value)


def story_id(row: dict[str, Any]) -> str:
    key = str(row.get("story_key") or "").strip()
    if key:
        return key
    url = normalize_url(row.get("url"))
    if url:
        return f"url:{url}"
    title = " ".join(str(row.get("title") or "").split()).lower()
    return f"title:{title}" if title else ""


def _read(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".brief-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1, sort_keys=True)
            handle.write("\n")
        os.chmod(tmp, 0o644)  # mkstemp creates 0600
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _compact_coverage(entries: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        source = str(entry.get("source") or "").strip()
        url = str(entry.get("url") or "").strip()
        title = " ".join(str(entry.get("title") or "").split())[:160]
        key = f"{source}|{normalize_url(url)}"
        if not (source or url or title) or key in seen:
            continue
        seen.add(key)
        out.append({"source": source, "url": url, "title": title})
        if len(out) >= 4:
            break
    return out


def _merge_coverage(base: Any, extra: Any) -> list[dict[str, str]]:
    return _compact_coverage(list(base or []) + list(extra or []))


def _strip_self_coverage(entries: list[dict[str, str]], source: Any, url: Any) -> list[dict[str, str]]:
    self_source = str(source or "")
    self_url = normalize_url(url)
    return [
        entry
        for entry in entries
        if str(entry.get("source") or "") != self_source
        and normalize_url(entry.get("url")) != self_url
    ]


def _display_row(item: dict[str, Any]) -> dict[str, Any]:
    row: dict[str, Any] = {}
    for field in DISPLAY_FIELDS:
        value = item.get(field)
        if value not in EMPTY:
            row[field] = value
    if item.get("summary") not in EMPTY:
        row["feed_text"] = item["summary"]
    return row


def _content_excerpt(merged: dict[str, Any]) -> str:
    excerpt = merged.get("content_excerpt") or merged.get("excerpt")
    if not excerpt and str(merged.get("type") or "").strip().lower() in OWN_TEXT_TYPES:
        excerpt = story_store.strip_html(merged.get("feed_text"))[:OWN_TEXT_CHARS]
    return strip_leading_code(excerpt or "")


def _merge_display(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for field, value in extra.items():
        if value not in EMPTY:
            out[field] = value
    return out


def load_display(day: str, *, processed_dir: Path | None = None, raw_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """Display fields for the day's URLs from raw items and run snapshots.

    The judged pool carries the judge fields and a squeezed summary. The run
    snapshots carry the enriched ``why_it_matters`` and ``also_covered`` the
    feed card uses; raw items are the fallback for stories that never won a
    run. A run snapshot wins over a raw item.
    """
    processed_dir = processed_dir or PROCESSED_DIR
    raw_dir = raw_dir or RAW_DIR
    out: dict[str, dict[str, Any]] = {}

    raw_path = raw_dir / day / "items.json"
    raw = _read(raw_path, [])
    raw_items = raw.get("items", []) if isinstance(raw, dict) else raw
    for item in raw_items or []:
        if not isinstance(item, dict):
            continue
        key = normalize_url(item.get("url"))
        if key:
            out[key] = _merge_display(out.get(key, {}), _display_row(item))

    wants = day
    index = _read(processed_dir / "runs_index.json", [])
    run_paths: list[str] = []
    if isinstance(index, list):
        for entry in index:
            if not isinstance(entry, dict):
                continue
            entry_day = utc_day(entry.get("run_at"))
            if entry_day is None or entry_day.isoformat() != wants:
                continue
            rel = entry.get("path") or entry.get("file")
            if rel:
                run_paths.append(str(rel))
    if not run_paths:
        runs_root = processed_dir / "runs" / day[:4] / day[5:7]
        if runs_root.is_dir():
            run_paths = [str(p.relative_to(processed_dir / "runs")) for p in sorted(runs_root.glob("*.json"))]

    for rel in run_paths:
        run = _read(processed_dir / "runs" / rel, {})
        items = run.get("items") if isinstance(run, dict) else run
        for item in items or []:
            if not isinstance(item, dict):
                continue
            key = normalize_url(item.get("url"))
            if key:
                out[key] = _merge_display(out.get(key, {}), _display_row(item))
    return out


def load_reader_config() -> dict[str, Any] | None:
    """The reader rubric, or None when it cannot be read: every story is then unlabelled."""
    try:
        return reader_rank.load_config()
    except Exception:
        return None


def _reader_fields(
    labels: dict[str, Any],
    judge_score: Any,
    reader_cfg: dict[str, Any],
    seen: datetime | None,
    published: Any,
    vouch: float,
) -> dict[str, Any]:
    pub = parse_ts(published)
    lag_hours = (seen - pub).total_seconds() / 3600 if seen and pub else None
    return reader_rank.card_fields(labels, judge_score, reader_cfg, lag_hours, vouch)


def admission_score(
    row: dict[str, Any],
    config: dict[str, Any],
    reader_cfg: dict[str, Any] | None,
    seen: datetime | None,
    role: str,
) -> tuple[float, str, dict[str, Any]]:
    """(utility, utility_basis, reader fields) for a pool row.

    ``seen`` is its first sighting and ``role`` the source role its card is
    stored with. A row from an open route is scored with whatever ``traction``
    it carries, usually none: the run's traction step lifts it once something
    outside picks it up.
    """
    if deck_select.is_release(row):
        tiers = config.get("release") or {}
        tier = str(row.get("release_tier") or "unknown")
        return float(tiers.get(tier, tiers.get("unknown", 0.0)) or 0.0), f"release:{tier}", {}
    labels = reader_rank.clean_labels(row.get("reader"), reader_cfg) if reader_cfg else None
    if labels is None:
        return 0.0, UNLABELLED, {}
    vouch = reader_rank.vouch_factor({**row, "source_role": role}, reader_cfg)
    fields = _reader_fields(labels, row.get("judge_score"), reader_cfg, seen, row.get("published"), vouch)
    return fields["reader_score"], READER_BASIS, fields


def quota_job(item: dict[str, Any]) -> str:
    """What the per-source guard knows about a row or card: ``release``, its reader job, or ``unlabelled``."""
    if deck_select.is_release(item):
        return "release"
    reader = item.get("reader")
    job = reader.get("job") if isinstance(reader, dict) else None
    return str(job) if job else UNLABELLED


def gate_reason(row: dict[str, Any], config: dict[str, Any]) -> str | None:
    category = str(row.get("judge_category") or "").strip()
    if category in {str(v) for v in (config.get("exclude_categories") or [])}:
        return "off_topic"
    if is_opinion(row):
        return _opinion_gate_reason(row, config)
    if deck_select.is_release(row):
        return None

    # A verdict is one unit: a row marked drop is rejected even if a stale or
    # inconsistent score happens to be high. The score threshold only orders
    # keep/review within the admissible band.
    if str(row.get("judge_verdict") or "") == "drop":
        return "judge_drop"

    score = row.get("judge_score")
    if score is not None:
        try:
            value = float(score)
        except (TypeError, ValueError):
            value = None
        if value is not None:
            if value >= float(config.get("min_admit_score", config.get("review_min_score", 0.35)) or 0.35):
                return None
            return "score_low"

    # Missing evidence is the judge-unavailable fail-open path. Present but
    # thin evidence is rejected; the feed should not empty when Jev is down.
    # The exception is a row the deterministic ranker gave an edition seat:
    # the judge leaves a thin item unjudged so that policy can decide, and for
    # a source whose pages cannot be fetched (openai_blog) that seat is the
    # only decision there will ever be.
    evidence = row.get("judge_evidence_chars")
    if evidence is not None:
        try:
            if int(evidence) < int(config.get("min_evidence_chars", 300) or 300):
                unjudged_cfg = config.get("unjudged") or {}
                if unjudged_cfg.get("admit_edition_picks") and int(row.get("edition_runs") or 0) > 0:
                    return None
                return "insufficient_evidence"
        except (TypeError, ValueError):
            pass
    return None


def _opinion_gate_reason(row: dict[str, Any], config: dict[str, Any]) -> str | None:
    """An opinion is in unless the judge dropped it. A post is its own whole
    text, so there is no evidence floor, and an unjudged post fails open."""
    if str(row.get("judge_verdict") or "") == "drop":
        return "judge_drop"
    floor = float((config.get("opinion") or {}).get("min_admit_score", 0.10) or 0.0)
    try:
        score = float(row["judge_score"])
    except (KeyError, TypeError, ValueError):
        return None
    return "score_low" if score < floor else None


def first_sightings(
    day: str,
    config: dict[str, Any],
    *,
    pool_dir: Path | None = None,
) -> dict[str, str]:
    """Earliest pool sighting per story and per article URL (``url:<url>``).

    A pool row's ``first_seen_run`` restarts every UTC day, so on its own it
    cannot tell a story that arrived this morning from one the pool has
    carried for a week. The minimum over the retained days can.
    """
    cfg = config.get("admission") or {}
    history = int(cfg.get("history_days", 14) or 0)
    if history <= 0:
        return {}
    directory = pool_dir or POOL_DIR
    try:
        end = date.fromisoformat(day)
    except ValueError:
        return {}
    seen: dict[str, str] = {}
    for offset in range(history, -1, -1):
        payload = _read(directory / f"{(end - timedelta(days=offset)).isoformat()}.json", {})
        for row in (payload.get("items") or {}).values():
            if not isinstance(row, dict):
                continue
            stamp = str(row.get("first_seen_run") or "")
            if not stamp:
                continue
            # Keyed by story and by article: a retitled page gets a new
            # story_key, and it is still the article the pool saw last week.
            url = normalize_url(row.get("url"))
            for key in (story_id(row), f"url:{url}" if url else ""):
                if key and (key not in seen or stamp < seen[key]):
                    seen[key] = stamp
    return seen


def _first_sighting(sightings: dict[str, str], sid: str, url: Any) -> datetime | None:
    """The pool's earliest sighting of a story or of its article, from ``first_sightings``."""
    stamps = [stamp for stamp in (sightings.get(sid), sightings.get(f"url:{normalize_url(url)}")) if stamp]
    return parse_ts(min(stamps)) if stamps else None


def stamp_reader_fields(
    cards: dict[str, dict[str, Any]],
    pool_rows: dict[str, dict[str, Any]],
    sightings: dict[str, str],
    reader_cfg: dict[str, Any] | None,
) -> int:
    """Give each card that has none its article's reader labels and the score. Returns cards changed.

    A card is scored once, with the lag from ``published`` to the pool's first
    sighting of the story, so its place in the reader order does not move
    while it is live. A non-release card's utility is its reader score: a card
    admitted unlabelled takes it when it is stamped here, and a card labelled
    while the labels were a shadow (its utility is still the old weighted one)
    takes the score it already carries. A card whose pool row has no usable
    labels is left exactly as it is.
    """
    if reader_cfg is None:
        return 0
    changed = 0
    for sid, item in cards.items():
        if not isinstance(item, dict):
            continue
        if not isinstance(item.get("reader"), dict):
            row = pool_rows.get(normalize_url(item.get("url"))) or {}
            labels = reader_rank.clean_labels(row.get("reader"), reader_cfg)
            if labels is None:
                continue
            seen = _first_sighting(sightings, sid, item.get("url")) or parse_ts(item.get("admitted_at"))
            vouch = reader_rank.vouch_factor(item, reader_cfg)
            item.update(_reader_fields(labels, item.get("judge_score"), reader_cfg, seen, item.get("published"), vouch))
            changed += 1
        elif item.get("utility_basis") == READER_BASIS or not isinstance(item.get("reader_score"), (int, float)):
            continue
        elif not deck_select.is_release(item):
            changed += 1
        if not deck_select.is_release(item):
            item.update(
                utility=item["reader_score"],
                score_at_first_seen=item["reader_score"],
                utility_basis=READER_BASIS,
            )
    return changed


def set_traction(item: dict[str, Any], traction: dict[str, int], reader_cfg: dict[str, Any] | None) -> bool:
    """Give a card its outside pickup and rescore it when its vouch factor moved. True when the card changed.

    ``traction`` replaces the card's when it is not empty and differs. A
    labelled non-release card is then rescored from its own fields
    (``reader_rank.rescore``); when the score moves, ``utility`` and
    ``score_at_first_seen`` follow it, as in ``stamp_reader_fields``. A release
    keeps its tier utility, and an unlabelled card is scored when its labels
    arrive.
    """
    changed = False
    if traction and traction != item.get("traction"):
        item["traction"] = traction
        changed = True
    if reader_cfg is None or deck_select.is_release(item) or not isinstance(item.get("reader"), dict):
        return changed
    fields = reader_rank.rescore(item, reader_cfg)
    if fields is None or (fields["reader"] == item["reader"] and fields["reader_score"] == item["reader_score"]):
        return changed
    item.update(
        fields,
        utility=fields["reader_score"],
        score_at_first_seen=fields["reader_score"],
        utility_basis=READER_BASIS,
    )
    return True


def _source_role(row: dict[str, Any], editorial_cfg: dict[str, Any]) -> str:
    role = str(row.get("source_role") or "").strip()
    if role:
        return role
    try:
        return str(editorial.source_role(str(row.get("source") or ""), editorial_cfg) or "default")
    except Exception:
        return "default"


def _render_item(
    row: dict[str, Any],
    display: dict[str, Any],
    *,
    utility: float,
    basis: str,
    reader: dict[str, Any],
    admitted_at: str,
    rank: int,
    editorial_cfg: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(display)
    merged.update({key: value for key, value in row.items() if value not in EMPTY})
    coverage = _merge_coverage(row.get("also_covered"), display.get("also_covered"))
    coverage = _strip_self_coverage(coverage, merged.get("source"), merged.get("url"))
    sources = {entry.get("source") for entry in coverage if entry.get("source")}
    sources.add(str(merged.get("source") or ""))
    sources.discard("")
    type_value = str(merged.get("type") or "news").strip().lower()
    slot_value = str(merged.get("slot") or "").strip()
    llm_category = str(merged.get("llm_category") or merged.get("judge_category") or "")
    if type_value in {"paper", "research"} or slot_value == "research_watch":
        llm_category = "research"
    elif type_value == "release":
        llm_category = "release"
    item = {
        "story_key": story_id(merged),
        "id": merged.get("id") or normalize_url(merged.get("url")),
        "url": merged.get("url") or "",
        "title": merged.get("title") or "",
        "source": merged.get("source") or "",
        "source_role": _source_role(merged, editorial_cfg),
        "type": merged.get("type") or "news",
        "published": merged.get("published"),
        "summary_1line": merged.get("summary_1line") or merged.get("summary") or "",
        "why_it_matters": merged.get("why_it_matters") or "",
        "content_excerpt": _content_excerpt(merged),
        "llm_category": llm_category,
        "v2_slot": merged.get("slot") or "",
        "slot": merged.get("slot") or "",
        "release_tier": merged.get("release_tier"),
        "source_tune": merged.get("source_tune"),
        "matched_topics": merged.get("matched_topics") or [],
        "image_url": merged.get("image_url"),
        "time_decay_factor": merged.get("time_decay_factor"),
        "also_covered": coverage,
        "source_count": len(sources) or 1,
        "admitted_at": admitted_at,
        "first_seen": admitted_at,
        "last_seen": merged.get("last_seen_run") or admitted_at,
        "seen_count": int(merged.get("runs_seen") or 1),
        "utility": utility,
        "utility_basis": basis,
        "admission_rank": rank,
        "score_at_first_seen": utility,
        "rank_at_first_seen": rank,
        **reader,
    }
    for field in (
        "judge_score",
        "judge_verdict",
        "judge_category",
        "judge_category_confidence",
        "judge_signals",
        "judge_evidence_chars",
        "judge_error",
        "judge_model",
        "judge_rubric_version",
        "judge_judged_at",
        "prefilter_score",
        "story_cluster_id",
        "publisher_name",
    ):
        if merged.get(field) not in EMPTY:
            item[field] = merged[field]
    return item


def _update_item(item: dict[str, Any], row: dict[str, Any], display: dict[str, Any]) -> bool:
    merged = dict(display)
    merged.update({key: value for key, value in row.items() if value not in EMPTY})
    merged["content_excerpt"] = _content_excerpt(merged)
    changed = False

    last_seen = merged.get("last_seen_run") or item.get("last_seen")
    if last_seen and str(last_seen) > str(item.get("last_seen") or ""):
        item["last_seen"] = last_seen
        changed = True
    seen = int(merged.get("runs_seen") or 1)
    if seen > int(item.get("seen_count") or 0):
        item["seen_count"] = seen
        changed = True

    coverage = _merge_coverage(item.get("also_covered"), row.get("also_covered"))
    coverage = _merge_coverage(coverage, display.get("also_covered"))
    coverage = _merge_coverage(coverage, [{
        "source": row.get("source"),
        "url": row.get("url"),
        "title": row.get("title"),
    }])
    coverage = _strip_self_coverage(coverage, item.get("source"), item.get("url"))
    if coverage != (item.get("also_covered") or []):
        item["also_covered"] = coverage
        sources = {entry.get("source") for entry in coverage if entry.get("source")}
        sources.add(str(item.get("source") or ""))
        sources.discard("")
        item["source_count"] = len(sources) or 1
        changed = True

    for field in ("summary_1line", "why_it_matters", "content_excerpt", "llm_category", "release_tier", "image_url", "publisher_name"):
        if item.get(field) in EMPTY and merged.get(field) not in EMPTY:
            item[field] = merged.get(field)
            changed = True
    # Cards admitted before X posts were typed opinions said "news".
    if is_opinion(merged) and not is_opinion(item):
        item["type"] = OPINION_TYPE
        changed = True

    return _take_late_judgment(item, merged) or changed


JUDGMENT_FIELDS = (
    "judge_score",
    "judge_verdict",
    "judge_category",
    "judge_category_confidence",
    "judge_signals",
    "judge_evidence_chars",
    "judge_model",
    "judge_rubric_version",
    "judge_judged_at",
)


def _take_late_judgment(item: dict[str, Any], row: dict[str, Any]) -> bool:
    """Give a card admitted while unjudged the judgment its story has since gained. True when it did.

    The admission decision does not change. The judge score feeds the reader
    score and the Brief's judge floor, so a card must have it before it is
    stamped (``stamp_reader_fields``).
    """
    if item.get("judge_score") is not None or row.get("judge_score") is None:
        return False
    for field in JUDGMENT_FIELDS:
        if row.get(field) not in EMPTY:
            item[field] = row[field]
    item.pop("judge_error", None)
    return True


def _within_six_hours(items: Iterable[dict[str, Any]], source: str, ts: datetime, *, bound_only: bool) -> int:
    """Same-source admissions within six hours of this candidate's arrival.

    Symmetric on purpose: a candidate can be considered after a later one on
    the same day (global utility order), and the cap must still hold.
    ``bound_only`` leaves out the cards the guard does not count.
    """
    window = timedelta(hours=6)
    count = 0
    for item in items:
        if str(item.get("source") or "") != source:
            continue
        if bound_only and quota_job(item) in FLOOD_EXEMPT_JOBS:
            continue
        at = parse_ts(item.get("admitted_at"))
        if at is not None and abs(at - ts) < window:
            count += 1
    return count


def _quota_reason(
    row: dict[str, Any],
    job: str,
    admitted_at: datetime,
    existing: dict[str, dict[str, Any]],
    new_items: dict[str, dict[str, Any]],
    config: dict[str, Any],
    prior_items: list[dict[str, Any]] | None = None,
) -> tuple[str | None, list[str]]:
    """(the quota that holds the row or None, the guards that let it pass only because of its job).

    The second value names ``source_quota`` or ``role_quota`` when a changed
    or proven row met a guard that the count-everything rule would have
    closed.
    """
    quotas = config.get("quotas") or {}
    source = str(row.get("source") or "")
    role = str(row.get("source_role") or "default")
    exempt = job in FLOOD_EXEMPT_JOBS
    passed: list[str] = []
    today = list(existing.values()) + list(new_items.values())

    per_source = int(quotas.get("per_source_per_6h", 0) or 0)
    if per_source > 0:
        all_items = today + list(prior_items or [])
        if _within_six_hours(all_items, source, admitted_at, bound_only=not exempt) >= per_source:
            if not exempt:
                return "source_quota", []
            passed.append("source_quota")

    if is_opinion(row):
        opinion_cap = int((config.get("opinion") or {}).get("per_day", 0) or 0)
        if opinion_cap > 0 and sum(1 for item in today if is_opinion(item)) >= opinion_cap:
            return "opinion_quota", []
        return None, passed

    stories = [item for item in today if not is_opinion(item)]
    roles = quotas.get("roles") or {}
    role_cap = int(roles.get(role, roles.get("default", 0)) or 0)
    if role_cap > 0:
        in_role = [item for item in stories if str(item.get("source_role") or "") == role]
        if exempt:
            if len(in_role) >= role_cap:
                passed.append("role_quota")
        elif sum(1 for item in in_role if quota_job(item) not in FLOOD_EXEMPT_JOBS) >= role_cap:
            return "role_quota", []
    global_cap = int(quotas.get("global_per_day", 0) or 0)
    if global_cap > 0 and len(stories) >= global_cap:
        return "global_quota", []
    return None, passed


def _admit(
    rows: dict[str, dict[str, Any]],
    existing: dict[str, dict[str, Any]],
    run_at: str,
    config: dict[str, Any],
    editorial_cfg: dict[str, Any],
    display: dict[str, dict[str, Any]],
    prior_stories: dict[str, str] | None = None,
    prior_items: list[dict[str, Any]] | None = None,
    admission_time_mode: str = "run",
    sightings: dict[str, str] | None = None,
    reader_cfg: dict[str, Any] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    sightings = sightings or {}
    diag: dict[str, Any] = {
        "candidates": len(rows),
        "stories": 0,
        "keeps": 0,
        "reviews": 0,
        "unjudged": 0,
        "releases": 0,
        "off_topic": 0,
        "rejected_gate": Counter(),
        "rejected_quota": Counter(),
        "prior_story": 0,
        "stale_story": 0,
        "duplicate_url": 0,
        **{key: 0 for key in EXEMPTED_DIAG_KEYS},
        "rejected_quota_jobs": Counter(),
    }
    # One card per story. The pool is keyed by URL, so two outlets reporting
    # the same event can still be two rows with one story_key; keep the best
    # candidate as the representative and roll the other into also_covered.
    best: dict[str, tuple[float, datetime, str, dict[str, Any], str, dict[str, Any]]] = {}
    for key, row in rows.items():
        verdict = str(row.get("judge_verdict") or "")
        if verdict == "keep":
            diag["keeps"] += 1
        elif verdict == "review":
            diag["reviews"] += 1
        elif verdict == "unjudged" or row.get("judge_score") is None:
            diag["unjudged"] += 1
        if deck_select.is_release(row):
            diag["releases"] += 1
        if str(row.get("judge_category") or "") in {str(v) for v in (config.get("exclude_categories") or [])}:
            diag["off_topic"] += 1

        first_seen = parse_ts(row.get("first_seen_run")) or parse_ts(run_at)
        if first_seen is None:
            first_seen = parse_ts(run_at) or datetime.now(timezone.utc)
        reason = gate_reason(row, config)
        if reason:
            diag["rejected_gate"][reason] += 1
            continue
        sid = story_id(row)
        if not sid:
            continue
        seen = _first_sighting(sightings, sid, row.get("url")) or first_seen
        total, basis, reader = admission_score(row, config, reader_cfg, seen, _source_role(row, editorial_cfg))
        prev = best.get(sid)
        if prev is None or (-total, first_seen, key) < (-prev[0], prev[1], prev[2]):
            coverage = _merge_coverage(row.get("also_covered"), prev[3].get("also_covered") if prev else [])
            if prev is not None:
                coverage = _merge_coverage(coverage, [{
                    "source": prev[3].get("source"),
                    "url": prev[3].get("url"),
                    "title": prev[3].get("title"),
                }])
            row = {**row, "also_covered": coverage}
            best[sid] = (total, first_seen, key, row, basis, reader)
        else:
            coverage = _merge_coverage(prev[3].get("also_covered"), row.get("also_covered"))
            coverage = _merge_coverage(coverage, [{
                "source": row.get("source"),
                "url": row.get("url"),
                "title": row.get("title"),
            }])
            prev[3]["also_covered"] = coverage
    diag["stories"] = len(best)

    scored = sorted(best.values(), key=lambda pair: (-pair[0], pair[1], pair[2]))
    new_items: dict[str, dict[str, Any]] = {}
    prior_stories = prior_stories or {}
    run_time = parse_ts(run_at)
    use_first_seen = str(admission_time_mode) == "first_seen"
    # A cluster's story_key can change when a later outlet joins it, which
    # would hand an already-admitted article a second card under the new key.
    carded_urls = {
        normalize_url(item.get("url"))
        for item in list(existing.values()) + list(prior_items or [])
        if isinstance(item, dict)
    }
    carded_urls.discard("")
    admission_cfg = config.get("admission") or {}
    max_wait = float(admission_cfg.get("max_hours_since_first_sighting", 0) or 0)
    for utility, first_seen, key, row, basis, reader in scored:
        sid = story_id(row)
        if sid in existing:
            continue
        # One card per story: a story already in a retained ledger is not
        # admitted again. Comparing against a 24-hour age let it back in on
        # the first build after its window ended, every day.
        if sid in prior_stories:
            diag["prior_story"] += 1
            continue
        if normalize_url(row.get("url")) in carded_urls:
            diag["duplicate_url"] += 1
            continue
        role = _source_role(row, editorial_cfg)
        row_for_quota = {**row, "source_role": role}
        # A story admitted late in the day gets a full 24-hour window from the
        # moment it entered the ledger, not from its first pool sighting. The
        # backfill intentionally uses first_seen to reconstruct a past day.
        admitted_time = first_seen if use_first_seen or run_time is None else run_time
        # A story is news once. The pool keeps a row for as long as its slot's
        # freshness window allows (up to ten days), longer than the ledgers
        # the prior_story guard can read, so the bound is on the pool's own
        # first sighting of the story or of its article.
        origin = _first_sighting(sightings, sid, row.get("url"))
        if max_wait > 0 and origin is not None and admitted_time - origin >= timedelta(hours=max_wait):
            diag["stale_story"] += 1
            continue
        job = quota_job({**row, "reader": reader.get("reader")})
        reason, passed = _quota_reason(
            row_for_quota,
            job,
            admitted_time,
            existing,
            new_items,
            config,
            prior_items=prior_items,
        )
        if reason:
            diag["rejected_quota"][reason] += 1
            diag["rejected_quota_jobs"][f"{reason}:{job}"] += 1
            continue
        item = _render_item(
            row_for_quota,
            display.get(normalize_url(row.get("url")), {}),
            utility=utility,
            basis=basis,
            reader=reader,
            admitted_at=admitted_time.isoformat(),
            rank=len(existing) + len(new_items) + 1,
            editorial_cfg=editorial_cfg,
        )
        if not item.get("story_key"):
            continue
        new_items[sid] = item
        carded_urls.add(normalize_url(item.get("url")))
        for guard in passed:
            diag[f"{guard}_exempted"] += 1

    diag["rejected_gate"] = dict(diag["rejected_gate"])
    diag["rejected_quota"] = dict(diag["rejected_quota"])
    diag["rejected_quota_jobs"] = dict(sorted(diag["rejected_quota_jobs"].items()))
    diag["admitted"] = len(new_items)
    diag["role_counts"] = dict(Counter(str(item.get("source_role") or "default") for item in new_items.values()))
    return new_items, diag


def prior_ledger_days(day: str, config: dict[str, Any]) -> list[str]:
    """The earlier days whose ledgers guard ``day`` against a second card, newest first."""
    lookback = max(2, int(config.get("retention_days", 3) or 3))
    day_date = date.fromisoformat(day)
    return [(day_date - timedelta(days=offset)).isoformat() for offset in range(1, lookback + 1)]


def admit_run(
    pool_rows: dict[str, dict[str, Any]],
    existing: dict[str, dict[str, Any]],
    prior_ledgers: list[dict[str, dict[str, Any]]],
    run_at: str,
    config: dict[str, Any],
    editorial_cfg: dict[str, Any],
    display: dict[str, dict[str, Any]],
    sightings: dict[str, str],
    *,
    admission_time_mode: str = "run",
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any], int]:
    """One build's ledger step, with no file access.

    Refreshes the day's admitted cards (``existing``, in place) from the pool,
    then admits new stories. ``prior_ledgers`` holds the ``items`` of the
    ``prior_ledger_days`` ledgers. ``record_run`` wraps this with the file
    reads and the write; an offline replay calls it once per run of a day.
    Returns (all cards, cards admitted now, admission diagnostics, refreshed count).
    """
    reader_cfg = load_reader_config()
    prior_stories: dict[str, str] = {}
    prior_items: list[dict[str, Any]] = []
    for ledger in prior_ledgers:
        for pid, pitem in ledger.items():
            if not isinstance(pitem, dict):
                continue
            prior_items.append(pitem)
            admitted = str(pitem.get("admitted_at") or "")
            if admitted and admitted > prior_stories.get(pid, ""):
                prior_stories[pid] = admitted
    updated = 0
    pool_by_story: dict[str, list[dict[str, Any]]] = {}
    for row in pool_rows.values():
        sid = story_id(row)
        if sid:
            pool_by_story.setdefault(sid, []).append(row)
    for key, item in list(existing.items()):
        for row in pool_by_story.get(key, []):
            if _update_item(item, row, display.get(normalize_url(row.get("url")), {})):
                updated += 1
    # After the refresh above, so a card judged late is scored with its judge
    # score. Before admission, so a card that just became changed or proven
    # no longer counts against its source or role.
    updated += stamp_reader_fields(existing, pool_rows, sightings, reader_cfg)

    new_items, admit_diag = _admit(
        pool_rows,
        existing,
        run_at,
        config,
        editorial_cfg,
        display,
        prior_stories=prior_stories,
        prior_items=prior_items,
        admission_time_mode=admission_time_mode,
        sightings=sightings,
        reader_cfg=reader_cfg,
    )
    return {**existing, **new_items}, new_items, admit_diag, updated


def stamp_previous_day(
    day: str,
    pool_rows: dict[str, dict[str, Any]],
    sightings: dict[str, str],
    *,
    brief_dir: Path | None = None,
) -> int:
    """Give yesterday's cards the judgment and the labels that reached the pool after midnight.

    A card admitted late in the day is served for 24 hours from yesterday's
    file, which the day's own run no longer touches. The judgment comes first,
    as in a same-day run, so the card is scored with its judge score. Returns
    cards stamped, or cards that only took a judgment when none was stamped.
    """
    reader_cfg = load_reader_config()
    previous = (date.fromisoformat(day) - timedelta(days=1)).isoformat()

    def stamp(cards: list[dict[str, Any]]) -> int:
        judged = sum(_take_late_judgment(card, pool_rows.get(normalize_url(card.get("url"))) or {}) for card in cards)
        stamped = stamp_reader_fields({story_id(card): card for card in cards}, pool_rows, sightings, reader_cfg)
        return stamped or judged

    return edit_items(previous, stamp, brief_dir=brief_dir)


def edit_items(
    day: str,
    edit: Callable[[list[dict[str, Any]]], int],
    *,
    brief_dir: Path | None = None,
) -> int:
    """Let ``edit`` change the day's admitted cards in place; rewrite the file when it reports changes.

    Used for text that is written after admission (the Haiku summaries), which
    ``_update_item`` would not overwrite. Returns ``edit``'s count, 0 when the
    day has no ledger. Admission, ranks, and diagnostics are left as they are.
    """
    path = (brief_dir or BRIEF_DIR) / f"{day}.json"
    payload = _read(path, {})
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, dict) or not items:
        return 0
    changed = edit([item for item in items.values() if isinstance(item, dict)])
    if changed:
        _atomic_write(path, payload)
    return changed


def record_run(
    candidates: list[dict[str, Any]] | None = None,
    edition: list[dict[str, Any]] | None = None,
    run_at: str | None = None,
    *,
    brief_dir: Path | None = None,
    pool_dir: Path | None = None,
    config_path: Path | None = None,
    rebuild: bool = False,
    admission_time_mode: str = "run",
) -> dict[str, Any]:
    """Append this build's candidates to the day's Brief ledger.

    Never raises; the feed build must not fail on ledger bookkeeping.
    """
    diag: dict[str, Any] = {"written": False}
    try:
        config = load_config(config_path)
        if not config.get("enabled", True):
            diag["reason"] = "disabled"
            return diag
        stamp = run_at or datetime.now(timezone.utc).isoformat()
        day = (utc_day(stamp) or datetime.now(timezone.utc).date()).isoformat()
        directory = brief_dir or BRIEF_DIR
        path = directory / f"{day}.json"

        pool_rows = judged_pool.load_pool_days([day], pool_dir=pool_dir)
        if not pool_rows and (candidates or edition):
            seed: dict[str, Any] = {}
            judged_pool.merge_run(seed, candidates or [], edition or [], stamp)
            pool_rows = seed.get("items") or {}
        # Safety net: if the pool write failed or was skipped, the current
        # build's candidates must still reach the admission gate.
        for item in list(candidates or []) + list(edition or []):
            if not isinstance(item, dict):
                continue
            key = normalize_url(item.get("url"))
            if not key:
                continue
            row = judged_pool._row_from_item(item)
            pool_rows[key] = judged_pool.merge_rows(pool_rows.get(key, {}), row)
        if not pool_rows:
            diag["reason"] = "empty"
            return diag

        display = load_display(day)
        for item in list(candidates or []) + list(edition or []):
            if not isinstance(item, dict):
                continue
            key = normalize_url(item.get("url"))
            if key:
                display[key] = _merge_display(display.get(key, {}), _display_row(item))

        existing_payload = {} if rebuild else _read(path, {})
        existing = dict(existing_payload.get("items") or {})
        sightings = first_sightings(day, config, pool_dir=pool_dir)
        if not rebuild:
            diag["stamped_previous_day"] = stamp_previous_day(day, pool_rows, sightings, brief_dir=directory)
        items, new_items, admit_diag, updated = admit_run(
            pool_rows,
            existing,
            [
                _read(directory / f"{prior_day}.json", {}).get("items") or {}
                for prior_day in prior_ledger_days(day, config)
            ],
            stamp,
            config,
            editorial.load_config(),
            display,
            sightings,
            admission_time_mode=admission_time_mode,
        )
        previous_diag = existing_payload.get("diagnostics") or {}
        for key in EXEMPTED_DIAG_KEYS:
            admit_diag[key] += int(previous_diag.get(key) or 0)
        diag_changed = any(
            admit_diag.get(key) != previous_diag.get(key)
            for key in STABLE_DIAG_KEYS
        )
        changed = bool(new_items) or updated > 0 or diag_changed
        diag.update(admit_diag)
        diag.update(
            {
                "written": changed,
                "path": str(path),
                "items": len(items),
                "new": len(new_items),
                "updated": updated,
                "run_candidates": len(candidates or []),
            }
        )
        if not changed:
            diag["reason"] = "no_change"
            return diag

        payload = {
            "schema_version": SCHEMA_VERSION,
            "date": day,
            "timezone": "UTC",
            "updated_at": stamp,
            "items": items,
            "diagnostics": {key: value for key, value in diag.items() if key not in {"path"}},
        }
        _atomic_write(path, payload)
        return diag
    except Exception as exc:  # the feed build must never fail on this
        diag["reason"] = f"error:{exc}"
        return diag


def backfill(
    days: int = 3,
    *,
    brief_dir: Path | None = None,
    pool_dir: Path | None = None,
    config_path: Path | None = None,
    force: bool = False,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """Rebuild ledgers for the last ``days`` UTC days from committed pools.

    Days with an existing ledger are skipped unless ``force`` is set, so the
    normal append-only writer is never rewound by a routine backfill.
    """
    directory = brief_dir or BRIEF_DIR
    end = today or datetime.now(timezone.utc).date()
    out: list[dict[str, Any]] = []
    for offset in range(max(1, days) - 1, -1, -1):
        day = (end - timedelta(days=offset)).isoformat()
        path = directory / f"{day}.json"
        if path.exists() and not force:
            out.append({"date": day, "skipped": True, "reason": "exists"})
            continue
        if path.exists():
            path.unlink()
        pool = _read((pool_dir or POOL_DIR) / f"{day}.json", {})
        run_at = pool.get("updated_at") or datetime.combine(
            date.fromisoformat(day), time(23, 59, 59), tzinfo=timezone.utc
        ).isoformat()
        diag = record_run(
            None,
            None,
            run_at=run_at,
            brief_dir=directory,
            pool_dir=pool_dir,
            config_path=config_path,
            rebuild=True,
            admission_time_mode="first_seen",
        )
        out.append({"date": day, **diag})
    return out


def prune(days: int | None = None, *, brief_dir: Path | None = None, today: date | None = None) -> dict[str, int]:
    directory = brief_dir or BRIEF_DIR
    if days is None:
        days = int(load_config().get("retention_days", 3) or 3)
    end = today or datetime.now(timezone.utc).date()
    cutoff = end - timedelta(days=max(0, days))
    deleted = kept = 0
    if days <= 0 or not directory.is_dir():
        return {"deleted": 0, "kept": 0}
    for path in sorted(directory.glob("*.json")):
        try:
            stamp = date.fromisoformat(path.stem)
        except ValueError:
            continue
        if stamp < cutoff:
            path.unlink()
            deleted += 1
        else:
            kept += 1
    return {"deleted": deleted, "kept": kept}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the served Brief admission ledger.")
    sub = parser.add_subparsers(dest="command")
    back = sub.add_parser("backfill", help="Rebuild recent ledgers from data/quality/pool.")
    back.add_argument("--days", type=int, default=3)
    back.add_argument("--force", action="store_true")
    pr = sub.add_parser("prune", help="Delete ledgers older than the retention window.")
    pr.add_argument("--days", type=int, default=None, help="Defaults to config/brief.yaml retention_days.")
    show = sub.add_parser("show", help="Print one day's ledger diagnostics.")
    show.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    args = parser.parse_args()

    if args.command == "backfill":
        for row in backfill(days=args.days, force=args.force):
            print(json.dumps(row, ensure_ascii=False, sort_keys=True))
    elif args.command == "prune":
        print(json.dumps(prune(days=args.days), sort_keys=True))
    elif args.command == "show":
        path = BRIEF_DIR / f"{args.date}.json"
        data = _read(path, {})
        print(json.dumps({
            "date": args.date,
            "exists": bool(data),
            "items": len((data.get("items") or {})),
            "updated_at": data.get("updated_at"),
            "diagnostics": data.get("diagnostics"),
        }, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
