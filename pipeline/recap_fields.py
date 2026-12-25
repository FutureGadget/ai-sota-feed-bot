"""The optional builder fields of a daily or weekly recap card.

- ``do_this``: one sentence a builder can act on this week. A number or a
  version in it must be in ``do_this_quote``, the source's own sentence.
- ``topic``: the slug of the Agent Know-How topic the story belongs to.

Both recap validators and every surface that shows the fields (recap pages,
emails) go through this module. A card without them is valid: every recap
published before 2026-12-25 has none.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping
from typing import Any

import recap_mix
import source_quotes

FIELDS = ("do_this", "do_this_quote", "topic")
MIN_CHARS, MAX_CHARS = 25, 200
# The weekly email carries the first three cards of a category.
MAX_POSITION = 3
_SENTENCE_BREAK = re.compile(r"(?<!\be\.g)(?<!\bi\.e)(?<!\bvs)[.!?][\"')\]]*\s+\S")
# A sentence that names nothing to do, or only tells the reader to look.
_FILLER = re.compile(
    r"^(?:this|these|that|it|the)\b|^(?:try|test|evaluate) (?:it|this)\b|^consider (?:whether|if)\b"
    r"|\bread the (?:post|article|paper|announcement|blog)\b|\bkeep an eye on\b|\bconsider whether\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z0-9][\w.-]{3,}")


def _cards(recap: Mapping[str, Any]) -> Iterator[tuple[str, int, dict]]:
    """Each card with where it is and its place in its category, from 1."""
    for ci, category in enumerate(recap.get("categories") or []):
        for ai, card in enumerate((category.get("articles") if isinstance(category, dict) else None) or []):
            if isinstance(card, dict):
                yield f"categories[{ci}].articles[{ai}]", ai + 1, card


def _restates(card: Mapping[str, Any]) -> bool:
    words = set(_WORD.findall(str(card["do_this"]).lower()))
    said = set(_WORD.findall(f"{card.get('title') or ''} {card.get('summary') or ''}".lower()))
    return len(words & said) >= 0.8 * len(words)


def _action_errors(where: str, place: int, card: Mapping[str, Any]) -> list[str]:
    action, quote = card.get("do_this"), card.get("do_this_quote")
    if action is None:
        return [f"{where} has 'do_this_quote' but no 'do_this'"] if quote is not None else []
    if not isinstance(action, str) or not MIN_CHARS <= len(action.strip()) <= MAX_CHARS:
        return [f"{where} 'do_this' must be one sentence of {MIN_CHARS} to {MAX_CHARS} characters; leave the field out when there is no action"]
    errors = []
    if "\n" in action or _SENTENCE_BREAK.search(action):
        errors.append(f"{where} 'do_this' must be one sentence")
    if _FILLER.search(action.strip()):
        errors.append(f"{where} 'do_this' names no concrete step; start with the verb and name what to change, or remove it")
    if _restates(card):
        errors.append(f"{where} 'do_this' repeats the title or summary; say what the reader does, or remove it")
    if quote is not None and (not isinstance(quote, str) or not quote.strip()):
        errors.append(f"{where} 'do_this_quote' must be the source's sentence, word for word")
        quote = None
    missing = source_quotes.missing_numbers(action, quote or "")
    if missing:
        errors.append(
            f"{where} 'do_this' states {', '.join(missing)}, which 'do_this_quote' does not. Open the source, copy the "
            "sentence with that number into 'do_this_quote' word for word, or remove the number"
        )
    if place > MAX_POSITION:
        errors.append(f"{where} has a 'do_this' in place {place} of its category; move the card into the first {MAX_POSITION}")
    return errors


def errors(deck: str, recap: Mapping[str, Any]) -> list[str]:
    """What is wrong with the fields, except whether a topic exists (``unknown_topics``)."""
    found = [
        f"{where} has '{field}'; it belongs on an article"
        for where, holder in [("the recap", recap)]
        + [(f"categories[{ci}]", c) for ci, c in enumerate(recap.get("categories") or []) if isinstance(c, dict)]
        for field in FIELDS
        if field in holder
    ]
    actions = 0
    for where, place, card in _cards(recap):
        found += _action_errors(where, place, card)
        actions += card.get("do_this") is not None
        if "topic" in card and not (isinstance(card["topic"], str) and card["topic"]):
            found.append(f"{where} 'topic' must be a topic slug; leave the field out when no topic fits")
    limit = recap_mix.recap_caps(deck)["max_actions"]
    if actions > limit:
        found.append(f"{actions} cards have a 'do_this'; the {deck} recap allows at most {limit}. Keep the most useful ones")
    return found


def unknown_topics(recap: Mapping[str, Any], topics: Collection[str]) -> list[str]:
    return [
        f"{where} 'topic' {card['topic']!r} is not a topic; use one of: {', '.join(sorted(topics))}"
        for where, _place, card in _cards(recap)
        if isinstance(card.get("topic"), str) and card["topic"] and card["topic"] not in topics
    ]


def topic_links(category: Mapping[str, Any], pages: Mapping[str, Any]) -> list[Any]:
    """For each card of ``category``, the page of its topic in ``pages``, or None.

    None for a topic without a page, and for one an earlier card of the
    category already links: the same line under four stories tells nothing new.
    """
    seen: set[str] = set()
    links = []
    for card in category.get("articles") or []:
        slug = card.get("topic") if isinstance(card, dict) else None
        links.append(pages.get(slug) if isinstance(slug, str) and slug not in seen else None)
        seen.add(str(slug))
    return links
