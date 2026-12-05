#!/usr/bin/env python3
"""Replay the served Brief and print its scorecards.

Usage:
    python scripts/feed_replay.py                      # stability and admission, as served
    python scripts/feed_replay.py --days 7 --end 2026-10-31 --no-write

    python scripts/feed_replay.py rank                 # rank scorecard, production config
    python scripts/feed_replay.py rank --name source-guard-8 --set quotas.per_source_per_6h=8
    python scripts/feed_replay.py rank --name variant --config path/to/override.yaml
    python scripts/feed_replay.py compare baseline source-guard-8
    python scripts/feed_replay.py packet               # grading packet for the owner

``rank`` rebuilds the Brief for every retained pool day under a config
variant, orders it with the real feed handler, and scores its top 5 and top 12
against the stories the daily recaps carried (silver) and owner grades (gold).
``compare`` prints the four ship gates of
``docs/exec-plans/active/2026-12-05-feed-value-score.md`` for two ``rank``
runs. ``packet`` adds a capped sample of stories to the owner's label files.

Reports go under ``data/quality/feed_benchmark/runs/`` (gitignored). The
script reads committed or local runtime artifacts, never calls the network,
and never changes feed data. Runbook: ``docs/how-to/feed-replay.md``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "scripts"))

import brief_labels  # noqa: E402
import brief_replay  # noqa: E402
import deck_replay  # noqa: E402
import feed_metrics  # noqa: E402
import judged_pool  # noqa: E402

RUNS_DIR = ROOT / "data" / "quality" / "feed_benchmark" / "runs"
# Recaps from this day on were written from importance-ordered bundles, so
# they are not an independent label for a variant that ranks by importance.
SILVER_SPLIT = "2026-12-03"
PERIODS = ("all", "before_split", "from_split")
LABEL_SETS = ("silver", "gold")
# A recap can carry a story published up to this many days before its day.
LABEL_POOL_DAYS = 3
BRIEF_SIZE = max(feed_metrics.BRIEF_SIZES)


def _read(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse_end(value: str | None) -> datetime | None:
    if not value:
        return None
    day = date.fromisoformat(value)
    return datetime.combine(day, time(23, 59, 59), tzinfo=timezone.utc)


def _day_start(day: str) -> datetime:
    return datetime.combine(date.fromisoformat(day), time.min, tzinfo=timezone.utc)


def served_snapshots(brief_dir: Path, times: list[datetime]) -> list[tuple[datetime, list[dict[str, Any]]]]:
    """(time, Brief as served) for each time whose whole window the ledgers hold."""
    orders = brief_replay.served_orders((at, brief_dir) for at in times)
    return [(at, order) for at, order in zip(times, orders) if order is not None]


# --- rank scorecard -------------------------------------------------------


def in_period(day: str, period: str, split: str) -> bool:
    if period == "before_split":
        return day < split
    if period == "from_split":
        return day >= split
    return True


def scorable_days(ledger_days: list[str], *, warmup: int, daily_dir: Path | None = None) -> dict[str, datetime]:
    """Day -> the moment it is scored at, for days the ledgers can score.

    A day needs a recap bundle (its build time is the scored moment) and a
    24-hour window that starts after the first ``warmup`` ledger days, which a
    replay admits without the earlier ledgers the once-per-story guard reads.
    """
    if len(ledger_days) <= warmup:
        return {}
    floor = _day_start(sorted(ledger_days)[warmup])
    out = {}
    for day in sorted(ledger_days):
        at = brief_labels.eval_time(day, daily_dir)
        if at is not None and at - timedelta(hours=24) >= floor:
            out[day] = at
    return out


def score_day(
    day: str,
    at: datetime,
    order: list[dict[str, Any]],
    cards: list[dict[str, Any]],
    config: dict[str, Any],
    *,
    pool_dir: Path | None = None,
    daily_dir: Path | None = None,
    labels_dir: Path | None = None,
) -> dict[str, Any]:
    """One day's rank scorecard row: the served order against silver and gold labels."""
    end = date.fromisoformat(day)
    pool_rows = judged_pool.load_pool_days(
        [(end - timedelta(days=offset)).isoformat() for offset in range(LABEL_POOL_DAYS, -1, -1)],
        pool_dir=pool_dir,
    )
    label_file = (labels_dir / f"daily-{day}.json") if labels_dir else deck_replay.label_path("daily", day)
    label_sets = {
        "silver": brief_labels.silver_labels(day, daily_dir),
        "gold": brief_labels.gold_labels(label_file),
    }
    row: dict[str, Any] = {
        "date": day,
        "at": at.isoformat(),
        "top": feed_metrics.visible_top(order, BRIEF_SIZE),
        # A recap carries what was published on its day, so these seats can
        # only score as late arrivals: the silver label's built-in recency bias.
        "top_published_before_day": sum(
            1
            for card in order[:BRIEF_SIZE]
            if (feed_metrics.parse_ts(card.get("published")) or at) < _day_start(day)
        ),
        "top_seats": dict(sorted(Counter(str(card.get("reader_seat")) for card in order[:BRIEF_SIZE]).items())),
        "order": [{"key": feed_metrics.story_key(card), "seat": card.get("reader_seat")} for card in order],
        "labels": {},
    }
    for name, labels in label_sets.items():
        stories = brief_labels.join_labels(labels, order, cards, pool_rows, config, at)
        row[name] = {**feed_metrics.rank_day(order, stories), "join": brief_labels.join_summary(stories)}
        row["labels"][name] = stories
    return row


