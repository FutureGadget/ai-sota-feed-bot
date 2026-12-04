#!/usr/bin/env python3
"""Build the labeled X-post (opinion) benchmark for the quality judge.

Each row is one post from a watched practitioner account, rebuilt with the
collector's own `collect_from_x_watch`, so `excerpt` is exactly the text the
judge reads in production: the post, then the quote, link card and thread.

Labels live in the output file itself. A row with `expected` set to `keep` or
`drop` is in `items` (what `pipeline/quality_benchmark.py` scores); a row
without one waits in `unlabeled`. Edit `expected` and `notes` in place and run
this script again: it keeps every label, adds new posts from
`data/browsed/x/` as unlabeled, refreshes each row's current production
verdict from `data/quality/pool/`, and keeps rows whose day file was pruned.

It then prints how the current production verdicts agree with the labels.

Usage:
    python3 scripts/build_opinion_benchmark.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collectors"))
sys.path.insert(0, str(ROOT / "pipeline"))
import brief_ledger  # noqa: E402
import collect  # noqa: E402
from judge import load_judge_config  # noqa: E402
from quality_benchmark import compute_metrics  # noqa: E402
from sources_config import BROWSED_DATA_DIR, load_sources  # noqa: E402

OUT_FILE = ROOT / "data" / "quality" / "benchmark" / "opinion_items.json"
POOL_DIR = ROOT / "data" / "quality" / "pool"
LABELS = {"keep", "drop"}
LABEL_POLICY = {
    "question": (
        "Would an engineer who builds and operates AI systems (platform and agent engineers) "
        "learn something from this post, or change a decision after reading it?"
    ),
    "keep": "A take, first-hand result, or annotated pointer about agents, evals, inference, tooling, cost or reliability.",
    "drop": (
        "Social chatter, thanks, congratulations, jokes, hiring, event logistics, promotion with no claim, "
        "framework or model hype, a bare share, or a take outside the engineering of AI systems."
    ),
    "labeled_by": "agent (provisional). The owner adjusts `expected` and `notes`; this script keeps every edit.",
}


def _row_id(url: str) -> str:
    return "op-" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]


def browsed_posts() -> dict[str, dict]:
    """Every post in data/browsed/x/, built as the collector builds it."""
    days = sorted(path.stem for path in (BROWSED_DATA_DIR / "x").glob("*.json"))
    if not days:
        return {}
    newest = datetime.strptime(days[-1], "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(hours=12)
    lookback = (newest - datetime.strptime(days[0], "%Y-%m-%d").replace(tzinfo=timezone.utc)).days + 1
    posts: dict[str, dict] = {}
    for source in load_sources("browsed"):
        if source.get("type") != "x_watch":
            continue
        for item in collect.collect_from_x_watch({**source, "lookback_days": lookback}, newest):
            posts[item["url"]] = {**item, "source": source["name"]}
    return posts


def current_verdicts() -> dict[str, dict]:
    """The newest judged pool row per post URL.

    Matched by source, not `type`: pool rows written before the collector
    typed X posts as opinions say `news`.
    """
    x_sources = {source["name"] for source in load_sources("browsed")}
    verdicts: dict[str, dict] = {}
    for path in sorted(POOL_DIR.glob("*.json")):
        rows = (json.loads(path.read_text(encoding="utf-8")).get("items") or {}).values()
        for row in rows:
            if row.get("source") in x_sources and row.get("judge_score") is not None:
                verdicts[row["url"]] = {
                    "verdict": row.get("judge_verdict"),
                    "score": row.get("judge_score"),
                    "rubric": row.get("judge_rubric_version"),
                    "category": row.get("judge_category"),
                }
    return verdicts


def build() -> dict:
    previous = json.loads(OUT_FILE.read_text(encoding="utf-8")) if OUT_FILE.exists() else {}
    rows = {row["url"]: row for row in [*previous.get("items", []), *previous.get("unlabeled", [])]}
    verdicts = current_verdicts()
    for url, post in browsed_posts().items():
        row = rows.get(url, {})
        rows[url] = {
            "id": _row_id(url),
            "slice": row.get("slice") or "",
            "source": post["source"],
            "source_role": "practitioner",
            "type": post["type"],
            "evidence_complete": True,
            "publisher_name": post.get("publisher_name", ""),
            "title": post["title"],
            "url": url,
            "published": post["published"],
            "excerpt": post["summary"],
            "expected": row.get("expected"),
            "notes": row.get("notes") or "",
        }
    for url, row in rows.items():
        row["current_judge"] = verdicts.get(url) or row.get("current_judge")
    ordered = sorted(rows.values(), key=lambda row: (row["published"], row["url"]))
    return {
        "benchmark_version": "opinion-labels-v1",
        "label_policy": LABEL_POLICY,
        "items": [row for row in ordered if row.get("expected") in LABELS],
        "unlabeled": [row for row in ordered if row.get("expected") not in LABELS],
    }


def _ledger_row(row: dict) -> dict:
    judged = row["current_judge"]
    return {
        "type": row["type"],
        "judge_verdict": judged.get("verdict"),
        "judge_score": judged.get("score"),
        "judge_category": judged.get("category"),
    }


def agreement(payload: dict) -> list[str]:
    """Current production verdicts against the labels, at the Brief ledger's
    own admission gate and at the judge's keep line."""
    labeled = payload["items"]
    judged = [row for row in labeled if (row.get("current_judge") or {}).get("score") is not None]
    keeps = sum(1 for row in labeled if row["expected"] == "keep")
    lines = [
        f"OPINION_BENCHMARK labeled={len(labeled)} keep={keeps} drop={len(labeled) - keeps} "
        f"unlabeled={len(payload['unlabeled'])} judged={len(judged)}",
    ]
    brief_cfg = brief_ledger.load_config()
    keep_at = float((load_judge_config().get("ranking") or {}).get("keep_at", 0.35))
    points = {
        "admitted by the Brief ledger": lambda row: brief_ledger.gate_reason(_ledger_row(row), brief_cfg) is None,
        f"judge keep (score >= {keep_at})": lambda row: float(row["current_judge"]["score"]) >= keep_at,
    }
    rubrics = ",".join(sorted({str(row["current_judge"].get("rubric")) for row in judged})) or "-"
    for name, passes in points.items():
        rows = [{"score": float(passes(row)), "expected": int(row["expected"] == "keep")} for row in judged]
        metrics = compute_metrics(rows, 0.5) if rows else {}
        lines.append(
            f"current_judge rubric={rubrics} {name}: "
            f"precision={metrics.get('precision')} recall={metrics.get('recall')} "
            f"tp={metrics.get('tp')} fp={metrics.get('fp')} fn={metrics.get('fn')} tn={metrics.get('tn')}"
        )
    return lines


def main() -> int:
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    payload = build()
    OUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n".join(agreement(payload)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
