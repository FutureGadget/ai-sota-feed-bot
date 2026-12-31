#!/usr/bin/env python3
"""Build the wiki-curator ingest bundle: recent stories in the desk order.

Reads the durable story store, keeps the last N days, and lists each story
whose text matches at least one obstacle area once, with `areas`, every area
whose keywords it matches. Stories a topic page or entry already cites are
gated out (`desk_order.rank_bundle`), so the curator sees only what is new.
Also emits the current topic list with each topic's themes, entry counts,
published Playbook cards (`techniques`), whether its page has a guide, and the
patterns due for a recheck of their sources (`patterns_to_recheck`).

`--slug S` adds a `focus` dossier for one topic: its themes, its entries, and
every source it cites (title, url, source, dates, summary), for rewriting the
overview or reorganizing entries.

    python .agents/skills/wiki-curator/scripts/build_wiki_input.py [--days 7] [--slug S]

Writes data/wiki/input/latest.json. Stdlib + the repo's story_store helper only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "pipeline"))
import desk_order  # noqa: E402
import topic_links  # noqa: E402
from deck_quality import deck_summary, load_quality_index, quality_summary  # noqa: E402
from story_store import load_store, parse_dt  # noqa: E402

import yaml  # noqa: E402

WIKI_DIR = ROOT / "data" / "wiki"
ENTRIES_DIR = WIKI_DIR / "entries"
RECHECKS_PER_RUN = 2
INPUT_DIR = WIKI_DIR / "input"
GUIDE_RE = re.compile(r"^## What to do\s*$", re.MULTILINE)
PATTERNS_RE = re.compile(r"^## Patterns\s*$", re.MULTILINE)
FRONT_MATTER_RE = re.compile(r"^---\n(.*?)\n---\n?", re.DOTALL)

# Keyword cues per problem area (cheap routing for the curator; not a classifier).
# The keys are the areas of config/wiki_schema.md (tests/test_topic_links.py).
AREA_CUES: dict[str, list[str]] = {
    "evaluation": ["eval", "benchmark", "regression", "judge", "trajectory"],
    "security": ["prompt injection", "exfiltrat", "sandbox", "permission", "jailbreak", "security"],
    "orchestration": [
        "planning", "reasoning", "decompos", "react", "plan-and-execute", "loop",
        "multi-agent", "multi agent", "orchestrat", "handoff", "swarm",
        "human-in-the-loop", "approval", "interrupt", "escalation", "steering",
    ],
    "memory": ["memory", "context window", "long-term", "forget", "recall", "compaction", "summariz"],
    "cost": ["token cost", "cost", "cheaper", "budget", "caching", "kv cache"],
    "latency": ["latency", "throughput", "serving", "vllm", "tgi", "triton", "speculative"],
    "tool-use": ["tool use", "tool call", "function call", "mcp", "tool selection", "interop"],
    "reliability": [
        "hallucinat", "mistake", "self-correct", "verifier", "guardrail", "reliab", "faithful",
        "retries", "idempoten", "checkpoint", "recovery", "determinism",
        "scalab", "concurren", "horizontal", "durable", "queue", "state",
    ],
    "observability": ["observability", "tracing", "debug", "logging", "telemetry"],
    "grounding": ["rag", "retrieval", "grounding", "embedding", "knowledge base", "citation", "vector"],
    "drift": ["drift", "regression", "upgrade", "deprecat", "version"],
}


def front_matter(path: Path) -> dict:
    m = FRONT_MATTER_RE.match(path.read_text(encoding="utf-8"))
    meta = yaml.safe_load(m.group(1)) if m else {}
    return meta if isinstance(meta, dict) else {}


def as_list(value) -> list[str]:
    if not value:
        return []
    return [str(value)] if isinstance(value, str) else [str(v) for v in value]


def topic_techniques() -> dict[str, list[dict]]:
    """Each topic's published Playbook cards, newest first, with the link a guide cites."""
    out: dict[str, list[dict]] = {}
    for card_id, card in reversed(topic_links.published_cards(ROOT / "data").items()):
        out.setdefault(topic_links.card_topic(card), []).append(
            {
                "link": f"{card['topic_url']}#{card_id}",
                "date": card["day"],
                "title": card.get("title"),
                "result": card.get("result"),
                "evidence": (card.get("evidence") or {}).get("kind"),
                "source_url": card.get("source_url"),
            }
        )
    return out