def rank_scorecard(
    brief_dir: Path,
    config: dict[str, Any],
    *,
    warmup: int,
    split: str = SILVER_SPLIT,
    first: str | None = None,
    last: str | None = None,
    pool_dir: Path | None = None,
    daily_dir: Path | None = None,
    labels_dir: Path | None = None,
    processed_dir: Path | None = None,
) -> dict[str, Any]:
    """Rank and stability scorecard for the ledgers in ``brief_dir``."""
    files = feed_metrics.load_ledger_files(brief_dir)
    cards = feed_metrics.flatten_entries(files)
    moments = {
        day: at
        for day, at in scorable_days([str(f["date"]) for f in files], warmup=warmup, daily_dir=daily_dir).items()
        if (first is None or day >= first) and (last is None or day <= last)
    }
    day_at = {at: day for day, at in moments.items()}
    days = [
        score_day(day_at[at], at, order, cards, config, pool_dir=pool_dir, daily_dir=daily_dir, labels_dir=labels_dir)
        for at, order in served_snapshots(brief_dir, list(moments.values()))
    ]
    pooled = {
        name: {
            period: feed_metrics.pool_rank_days(row[name] for row in days if in_period(row["date"], period, split))
            for period in PERIODS
        }
        for name in LABEL_SETS
    }
    stability: dict[str, Any] = feed_metrics.stability([])
    if moments:
        start = min(moments.values()) - timedelta(hours=24)
        end = max(moments.values())
        runs = [
            at
            for at in feed_metrics.load_run_times(
                processed_dir=processed_dir, days=(end - start).days + 1, end=end
            )
            if start <= at <= end
        ]
        stability = feed_metrics.stability(served_snapshots(brief_dir, runs))
    stability.pop("per_pair", None)
    return {"split": split, "days": days, "pooled": pooled, "stability": stability}


