"""Outside pickup for the stories in the Brief: the card field ``traction``.

Every reader label is read from the story's own text, which its author
controls. ``traction`` is what readers outside the story did with it: Hacker
News points, GitHub stars, Hugging Face paper upvotes. The reader score counts
a story from an open-submission route at a fraction until one of these numbers
reaches its threshold (``config/reader_rank.yaml`` ``score.vouch``).

    python pipeline/traction.py refresh     # run by run_full.sh, fail-open

Refresh reads the cards in today's and yesterday's Brief ledgers. For each
signal in ``SIGNALS`` that applies to a card's URL, it fetches when the stored
read is missing or ``REFRESH_HOURS`` old or more, at most ``MAX_REQUESTS``
requests per run, oldest read first. A failed request leaves the entry as it
was, so it is retried next run. Then each card takes its ``traction``
(``card_traction``) and a card whose vouch factor moved is rescored
(``brief_ledger.set_traction``). Hacker News points are not fetched here:
they come from ``data/processed/hn_signal.json`` (``pipeline/hn_signal.py``).

Store: ``data/processed/traction.json``

    {"version": 1, "items": {"<normalized url>": {"github_stars": 894,
                                                  "checked_at": "<iso>"}}}

An entry without a value is a successful read of "nothing known" (an arXiv
paper with no Hugging Face page). Entries read more than ``KEEP_DAYS`` ago
are dropped.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import urlsplit

try:
    import brief_ledger
    import hn_signal
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {"brief_ledger", "hn_signal"}:
        raise
    from pipeline import brief_ledger, hn_signal

ROOT = Path(__file__).resolve().parents[1]
STORE_PATH = ROOT / "data" / "processed" / "traction.json"

REFRESH_HOURS = 3
MAX_REQUESTS = 120
KEEP_DAYS = 10
TIMEOUT_SECONDS = 10.0
USER_AGENT = "ai-sota-feed-bot/1.0"

# First path segments of github.com pages that are not a repository.
GITHUB_RESERVED = frozenset({
    "about", "apps", "collections", "customer-stories", "enterprise", "events", "explore", "features",
    "login", "marketplace", "new", "notifications", "orgs", "organizations", "pricing", "pulls", "issues",
    "search", "security", "settings", "site", "sponsors", "topics", "trending", "users",
})
_GITHUB_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")
_ARXIV_PATH = re.compile(r"^/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?$")


@dataclass(frozen=True)
class Signal:
    """One fetched number: the ``traction`` key it fills, how a URL names what to
    look up, and the read. ``fetch`` returns None when the thing has no such
    number (HTTP 404) and raises when the read failed."""

    field: str
    key: Callable[[str], "str | None"]
    fetch: Callable[[str], "int | None"]


def github_repo(url: str) -> str | None:
    """``owner/repo`` for a ``github.com/<owner>/<repo>[/...]`` URL, else None."""
    parts = urlsplit(str(url or "").strip())
    if parts.hostname not in {"github.com", "www.github.com"}:
        return None
    segments = [segment for segment in parts.path.split("/") if segment]
    if len(segments) < 2:
        return None
    owner, repo = segments[0], segments[1].removesuffix(".git")
    if owner.lower() in GITHUB_RESERVED or not _GITHUB_NAME.match(owner) or not _GITHUB_NAME.match(repo):
        return None
    return f"{owner}/{repo}"


def arxiv_id(url: str) -> str | None:
    """The arXiv id without its version for an ``arxiv.org/abs/`` or ``/pdf/`` URL, else None."""
    parts = urlsplit(str(url or "").strip())
    if parts.hostname not in {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}:
        return None
    match = _ARXIV_PATH.match(parts.path)
    return match.group(1) if match else None


def _get_json(url: str, headers: dict[str, str] | None = None) -> Any:
    """The parsed body, or None on HTTP 404. Any other failure raises."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310 - fixed https hosts
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def _count(data: Any, field: str) -> int | None:
    value = data.get(field) if isinstance(data, dict) else None
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None


def fetch_github_stars(repo: str) -> int | None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return _count(_get_json(f"https://api.github.com/repos/{repo}", headers), "stargazers_count")


def fetch_hf_upvotes(paper: str) -> int | None:
    return _count(_get_json(f"https://huggingface.co/api/papers/{paper}"), "upvotes")


SIGNALS: tuple[Signal, ...] = (
    Signal("github_stars", github_repo, fetch_github_stars),
    Signal("hf_upvotes", arxiv_id, fetch_hf_upvotes),
)


def load_store(path: Path = STORE_PATH) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    items = data.get("items") if isinstance(data, dict) else None
    return {"version": 1, "items": items if isinstance(items, dict) else {}}


