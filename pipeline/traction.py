"""Outside pickup for the stories in the Brief: the card field ``traction``.

Every reader label is read from the story's own text, which its author
controls. ``traction`` is what readers outside the story did with it: Hacker
News points, GitHub stars, Hugging Face paper upvotes, and whether a venue
accepted the paper (``arxiv_accepted``). The reader score counts a story from
an open-submission route at a fraction until one of these numbers reaches its
threshold (``config/reader_rank.yaml`` ``score.vouch``).

    python pipeline/traction.py refresh     # run by run_full.sh, fail-open

Refresh reads the cards in today's and yesterday's Brief ledgers, and the rows
of today's and yesterday's judged pool (``data/quality/pool/``) that a recap
bundle can take (``deck_bundle.recap_can_take``) and whose score a lookup can
change (``reader_rank.needs_vouch``: an open route, not a known publisher's
site). So a recap build reads every number it needs from the store and never
goes to the network. Pool rows are only looked up, never written back. For
each signal in ``SIGNALS`` that applies to a URL, it fetches when that
signal's stored read is missing or its ``refresh_hours`` old, at most
``MAX_REQUESTS`` HTTP requests per run, oldest read first. A signal can read
several keys in one request (the arXiv API takes 50 ids) and can space its
requests apart. A failed request, or a key the answer leaves out, keeps the
entry as it was, so it is retried next run. Then each card takes its ``traction``
(``card_traction``) and a card whose vouch factor moved is rescored
(``brief_ledger.set_traction``). Hacker News points are not fetched here:
they come from ``data/processed/hn_signal.json`` (``pipeline/hn_signal.py``).

Store: ``data/processed/traction.json``

    {"version": 1, "items": {"<normalized url>": {
        "hf_upvotes": 37, "arxiv_accepted": 1,
        "checked_at": {"hf_upvotes": "<iso>", "arxiv_accepted": "<iso>"}}}}

A signal with a ``checked_at`` and no value is a successful read of "nothing
known" (an arXiv paper with no Hugging Face page). Entries whose newest read
is more than ``KEEP_DAYS`` old are dropped.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import urlsplit

try:
    import brief_ledger
    import deck_bundle
    import hn_signal
    import judged_pool
    import reader_rank
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {"brief_ledger", "deck_bundle", "hn_signal", "judged_pool", "reader_rank"}:
        raise
    from pipeline import brief_ledger, deck_bundle, hn_signal, judged_pool, reader_rank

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
# Pages of a repository that anyone can write, so the repository's stars do
# not vouch for them: an issue or pull request opened in a popular project.
GITHUB_OPEN_PAGES = frozenset({"issues", "pull", "pulls", "discussions"})
_GITHUB_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")
_ARXIV_PATH = re.compile(r"^/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?$")
_ARXIV_ENTRY_ID = re.compile(r"/abs/(\d{4}\.\d{4,5})(?:v\d+)?$")
ARXIV_API = "https://export.arxiv.org/api/query?id_list={ids}&max_results={n}"
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"
# A venue's decision about the paper. "Published" counts only with the venue
# it was published in or at, never a link to the code.
_ACCEPTED = re.compile(
    r"\b(?:accepted|to appear|presented at|published (?:in|at)(?! (?:https?:|github|hugging ?face|arxiv|zenodo)))\b", re.I
)
# "to be updated when accepted", "code is published at": the words follow a
# condition, or are about the paper's code or data, not the paper.
_NOT_A_DECISION = re.compile(
    r"\b(?:when|if|once|until|after|before|unless|not|not yet|pending"
    r"|code|data|datasets?|benchmarks?|models?|weights|software)\s+(?:\w+\s+){0,3}$",
    re.I,
)

Fetch = Callable[[list], "dict[str, int | None]"]


@dataclass(frozen=True)
class Signal:
    """One fetched number.

    ``field`` is the ``traction`` key it fills and ``key`` names what a URL
    looks up. ``fetch`` reads up to ``batch`` keys in one HTTP request and
    returns a value for each key it read: an int, or None for a read of
    nothing known (HTTP 404). A key it leaves out was not read, and a raise
    fails the whole request; either way the key is retried next run. A key is
    read again ``refresh_hours`` after its last read, and one signal's
    requests are at least ``spacing_seconds`` apart.
    """

    field: str
    key: Callable[[str], "str | None"]
    fetch: Fetch
    batch: int = 1
    refresh_hours: float = REFRESH_HOURS
    spacing_seconds: float = 0.0


def one_per_request(read: Callable[[str], "int | None"]) -> Fetch:
    return lambda keys: {key: read(key) for key in keys}


def github_repo(url: str) -> str | None:
    """``owner/repo`` for a ``github.com/<owner>/<repo>[/...]`` URL that the repository's owners publish, else None."""
    parts = urlsplit(str(url or "").strip())
    if parts.hostname not in {"github.com", "www.github.com"}:
        return None
    segments = [segment for segment in parts.path.split("/") if segment]
    if len(segments) < 2:
        return None
    owner, repo = segments[0], segments[1].removesuffix(".git")
    if owner.lower() in GITHUB_RESERVED or not _GITHUB_NAME.match(owner) or not _GITHUB_NAME.match(repo):
        return None
    if len(segments) > 2 and segments[2].lower() in GITHUB_OPEN_PAGES:
        return None
    return f"{owner}/{repo}"


