#!/usr/bin/env python3
"""Weekly reach of the home page's sections, and the retirement review.

After the Brief the home page shows one section, `problems` ("What are you
trying to fix?"). Until 2026-12 it showed the seven in RETIRED; their counts
stay in the history and leave the review. The owner's rule: once
`review_after_weeks` full weeks have passed since `release_date`
(config/home_section_metrics.yaml), a section that readers saw and never
clicked loses its home slot. With a few dozen returning readers the rule is
"seen and never clicked", not a click rate. The owner decides; this module
only reports.

Events (sent by the home page through web/posthog-client.js):
  home_section_view      {section}  half on screen for 1s, once per reader per UTC day
  home_section_click     {section, id, position}  id is the problem, or "all"
Sent for the retired sections only:
  home_section_collapse  {section, collapsed}  by hand only
  home_index_click       {section}  the rail's "Also new" index line

Per completed ISO week and per section in SECTIONS and RETIRED, a row holds:
  view_readers   readers with a home_section_view
  click_readers  readers with a home_section_click
  clicks         home_section_click events
  collapses      home_section_collapse events with collapsed=true (reopens are not counted)
  index_clicks   home_index_click events
`clicked` in the review means a home_section_click; an index click is a
click on the rail, not on the section's slot, so it never saves a section.
Events whose `section` is in neither are dropped.

A reader is the north-star reader (pipeline/north_star_metric.py,
docs/status/north-star-metric.md): a `distinct_id` with at least
`MIN_PAGEVIEWS_PER_WEEK` pageviews in the same week. The pageview floor
applies here too because a JS-rendering crawler runs a real browser with a
viewport: it can hold a section on screen for a second and send
home_section_view under a fresh id, which would turn every section into
"seen". Section events from ids under the floor are left out of every count
and recorded as `non_reader_events`, so a crawler wave stays visible.

data/metrics/home_sections.json keeps one row per completed week. A sync
recomputes the last WEEKS_LOOKBACK completed weeks and replaces those rows;
older rows stay. The in-progress week is never written.

Commands:
  sync     pull section and pageview events from PostHog and recompute recent weeks
  summary  print the tracked history and, after release, the review

sync reads POSTHOG_PERSONAL_API_KEY, POSTHOG_PROJECT_ID and optional
POSTHOG_API_HOST (default https://us.posthog.com) and no-ops without them.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

import north_star_metric as nsm

ROOT = Path(__file__).resolve().parents[1]
HISTORY_PATH = ROOT / "data" / "metrics" / "home_sections.json"
CONFIG_PATH = ROOT / "config" / "home_section_metrics.yaml"

SECTIONS = ("problems",)
RETIRED = ("storylines", "radar", "weekly", "playbook", "map", "foundations", "community")
COUNTED = SECTIONS + RETIRED

VIEW = "home_section_view"
CLICK = "home_section_click"
COLLAPSE = "home_section_collapse"
INDEX_CLICK = "home_index_click"
SECTION_EVENTS = (VIEW, CLICK, COLLAPSE, INDEX_CLICK)
PAGEVIEW_EVENTS = ("$pageview", "page_view")

COUNTS = ("view_readers", "click_readers", "clicks", "collapses", "index_clicks")

CLICKED = "clicked"
SEEN_NEVER_CLICKED = "seen_never_clicked"
NOT_SEEN = "not_seen"

WEEKS_LOOKBACK = 4
SYNC_LIMIT = 200000

READER_DEFINITION = nsm.READER_DEFINITION


def _is_true(value) -> bool:
    return value is True or str(value).strip().lower() in ("true", "1")


def rollup_weeks(
    rows: list[tuple],
    min_pageviews: int = nsm.MIN_PAGEVIEWS_PER_WEEK,
) -> dict[str, dict]:
    """Per-week section rows from (week_start, distinct_id, event, section, collapsed, count).

    A week gets a row when it has at least one section event with a known
    section, from a reader or not, so weeks before the release stay absent.
    """
    pageviews: dict[tuple[str, str], int] = {}
    section_rows = []
    for week_start, distinct_id, event, section, collapsed, count in rows:
        if not week_start or not distinct_id:
            continue
        week = str(week_start)[:10]
        key = (week, str(distinct_id))
        if event in PAGEVIEW_EVENTS:
            pageviews[key] = pageviews.get(key, 0) + nsm._as_count(count)
        elif event in SECTION_EVENTS and section in COUNTED:
            section_rows.append((key, event, section, collapsed, nsm._as_count(count)))

    weeks: dict[str, dict] = {}
    viewers: dict[tuple[str, str], set[str]] = {}
    clickers: dict[tuple[str, str], set[str]] = {}
    for (week, reader), event, section, collapsed, count in section_rows:
        row = weeks.setdefault(
            week,
            {
                "week_start": week,
                "non_reader_events": 0,
                "sections": {s: dict.fromkeys(COUNTS, 0) for s in COUNTED},
            },
        )
        if pageviews.get((week, reader), 0) < min_pageviews:
            row["non_reader_events"] += count
            continue
        counts = row["sections"][section]
        if event == VIEW:
            viewers.setdefault((week, section), set()).add(reader)
        elif event == CLICK:
            clickers.setdefault((week, section), set()).add(reader)
            counts["clicks"] += count
        elif event == COLLAPSE and _is_true(collapsed):
            counts["collapses"] += count
        elif event == INDEX_CLICK:
            counts["index_clicks"] += count

    for (week, section), ids in viewers.items():
        weeks[week]["sections"][section]["view_readers"] = len(ids)
    for (week, section), ids in clickers.items():
        weeks[week]["sections"][section]["click_readers"] = len(ids)
    return weeks


def full_weeks_since(release: date, today: date) -> int:
    """Full weeks between `release` and the end of the last completed ISO week.

    Counted to this week's Monday, not to today, because the history only
    holds completed weeks: the review never judges days the file lacks.
    """
    covered_until = today - timedelta(days=today.weekday())
    return max(0, (covered_until - release).days // 7)


def review_sections(weeks: list[dict], release: date | None, today: date) -> dict | None:
    """Each section's status over the weeks since `release`, or None before release.

    Returns {"full_weeks": int, "sections": {section: clicked|seen_never_clicked|not_seen}}.
    The week that contains `release` counts: no section event predates it.
    """
    if release is None:
        return None
    first_week = (release - timedelta(days=release.weekday())).isoformat()
    viewed: set[str] = set()
    clicked: set[str] = set()
    for row in weeks:
        if str(row.get("week_start", ""))[:10] < first_week:
            continue
        for section, counts in (row.get("sections") or {}).items():
            if counts.get("click_readers"):
                clicked.add(section)
            if counts.get("view_readers"):
                viewed.add(section)
    statuses = {
        s: CLICKED if s in clicked else SEEN_NEVER_CLICKED if s in viewed else NOT_SEEN
        for s in SECTIONS
    }
    return {"full_weeks": full_weeks_since(release, today), "sections": statuses}


def load_config(path: Path) -> tuple[date | None, int]:
    """(release_date, review_after_weeks). A malformed release_date raises."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
    data = data or {}
    raw = data.get("release_date")
    if raw is None or isinstance(raw, date):
        release = raw
    else:
        release = date.fromisoformat(str(raw))
    return release, int(data.get("review_after_weeks", 3))