def replay_fidelity(replayed: dict[str, Any], served: dict[str, Any], replay_dir: Path, served_dir: Path) -> dict[str, Any]:
    """How close the production-config replay is to what was served, on the days both hold."""
    served_days = {row["date"]: row for row in served["days"]}
    rows = []
    for row in replayed["days"]:
        other = served_days.get(row["date"])
        if other is None:
            continue
        entry = {"date": row["date"]}
        for n in feed_metrics.BRIEF_SIZES:
            entry[f"top{n}_shared"] = len(set(row["top"][:n]) & set(other["top"][:n]))
            entry[f"served_recall_at_{n}"] = other["silver"][f"recall_at_{n}"]
            entry[f"replay_recall_at_{n}"] = row["silver"][f"recall_at_{n}"]
        rows.append(entry)
    admitted = []
    served_files = {str(f["date"]): f for f in feed_metrics.load_ledger_files(served_dir)}
    for file in feed_metrics.load_ledger_files(replay_dir):
        other = served_files.get(str(file["date"]))
        if other is None:
            continue
        # Releases never show in the Brief.
        keys = [
            {feed_metrics.story_key(item) for item in ledger["items"] if str(item.get("type") or "") != "release"}
            for ledger in (file, other)
        ]
        admitted.append({"date": file["date"], "jaccard": feed_metrics.jaccard(*keys)})
    return {"days": rows, "admitted": admitted}


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.1%}"