def collect_topics() -> list[dict]:
    topics = []
    techniques = topic_techniques()
    recheck = {slug: due[:RECHECKS_PER_RUN] for slug, due in topic_links.patterns_to_recheck(ROOT / "data").items()}
    for sub in ("obstacles", "solutions"):
        d = WIKI_DIR / sub
        for path in sorted(d.glob("*.md")) if d.is_dir() else []:
            meta = front_matter(path)
            slug = str(meta.get("slug") or path.stem)
            entries = []
            edir = ENTRIES_DIR / slug
            for epath in sorted(edir.glob("*.md")) if edir.is_dir() else []:
                em = front_matter(epath)
                entries.append(
                    {
                        "id": epath.stem,
                        "date": str(em.get("date") or ""),
                        "title": em.get("title"),
                        "theme": em.get("theme"),
                        "evidence": as_list(em.get("evidence")),
                        "also": as_list(em.get("also")),
                    }
                )
            entries.sort(key=lambda e: (e["date"], e["id"]), reverse=True)
            themes = []
            for t in meta.get("themes") or []:
                if isinstance(t, dict):
                    key = t.get("key")
                    themes.append(
                        {
                            "key": key,
                            "title": t.get("title"),
                            "count": sum(1 for e in entries if e["theme"] == key),
                        }
                    )
            topics.append(
                {
                    "slug": slug,
                    "kind": meta.get("kind"),
                    "area": meta.get("area"),
                    "title": meta.get("title"),
                    "themes": themes,
                    "entry_count": len(entries),
                    "latest_entry_date": entries[0]["date"] if entries else None,
                    "has_guide": bool(GUIDE_RE.search(path.read_text(encoding="utf-8"))),
                    "has_patterns": bool(PATTERNS_RE.search(path.read_text(encoding="utf-8"))),
                    **({"patterns_to_recheck": recheck[slug]} if recheck.get(slug) else {}),
                    "techniques": techniques.get(slug, []),
                    "_page_evidence": as_list(meta.get("evidence")),
                    "_entries": entries,
                }
            )
    return topics


def filed_index(topics: list[dict]) -> dict[str, list[str]]:
    """sid -> topics whose page evidence or entries already cite it."""
    filed: dict[str, list[str]] = {}
    for t in topics:
        sids = set(t["_page_evidence"])
        for e in t["_entries"]:
            sids.update(e["evidence"])
        for sid in sids:
            filed.setdefault(sid, []).append(t["slug"])
    return filed


def story_row(sid: str, rec: dict, quality=None) -> dict:
    summary, summary_source = deck_summary(rec, excerpt_limit=600, teaser_limit=280)
    row = {
        "sid": sid,
        "title": rec.get("title"),
        "url": rec.get("url"),
        "source": rec.get("source"),
        "type": rec.get("type"),
        "summary": summary,
        "published": rec.get("published"),
        "first_seen": rec.get("first_seen"),
    }
    if summary:
        row["summary_source"] = summary_source
    if quality is not None:
        quality.annotate(row)
    return row


def areas_for(text: str) -> list[str]:
    t = text.lower()
    return [area for area, cues in AREA_CUES.items() if any(c in t for c in cues)]


def focus_dossier(topic: dict, store: dict, quality=None) -> dict:
    cited: list[str] = list(topic["_page_evidence"])
    filed_as: dict[str, list[str]] = {}
    for e in topic["_entries"]:
        for sid in e["evidence"]:
            filed_as.setdefault(sid, []).append(e["id"])
            if sid not in cited:
                cited.append(sid)
    sources = []
    for sid in cited:
        rec = store.get(sid)
        if rec is None:
            sources.append({"sid": sid, "missing": True})
            continue
        row = story_row(sid, rec, quality)
        row["summary"] = deck_summary(rec, excerpt_limit=600, teaser_limit=600)[0]
        row["filed_as"] = filed_as.get(sid, [])
        sources.append(row)
    return {
        "slug": topic["slug"],
        "themes": topic["themes"],
        "entries": topic["_entries"],
        "sources": sources,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--slug", default="")
    ap.add_argument("--out", default=str(INPUT_DIR / "latest.json"))
    args = ap.parse_args()

    topics = collect_topics()
    filed = filed_index(topics)
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=args.days)
    store = load_store()
    quality = load_quality_index(ROOT / "data" / "processed")
    candidates: list[dict] = []
    for sid, rec in store.items():
        dt = parse_dt(rec.get("published") or rec.get("first_seen"))
        if dt and dt < cutoff:
            continue
        blob = (
            f"{rec.get('title', '')} "
            f"{rec.get('summary_1line') or rec.get('summary', '')} "
            f"{rec.get('content_excerpt', '')}"
        )
        areas = areas_for(blob)
        if areas:
            row = story_row(sid, rec, quality)
            row["areas"] = areas
            row["filed_in"] = filed.get(sid, [])
            candidates.append(row)

    stories, must_consider, order_diag = desk_order.rank_bundle(
        "wiki", candidates, cutoff, now, now=now, pool_dir=ROOT / "data" / "quality" / "pool"
    )
    for row in stories:
        # The gate removed every filed story; when it failed open, the rest keep their filed_in.
        if not row["filed_in"]:
            del row["filed_in"]
    deck_filters = order_diag.pop("deck_filters")

    focus = None
    if args.slug:
        match = next((t for t in topics if t["slug"] == args.slug), None)
        if match is None:
            sys.exit(f"unknown slug {args.slug!r}")
        focus = focus_dossier(match, store, quality)

    bundle = {
        "generated_at": now.isoformat(),
        "window_days": args.days,
        "must_consider": must_consider,
        "desk_order": order_diag,
        "deck_filters": deck_filters,
        "topics": [{k: v for k, v in t.items() if not k.startswith("_")} for t in topics],
        "stories": stories,
        "focus": focus,
        "quality": quality_summary(stories),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(bundle, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    n_areas = len({area for row in stories for area in row["areas"]})
    print(
        f"wiki input: {len(topics)} topics, {len(stories)} unfiled stories across "
        f"{n_areas} areas (last {args.days}d)"
        + (f", focus={args.slug} ({len(focus['sources'])} sources)" if focus else "")
        + f" -> {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}"
    )


if __name__ == "__main__":
    main()
