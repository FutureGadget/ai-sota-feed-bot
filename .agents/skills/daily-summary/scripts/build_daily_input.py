"""Build the daily recap *input bundle* for an agent to summarize.

Aggregates the unique articles that appeared in the feed over a single calendar
day and writes them to ``data/daily/input/<date>.json`` (+ ``input/latest.json``).

A Claude Code routine reads this bundle, summarizes/categorizes the articles,
and writes the published recap to ``data/daily/<date>.json``.

Usage:
    python build_daily_input.py                 # next unprocessed UTC day
    python build_daily_input.py --date 2026-06-07
    python build_daily_input.py --date 2026-06-07 --days 1
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, time, timedelta, timezone

from daily_common import (
    add_pool_articles,
    deck_selection,
    DAILY_DIR,
    DAILY_INPUT_DIR,
    collect_day_articles,
    date_id,
    due_at,
    deck_category_hint,
    deck_quality_summary,
    fmt_day,
    is_target_due,
    judge_category_hint,
    next_target_date,
    prepare_articles,
    previous_bundle_generated_at,
    recap_article_urls,
    rank_by_reader,
    record_skipped_date,
    write_json,
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--date",
        help="Calendar date YYYY-MM-DD (default: the next unprocessed UTC day - "
        "one day past the latest published recap or confirmed-empty day)",
    )
    ap.add_argument(
        "--days",
        type=int,
        default=1,
        help="Lookback window in days ending on --date (default 1 = just that day)",
    )
    ap.add_argument(
        "--types",
        default="news",
        help="Comma-separated item types to include, or 'all' (default: news). "
        "`news` admits first-party, practitioner, community and search sources "
        "whatever slot type the feed gave them; papers, releases, videos and "
        "aggregators stay in the live feed.",
    )
    ap.add_argument(
        "--keep-carryover",
        action="store_true",
        help="Keep articles still in the feed today but published on an earlier "
        "day (default: drop them — only include articles published within the "
        "window).",
    )
    ap.add_argument(
        "--no-prior-dedup",
        action="store_true",
        help="Do not exclude articles already published in an earlier day's "
        "recap (default: exclude them to avoid cross-day duplicates).",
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

    today = datetime.now(timezone.utc).date()
    if args.date:
        end_d = date.fromisoformat(args.date)
    else:
        end_d = next_target_date(today)
        if not is_target_due(end_d, datetime.now(timezone.utc)):
            print(
                json.dumps(
                    {
                        "due": False,
                        "target_date": date_id(end_d),
                        "today_utc": date_id(today),
                        "due_at": due_at(end_d).isoformat(),
                        "reason": "the target UTC day is not due yet",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return

    day = date_id(end_d)
    start_d = end_d - timedelta(days=args.days - 1)

    start_dt = datetime.combine(start_d, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end_d, time.max, tzinfo=timezone.utc)

    # #2: don't re-surface articles a prior day's recap already covered.
    exclude_urls = set() if args.no_prior_dedup else recap_article_urls(exclude_date=day)

    # Items first seen after the previous bundle was built, published up to
    # three days before this window, still belong to a recap.
    late_after = previous_bundle_generated_at(day)
    articles = collect_day_articles(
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

    articles, must_consider, reader_diag = rank_by_reader(articles, start_dt, end_dt, refresh_traction=not args.no_traction)

    # The judge categories replace the single type-based "Industry News"
    # bucket when an item was judged. The agent still owns the final grouping.
    category_hint = deck_category_hint(articles)

    bundle = {
        "date": day,
        "range_label": fmt_day(end_d),
        "generated_at": now.isoformat(),
        "included_types": sorted(include_types) if include_types is not None else "all",
        "lookback_days": args.days,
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
        bundle["selection"] = deck_selection("daily", start_d, end_d, include_types, exclude_urls)

    write_json(DAILY_INPUT_DIR / f"{day}.json", bundle)
    write_json(DAILY_INPUT_DIR / "latest.json", bundle)

    # Dedup signal: a recap for this day is keyed by its date id (the filename
    # below). If it already exists, the routine should NOT re-write it.
    already_published = (DAILY_DIR / f"{day}.json").exists()

    empty = len(articles) == 0
    if empty and not args.date:
        # Automatic mode found nothing to publish for the target day. Advance
        # the state cursor past it so the next run doesn't recompute this same
        # empty target forever - an explicit --date call never mutates it.
        record_skipped_date(day)

    print(
        json.dumps(
            {
                "due": True,
                "empty": empty,
                "date": day,
                "range": bundle["range_label"],
                "included_types": bundle["included_types"],
                "published_window": bundle["published_window"],
                "prior_recap_dedup": bundle["prior_recap_dedup"],
                "prior_recap_urls": bundle["prior_recap_urls"],
                "article_count": len(articles),
                "late_arrivals": bundle["late_arrivals"],
                "categories": category_hint,
                "quality": bundle["quality"],
                "input_path": f"data/daily/input/{day}.json",
                "recap_path": f"data/daily/{day}.json",
                "already_published": already_published,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
