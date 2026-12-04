"""Durable store of story briefs in every language: ``data/i18n/<locale>/briefs/<x>.json``.

The stores that write briefs are short-lived caches: the English summary
store (``summaries``) drops entries unseen for 30 days, and each language's
per-card store (``card_store``) drops cards unseen for two weeks. Recap pages
and emails are re-rendered from data on every run, so the briefs they show
must outlive those caches. Every brief either store holds is also recorded
here (English under ``en``), keyed by the story's ``sid``
(``story_store.story_sid``, the same id as ``/story/<sid>``). Entries are
spread over 16 shards by the sid's first hex digit, so a run rewrites only
the shards it touched.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypedDict

try:
    from .story_store import story_sid
except ImportError:
    from story_store import story_sid


class BriefEntry(TypedDict):
    brief: str
    brief_source: str  # hash of the text the brief was written from
    written_at: str


def archive_dir(root: Path, locale: str) -> Path:
    return root / "data" / "i18n" / locale / "briefs"


def _read(path: Path) -> dict[str, BriefEntry]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def record(root: Path, locale: str, briefs: dict[str, BriefEntry]) -> int:
    """Upsert briefs keyed by story URL. Returns how many entries changed."""
    by_shard: dict[Path, dict[str, BriefEntry]] = {}
    for url, entry in briefs.items():
        if entry.get("brief"):
            sid = story_sid(url)
            by_shard.setdefault(archive_dir(root, locale) / f"{sid[0]}.json", {})[sid] = entry
    changed = 0
    for path, updates in by_shard.items():
        current = _read(path)
        fresh = {
            sid: e for sid, e in updates.items()
            if {k: (current.get(sid) or {}).get(k) for k in ("brief", "brief_source")}
            != {k: e[k] for k in ("brief", "brief_source")}
        }
        if not fresh:
            continue
        current.update(fresh)
        changed += len(fresh)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(dict(sorted(current.items())), ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )
    return changed


def load(root: Path, locale: str) -> dict[str, str]:
    """Every archived brief for a language, ``{sid: brief}``."""
    out: dict[str, str] = {}
    for path in sorted(archive_dir(root, locale).glob("*.json")):
        for sid, entry in _read(path).items():
            if isinstance(entry, dict) and entry.get("brief"):
                out[sid] = str(entry["brief"])
    return out
