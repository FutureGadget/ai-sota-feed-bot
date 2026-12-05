"""Importance packets for the editor desks.

The five desks (daily and weekly recaps, Playbook, wiki, Foundations) read
input bundles sorted newest-first with one number per article, Jev's
``judge_score``. That score saturates and ranks at chance against owner
grades, so nothing tells an agent which of 400 articles mattered. This module
computes the signals the site already holds and never passed on:

* how many distinct publishers covered the same event in the window,
* whether the article is a first-party launch post,
* how many points the event reached on Hacker News,
* how many daily recaps already carried it.

``ImportanceIndex.build`` groups every item collected in the window into
events before any deck filter or search quarantine, so a launch reported under
fifteen headlines is one event with its publisher count. ``annotate`` writes
the packet onto bundle articles, ``rank`` orders a bundle by it and
``must_consider`` returns a short list of events the agent must weigh.

Events reuse the feed's own clustering (``editorial._same_story_features``),
then join clusters whose titles carry the same ``model|version`` anchor
(``deck_select.event_tokens``). Weights live in ``config/importance.yaml``.
Every source file is optional: a missing or unreadable one degrades the
packet (``publishers`` falls to 1, ``hn_points`` to ``None``) and never raises
into a bundle build.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

import yaml
from dateutil import parser as dt_parser

try:
    import deck_select
    import editorial
    import hn_signal
    import judged_pool
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {"deck_select", "editorial", "hn_signal", "judged_pool"}:
        raise
    from pipeline import deck_select, editorial, hn_signal, judged_pool

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "importance.yaml"
RANKING_PATH = ROOT / "config" / "ranking.yaml"

# Items are collected after they are published; a run on day D can first see an
# article published on D-2 (same lag as deck_candidates.RUN_LAG_DAYS).
LOOKBACK_DAYS = 2
LAG_DAYS = 2
HN_PUBLISHER = "hackernews"
AGGREGATOR_HOSTS = {"news.google.com", "news.ycombinator.com"}


@dataclass(frozen=True)
class Importance:
    score: float
    publishers: int
    first_party: bool
    launch: bool
    hn_points: int | None
    recap_days: int
    event_id: str
    reasons: tuple[str, ...]


# --- config ---------------------------------------------------------------


def load_config(path: Path | None = None) -> dict[str, Any]:
    try:
        data = yaml.safe_load((path or CONFIG_PATH).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        data = None
    return data if isinstance(data, dict) else {}


def _tier(value: float | int | None, table: dict[Any, Any] | None) -> float:
    """Weight of the highest threshold ``value`` reaches, 0 below the lowest."""
    if value is None:
        return 0.0
    weight = 0.0
    for threshold, w in sorted((table or {}).items(), key=lambda kv: float(kv[0])):
        if value >= float(threshold):
            weight = float(w)
    return weight


def _deck_cfg(cfg: dict[str, Any], deck: str) -> dict[str, Any]:
    decks = cfg.get("decks") or {}
    if deck not in decks:
        raise ValueError(f"unknown deck {deck!r}; configured: {sorted(decks)}")
    return decks[deck] or {}


# --- reading the window's files ------------------------------------------


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        ts = dt_parser.parse(str(value))
    except (ValueError, TypeError, OverflowError):
        return None
    return _utc(ts)


def _days(start: datetime, end: datetime) -> list[str]:
    day = (start - timedelta(days=LOOKBACK_DAYS)).date()
    last = (end + timedelta(days=LAG_DAYS)).date()
    out = []
    while day <= last:
        out.append(day.isoformat())
        day += timedelta(days=1)
    return out


def _rows(data: Any) -> list[dict[str, Any]]:
    rows = data.get("items") if isinstance(data, dict) else data
    if isinstance(rows, dict):
        rows = list(rows.values())
    return [r for r in rows or [] if isinstance(r, dict)]


def _known(stamp: Any, as_of: datetime | None) -> bool:
    """Whether a row stamped ``stamp`` was on disk at ``as_of``. No stamp counts as known."""
    if as_of is None or not stamp:
        return True
    try:
        ts = _utc(datetime.fromisoformat(str(stamp).replace("Z", "+00:00")))
    except ValueError:
        ts = _parse_ts(stamp)
    return ts is None or ts <= as_of


def _source_rows(
    root: Path, start: datetime, end: datetime, diag: dict[str, Any], as_of: datetime | None = None
) -> Iterable[dict[str, Any]]:
    """Raw items, feed-run items and judged-pool rows, in that order.

    With ``as_of``, only rows a build at that time could read: raw items
    collected, runs finished and pool rows first seen by then.
    """
    days = _days(start, end)
    counts = {"raw": 0, "runs": 0, "pool": 0}
    for day in days:
        for row in _rows(_read(root / "data" / "raw" / day / "items.json")):
            if not _known(row.get("collected_at"), as_of):
                continue
            counts["raw"] += 1
            yield row
    index = _read(root / "data" / "processed" / "runs_index.json")
    lo, hi = start - timedelta(days=LOOKBACK_DAYS), end + timedelta(days=LAG_DAYS)
    for entry in index if isinstance(index, list) else []:
        run_at = _parse_ts(entry.get("run_at")) if isinstance(entry, dict) else None
        rel = entry.get("path") or entry.get("file") if isinstance(entry, dict) else None
        if run_at is None or not rel or not lo <= run_at <= hi or (as_of is not None and run_at > as_of):
            continue
        for row in _rows(_read(root / "data" / "processed" / "runs" / str(rel))):
            counts["runs"] += 1
            yield row
    for day in days:
        for row in _rows(_read(root / "data" / "quality" / "pool" / f"{day}.json")):
            if not _known(row.get("first_seen_run"), as_of):
                continue
            counts["pool"] += 1
            yield row
    diag["rows_read"] = counts


# --- publishers and flags ------------------------------------------------


def _publisher(item: dict[str, Any], role: str) -> str:
    """Distinct-publisher key: HN once, else publisher domain, URL host, source."""
    if role == "community" and item.get("source") == hn_signal.SOURCE:
        return HN_PUBLISHER
    domain = str(item.get("publisher_domain") or "").strip().lower()
    host = (urlparse(str(item.get("url") or "")).hostname or "").lower()
    for candidate in (domain, host):
        candidate = candidate.removeprefix("www.")
        if candidate and candidate not in AGGREGATOR_HOSTS:
            return candidate
    name = str(item.get("publisher_name") or "").strip().lower()
    return name or str(item.get("source") or "").strip().lower() or host


def _frontier_sources(cfg: dict[str, Any]) -> set[str]:
    slots = _read_yaml(RANKING_PATH).get("slots") or {}
    out: set[str] = set()
    for name in (cfg.get("launch") or {}).get("ranking_slots") or []:
        out.update(str(s) for s in (slots.get(name) or {}).get("sources") or [])
    return out


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return data if isinstance(data, dict) else {}


# --- the index ------------------------------------------------------------


def _group_stories(items: list[dict[str, Any]], ecfg: dict[str, Any]) -> list[list[int]]:
    """Greedy anchor clustering of ``editorial.cluster_items``, with blocking.

    ``cluster_items`` compares every item with every cluster anchor. Two
    titles can share a story only through two shared title tokens, an equal
    canonical URL or an equal normalized title, so each item is compared only
    with the anchors that share one of those. The anchor order and the
    first-match rule are the same, so the clusters are the feed's own.
    """
    feats = [editorial._features(item, ecfg) for item in items]
    order = sorted(range(len(items)), key=lambda i: (-editorial._specificity(feats[i]), i))
    anchors: list[int] = []
    members: list[list[int]] = []
    by_token: dict[str, list[int]] = defaultdict(list)
    by_url: dict[str, int] = {}
    by_title: dict[str, int] = {}
    for i in order:
        feat = feats[i]
        shared: Counter[int] = Counter()
        for token in feat["tokens"]:
            shared.update(by_token.get(token, ()))
        candidates = {c for c, n in shared.items() if n >= 2}
        url = editorial.canonical_url(items[i].get("url"))
        if url in by_url:
            candidates.add(by_url[url])
        if len(feat["norm_title"]) >= 12 and feat["norm_title"] in by_title:
            candidates.add(by_title[feat["norm_title"]])
        match = next(
            (
                c
                for c in sorted(candidates)
                if editorial._same_story_features(feat, feats[anchors[c]], items[i], items[anchors[c]], ecfg)
            ),
            None,
        )
        if match is not None:
            members[match].append(i)
            continue
        cluster = len(anchors)
        anchors.append(i)
        members.append([i])
        for token in feat["tokens"]:
            by_token[token].append(cluster)
        by_url.setdefault(url, cluster)
        by_title.setdefault(feat["norm_title"], cluster)
    return members


def _join_by_event_token(items: list[dict[str, Any]], clusters: list[list[int]]) -> list[list[int]]:
    """Merge clusters whose titles carry the same ``model|version`` anchor."""
    parent = list(range(len(clusters)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    first_with: dict[str, int] = {}
    for cluster, idxs in enumerate(clusters):
        for i in idxs:
            for token in deck_select.event_tokens(items[i]):
                other = first_with.setdefault(token, cluster)
                if find(other) != find(cluster):
                    parent[max(find(other), find(cluster))] = min(find(other), find(cluster))
    merged: dict[int, list[int]] = defaultdict(list)
    for cluster, idxs in enumerate(clusters):
        merged[find(cluster)].extend(idxs)
    return list(merged.values())


class ImportanceIndex:
    """Events for one window and the importance packet of any article in it."""

    def __init__(self, cfg: dict[str, Any], ecfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self._ecfg = ecfg
        self._frontier = _frontier_sources(cfg)
        self._events: dict[str, dict[str, Any]] = {}
        self._event_of_url: dict[str, str] = {}
        self._event_of_canon: dict[str, str] = {}
        self.diagnostics: dict[str, Any] = {"errors": []}

    @classmethod
    def build(
        cls,
        start: datetime,
        end: datetime,
        *,
        root: Path = ROOT,
        cfg: dict[str, Any] | None = None,
        as_of: datetime | None = None,
        hn_latest: bool = False,
        recaps: bool = True,
    ) -> "ImportanceIndex":
        """Index the window's events.

        ``as_of`` rebuilds the index a run at that time would have built: rows
        that reached disk later are left out, and so are Hacker News reads
        taken later unless ``hn_latest`` keeps the store's current ones.
        ``recaps=False`` leaves the recap tier at zero for every event.
        """
        start, end = _utc(start), _utc(end)
        as_of = _utc(as_of) if as_of is not None else None
        index = cls(cfg if cfg is not None else load_config(), editorial.load_config())
        try:
            items = index._collect(root, start, end, as_of)
            index._form_events(items)
            index._attach_hn(root, None if hn_latest else as_of)
            if recaps:
                index._attach_recaps(root, start, end)
        except Exception as exc:  # fail open: a degraded packet beats a failed bundle
            index.diagnostics["errors"].append(f"{type(exc).__name__}: {exc}")
        index.diagnostics["events"] = len(index._events)
        return index

    # steps ---------------------------------------------------------------

    def _collect(
        self, root: Path, start: datetime, end: datetime, as_of: datetime | None = None
    ) -> list[dict[str, Any]]:
        by_key: dict[str, dict[str, Any]] = {}
        for row in _source_rows(root, start, end, self.diagnostics, as_of):
            key = judged_pool.normalize_url(row.get("url"))
            if not key:
                continue
            kept = by_key.setdefault(key, {})
            for field, value in row.items():
                if value not in (None, "", [], {}) and kept.get(field) in (None, "", [], {}):
                    kept[field] = value
        items = []
        for key, item in by_key.items():
            published = _parse_ts(item.get("published")) or _parse_ts(item.get("collected_at"))
            if published is None or not start <= published <= end:
                continue
            item["url"] = item.get("url") or key
            item["_key"] = key
            items.append(item)
        items.sort(key=lambda it: it["_key"])
        self.diagnostics["items"] = len(items)
        return items

    def _form_events(self, items: list[dict[str, Any]]) -> None:
        try:
            clusters = _join_by_event_token(items, _group_stories(items, self._ecfg))
        except Exception as exc:
            self.diagnostics["errors"].append(f"clustering: {type(exc).__name__}: {exc}")
            clusters = [[i] for i in range(len(items))]
        for idxs in clusters:
            members = [items[i] for i in idxs]
            event_id = "ev-" + hashlib.sha1(min(m["_key"] for m in members).encode()).hexdigest()[:10]
            publishers = {
                _publisher(m, editorial.source_role(str(m.get("source") or ""), self._ecfg)) for m in members
            }
            self._events[event_id] = {
                "members": members,
                "publishers": len(publishers - {""}) or 1,
                "hn_points": None,
                "recap_days": set(),
            }
            for m in members:
                self._event_of_url[m["_key"]] = event_id
                self._event_of_canon.setdefault(editorial.canonical_url(m["url"]), event_id)

    def _attach_hn(self, root: Path, as_of: datetime | None = None) -> None:
        store = hn_signal.load_store(root / "data" / "processed" / "hn_signal.json")["items"]
        if as_of is not None:
            store = {
                key: entry
                for key, entry in store.items()
                if isinstance(entry, dict) and _known(entry.get("checked_at"), as_of)
            }
        by_url = {}
        for entry in store.values():
            if isinstance(entry, dict) and "points" in entry:
                by_url[judged_pool.normalize_url(entry.get("url"))] = entry
        for event in self._events.values():
            reads = []
            for m in event["members"]:
                entry = store.get(hn_signal.hn_id(m) or "") or by_url.get(m["_key"])
                if isinstance(entry, dict) and isinstance(entry.get("points"), (int, float)):
                    reads.append(int(entry["points"]))
            event["hn_points"] = max(reads) if reads else None

    def _attach_recaps(self, root: Path, start: datetime, end: datetime) -> None:
        day, last = start.date(), (end - timedelta(microseconds=1)).date()
        while day <= last:
            recap = _read(root / "data" / "daily" / f"{day.isoformat()}.json")
            for category in (recap or {}).get("categories") or [] if isinstance(recap, dict) else []:
                for article in (category or {}).get("articles") or []:
                    url = article.get("url") if isinstance(article, dict) else None
                    event_id = self._event_of_url.get(judged_pool.normalize_url(url)) or self._event_of_canon.get(
                        editorial.canonical_url(url)
                    )
                    if event_id:
                        self._events[event_id]["recap_days"].add(day.isoformat())
            day += timedelta(days=1)

    # lookup --------------------------------------------------------------

    def _flags(self, article: dict[str, Any]) -> tuple[bool, bool]:
        source = str(article.get("source") or "")
        role = editorial.source_role(source, self._ecfg)
        spec = self.cfg.get("launch") or {}
        first_party = role == "first_party"
        eligible = role in (spec.get("source_roles") or []) or source in self._frontier
        launch = eligible and bool(deck_select.event_tokens({**article, "source_role": role}))
        return first_party, launch

    def of(self, article: dict[str, Any], deck: str | None = None) -> Importance:
        """Packet for ``article``. Articles outside the window's events get publishers=1.

        ``deck`` selects the per-deck switches (``recap_days``); without it
        every tier counts.
        """
        key = judged_pool.normalize_url(article.get("url"))
        event_id = self._event_of_url.get(key) or self._event_of_canon.get(editorial.canonical_url(article.get("url")))
        event = self._events.get(event_id) if event_id else None
        first_party, launch = self._flags(article)
        publishers = event["publishers"] if event else 1
        hn_points = event["hn_points"] if event else None
        recap_days = len(event["recap_days"]) if event else 0
        tiers = self.cfg.get("tiers") or {}
        use_recaps = True if deck is None else bool(_deck_cfg(self.cfg, deck).get("recap_days", True))

        parts: list[tuple[float, str]] = [
            (_tier(publishers, tiers.get("publishers")), f"{publishers} publishers"),
            (float(tiers.get("first_party", 0)) if first_party else 0.0, "first-party source"),
            (float(tiers.get("launch", 0)) if launch else 0.0, ""),
            (_tier(hn_points, tiers.get("hn_points")), f"HN {hn_points} points"),
            (
                _tier(recap_days, tiers.get("recap_days")) if use_recaps else 0.0,
                f"in {recap_days} daily recap{'s' if recap_days != 1 else ''}",
            ),
        ]
        reasons = [text for weight, text in parts if weight and text]
        if launch:  # the launch tier includes the first-party tier, so one line covers both
            reasons = [r for r in reasons if r != "first-party source"]
            reasons.insert(0, "first-party launch" if first_party else "frontier-lab launch")
        return Importance(
            score=sum(weight for weight, _ in parts),
            publishers=publishers,
            first_party=first_party,
            launch=launch,
            hn_points=hn_points,
            recap_days=recap_days,
            event_id=event_id or "url-" + hashlib.sha1(key.encode()).hexdigest()[:10],
            reasons=tuple(reasons),
        )

    def events(self) -> list[dict[str, Any]]:
        """Every event with its members, for inspection and reports."""
        return [{"event_id": eid, **ev} for eid, ev in self._events.items()]


# --- the served Brief -----------------------------------------------------


def brief_index(
    run_at: datetime,
    *,
    root: Path = ROOT,
    cfg: dict[str, Any] | None = None,
    as_of: datetime | None = None,
    hn_latest: bool = False,
) -> ImportanceIndex:
    """The index one Brief ledger run reads: the ``brief.window_days`` up to ``run_at``."""
    cfg = cfg if cfg is not None else load_config()
    spec = cfg.get("brief") or {}
    start = _utc(run_at) - timedelta(days=float(spec.get("window_days", 3)))
    return ImportanceIndex.build(
        start, run_at, root=root, cfg=cfg, as_of=as_of, hn_latest=hn_latest, recaps=bool(spec.get("recap_days", False))
    )


def brief_packet(index: ImportanceIndex, card: dict[str, Any]) -> dict[str, Any]:
    """The packet a Brief card stores. It has no ``recap_days``: the Brief is upstream of the recaps."""
    packet = asdict(index.of(card))
    del packet["recap_days"]
    packet["reasons"] = list(packet["reasons"])
    return packet


# --- bundle helpers -------------------------------------------------------


def annotate(articles: list[dict[str, Any]], index: ImportanceIndex, deck: str) -> None:
    """Set ``article["importance"]`` on every article (reasons as a list)."""
    _deck_cfg(index.cfg, deck)
    for article in articles:
        packet = asdict(index.of(article, deck))
        packet["reasons"] = list(packet["reasons"])
        article["importance"] = packet


def _score(article: dict[str, Any]) -> float:
    return float((article.get("importance") or {}).get("score") or 0.0)


def _published(article: dict[str, Any]) -> float:
    ts = _parse_ts(article.get("published"))
    try:
        return ts.timestamp() if ts else 0.0
    except (OverflowError, OSError, ValueError):
        return 0.0


def rank(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Articles by importance score, then newest first. Stable; returns a new list."""
    return sorted(articles, key=lambda a: (-_score(a), -_published(a)))


