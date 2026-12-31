from __future__ import annotations

import json
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import home_section_metrics
import home_sections
import topic_links

ROOT = Path(__file__).resolve().parents[1]


def parse_ts(v: str | None) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except Exception:
        return None


def load_json(path: Path, fallback: Any):
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            row = json.loads(ln)
            if isinstance(row, dict):
                out.append(row)
        except Exception:
            continue
    return out


def recent_count(index_rows: list[dict[str, Any]], hours: int = 24) -> int:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    c = 0
    for r in index_rows:
        d = parse_ts(r.get("run_at"))
        if d and d >= cutoff:
            c += 1
    return c


def latest_row(index_rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not index_rows:
        return None
    rows = sorted(index_rows, key=lambda x: str(x.get("run_at") or ""), reverse=True)
    return rows[0]


def brief_ledger_summary(brief_dir: Path) -> dict[str, Any] | None:
    """Latest served-Brief ledger snapshot for the daily ops line."""
    if not brief_dir.is_dir():
        return None
    files = sorted(
        path for path in brief_dir.glob("*.json")
        if len(path.stem) == 10 and path.stem[4] == "-" and path.stem[7] == "-"
    )
    if not files:
        return None
    latest = files[-1]
    data = load_json(latest, {})
    if not isinstance(data, dict):
        return None
    rows = data.get("items") or {}
    if isinstance(rows, dict):
        rows = rows.values()
    items = [row for row in rows if isinstance(row, dict)]
    diagnostics = data.get("diagnostics") or {}
    roles = Counter(str(item.get("source_role") or "default") for item in items)
    sources = Counter(str(item.get("source") or "unknown") for item in items)
    return {
        "date": data.get("date") or latest.stem,
        "updated_at": data.get("updated_at"),
        "items": len(items),
        "rejected_gate": diagnostics.get("rejected_gate") or {},
        "rejected_quota": diagnostics.get("rejected_quota") or {},
        "prior_story": int(diagnostics.get("prior_story") or 0),
        "role_counts": dict(sorted(roles.items(), key=lambda kv: (-kv[1], kv[0]))),
        "top_sources": dict(sources.most_common(5)),
    }


def home_sections_summary(
    history_path: Path,
    config_path: Path,
    today: date,
) -> dict[str, Any] | None:
    """Latest completed week of home section reach, plus the review once due."""
    weeks = sorted(
        home_section_metrics.load_history(history_path).values(),
        key=lambda r: str(r["week_start"]),
    )
    if not weeks:
        return None
    latest = weeks[-1]
    release, review_after = home_section_metrics.load_config(config_path)
    review = home_section_metrics.review_sections(weeks, release, today)
    due = review is not None and review["full_weeks"] >= review_after
    return {
        "week_start": latest["week_start"],
        "sections": {
            section: {
                field: (latest["sections"].get(section) or {}).get(field, 0)
                for field in ("view_readers", "click_readers", "collapses")
            }
            for section in home_section_metrics.SECTIONS
        },
        "release_date": release.isoformat() if release else None,
        "full_weeks": review["full_weeks"] if review else None,
        "review_after_weeks": review_after,
        "seen_never_clicked": [
            s for s, status in review["sections"].items()
            if status == home_section_metrics.SEEN_NEVER_CLICKED
        ] if due else None,
    }


def ingest_statuses_last_24h(rows: list[dict[str, Any]]) -> dict[str, int]:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=24)
    out: dict[str, int] = {}
    for r in rows:
        d = parse_ts(r.get("ts"))
        if not d or d < cutoff:
            continue
        st = str(r.get("status") or "unknown")
        out[st] = out.get(st, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: kv[0]))


def home_sections_log_fields(block: dict[str, Any] | None) -> str:
    if not block:
        return ""
    sections = block["sections"]

    def per_section(field: str) -> str:
        return ",".join(f"{s}:{counts[field]}" for s, counts in sections.items())

    flagged = block["seen_never_clicked"]
    return (
        f" home_sections_week={block['week_start']}"
        f" home_sections_views={per_section('view_readers')}"
        f" home_sections_click_readers={per_section('click_readers')}"
        f" home_sections_collapses={per_section('collapses')}"
        f" home_sections_full_weeks={block['full_weeks']}"
        f" home_sections_seen_never_clicked={(','.join(flagged) or 'none') if flagged is not None else None}"
    )