def save_store(store: dict[str, Any], path: Path = STORE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def refresh(
    store: dict[str, Any],
    urls: Iterable[str],
    now: datetime,
    *,
    signals: tuple[Signal, ...] = SIGNALS,
    max_requests: int = MAX_REQUESTS,
) -> dict[str, int]:
    """Read the signals that are due for ``urls`` into ``store`` in place; return counts for the log line."""
    items = store["items"]
    due: list[tuple[str, str, list[tuple[Signal, str]]]] = []
    by_stored = {brief_ledger.normalize_url(url): url for url in urls}
    by_stored.pop("", None)
    for stored, url in by_stored.items():
        lookups = [(signal, key) for signal in signals if (key := signal.key(url))]
        if not lookups:
            continue
        checked = brief_ledger.parse_ts((items.get(stored) or {}).get("checked_at"))
        if checked is None or now - checked >= timedelta(hours=REFRESH_HOURS):
            due.append((checked.isoformat() if checked else "", stored, lookups))
    due.sort(key=lambda entry: entry[0])

    stats = {"due": len(due), "read": 0, "failed": 0}
    requests = 0
    for _, stored, lookups in due:
        if requests + len(lookups) > max_requests:
            break
        values: dict[str, Any] = {}
        try:
            for signal, key in lookups:
                requests += 1
                value = signal.fetch(key)
                if value is not None:
                    values[signal.field] = value
        except Exception:  # one unreachable read must not stop the rest
            stats["failed"] += 1
            continue
        items[stored] = {**values, "checked_at": now.isoformat()}
        stats["read"] += 1

    cutoff = now - timedelta(days=KEEP_DAYS)
    for key in [k for k, entry in items.items() if (brief_ledger.parse_ts(entry.get("checked_at")) or now) < cutoff]:
        del items[key]
    stats["stored"] = len(items)
    return stats


def _hn_reads(hn_store: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    entries = {key: entry for key, entry in (hn_store.get("items") or {}).items() if isinstance(entry, dict) and "points" in entry}
    by_url = {brief_ledger.normalize_url(entry.get("url")): entry for entry in entries.values() if entry.get("url")}
    return entries, by_url


def card_traction(card: dict[str, Any], store: dict[str, Any], hn_store: dict[str, Any]) -> dict[str, int]:
    """The ``traction`` the stores know for a card or recap article: only known, non-negative counts."""
    url = brief_ledger.normalize_url(card.get("url"))
    entry = store["items"].get(url) or {}
    out = {signal.field: entry[signal.field] for signal in SIGNALS if isinstance(entry.get(signal.field), int)}
    by_id, by_url = _hn_reads(hn_store)
    key = hn_signal.hn_id(card)
    read = (by_id.get(key) if key else None) or (by_url.get(url) if url else None)
    if read:
        out["hn_points"] = int(read["points"])
        out["hn_comments"] = int(read.get("comments") or 0)
    return dict(sorted(out.items()))


def ledger_days(now: datetime) -> list[str]:
    today = now.astimezone(timezone.utc).date()
    return [today.isoformat(), (today - timedelta(days=1)).isoformat()]


def ledger_urls(days: Iterable[str], brief_dir: Path) -> list[str]:
    urls: list[str] = []
    for day in days:
        try:
            payload = json.loads((brief_dir / f"{day}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        items = payload.get("items") if isinstance(payload, dict) else None
        for card in items.values() if isinstance(items, dict) else []:
            if isinstance(card, dict) and card.get("url"):
                urls.append(str(card["url"]))
    return urls


def stamp(
    days: Iterable[str],
    store: dict[str, Any],
    hn_store: dict[str, Any],
    reader_cfg: dict[str, Any] | None,
    brief_dir: Path,
) -> dict[str, int]:
    """Give every card of ``days`` its ``traction`` and rescore the cards whose vouch factor moved."""
    counts = {"stamped": 0, "rescored": 0}

    def edit(cards: list[dict[str, Any]]) -> int:
        changed = 0
        for card in cards:
            before = card.get("reader_score")
            if brief_ledger.set_traction(card, card_traction(card, store, hn_store), reader_cfg):
                changed += 1
                counts["rescored"] += int(card.get("reader_score") != before)
        return changed

    for day in days:
        counts["stamped"] += brief_ledger.edit_items(day, edit, brief_dir=brief_dir)
    return counts


def run(
    now: datetime,
    *,
    store_path: Path = STORE_PATH,
    hn_store_path: Path = hn_signal.STORE_PATH,
    brief_dir: Path = brief_ledger.BRIEF_DIR,
    signals: tuple[Signal, ...] = SIGNALS,
    max_requests: int = MAX_REQUESTS,
) -> dict[str, int]:
    days = ledger_days(now)
    store = load_store(store_path)
    before = json.dumps(store, sort_keys=True)
    stats = refresh(store, ledger_urls(days, brief_dir), now, signals=signals, max_requests=max_requests)
    if json.dumps(store, sort_keys=True) != before:
        save_store(store, store_path)
    stats.update(stamp(days, store, hn_signal.load_store(hn_store_path), brief_ledger.load_reader_config(), brief_dir))
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["refresh"])
    parser.add_argument("--max-requests", type=int, default=MAX_REQUESTS)
    args = parser.parse_args()
    stats = run(datetime.now(timezone.utc), max_requests=args.max_requests)
    print("traction " + " ".join(f"{k}={v}" for k, v in stats.items()))


if __name__ == "__main__":
    main()