def must_consider(
    articles: list[dict[str, Any]], deck: str, cfg: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """One entry per event scoring at least the deck's minimum, best first.

    The entry for an event is its highest-scoring article, preferring a
    first-party one, then the earliest. ``articles`` must be annotated.
    """
    cfg = cfg if cfg is not None else load_config()
    spec = _deck_cfg(cfg, deck).get("must_consider") or {}
    floor, limit = float(spec.get("min_score", 0)), int(spec.get("max_items", 0))
    best: dict[str, dict[str, Any]] = {}
    for article in articles:
        packet = article.get("importance")
        if not packet or _score(article) < floor:
            continue
        key = packet.get("event_id") or article.get("url")
        held = best.get(key)
        rank_key = (_score(article), bool(packet.get("first_party")), -_published(article))
        if held is None or rank_key > held["_rank"]:
            best[key] = {"article": article, "_rank": rank_key}
    chosen = rank([h["article"] for h in best.values()])[:limit]
    return [
        {
            "url": a.get("url"),
            "title": a.get("title"),
            "source": a.get("source"),
            "score": _score(a),
            "reasons": list(a["importance"].get("reasons") or []),
        }
        for a in chosen
    ]


def rank_bundle(
    deck: str,
    articles: list[dict[str, Any]],
    start: datetime,
    end: datetime,
    *,
    root: Path = ROOT,
    cfg: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Annotate, rank and list must-consider events for one desk's bundle.

    The one call every bundle builder makes. The index window runs from the
    earlier of ``start`` and the oldest article (late arrivals precede the
    window) to the later of ``end`` and the newest. Returns (articles ranked by
    importance, ``must_consider``, diagnostics for the bundle).

    Fails open: any error other than a missing module leaves ``articles`` as
    given, without ``importance``, with an empty list and the error recorded.
    """
    cfg = cfg if cfg is not None else load_config()
    started = time.perf_counter()
    diag: dict[str, Any] = {"config_version": cfg.get("version"), "items": 0, "events": 0, "errors": []}
    try:
        stamps = [t for t in (_parse_ts(a.get("published") or a.get("first_seen")) for a in articles) if t]
        window = (min([_utc(start), *stamps]), max([_utc(end), *stamps]))
        diag["window"] = [w.isoformat() for w in window]
        index = ImportanceIndex.build(*window, root=root, cfg=cfg)
        diag["errors"].extend(index.diagnostics.get("errors", []))
        diag["items"], diag["events"] = index.diagnostics.get("items", 0), index.diagnostics.get("events", 0)
        annotate(articles, index, deck)
        ranked, picks = rank(articles), must_consider(articles, deck, cfg)
    except ImportError:
        raise
    except Exception as exc:
        for article in articles:
            article.pop("importance", None)
        diag["errors"].append(f"{type(exc).__name__}: {exc}")
        ranked, picks = articles, []
    diag["build_seconds"] = round(time.perf_counter() - started, 2)
    return ranked, picks, diag