def topic_links_log_fields(block: dict[str, Any]) -> str:
    return (
        f" topic_links_cards={block['cards']}"
        f" topic_links_concepts={block['concepts']}"
        f" topic_links_unlinked={','.join(block['unlinked']) or 'none'}"
        f" topics_without_links={','.join(block['topics_without_links']) or 'none'}"
        f" patterns_to_recheck={block['patterns_to_recheck']}"
    )


def main() -> None:
    processed_idx = load_json(ROOT / "data" / "processed" / "runs_index.json", [])
    ingest_rows = load_jsonl(ROOT / "data" / "health" / "ingest_runs.jsonl")

    latest_processed = latest_row(processed_idx if isinstance(processed_idx, list) else [])
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    classified = load_json(ROOT / "data" / "quality" / "classified" / f"{today}.json", None)
    judge_verdicts: dict[str, int] = {}
    judge_categories: dict[str, int] = {}
    if isinstance(classified, dict):
        for item in classified.get("items") or []:
            if not isinstance(item, dict):
                continue
            verdict = str(item.get("judge_verdict") or "unknown")
            judge_verdicts[verdict] = judge_verdicts.get(verdict, 0) + 1
            category = str(item.get("judge_category") or "unknown")
            judge_categories[category] = judge_categories.get(category, 0) + 1

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "processed_runs_24h": recent_count(processed_idx if isinstance(processed_idx, list) else [], 24),
        "latest_processed_run_at": latest_processed.get("run_at") if latest_processed else None,
        "latest_processed_item_count": latest_processed.get("item_count") if latest_processed else None,
        "judge_verdicts_today": dict(sorted(judge_verdicts.items())),
        "judge_categories_today": dict(sorted(judge_categories.items(), key=lambda kv: -kv[1])),
        "ingest_status_counts_24h": ingest_statuses_last_24h(ingest_rows),
    }

    summary["brief_ledger"] = brief_ledger_summary(ROOT / "data" / "brief")

    north_star = load_json(ROOT / "data" / "metrics" / "weekly_returning_readers.json", None)
    if isinstance(north_star, dict) and north_star.get("weeks"):
        latest_week = sorted(north_star["weeks"], key=lambda r: str(r.get("week_start")))[-1]
        summary["north_star_weekly_returning_readers"] = latest_week
    else:
        summary["north_star_weekly_returning_readers"] = None

    summary["home_sections"] = home_sections_summary(
        home_section_metrics.HISTORY_PATH,
        home_section_metrics.CONFIG_PATH,
        datetime.now(timezone.utc).date(),
    )

    summary["topic_links"] = topic_links.coverage(ROOT / "data")
    summary["home_problems_missing"] = home_sections.missing_problems(ROOT / "data")

    tune = load_json(ROOT / "data" / "feedback" / "source_adjustments.json", None)
    if isinstance(tune, dict):
        adjustments = tune.get("adjustments") or {}
        top = sorted(adjustments.items(), key=lambda kv: -abs(kv[1]))[:5]
        summary["source_tuning"] = {
            "generated_at": tune.get("generated_at"),
            "adjusted_sources": len(adjustments),
            "top_adjustments": dict(top),
        }
    else:
        summary["source_tuning"] = None

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    ns = summary["north_star_weekly_returning_readers"]
    brief = summary.get("brief_ledger") or {}
    print(
        "ops_summary "
        f"processed_24h={summary['processed_runs_24h']} "
        f"latest_processed_items={summary['latest_processed_item_count']} "
        f"judge_judged={sum(judge_verdicts.values())} "
        f"judge_dropped={judge_verdicts.get('drop', 0)} "
        f"brief_date={brief.get('date')} "
        f"brief_items={brief.get('items')} "
        f"brief_gate={brief.get('rejected_gate')} "
        f"brief_quota={brief.get('rejected_quota')} "
        f"weekly_readers={ns['total_readers'] if ns else None} "
        f"weekly_returning_readers={ns['returning_readers'] if ns else None} "
        f"weekly_returning_rate={ns['returning_rate'] if ns else None} "
        f"weekly_single_page_readers={ns.get('single_page_readers') if ns else None}"
        + home_sections_log_fields(summary["home_sections"])
        + topic_links_log_fields(summary["topic_links"])
        + f" home_problems_missing={','.join(summary['home_problems_missing']) or 'none'}"
    )


if __name__ == "__main__":
    main()