def load_history(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        rows = json.loads(path.read_text(encoding="utf-8")).get("weeks") or []
    except (json.JSONDecodeError, OSError):
        return {}
    return {str(r["week_start"]): r for r in rows if isinstance(r, dict) and r.get("week_start")}


def save_history(by_week: dict[str, dict], path: Path) -> None:
    payload = {
        "generated_at": nsm.utc_now().isoformat(),
        "reader_definition": READER_DEFINITION,
        "sections": list(SECTIONS),
        "weeks": sorted(by_week.values(), key=lambda r: str(r["week_start"])),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def merge_sync(
    history: dict[str, dict],
    computed: dict[str, dict],
    window_start: str,
    current_week: str,
) -> dict[str, dict]:
    """History after a sync that recomputed the weeks in [window_start, current_week).

    A week inside the window that the sync found no events for loses its old
    row instead of keeping stale counts.
    """
    kept = {w: r for w, r in history.items() if not (window_start <= w < current_week)}
    kept.update({w: r for w, r in computed.items() if window_start <= w < current_week})
    return kept


def build_query(since: datetime) -> str:
    events = ", ".join(f"'{e}'" for e in SECTION_EVENTS + PAGEVIEW_EVENTS)
    return (
        "SELECT toStartOfWeek(timestamp, 1) AS week_start, distinct_id, event, "
        "properties.section AS section, properties.collapsed AS collapsed, count() AS n "
        "FROM events "
        f"WHERE event IN ({events}) "
        f"AND timestamp >= toDateTime('{since.strftime('%Y-%m-%d %H:%M:%S')}') "
        "GROUP BY week_start, distinct_id, event, section, collapsed "
        f"ORDER BY week_start LIMIT {SYNC_LIMIT}"
    )


def fetch_rows(host: str, project_id: str, api_key: str, hogql: str) -> list[tuple]:
    import requests

    resp = requests.post(
        f"{host}/api/projects/{project_id}/query",
        headers={"Authorization": f"Bearer {api_key}"},
        json={"query": {"kind": "HogQLQuery", "query": hogql}},
        timeout=60,
    )
    resp.raise_for_status()
    return [tuple(r[:6]) for r in resp.json().get("results") or [] if len(r) >= 6]


def _section_counts(row: dict, field: str) -> str:
    sections = row.get("sections") or {}
    return ",".join(f"{s}:{(sections.get(s) or {}).get(field, 0)}" for s in SECTIONS)


def cmd_sync(args: argparse.Namespace) -> int:
    api_key = os.environ.get("POSTHOG_PERSONAL_API_KEY", "").strip()
    project_id = os.environ.get("POSTHOG_PROJECT_ID", "").strip()
    host = (os.environ.get("POSTHOG_API_HOST", "").strip() or "https://us.posthog.com").rstrip("/")
    if not api_key or not project_id:
        print("home_sections_sync_skipped reason=missing_credentials")
        return 0

    this_monday = nsm.monday_of(nsm.utc_now())
    since = this_monday - timedelta(weeks=WEEKS_LOOKBACK)
    rows = fetch_rows(host, project_id, api_key, build_query(since))
    history = merge_sync(
        load_history(HISTORY_PATH),
        rollup_weeks(rows),
        since.strftime("%Y-%m-%d"),
        this_monday.strftime("%Y-%m-%d"),
    )
    save_history(history, HISTORY_PATH)

    latest = history[max(history)] if history else None
    print(
        "home_sections_sync_done "
        f"rows={len(rows)} truncated={len(rows) >= SYNC_LIMIT} "
        f"weeks_tracked={len(history)} "
        f"latest_week={latest['week_start'] if latest else None} "
        f"latest_views={_section_counts(latest, 'view_readers') if latest else None} "
        f"latest_click_readers={_section_counts(latest, 'click_readers') if latest else None} "
        f"latest_non_reader_events={latest['non_reader_events'] if latest else None}"
    )
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    history = load_history(HISTORY_PATH)
    if not history:
        print("No home section history yet; run `sync` with PostHog credentials first.")
        return 0
    weeks = sorted(history.values(), key=lambda r: str(r["week_start"]))
    shown = weeks[-args.weeks:] if args.weeks else weeks

    print(f"{'week_start':<12} {'section':<12} " + " ".join(f"{c:>13}" for c in COUNTS))
    for row in shown:
        for section in SECTIONS:
            counts = row["sections"].get(section) or {}
            print(
                f"{row['week_start']:<12} {section:<12} "
                + " ".join(f"{counts.get(c, 0):>13}" for c in COUNTS)
            )

    release, review_after = load_config(CONFIG_PATH)
    review = review_sections(weeks, release, datetime.now(timezone.utc).date())
    if review is None:
        print("home_sections_review release_date=None")
        return 0
    flagged = [s for s, st in review["sections"].items() if st == SEEN_NEVER_CLICKED]
    print(
        "home_sections_review "
        f"release_date={release.isoformat()} full_weeks={review['full_weeks']} "
        f"review_after_weeks={review_after} due={review['full_weeks'] >= review_after} "
        f"seen_never_clicked={','.join(flagged) or None}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p_sync = sub.add_parser("sync", help="pull section events from PostHog and recompute recent weeks")
    p_sync.set_defaults(func=cmd_sync)

    p_summary = sub.add_parser("summary", help="print tracked weekly history and the review")
    p_summary.add_argument("--weeks", type=int, default=None, help="only show the last N weeks")
    p_summary.set_defaults(func=cmd_summary)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
