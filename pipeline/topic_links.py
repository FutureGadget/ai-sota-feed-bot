"""What the other sections hold for each Agent Know-How topic.

Nothing here is stored. Each routine writes one field in its own source file,
and every render joins them again:

- a Playbook card names its topic in ``topic_url``;
- a Foundations concept names its topics in ``related_topics``;
- a wiki entry (or a concept) names the stories it cites in ``evidence``;
- a daily or weekly recap card names its topic in ``topic``.

``build_playbook_index.py`` and ``build_foundations.py`` reject a card or a
concept without a topic, and ``build_wiki.py`` rejects a wiki that lost a topic
others link to (``linked_topics``, ``recap_topics``). The join itself skips a link it cannot
resolve, so one bad record never stops the hourly render; ``coverage`` counts
what it skipped for the daily ops summary.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

TOPIC_PREFIX = "/topic/"
PATTERN_RECHECK_DAYS = 30
# A measured result is worth more to a builder than a claimed one.
EVIDENCE_ORDER = {"source-measured": 0, "source-claimed": 1}


@dataclass(frozen=True)
class Technique:
    """One Playbook card as a topic page shows it."""

    id: str
    day: str
    text: dict[str, str]  # title, problem, apply and result in the page's language
    lang: str | None  # "en" on a localized page whose edition has no current translation
    effort: str
    evidence: str
    source: str
    source_url: str


@dataclass(frozen=True)
class Link:
    href: str
    title: str
    lang: str | None = None


@dataclass(frozen=True)
class TopicLinks:
    techniques: dict[str, list[Technique]] = field(default_factory=dict)  # topic slug -> cards, best first
    concepts: dict[str, list[Link]] = field(default_factory=dict)  # topic slug -> Foundations concepts
    stories: dict[str, list[Link]] = field(default_factory=dict)  # story sid -> pages that build on it


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _editions(data_dir: Path) -> Iterator[tuple[str, dict]]:
    for path in sorted((data_dir / "playbook").glob("[0-9]*.json")):
        edition = _read(path)
        if isinstance(edition, dict) and edition.get("status") not in ("draft", "withdrawn"):
            yield path.stem, edition


def _cards(edition: dict) -> Iterator[dict]:
    return (c for c in edition.get("cards") or [] if isinstance(c, dict))


def _concepts(data_dir: Path) -> dict[str, dict]:
    return (_read(data_dir / "foundations" / "index.json") or {}).get("concepts") or {}


def card_topic(card: dict) -> str:
    url = str(card.get("topic_url") or "")
    return url.removeprefix(TOPIC_PREFIX) if url.startswith(TOPIC_PREFIX) else ""


def published_cards(data_dir: Path) -> dict[str, dict]:
    """Every published card that names a topic, by id, oldest first, with its edition ``day``."""
    return {
        str(card.get("id")): {**card, "day": day}
        for day, edition in _editions(data_dir)
        for card in _cards(edition)
        if card_topic(card)
    }


def linked_topics(data_dir: Path) -> dict[str, list[str]]:
    """Each topic a published card or concept links to, with the ids that link to it."""
    out: dict[str, list[str]] = defaultdict(list)
    for _day, edition in _editions(data_dir):
        for card in _cards(edition):
            if card_topic(card):
                out[card_topic(card)].append(str(card.get("id")))
    for slug, concept in _concepts(data_dir).items():
        for topic in concept.get("related_topics") or []:
            out[topic["slug"]].append(slug)
    return dict(out)


def recap_topics(data_dir: Path) -> dict[str, list[str]]:
    """Each topic a daily or weekly recap card names, with the recaps that name it."""
    out: dict[str, list[str]] = defaultdict(list)
    for kind in ("daily", "weekly"):
        for path in sorted((data_dir / kind).glob("20*.json")):
            for category in (_read(path) or {}).get("categories") or []:
                for card in category.get("articles") or []:
                    if card.get("topic") and path.stem not in out[card["topic"]]:
                        out[card["topic"]].append(path.stem)
    return dict(out)


def topic_choices(data_dir: Path) -> list[dict[str, Any]]:
    """The topics a recap card's ``topic`` may name, for the input bundles."""
    nodes = (_read(data_dir / "wiki" / "index.json") or {}).get("nodes") or {}
    return [
        {"topic": slug, "area": node.get("area"), "title": node.get("title"), "summary": node.get("summary")}
        for slug, node in sorted(nodes.items())
    ]


def topic_pages(data_dir: Path, web_dir: Path, locale: str) -> dict[str, Link]:
    """The page of every topic, titled in ``locale`` while the English title is the one that was translated."""
    import home_sections
    import i18n_fields

    ctx = home_sections.Context(locale=locale, data_dir=data_dir, web_dir=web_dir)
    pages = {}
    for slug, node in ((_read(data_dir / "wiki" / "index.json") or {}).get("nodes") or {}).items():
        artifact = (ctx.read(f"i18n/{locale}/topic/{slug}.json") if ctx.localized else None) or {}
        record = artifact.get(i18n_fields.FIELD_RECORD_KEY) or {}
        current = (record.get("fields") or {}).get("title") == i18n_fields.field_hash(node["title"])
        title, lang = ctx.pick({"title": node["title"]}, {"title": artifact["title"]} if current and artifact.get("title") else None)
        links = ctx.links(f"{TOPIC_PREFIX}{slug}")
        pages[slug] = Link(links.get("localized_href", links["href"]), title["title"], lang.get("lang"))
    return pages


