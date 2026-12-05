#!/usr/bin/env python3
"""Ask live Jev the reader questions for a reference Brief and compare with the labels on record.

    python scripts/reader_label_trial.py run --out data/quality/reader_trial/<name>
    python scripts/reader_label_trial.py report --out data/quality/reader_trial/<name>

``run`` sends each reference card to Jev exactly as the feed build does
(``reader_labels.request_config``, the production client, the questions in
``config/reader_rank.yaml``), once per round and never from a cache, then
writes ``round-<n>.json`` (the labels per card) and the report. It needs
OPENROUTER_API_KEY and costs about half a cent per round. ``report`` rebuilds
the report from saved rounds with no API call.

The reference (``tests/fixtures/reader_rank_trial.json``) is the Brief the
owner saw on 2026-12-05 in served order, with the labels and scores Jev gave
that day. The report says how far a new run moves from them. It does not
compose an order: ``lib/reader-order.js`` owns that rule, behind the feed API.
Runbook: docs/how-to/jev-quality-benchmark.md ("Reader labels").
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import judge  # noqa: E402
import reader_labels  # noqa: E402
import reader_rank  # noqa: E402

REFERENCE = ROOT / "tests" / "fixtures" / "reader_rank_trial.json"
BRIEF_DIR = ROOT / "data" / "brief"
DAYS = ("2026-12-04", "2026-12-05")
USAGE_FIELDS = ("input_tokens", "output_tokens", "cost")


def reference_cards(reference: dict[str, Any], days: list[str]) -> tuple[list[dict[str, Any]], list[int]]:
    """Each reference card joined to its ledger card by URL, and the served positions with no ledger card."""
    ledger: dict[str, dict[str, Any]] = {}
    for day in days:
        payload = json.loads((BRIEF_DIR / f"{day}.json").read_text(encoding="utf-8"))
        for card in (payload.get("items") or {}).values():
            ledger[str(card.get("url") or "")] = card
    joined = [{**ref, "card": ledger[ref["url"]]} for ref in reference["cards"] if ref["url"] in ledger]
    missing = [ref["served"] for ref in reference["cards"] if ref["url"] not in ledger]
    return joined, missing


def ask_round(number: int, rows: list[dict[str, Any]], reader_cfg: dict[str, Any]) -> dict[str, Any]:
    request_cfg = reader_labels.request_config(judge.load_judge_config(), reader_cfg)
    with tempfile.TemporaryDirectory() as cache:
        # An empty response cache, so every card of every round is a live answer.
        request_cfg["openrouter"]["cache_dir"] = cache
        provider = judge.OpenRouterSystemOneProvider(request_cfg)
        if not provider.configured():
            raise SystemExit("OPENROUTER_API_KEY is not set")

        def ask(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
            out = {"served": row["served"], "url": row["url"]}
            try:
                result = provider.score(row["card"], request_cfg)
            except Exception as exc:
                return {**out, "labels": None, "error": type(exc).__name__}, {}
            labels = reader_rank.labels_from_answers(result.get("signals"), result.get("choices"), reader_cfg)
            usage = (result.get("raw") or {}).get("usage")
            return {**out, "labels": labels}, usage if isinstance(usage, dict) else {}

        workers = max(1, int((judge.load_judge_config().get("reader_labels") or {}).get("max_workers", 12) or 12))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            answers = list(pool.map(ask, rows))
    return {
        "round": number,
        "asked_at": datetime.now(timezone.utc).isoformat(),
        "model": provider.model,
        "rubric": reader_cfg["version"],
        "usage": {
            field: round(sum(float(usage.get(field) or 0) for _card, usage in answers), 6) for field in USAGE_FIELDS
        },
        "cards": [card for card, _usage in answers],
    }


def scores(labels_by_served: dict[int, dict[str, Any]], reference: dict[str, Any], reader_cfg: dict[str, Any]) -> dict[int, float]:
    """reader_score per served position, as the ledger would stamp it."""
    return {
        ref["served"]: reader_rank.card_fields(
            labels_by_served[ref["served"]], ref["judge_score"], reader_cfg, ref.get("lag_hours")
        )["reader_score"]
        for ref in reference["cards"]
        if labels_by_served.get(ref["served"])
    }


def _spread(values: list[float]) -> dict[str, float] | None:
    if len(values) < 10:
        return None
    deciles = statistics.quantiles(values, n=10)
    return {"p10": round(deciles[0], 2), "median": round(statistics.median(values), 2), "p90": round(deciles[-1], 2)}


def summarize_round(round_data: dict[str, Any], reference: dict[str, Any], reader_cfg: dict[str, Any]) -> dict[str, Any]:
    labelled = {row["served"]: row["labels"] for row in round_data["cards"] if row.get("labels")}
    before = {ref["served"]: ref["reader"] for ref in reference["cards"]}
    recorded = {ref["served"]: float(ref["trial_score"]) for ref in reference["cards"]}
    now = scores(labelled, reference, reader_cfg)
    choice = [name for name, spec in reader_cfg["labels"].items() if spec["type"] == reader_rank.CHOICE]
    noul = [name for name, spec in reader_cfg["labels"].items() if spec["type"] == reader_rank.NOUL]
    return {
        "round": round_data["round"],
        "asked": len(round_data["cards"]),
        "labelled": len(labelled),
        "errors": sum(1 for row in round_data["cards"] if row.get("error")),
        "usage": round_data.get("usage") or {},
        "scores": {str(served): score for served, score in sorted(now.items())},
        "largest_score_shift_from_reference": round(max((abs(score - recorded[served]) for served, score in now.items()), default=0.0), 3),
        "distribution": {name: dict(Counter(labels[name] for labels in labelled.values()).most_common()) for name in choice},
        "spread": {name: _spread([float(labels[name]) for labels in labelled.values()]) for name in noul},
        "same_as_reference": {name: sum(1 for served, labels in labelled.items() if labels[name] == before[served][name]) for name in choice},
        "largest_shift_from_reference": {
            name: round(max((abs(float(labels[name]) - float(before[served][name])) for served, labels in labelled.items()), default=0.0), 2)
            for name in noul
        },
    }


def stability(first: dict[str, Any], second: dict[str, Any], reader_cfg: dict[str, Any]) -> dict[str, Any]:
    a = {row["served"]: row["labels"] for row in first["cards"] if row.get("labels")}
    b = {row["served"]: row["labels"] for row in second["cards"] if row.get("labels")}
    both = sorted(set(a) & set(b))
    out: dict[str, Any] = {"cards_labelled_in_both": len(both)}
    for name, spec in reader_cfg["labels"].items():
        if spec["type"] == reader_rank.CHOICE:
            out[f"same_{name}"] = sum(1 for served in both if a[served][name] == b[served][name])
        else:
            out[f"largest_{name}_shift"] = round(max((abs(a[s][name] - b[s][name]) for s in both), default=0.0), 2)
    return out


def build_report(out: Path, reference: dict[str, Any], reader_cfg: dict[str, Any], missing: list[int]) -> dict[str, Any]:
    rounds = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(out.glob("round-*.json"))]
    report: dict[str, Any] = {
        "reference_cards": len(reference["cards"]),
        "missing_from_ledger": missing,
        "rubric": reader_cfg["version"],
        "model": rounds[0]["model"] if rounds else None,
        "rounds": [summarize_round(r, reference, reader_cfg) for r in rounds],
    }
    if len(rounds) >= 2:
        report["stability"] = stability(rounds[0], rounds[1], reader_cfg)
        first, second = report["rounds"][0]["scores"], report["rounds"][1]["scores"]
        report["stability"]["largest_score_shift"] = round(
            max((abs(first[served] - second[served]) for served in set(first) & set(second)), default=0.0), 3
        )
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "report.md").write_text(render(report), encoding="utf-8")
    return report


def render(report: dict[str, Any]) -> str:
    lines = [
        "# Jev reader-label trial",
        "",
        f"Model `{report['model']}`, rubric `{report['rubric']}`, {report['reference_cards']} reference cards, "
        f"{len(report['missing_from_ledger'])} missing from the ledger.",
        "",
        "Each round is compared with the labels and scores Jev gave the same cards on 2026-12-05.",
        "",
    ]
    for r in report["rounds"]:
        usage = r["usage"]
        lines += [
            f"## Round {r['round']}",
            "",
            f"Labelled {r['labelled']} of {r['asked']}, {r['errors']} errors. The responses report "
            f"{usage.get('input_tokens', 0):.0f} input tokens, {usage.get('output_tokens', 0):.0f} output tokens "
            f"and a cost of ${usage.get('cost', 0):.4f}.",
            "",
            f"The largest move of a card's reader_score from the reference is {r['largest_score_shift_from_reference']}.",
            "",
            "| Label | Answers | Same as the reference |",
            "|---|---|---|",
        ]
        for name, counts in r["distribution"].items():
            spread = ", ".join(f"{word} {count}" for word, count in counts.items())
            lines.append(f"| {name} | {spread} | {r['same_as_reference'][name]} of {r['labelled']} |")
        for name, spread in r["spread"].items():
            shown = f"p10 {spread['p10']}, median {spread['median']}, p90 {spread['p90']}" if spread else "too few cards"
            lines.append(f"| {name} | {shown} | largest shift {r['largest_shift_from_reference'][name]} |")
        lines.append("")
    if "stability" in report:
        s = report["stability"]
        parts = ", ".join(f"{key.replace('_', ' ')} {value}" for key, value in s.items() if key != "cards_labelled_in_both")
        lines += ["## Stability", "", f"Across the two rounds, on {s['cards_labelled_in_both']} cards: {parts}.", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("run", "report"))
    parser.add_argument("--out", type=Path, required=True, help="directory for round-<n>.json and the report")
    parser.add_argument("--reference", type=Path, default=REFERENCE)
    parser.add_argument("--config", type=Path, default=reader_rank.CONFIG_PATH, help="reader_rank config to ask with")
    parser.add_argument("--days", default=",".join(DAYS), help="ledger days that hold the reference cards")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--limit", type=int, default=0, help="ask only the first N cards")
    args = parser.parse_args()

    reference = json.loads(args.reference.read_text(encoding="utf-8"))
    reader_cfg = reader_rank.load_config(args.config)
    rows, missing = reference_cards(reference, [d for d in args.days.split(",") if d])
    if args.command == "run":
        args.out.mkdir(parents=True, exist_ok=True)
        for number in range(1, args.rounds + 1):
            data = ask_round(number, rows[: args.limit] if args.limit else rows, reader_cfg)
            (args.out / f"round-{number}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    build_report(args.out, reference, reader_cfg, missing)
    print((args.out / "report.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
