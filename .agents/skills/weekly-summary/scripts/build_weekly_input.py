"""Build the weekly recap *input bundle* for an agent to summarize.

Aggregates the unique articles that appeared in the feed over an ISO week and
writes them to ``data/weekly/input/<week>.json`` (+ ``input/latest.json``).

A Claude Code routine reads this bundle, summarizes/categorizes the articles,
and writes the published recap to ``data/weekly/<week>.json``.

Usage:
    python pipeline/build_weekly_input.py                 # ISO week containing today
    python pipeline/build_weekly_input.py --week 2026-W23
    python pipeline/build_weekly_input.py --end 2026-06-07 --days 7
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, time, timedelta, timezone

from weekly_common import (
    add_pool_articles,
    deck_selection,
    ROOT,
    WEEKLY_DIR,
    WEEKLY_INPUT_DIR,
    collect_week_articles,
    deck_category_hint,
    deck_quality_summary,
    fmt_range,
    iso_week_id,
    judge_category_hint,
    load_json,
    prepare_articles,
    previous_bundle_generated_at,
    rank_by_reader,
    recap_article_urls,
    week_bounds,
    write_json,
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--week", help="ISO week id, e.g. 2026-W23 (default: week containing --end/today)")
    ap.add_argument("--end", help="End date YYYY-MM-DD (used when --week is omitted)")
    ap.add_argument("--days", type=int, default=7, help="Lookback window in days when using --end (default 7)")
    ap.add_argument(
        "--types",
        default="news,release,research,paper",
        help="Comma-separated item types to include, or 'all' "
        "(default: news,release,research,paper). `news` admits first-party, "
        "practitioner, community and search sources whatever slot type the feed "
        "gave them; videos and aggregators stay out.",
    )
    ap.add_argument(
        "--keep-carryover",
        action="store_true",
        help="Keep articles still in the feed this week but published in an "
        "earlier week (default: drop them — only include articles published "
        "within the window).",
    )
    ap.add_argument(
        "--no-prior-dedup",
        action="store_true",
        help="Do not exclude articles already published in an earlier week's "
        "recap (default: exclude them to avoid cross-week duplicates).",
    )
    ap.add_argument(
        "--no-pool",
        action="store_true",
        help="Do not add judged keeps that never reached a feed edition "
        "(config/decks.yaml bundle.pool_additions; ON by default).",
    )
    ap.add_argument(
        "--no-traction",
        action="store_true",
        help="Do not read GitHub stars, Hugging Face upvotes or venue acceptance "
        "for the articles that need a vouch (ON by default; offline builds).",
    )
    ap.add_argument(
        "--selector",
        action="store_true",
        help="Also run the deck selector over the judged candidate pool and add "
        "its ranked shortlist and bench as `selection` (articles are unchanged).",
    )
    ap.add_argument(
        "--include-dropped",
        action="store_true",
        help="Keep items the Jev gate marked drop/off-topic (debugging only; "
        "release items are always exempt).",
    )
    args = ap.parse_args()

    types_raw = args.types.strip().lower()
    include_types = None if types_raw in ("", "all", "*") else {t.strip() for t in types_raw.split(",") if t.strip()}

    if args.week:
        week = args.week
        start_d, end_d = week_bounds(week)
    else:
        # Default mode: a 7-day trailing window ending today, not strictly
        # Monday-Sunday. Because the production routine always runs Friday
        # (before the weekend happens), this deliberately reaches back into
        # the previous week's Saturday/Sunday so those days' articles — which
        # the previous week's own run could never have captured — get swept
        # into this week's recap instead of being silently lost. They land
        # under this week's id rather than their own; that's an accepted
        # trade-off for not dropping a week's worth of weekend coverage.
        end_d = date.fromisoformat(args.end) if args.end else datetime.now(timezone.utc).date()
        week = iso_week_id(end_d)
        start_d = end_d - timedelta(days=args.days - 1)

    start_dt = datetime.combine(start_d, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end_d, time.max, tzinfo=timezone.utc)

    # #2: don't re-surface articles a prior week's recap already covered.
    exclude_urls = set() if args.no_prior_dedup else recap_article_urls(exclude_week=week)

    # Items first seen after the previous bundle was built, published up to
    # three days before this window, still belong to a recap.
    late_after = previous_bundle_generated_at(week)
    articles = collect_week_articles(
        start_dt,
        end_dt,
        require_published_in_window=not args.keep_carryover,  # #1
        exclude_urls=exclude_urls,
        include_dropped=args.include_dropped,
        late_after=late_after,
    )
    now = datetime.now(timezone.utc)
    articles, deck_filters = prepare_articles(articles, include_types, now)
    articles, pool_diag = add_pool_articles(
        articles, start_d, end_d, include_types, exclude_urls, enabled=False if args.no_pool else None
    )
    playbook_index = load_json(ROOT / "data" / "playbook" / "source-index.json", {})
    if not isinstance(playbook_index, dict):
        playbook_index = {}
    for article in articles:
        card = playbook_index.get(article.get("source_sid"))
        article["playbook_card_id"] = card.get("id") if isinstance(card, dict) else None

    articles, must_consider, reader_diag = rank_by_reader(articles, start_dt, end_dt, refresh_traction=not args.no_traction)

    # The judge categories replace the single type-based "Industry News"
    # bucket when an item was judged. The agent still owns the final grouping.
    category_hint = deck_category_hint(articles)

    bundle = {
        "week": week,
        "start": start_d.isoformat(),
        "end": end_d.isoformat(),
        "range_label": fmt_range(start_d, end_d),
        "generated_at": now.isoformat(),
        "included_types": sorted(include_types) if include_types is not None else "all",
        "published_window": not args.keep_carryover,
        "prior_recap_dedup": not args.no_prior_dedup,
        "prior_recap_urls": len(exclude_urls),
        "article_count": len(articles),
        "must_consider": must_consider,
        "reader_order": reader_diag,
        "late_arrivals": sum(1 for a in articles if a.get("late_arrival")),
        "late_arrival_cutoff": late_after.isoformat() if late_after else None,
        "category_hint": category_hint,
        "judge_category_hint": judge_category_hint(articles),
        "quality": deck_quality_summary(articles),
        "judge_drop_filter": not args.include_dropped,
        "hn_signal_annotated": deck_filters["hn_annotated"],
        "deck_filters": deck_filters,
        "articles": articles,
    }
    if pool_diag is not None:
        bundle["pool_additions"] = pool_diag
    if args.selector:
        bundle["selection"] = deck_selection("weekly", start_d, end_d, include_types, exclude_urls)

    write_json(WEEKLY_INPUT_DIR / f"{week}.json", bundle)
    write_json(WEEKLY_INPUT_DIR / "latest.json", bundle)

    # Dedup signal: a recap for this week is keyed by its ISO week id (the
    # filename below). If it already exists, the routine should NOT re-write it.
    already_published = (WEEKLY_DIR / f"{week}.json").exists()

    print(
        json.dumps(
            {
                "week": week,
                "range": bundle["range_label"],
                "included_types": bundle["included_types"],
                "published_window": bundle["published_window"],
                "prior_recap_dedup": bundle["prior_recap_dedup"],
                "prior_recap_urls": bundle["prior_recap_urls"],
                "article_count": len(articles),
                "late_arrivals": bundle["late_arrivals"],
                "categories": category_hint,
                "quality": bundle["quality"],
                "input_path": f"data/weekly/input/{week}.json",
                "recap_path": f"data/weekly/{week}.json",
                "already_published": already_published,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