def technique_counts(data_dir: Path) -> dict[str, int]:
    """How many Playbook cards name each topic."""
    return Counter(card_topic(card) for _day, edition in _editions(data_dir) for card in _cards(edition))


def load(data_dir: Path, web_dir: Path, locale: str) -> TopicLinks:
    """The links of every topic and story, in ``locale``'s text where its translation is current."""
    import home_sections

    ctx = home_sections.Context(locale=locale, data_dir=data_dir, web_dir=web_dir)
    nodes = (_read(data_dir / "wiki" / "index.json") or {}).get("nodes") or {}
    techniques: dict[str, list[Technique]] = defaultdict(list)
    concepts: dict[str, list[Link]] = defaultdict(list)
    stories: dict[str, list[Link]] = defaultdict(list)

    def cite(sid: str, link: Link) -> None:
        if sid and link not in stories[sid]:
            stories[sid].append(link)

    for slug, node in nodes.items():
        for evidence in node.get("evidence") or []:
            cite(evidence.get("sid"), Link(f"{TOPIC_PREFIX}{slug}", node["title"]))

    for day, edition in _editions(data_dir):
        shown = home_sections.playbook_edition(ctx, day, edition, None)
        for card, text in shown.cards:
            topic = card_topic(card)
            if topic not in nodes or not all(text.values()):
                continue
            techniques[topic].append(
                Technique(
                    id=str(card.get("id")),
                    day=day,
                    text=text,
                    lang=shown.lang.get("lang"),
                    effort=str(card.get("effort") or ""),
                    evidence=str((card.get("evidence") or {}).get("kind") or ""),
                    source=str(card.get("source") or ""),
                    source_url=str(card.get("source_url") or ""),
                )
            )
            cite(card.get("source_sid"), Link(f"{TOPIC_PREFIX}{topic}", nodes[topic]["title"]))
    for cards in techniques.values():
        cards.sort(key=lambda t: (t.day, t.id), reverse=True)
        # Cards in the page's language come before the ones it can only show in English.
        cards.sort(key=lambda t: (t.lang is not None, EVIDENCE_ORDER.get(t.evidence, len(EVIDENCE_ORDER))))

    for slug, concept in _concepts(data_dir).items():
        if concept.get("status") != "active":
            continue
        artifact = ctx.translation("foundations", slug, concept)
        english = {"title": concept["title"]}
        shown_text, lang = ctx.pick(english, {"title": artifact["title"]} if artifact and artifact.get("title") else None)
        for topic in concept.get("related_topics") or []:
            if topic["slug"] in nodes:
                concepts[topic["slug"]].append(Link(f"/foundations/{slug}", shown_text["title"], lang.get("lang")))
        for evidence in concept.get("evidence") or []:
            cite(evidence.get("sid"), Link(f"/foundations/{slug}", concept["title"]))
    return TopicLinks(dict(techniques), dict(concepts), {sid: links for sid, links in stories.items() if links})


def patterns_to_recheck(data_dir: Path, today: date | None = None) -> dict[str, list[dict[str, str]]]:
    """topic -> its catalog patterns whose sources nobody opened for ``PATTERN_RECHECK_DAYS``, oldest first."""
    today = today or datetime.now(timezone.utc).date()
    nodes = (_read(data_dir / "wiki" / "index.json") or {}).get("nodes") or {}
    due = {
        slug: sorted(
            (
                {"id": item["id"], "title": item["title"], "checked": item["checked"]}
                for group in (node.get("patterns") or {}).get("groups") or []
                for item in group["items"]
                if (today - date.fromisoformat(item["checked"])).days >= PATTERN_RECHECK_DAYS
            ),
            key=lambda item: item["checked"],
        )
        for slug, node in nodes.items()
    }
    return {slug: items for slug, items in due.items() if items}


def coverage(data_dir: Path) -> dict[str, Any]:
    """How much of each section is linked, for the daily ops summary."""
    nodes = (_read(data_dir / "wiki" / "index.json") or {}).get("nodes") or {}
    cards = [(str(c.get("id")), card_topic(c)) for _day, edition in _editions(data_dir) for c in _cards(edition)]
    concepts = {
        slug: [t["slug"] for t in concept.get("related_topics") or []] for slug, concept in _concepts(data_dir).items()
    }
    linked = linked_topics(data_dir)
    return {
        "cards": len(cards),
        "concepts": len(concepts),
        "topics": len(nodes),
        "unlinked": sorted(
            [card for card, topic in cards if topic not in nodes]
            + [slug for slug, topics in concepts.items() if not topics or not set(topics) <= set(nodes)]
        ),
        "patterns_to_recheck": sum(len(due) for due in patterns_to_recheck(data_dir).values()),
        "topics_without_links": sorted(slug for slug in nodes if slug not in linked),
    }
