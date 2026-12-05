"""Labels for the Brief rank scorecard, and their join to Brief cards.

Two label sets say which stories mattered on a day:

- **Silver:** the stories that day's daily recap carried (grade 1 each).
- **Gold:** owner grades (2 must-read, 1 useful, 0 should not be there) from
  the label files ``scripts/deck_replay.py --packet`` and
  ``scripts/feed_replay.py packet`` write.

A recap for day D is written from the bundle built at about 22:15 UTC on D,
which holds what arrived since the previous bundle. The Brief at that moment
shows the same 24 hours of arrivals, so a day is scored on the Brief as
served at its bundle's build time (``eval_time``).

Pure functions over loaded dicts, plus two small file readers. No network.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

try:
    import brief_ledger
    import deck_metrics
    import deck_select
    from feed_metrics import story_key as card_key
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {"brief_ledger", "deck_metrics", "deck_select", "feed_metrics"}:
        raise
    from pipeline import brief_ledger, deck_metrics, deck_select
    from pipeline.feed_metrics import story_key as card_key

ROOT = Path(__file__).resolve().parents[1]
DAILY_DIR = ROOT / "data" / "daily"

# Where a labeled story stands against the Brief at the scored moment.
SERVED = "served"  # in the cap-compliant list a reader scrolls
BEYOND_CAP = "beyond_cap"  # admitted, folded under "More from ..."
OUTSIDE_WINDOW = "outside_window"  # has a card, admitted outside these 24 hours
NOT_IN_LENS = "not_in_brief_lens"  # has a card the Brief lens leaves out (a release, a quarantined title)
BELOW_GATE = "below_gate"  # in the pool, rejected by the admission gate
NOT_ADMITTED = "not_admitted"  # passed the gate, no card (a quota, or the once-per-story rules)
NOT_IN_POOL = "not_in_pool"  # no pool row and no card: unjoined

# Join tiers, strongest first. The last two only look at cards being served,
# so a model launch is not matched to last week's card about the same model.
JOIN_TIERS = ("story_id", "url", "also_covered", "story_key", "event", "title")
STRATA = ("variant", "boundary", "recap_outside", "front")


def _read(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def norm_url(value: Any) -> str:
    return brief_ledger.normalize_url(value)


def norm_title(value: Any) -> str:
    """The feed API's title key (``lib/editorial.js`` normalizeTitle)."""
    title = re.sub(r"^(?:show\s+hn|hn)\s*:\s*", "", str(value or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", title).strip()


def eval_time(day: str, daily_dir: Path | None = None) -> datetime | None:
    """When the recap bundle for ``day`` was built; None when the day has no recap."""
    directory = daily_dir or DAILY_DIR
    for path in (directory / "input" / f"{day}.json", directory / f"{day}.json"):
        stamp = brief_ledger.parse_ts((_read(path, {}) or {}).get("generated_at"))
        if stamp is not None:
            return stamp
    return None


def silver_labels(day: str, daily_dir: Path | None = None) -> list[dict[str, Any]]:
    """One grade-1 label per article the day's recap carried, in recap order."""
    recap = _read((daily_dir or DAILY_DIR) / f"{day}.json", {}) or {}
    labels: list[dict[str, Any]] = []
    seen: set[str] = set()
    for category in recap.get("categories") or []:
        for article in category.get("articles") or []:
            url = norm_url(article.get("url"))
            if not url or url in seen:
                continue
            seen.add(url)
            labels.append(
                {
                    "id": f"url:{url}",
                    "url": article.get("url"),
                    "title": article.get("title") or "",
                    "source": article.get("source") or "",
                    "grade": 1.0,
                    "same_as": None,
                }
            )
    return labels


def gold_labels(path: Path) -> list[dict[str, Any]]:
    """The graded stories of one label file. Ungraded entries are not labels."""
    stories = (_read(path, {}) or {}).get("stories") or {}
    return [
        {
            "id": sid,
            "url": entry.get("url"),
            "title": entry.get("title") or "",
            "source": entry.get("source") or "",
            "grade": float(entry["grade"]),
            "same_as": entry.get("same_as"),
        }
        for sid, entry in stories.items()
        if isinstance(entry, dict) and entry.get("grade") is not None
    ]


def _event_token(title: Any, kind: Any = None) -> str:
    tokens = deck_select.event_tokens({"title": title, "type": kind or "news"})
    return next(iter(tokens)) if len(tokens) == 1 else ""


def _index(cards: Iterable[dict[str, Any]], key_of) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for card in cards:
        for key in key_of(card):
            if key:
                out.setdefault(key, []).append(card)
    return out


def join_labels(
    labels: list[dict[str, Any]],
    order: list[dict[str, Any]],
    cards: Iterable[dict[str, Any]],
    pool_rows: dict[str, dict[str, Any]],
    config: dict[str, Any],
    at: datetime,
    *,
    hours: int = 24,
) -> list[dict[str, Any]]:
    """Join labels to Brief cards and say where each labeled story stands.

    ``order`` is the Brief as served at ``at``. ``cards`` are all replayed
    ledger cards, which is how a story admitted on another day is told from
    one that never got a card. ``pool_rows`` (normalized URL -> row, the days
    up to ``at``) give a label's story key and its gate reason.

    Returns one row per labeled story: labels that reach the same card are
    one story with the highest grade. ``key`` is the card's story key when
    joined and the label's own otherwise, so an unserved story still counts
    in a recall denominator. ``rank`` is the 1-based place in ``order``.
    """
    cards = list(cards)
    rank = {card_key(card): place for place, card in enumerate(order, start=1)}
    beyond = {card_key(card) for card in order if card.get("beyond_cap")}
    tiers = {
        "story_id": _index(cards, lambda c: [card_key(c)]),
        "url": _index(cards, lambda c: [norm_url(c.get("url"))]),
        "also_covered": _index(
            cards, lambda c: [norm_url(e.get("url")) for e in c.get("also_covered") or [] if isinstance(e, dict)]
        ),
        "event": _index(order, lambda c: [_event_token(c.get("title"), c.get("type"))]),
        "title": _index(order, lambda c: [t for t in [norm_title(c.get("title"))] if len(t) >= 20]),
    }
    lo = at - timedelta(hours=hours)

    def nearest(found: list[dict[str, Any]]) -> dict[str, Any]:
        def distance(card: dict[str, Any]) -> tuple:
            key = card_key(card)
            admitted = brief_ledger.parse_ts(card.get("admitted_at"))
            gap = abs((admitted - at).total_seconds()) if admitted else float("inf")
            return (key not in rank, rank.get(key, 0), gap, key)

        return min(found, key=distance)

    def find(label: dict[str, Any], row: dict[str, Any] | None) -> tuple[dict[str, Any] | None, str | None]:
        url = norm_url(label.get("url"))
        lookups = {
            "story_id": str(label.get("id") or ""),
            "url": url,
            "also_covered": url,
            "story_key": brief_ledger.story_id(row) if row else "",
            "event": _event_token(label.get("title")),
            "title": norm_title(label.get("title")),
        }
        for tier in JOIN_TIERS:
            index = tiers["story_id"] if tier == "story_key" else tiers[tier]
            found = index.get(lookups[tier]) if lookups[tier] else None
            if found:
                return nearest(found), tier
        return None, None

    stories: dict[str, dict[str, Any]] = {}
    key_of_label: dict[str, str] = {}
    for label in labels:
        row = pool_rows.get(norm_url(label.get("url")))
        card, via = find(label, row)
        detail = ""
        if card is not None:
            key = card_key(card)
            if key in rank:
                status = BEYOND_CAP if key in beyond else SERVED
            else:
                admitted = brief_ledger.parse_ts(card.get("admitted_at"))
                if admitted is not None and lo <= admitted <= at:
                    status = NOT_IN_LENS
                else:
                    status = OUTSIDE_WINDOW
                    detail = "earlier" if admitted is not None and admitted < lo else "later"
        elif row is not None:
            key = brief_ledger.story_id(row) or str(label.get("id"))
            detail = brief_ledger.gate_reason(row, config) or ""
            status = BELOW_GATE if detail else NOT_ADMITTED
        else:
            key, status = str(label.get("id")), NOT_IN_POOL
        key_of_label[str(label.get("id"))] = key
        story = stories.get(key)
        if story is None:
            stories[key] = {
                "key": key,
                "grade": float(label.get("grade") or 0.0),
                "title": label.get("title") or "",
                "url": label.get("url") or "",
                "source": label.get("source") or "",
                "via": via,
                "status": status,
                "detail": detail,
                "rank": rank.get(key),
                "labels": 1,
            }
        else:
            story["grade"] = max(story["grade"], float(label.get("grade") or 0.0))
            story["labels"] += 1

    groups = deck_metrics.duplicate_groups({str(label.get("id")): label.get("same_as") for label in labels})
    for label_id, root in groups.items():
        key = key_of_label.get(label_id)
        if key in stories:
            stories[key].setdefault("group", key_of_label.get(root, root))
    for story in stories.values():
        story.setdefault("group", story["key"])
    return list(stories.values())


def join_summary(stories: list[dict[str, Any]]) -> dict[str, Any]:
    """How the labeled stories joined.

    ``resolved`` found a Brief card or a pool row, so the scorecard can say
    where the story stands; the rest are lost to the join. ``with_card`` found
    a card, by the tiers in ``via``.
    """
    via: dict[str, int] = {}
    for story in stories:
        tier = story.get("via") or "none"
        via[tier] = via.get(tier, 0) + 1
    with_card = sum(count for tier, count in via.items() if tier != "none")
    resolved = sum(1 for story in stories if story.get("status") != NOT_IN_POOL)
    return {
        "stories": len(stories),
        "resolved": resolved,
        "join_rate": round(resolved / len(stories), 4) if stories else None,
        "with_card": with_card,
        "card_rate": round(with_card / len(stories), 4) if stories else None,
        "via": dict(sorted(via.items())),
    }


def packet_sample(
    order: list[dict[str, Any]],
    stories: list[dict[str, Any]],
    *,
    per_day: int = 4,
    brief_size: int = 12,
    front_size: int = 5,
    rotate: int = 0,
    other_order: list[dict[str, Any]] | None = None,
    skip: Iterable[str] = (),
    only: Iterable[str] | None = None,
) -> list[tuple[str, str]]:
    """Which stories of one day to put in front of the owner: (story key, stratum).

    A grade only separates two rankings when it lands on a story they place
    differently, so the sample is taken where rankings differ:

    - ``variant``: stories in the top ``brief_size`` of exactly one of
      ``order`` and ``other_order`` (when a variant is given).
    - ``boundary``: the last Brief seat and the first story below it, then
      outward (ranks 12, 13, 11, 14, ...).
    - ``recap_outside``: stories the recap carried that the Brief did not
      show in its top ``brief_size``, ones with no card first.
    - ``front``: one front-page story, a different seat each day (``rotate``).

    One story is taken from each stratum in that order, round and round, until
    ``per_day`` are picked. ``skip`` holds keys already in the label file.
    ``only`` names the strata to sample; ``["variant"]`` with a high
    ``per_day`` is every story the two rankings seat differently, the set the
    plan's first ship gate reads.
    """
    visible = [card_key(card) for card in order if not card.get("beyond_cap")]
    top = visible[:brief_size]
    below = [card_key(card) for card in order if card_key(card) not in set(top)]
    inside = list(reversed(top))
    boundary = [key for pair in zip(inside, below) for key in pair]
    boundary += inside[len(below) :] + below[len(inside) :]

    variant: list[str] = []
    if other_order is not None:
        other_top = [card_key(card) for card in other_order if not card.get("beyond_cap")][:brief_size]
        moved = [(brief_size - place, key) for place, key in enumerate(top) if key not in set(other_top)]
        moved += [(brief_size - place, key) for place, key in enumerate(other_top) if key not in set(top)]
        variant = [key for _, key in sorted(moved)]

    unserved = [s["key"] for s in stories if s["grade"] >= 1 and s["status"] not in (SERVED, BEYOND_CAP)]
    folded = [
        s["key"]
        for s in stories
        if s["grade"] >= 1 and s["status"] in (SERVED, BEYOND_CAP) and s["key"] not in set(top)
    ]
    front = top[:front_size]
    start = rotate % len(front) if front else 0
    strata = [
        ("variant", variant),
        ("boundary", boundary),
        ("recap_outside", unserved + folded),
        ("front", front[start:] + front[:start]),
    ]
    wanted = set(STRATA if only is None else only)
    taken = set(skip)
    picks: list[tuple[str, str]] = []
    queues = [(name, iter(keys)) for name, keys in strata if name in wanted]
    while queues and len(picks) < per_day:
        for name, queue in list(queues):
            if len(picks) >= per_day:
                break
            key = next((k for k in queue if k not in taken), None)
            if key is None:
                queues.remove((name, queue))
                continue
            taken.add(key)
            picks.append((key, name))
    return picks