def arxiv_id(url: str) -> str | None:
    """The arXiv id without its version for an ``arxiv.org/abs/`` or ``/pdf/`` URL, else None."""
    parts = urlsplit(str(url or "").strip())
    if parts.hostname not in {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}:
        return None
    match = _ARXIV_PATH.match(parts.path)
    return match.group(1) if match else None


def _get(url: str, headers: dict[str, str] | None = None) -> bytes | None:
    """The body, or None on HTTP 404. Any other failure raises."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310 - fixed https hosts
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def _get_json(url: str, headers: dict[str, str] | None = None) -> Any:
    body = _get(url, {"Accept": "application/json", **(headers or {})})
    return None if body is None else json.loads(body.decode("utf-8"))


def _count(data: Any, field: str) -> int | None:
    value = data.get(field) if isinstance(data, dict) else None
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None


def github_token() -> str | None:
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


def fetch_github_stars(repo: str) -> int | None:
    token = github_token()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return _count(_get_json(f"https://api.github.com/repos/{repo}", headers), "stargazers_count")


def fetch_hf_upvotes(paper: str) -> int | None:
    return _count(_get_json(f"https://huggingface.co/api/papers/{paper}"), "upvotes")


def venue_accepted(comment: Any, journal_ref: Any) -> int:
    """1 when the paper has a journal reference or its comment says a venue accepted or published it."""
    if str(journal_ref or "").strip():
        return 1
    text = str(comment or "")
    return int(any(not _NOT_A_DECISION.search(text[: m.start()]) for m in _ACCEPTED.finditer(text)))


def parse_arxiv_feed(body: bytes, papers: list[str]) -> dict[str, int]:
    """``venue_accepted`` for each of ``papers`` the arXiv API answer holds."""
    wanted = set(papers)
    out: dict[str, int] = {}
    for entry in ET.fromstring(body).findall(f"{ATOM}entry"):
        match = _ARXIV_ENTRY_ID.search((entry.findtext(f"{ATOM}id") or "").strip())
        if match and match.group(1) in wanted:
            out[match.group(1)] = venue_accepted(entry.findtext(f"{ARXIV_NS}comment"), entry.findtext(f"{ARXIV_NS}journal_ref"))
    return out


def fetch_arxiv_accepted(papers: list[str]) -> dict[str, int]:
    body = _get(ARXIV_API.format(ids=",".join(papers), n=len(papers)), {"Accept": "application/atom+xml"})
    return {} if body is None else parse_arxiv_feed(body, papers)


SIGNALS: tuple[Signal, ...] = (
    Signal("github_stars", github_repo, one_per_request(fetch_github_stars)),
    Signal("hf_upvotes", arxiv_id, one_per_request(fetch_hf_upvotes)),
    # A comment rarely changes once posted, and the arXiv API asks for one request every 3 seconds.
    Signal("arxiv_accepted", arxiv_id, fetch_arxiv_accepted, batch=50, refresh_hours=24, spacing_seconds=3.0),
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


def _checks(entry: Any) -> dict[str, Any]:
    checks = entry.get("checked_at") if isinstance(entry, dict) else None
    return checks if isinstance(checks, dict) else {}


def refresh(
    store: dict[str, Any],
    urls: Iterable[str],
    now: datetime,
    *,
    signals: tuple[Signal, ...] = SIGNALS,
    max_requests: int = MAX_REQUESTS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, int]:
    """Read the signals that are due for ``urls`` into ``store`` in place; return counts for the log line.

    ``due``, ``read`` and ``failed`` count lookups (a signal for a key);
    ``requests`` counts HTTP requests.
    """
    items = store["items"]
    by_stored = {brief_ledger.normalize_url(url): url for url in urls}
    by_stored.pop("", None)
    # signal index -> key -> (oldest read, stored urls)
    due: list[dict[str, tuple[str, list[str]]]] = [{} for _ in signals]
    for stored, url in by_stored.items():
        checks = _checks(items.get(stored))
        for index, signal in enumerate(signals):
            key = signal.key(url)
            if not key:
                continue
            checked = brief_ledger.parse_ts(checks.get(signal.field))
            if checked is not None and now - checked < timedelta(hours=signal.refresh_hours):
                continue
            since, stored_urls = due[index].get(key, (None, []))
            stamp = checked.isoformat() if checked else ""
            due[index][key] = (stamp if since is None else min(since, stamp), [*stored_urls, stored])

    requests: list[tuple[str, int, list[str]]] = []
    for index, signal in enumerate(signals):
        keys = sorted(due[index], key=lambda k: due[index][k][0])
        for start in range(0, len(keys), max(1, signal.batch)):
            batch = keys[start : start + max(1, signal.batch)]
            requests.append((due[index][batch[0]][0], index, batch))
    requests.sort(key=lambda request: request[0])

    stats = {"due": sum(len(keys) for keys in due), "read": 0, "failed": 0, "requests": 0}
    last_request: dict[int, float] = {}
    for _, index, keys in requests[: max(0, max_requests)]:
        signal = signals[index]
        if index in last_request:
            wait = signal.spacing_seconds - (clock() - last_request[index])
            if wait > 0:
                sleep(wait)
        last_request[index] = clock()
        stats["requests"] += 1
        try:
            values = signal.fetch(keys)
        except Exception:  # one unreachable request must not stop the rest
            stats["failed"] += len(keys)
            continue
        for key in keys:
            if key not in values:
                stats["failed"] += 1
                continue
            for stored in due[index][key][1]:
                entry = items.setdefault(stored, {})
                if values[key] is None:
                    entry.pop(signal.field, None)
                else:
                    entry[signal.field] = values[key]
                entry["checked_at"] = {**_checks(entry), signal.field: now.isoformat()}
            stats["read"] += 1

    cutoff = now - timedelta(days=KEEP_DAYS)
    for stored in list(items):
        reads = [ts for ts in map(brief_ledger.parse_ts, _checks(items[stored]).values()) if ts]
        if not reads or max(reads) < cutoff:
            del items[stored]
    stats["stored"] = len(items)
    return stats


def _hn_reads(hn_store: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    entries = {key: entry for key, entry in (hn_store.get("items") or {}).items() if isinstance(entry, dict) and "points" in entry}
    # One URL can be submitted several times. Its pickup is its best
    # submission: a later one with no votes does not take the points back.
    by_url: dict[str, dict[str, Any]] = {}
    for entry in entries.values():
        url = brief_ledger.normalize_url(entry.get("url")) if entry.get("url") else ""
        if url and (url not in by_url or int(entry["points"]) > int(by_url[url]["points"])):
            by_url[url] = entry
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


def recap_urls(days: Iterable[str], reader_cfg: dict[str, Any], pool_dir: Path) -> list[str]:
    """URLs of the judged pool rows of ``days`` that a recap bundle can take and whose score a lookup can change."""
    specs = [deck_bundle.bundle_config(deck) for deck in deck_bundle.RECAP_DECKS]
    rows = judged_pool.load_pool_days(list(days), pool_dir=pool_dir).values()
    return [
        str(row.get("url") or row.get("key"))
        for row in rows
        if (row.get("url") or row.get("key")) and deck_bundle.recap_can_take(row, specs) and reader_rank.needs_vouch(row, reader_cfg)
    ]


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
    pool_dir: Path = judged_pool.POOL_DIR,
    signals: tuple[Signal, ...] = SIGNALS,
    max_requests: int = MAX_REQUESTS,
) -> dict[str, int]:
    days = ledger_days(now)
    reader_cfg = brief_ledger.load_reader_config()
    cards = {brief_ledger.normalize_url(url): url for url in ledger_urls(days, brief_dir)}
    try:
        recap = {brief_ledger.normalize_url(url): url for url in recap_urls(days, reader_cfg, pool_dir)}
    except Exception:  # a broken pool or config costs the recap lookups, never the ledger's
        recap = {}
    extra = [url for stored, url in recap.items() if stored not in cards]
    store = load_store(store_path)
    before = json.dumps(store, sort_keys=True)
    stats = {"cards": len(cards), "recap": len(extra)}
    stats.update(refresh(store, [*cards.values(), *extra], now, signals=signals, max_requests=max_requests))
    if json.dumps(store, sort_keys=True) != before:
        save_store(store, store_path)
    stats.update(stamp(days, store, hn_signal.load_store(hn_store_path), reader_cfg, brief_dir))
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