def rank_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Brief rank scorecard: {report['name']}",
        "",
        f"- Config overrides: `{json.dumps(report['overrides'], sort_keys=True)}`",
        f"- Replayed pool days: {report['replayed_days'][0]} to {report['replayed_days'][-1]}"
        if report.get("replayed_days")
        else "- Ledgers: as served",
        f"- Silver labels are independent of importance before {report['split']}.",
        "",
    ]
    for name in LABEL_SETS:
        scored = [row for row in report["days"] if row[name]["labeled"]]
        lines += [f"## {name.capitalize()} labels", ""]
        if not scored:
            lines += ["No labeled day in the window.", ""]
            continue
        lines += [
            "| day | labeled | reachable | hits@5 | hits@12 | recall@5 | recall@12 | chance@12 | ceiling@12 | nDCG | joined | has a card | top-12 seats published earlier | where the labeled stories are |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
        for row in scored:
            m = row[name]
            placement = ", ".join(f"{key}:{value}" for key, value in m["placement"].items())
            lines.append(
                f"| {row['date']} | {m['labeled']} | {m['reachable']} | {m['hits_at_5']} | {m['hits_at_12']} | "
                f"{_pct(m['recall_at_5'])} | {_pct(m['recall_at_12'])} | {_pct(m.get('chance_at_12'))} | "
                f"{_pct(m.get('ceiling_at_12'))} | {m['ndcg']} | {_pct(m['join']['join_rate'])} | "
                f"{_pct(m['join']['card_rate'])} | {row['top_published_before_day']} | {placement} |"
            )
        lines += ["", "| period | days | labeled | hits@5 | hits@12 | recall@5 | recall@12 | chance@12 | ceiling@12 | nDCG mean |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for period in PERIODS:
            m = report["pooled"][name][period]
            lines.append(
                f"| {period} | {m['days']} | {m['labeled']} | {m['hits_at_5']} | {m['hits_at_12']} | "
                f"{_pct(m['recall_at_5'])} | {_pct(m['recall_at_12'])} | {_pct(m['chance_at_12'])} | "
                f"{_pct(m['ceiling_at_12'])} | {m['ndcg_mean']} |"
            )
        lines.append("")
    if report.get("admission"):
        lines += [
            "## Admission",
            "",
            "| day | cards admitted | source guard exempted | role caps exempted | quota rejections by reader job |",
            "|---|---:|---:|---:|---|",
        ]
        for row in report["admission"]:
            jobs = ", ".join(f"{key}:{value}" for key, value in row["rejected_quota_jobs"].items()) or "-"
            lines.append(
                f"| {row['date']} | {row['admitted']} | {row['source_quota_exempted']} | "
                f"{row['role_quota_exempted']} | {jobs} |"
            )
        lines.append("")
    stability = report["stability"]
    lines += [
        "## Stability",
        "",
        f"- Run pairs: {stability.get('pairs')}",
        f"- Top-10 Jaccard mean: {stability.get('top10_jaccard_mean')} (min {stability.get('top10_jaccard_min')})",
        f"- Unexpected removals: {stability.get('unexpected_removals')}",
        "",
    ]
    fidelity = report.get("fidelity")
    if fidelity:
        lines += [
            "## Replay against what was served",
            "",
            "| day | top-5 shared | top-12 shared | recall@12 served | recall@12 replay |",
            "|---|---:|---:|---:|---:|",
        ]
        for row in fidelity["days"]:
            lines.append(
                f"| {row['date']} | {row['top5_shared']}/5 | {row['top12_shared']}/12 | "
                f"{_pct(row['served_recall_at_12'])} | {_pct(row['replay_recall_at_12'])} |"
            )
        lines += ["", "Admitted stories shared with the committed ledger (Jaccard, releases left out): "
                  + ", ".join(f"{row['date']} {row['jaccard']}" for row in fidelity["admitted"]), ""]
    lines += ["## Labeled stories outside the top 12", ""]
    for row in report["days"]:
        misses = [
            story
            for story in row["labels"]["silver"]
            if story["grade"] >= 1 and story["key"] not in set(row["top"])
        ]
        if not misses:
            continue
        lines += [f"### {row['date']}", ""]
        for story in misses:
            where = story["status"] + (f" ({story['detail']})" if story["detail"] else "")
            place = f", rank {story['rank']}" if story["rank"] else ""
            lines.append(f"- {where}{place}, joined by {story['via'] or 'nothing'}: {story['title']}")
        lines.append("")
    return "\n".join(lines)


def rank_lines(report: dict[str, Any]) -> list[str]:
    stability = report["stability"]
    silver, gold = report["pooled"]["silver"], report["pooled"]["gold"]
    joins = [row["silver"]["join"] for row in report["days"] if row["silver"]["join"]["stories"]]
    stories = sum(join["stories"] for join in joins)
    lines = [
        "feed_rank "
        f"name={report['name']} days={silver['all']['days']} split={report['split']} "
        f"silver_labeled={silver['all']['labeled']} "
        f"silver_recall_at_5={silver['all']['recall_at_5']} "
        f"silver_recall_at_12={silver['all']['recall_at_12']} "
        f"silver_ndcg_mean={silver['all']['ndcg_mean']} "
        f"before_split_days={silver['before_split']['days']} "
        f"before_split_recall_at_5={silver['before_split']['recall_at_5']} "
        f"before_split_recall_at_12={silver['before_split']['recall_at_12']} "
        f"from_split_days={silver['from_split']['days']} "
        f"from_split_recall_at_12={silver['from_split']['recall_at_12']} "
        f"gold_days={gold['all']['days']} gold_labeled={gold['all']['labeled']} "
        f"gold_recall_at_12={gold['all']['recall_at_12']} "
        f"join_rate={round(sum(join['resolved'] for join in joins) / stories, 4) if stories else None} "
        f"card_rate={round(sum(join['with_card'] for join in joins) / stories, 4) if stories else None} "
        f"top10_jaccard_mean={stability.get('top10_jaccard_mean')} "
        f"top10_jaccard_min={stability.get('top10_jaccard_min')} "
        f"unexpected_removals={stability.get('unexpected_removals')}"
    ]
    for row in report["days"]:
        m = row["silver"]
        lines.append(
            "feed_rank_day "
            f"date={row['date']} labeled={m['labeled']} reachable={m['reachable']} "
            f"hits_at_5={m['hits_at_5']} hits_at_12={m['hits_at_12']} "
            f"recall_at_5={m['recall_at_5']} recall_at_12={m['recall_at_12']} "
            f"chance_at_12={m.get('chance_at_12')} ceiling_at_12={m.get('ceiling_at_12')} "
            f"ndcg={m['ndcg']} join_rate={m['join']['join_rate']} card_rate={m['join']['card_rate']} "
            f"top_published_before_day={row['top_published_before_day']} "
            f"top_seats={json.dumps(row.get('top_seats') or {}, sort_keys=True)} "
            f"gold_labeled={row['gold']['labeled']} placement={json.dumps(m['placement'], sort_keys=True)}"
        )
    for row in report.get("admission") or []:
        lines.append(
            "feed_rank_admission "
            f"date={row['date']} admitted={row['admitted']} "
            f"source_quota_exempted={row['source_quota_exempted']} "
            f"role_quota_exempted={row['role_quota_exempted']} "
            f"rejected_quota_jobs={json.dumps(row['rejected_quota_jobs'], sort_keys=True)}"
        )
    return lines


def admission_row(summary: dict[str, Any]) -> dict[str, Any]:
    """One replayed day's admission: cards, changed or proven stories the source guard and the
    role caps let through, and each quota's rejections by reader job at the day's last run."""
    return {
        "date": summary["date"],
        "admitted": summary.get("items", 0),
        "source_quota_exempted": summary.get("source_quota_exempted", 0),
        "role_quota_exempted": summary.get("role_quota_exempted", 0),
        "rejected_quota_jobs": summary.get("rejected_quota_jobs") or {},
    }


def run_dir(name_or_path: str) -> Path:
    path = Path(name_or_path)
    if path.name == "report.json":
        return path.parent
    return path if path.is_dir() else RUNS_DIR / f"rank-{name_or_path}"


def cmd_rank(args: argparse.Namespace) -> None:
    overrides = brief_replay.variant_overrides(Path(args.config) if args.config else None, args.set or [])
    config = brief_replay.variant_config(overrides)
    name = args.name or ("variant" if overrides else "baseline")
    out_dir = Path(args.out) if args.out else RUNS_DIR / f"rank-{name}"
    ledger_dir = out_dir / "ledger"
    warmup = int(config.get("retention_days", 3) or 3)
    replay = brief_replay.replay_ledgers(config, ledger_dir)
    report = {
        "name": name,
        "overrides": overrides,
        "replayed_days": [row["date"] for row in replay],
        "admission": [admission_row(row) for row in replay],
        **rank_scorecard(ledger_dir, config, warmup=warmup, split=args.split, first=args.first, last=args.last),
    }
    if not overrides:
        # The committed ledgers were admitted with their own history, so no warm-up.
        served = rank_scorecard(feed_metrics.BRIEF_DIR, config, warmup=0, split=args.split)
        report["fidelity"] = replay_fidelity(report, served, ledger_dir, feed_metrics.BRIEF_DIR)
    _write(out_dir / "report.json", report)
    (out_dir / "report.md").write_text(rank_markdown(report), encoding="utf-8")
    print(f"feed_rank_report={out_dir / 'report.md'}")
    for line in rank_lines(report):
        print(line)


# --- ship gates -----------------------------------------------------------


def cmd_compare(args: argparse.Namespace) -> None:
    reports = [_read(run_dir(name) / "report.json", None) for name in (args.baseline, args.variant)]
    for name, report in zip((args.baseline, args.variant), reports):
        if not report:
            raise SystemExit(f"no rank report for {name!r}: run `feed_replay.py rank --name {name}` first")
    baseline, variant = reports
    split = baseline["split"]
    sides = [
        {row["date"]: row[args.labels] for row in report["days"] if in_period(row["date"], args.period, split)}
        for report in reports
    ]
    gates = feed_metrics.ship_gates(sides[0], sides[1], variant["stability"])
    days = sorted(day for day in set(sides[0]) & set(sides[1]) if sides[0][day]["labeled"] and sides[1][day]["labeled"])
    print(
        "feed_rank_compare "
        f"baseline={baseline['name']} variant={variant['name']} labels={args.labels} period={args.period} "
        f"split={split} days={len(days)} ship={'pass' if all(gate['pass'] for gate in gates) else 'fail'}"
    )
    for number, gate in enumerate(gates, start=1):
        print(
            f"feed_rank_gate n={number} gate={gate['gate']} pass={'yes' if gate['pass'] else 'no'} "
            f"baseline={gate['baseline']} variant={gate['variant']}"
        )
    rows = [{row["date"]: row for row in report["days"]} for report in reports]
    null = feed_metrics.random_order_null(
        (
            [entry["key"] for entry in rows[0][day]["order"]],
            {story["key"] for story in rows[0][day]["labels"][args.labels] if story["grade"] >= 1},
            sides[0][day][f"hits_at_{BRIEF_SIZE}"],
        )
        for day in days
    )
    print(
        f"feed_rank_noise draws={null['draws']} random_order_recall_at_{BRIEF_SIZE}={null['recall_mean']} "
        f"p05={null['recall_p05']} p95={null['recall_p95']} "
        f"random_order_passes_gates_1_and_2={null['false_pass_rate']}"
    )
    recall = f"recall_at_{BRIEF_SIZE}"
    for day in days:
        moved = len(set(rows[0][day]["top"]) ^ set(rows[1][day]["top"])) // 2
        print(
            f"feed_rank_compare_day date={day} labeled={sides[0][day]['labeled']} "
            f"baseline_{recall}={sides[0][day][recall]} variant_{recall}={sides[1][day][recall]} "
            f"top{BRIEF_SIZE}_seats_changed={moved}"
        )


# --- grading packet -------------------------------------------------------


def packet_entry(key: str, stratum: str, card: dict[str, Any] | None, story: dict[str, Any] | None) -> dict[str, Any]:
    """A label-file entry in the format ``scripts/deck_replay.py --packet`` writes."""
    source = card or story or {}
    return {
        "grade": None,
        "same_as": None,
        "note": "",
        "picked_by": stratum,
        "title": source.get("title"),
        "url": source.get("url"),
        "source": source.get("source"),
        "judge_score": (card or {}).get("judge_score"),
        "judge_category": (card or {}).get("judge_category"),
        "summary": str((card or {}).get("summary_1line") or "")[:280],
        "silver": ["recap"] if story is not None else [],
    }


def write_packet(
    report: dict[str, Any],
    cards: dict[str, dict[str, Any]],
    *,
    days: int,
    per_day: int,
    labels_dir: Path,
    against: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Add each day's sample to its label file. Existing entries are never touched."""
    other_days = {row["date"]: row for row in (against or {}).get("days") or []}
    written = []
    for row in report["days"][-max(1, days) :]:
        path = labels_dir / f"daily-{row['date']}.json"
        existing = _read(path, None) or {
            "deck": "daily",
            "window": row["date"],
            "guide": deck_replay.GUIDE,
            "stories": {},
        }
        stories = existing.setdefault("stories", {})
        silver = {story["key"]: story for story in row["labels"]["silver"]}
        other = other_days.get(row["date"])
        picks = brief_labels.packet_sample(
            [{"story_key": entry["key"]} for entry in row["order"]],
            list(silver.values()),
            per_day=per_day,
            rotate=date.fromisoformat(row["date"]).toordinal(),
            other_order=[{"story_key": entry["key"]} for entry in other["order"]] if other else None,
            skip=stories.keys(),
        )
        for key, stratum in picks:
            stories[key] = packet_entry(key, stratum, cards.get(key), silver.get(key))
        if picks:
            _write(path, existing)
        written.append(
            {
                "date": row["date"],
                "path": str(path),
                "added": len(picks),
                "pending": sum(1 for entry in stories.values() if entry.get("grade") is None),
            }
        )
    return written


def cmd_packet(args: argparse.Namespace) -> None:
    source = run_dir(args.run)
    report = _read(source / "report.json", None)
    if not report:
        raise SystemExit(f"no rank report for {args.run!r}: run `feed_replay.py rank --name {args.run}` first")
    against = _read(run_dir(args.against) / "report.json", None) if args.against else None
    runs = [run_dir(args.against), source] if against else [source]
    cards = {
        feed_metrics.story_key(card): card
        for run in runs
        for card in feed_metrics.flatten_entries(feed_metrics.load_ledger_files(run / "ledger"))
    }
    labels_dir = Path(args.labels_dir) if args.labels_dir else deck_replay.LABELS_DIR
    for row in write_packet(
        report, cards, days=args.days, per_day=args.per_day, labels_dir=labels_dir, against=against
    ):
        print(f"feed_packet date={row['date']} added={row['added']} pending={row['pending']} path={row['path']}")


# --- served stability and admission ---------------------------------------


def _day_lines(scorecard: dict) -> list[str]:
    lines = []
    for row in scorecard.get("day_summaries") or []:
        gate = row.get("rejected_gate") or {}
        quota = row.get("rejected_quota") or {}
        lines.append(
            "feed_day "
            f"date={row['date']} "
            f"admitted={row['admitted']} "
            f"admitted_keeps={row['admitted_keeps']} "
            f"admitted_reviews={row['admitted_reviews']} "
            f"admitted_releases={row['admitted_releases']} "
            f"keeps={row['keeps_total']} "
            f"keeps_admitted={row['keeps_admitted']} "
            f"keeps_rate={row['keeps_admission_rate']} "
            f"gate={gate} "
            f"quota={quota} "
            f"quota_jobs={json.dumps(row.get('rejected_quota_jobs') or {}, sort_keys=True)} "
            f"source_quota_exempted={row.get('source_quota_exempted', 0)} "
            f"role_quota_exempted={row.get('role_quota_exempted', 0)} "
            f"prior_story={row['prior_story']} "
            f"stale_story={row.get('stale_story', 0)} "
            f"duplicate_url={row.get('duplicate_url', 0)} "
            f"lag_median_h={row['published_lag_median_hours']}"
        )
    return lines


def _markdown(scorecard: dict) -> str:
    lines = [
        "# Served Brief replay",
        "",
        f"- Ledgers: {scorecard['ledgers']}",
        f"- Runs: {scorecard['runs']}",
        f"- Admitted: {scorecard['admitted']}",
        f"- Judge keeps: {scorecard['keeps_total']}",
        f"- Keeps admitted: {scorecard['keeps_admitted']} ({scorecard['keeps_admission_rate']})",
        "",
        "| day | admitted | keeps | keeps admitted | gate rejects | quota rejects | quota rejects by reader job | source guard exempted | role caps exempted | lag median (h) |",
        "|---|---:|---:|---:|---|---|---|---:|---:|---:|",
    ]
    for row in scorecard.get("day_summaries") or []:
        gate = ", ".join(f"{k}:{v}" for k, v in sorted((row.get("rejected_gate") or {}).items())) or "-"
        quota = ", ".join(f"{k}:{v}" for k, v in sorted((row.get("rejected_quota") or {}).items())) or "-"
        jobs = ", ".join(f"{k}:{v}" for k, v in sorted((row.get("rejected_quota_jobs") or {}).items())) or "-"
        lines.append(
            f"| {row['date']} | {row['admitted']} | {row['keeps_total']} | "
            f"{row['keeps_admitted']} | {gate} | {quota} | {jobs} | {row.get('source_quota_exempted', 0)} | "
            f"{row.get('role_quota_exempted', 0)} | {row['published_lag_median_hours']} |"
        )
    stability = scorecard.get("stability") or {}
    lines += [
        "",
        "## Stability",
        "",
        f"- Pairs: {stability.get('pairs')}",
        f"- Rated pairs (>= {stability.get('min_visible')} visible): {stability.get('rated_pairs')}",
        f"- Top-10 Jaccard mean: {stability.get('top10_jaccard_mean')}",
        f"- Top-10 Jaccard min: {stability.get('top10_jaccard_min')}",
        f"- Rank displacement mean: {stability.get('rank_displacement_mean')}",
        f"- Expired removals: {stability.get('expired_total')}",
        f"- Unexpected removals: {stability.get('unexpected_removals')}",
        "",
        "## Repeats",
        "",
        f"- Stories admitted: {scorecard.get('stories')}",
        f"- Stories holding a card on more than one day: {scorecard.get('repeat_stories')}",
        "",
    ]
    return "\n".join(lines)


def cmd_served(args: argparse.Namespace) -> None:
    end = _parse_end(args.end)
    run_times = feed_metrics.load_run_times(days=args.days, end=end)
    card = feed_metrics.scorecard(
        served_snapshots(feed_metrics.BRIEF_DIR, run_times), runs=len(run_times), days=args.days, end=end
    )
    if not args.no_write:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out_dir = Path(args.out_dir) / stamp
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "report.json").write_text(
            json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(), **card}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (out_dir / "report.md").write_text(_markdown(card), encoding="utf-8")
        print(f"feed_replay_report={out_dir / 'report.md'}")

    stability = card.get("stability") or {}
    print(
        "feed_replay "
        f"days={card['days']} ledgers={card['ledgers']} runs={card['runs']} "
        f"admitted={card['admitted']} stories={card.get('stories')} "
        f"repeat_stories={card.get('repeat_stories')} keeps={card['keeps_total']} "
        f"keeps_admitted={card['keeps_admitted']} keeps_rate={card['keeps_admission_rate']} "
        f"top10_jaccard_mean={stability.get('top10_jaccard_mean')} "
        f"top10_jaccard_min={stability.get('top10_jaccard_min')} "
        f"rank_displacement_mean={stability.get('rank_displacement_mean')} "
        f"unexpected_removals={stability.get('unexpected_removals')} "
        f"expired_removals={stability.get('expired_total')}"
    )
    for line in _day_lines(card):
        print(line)


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay the served Brief and print its scorecards.")
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--end", default=None, help="UTC date to replay through (YYYY-MM-DD).")
    parser.add_argument("--out-dir", default=str(RUNS_DIR))
    parser.add_argument("--no-write", action="store_true")
    parser.set_defaults(handler=cmd_served)
    sub = parser.add_subparsers(dest="command")

    rank = sub.add_parser("rank", help="Rebuild the Brief under a config variant and score its top 5 and top 12.")
    rank.add_argument("--name", help="Run name (default: baseline, or variant when the config is overridden).")
    rank.add_argument("--config", help="YAML file laid over config/brief.yaml.")
    rank.add_argument("--set", action="append", metavar="KEY.PATH=VALUE", help="One config override; repeatable.")
    rank.add_argument("--from", dest="first", help="First day to score (YYYY-MM-DD).")
    rank.add_argument("--to", dest="last", help="Last day to score (YYYY-MM-DD).")
    rank.add_argument("--split", default=SILVER_SPLIT, help="First day whose recap is not an independent label.")
    rank.add_argument("--out", help="Run directory (default data/quality/feed_benchmark/runs/rank-<name>).")
    rank.set_defaults(handler=cmd_rank)

    compare = sub.add_parser("compare", help="Print the four ship gates for two rank runs.")
    compare.add_argument("baseline", help="Run name or directory.")
    compare.add_argument("variant", help="Run name or directory.")
    compare.add_argument("--labels", choices=LABEL_SETS, default="silver")
    compare.add_argument("--period", choices=PERIODS, default="before_split")
    compare.set_defaults(handler=cmd_compare)

    packet = sub.add_parser("packet", help="Add a capped sample of stories to the owner's label files.")
    packet.add_argument("--run", default="baseline", help="Rank run to sample from.")
    packet.add_argument("--against", help="A second rank run: stories the two rank differently come first.")
    packet.add_argument("--days", type=int, default=7, help="Most recent scored days to sample.")
    packet.add_argument("--per-day", type=int, default=4, help="Stories per day.")
    packet.add_argument("--labels-dir", help="Label directory (default data/quality/deck_benchmark/labels).")
    packet.set_defaults(handler=cmd_packet)

    args = parser.parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
