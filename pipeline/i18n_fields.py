"""Which fields of a static page are translated, and how to walk them.

One table and one walk shared by the three places that must agree: the exporter
lists a page's translatable fields, the translator sends them, and the renderer
puts the translations back on the English source.

A field path names string values in a page's source object: ``summary``,
``editorial.tldr``, ``sections[].html``, ``open_questions[]``. ``[]`` means
every element of the list before it.
"""

from __future__ import annotations

import copy
import hashlib
import re
from collections import Counter
from typing import Any

Address = list[Any]  # dict keys (str) and list indexes (int), from the page root
Entry = tuple[Address, str]  # where an English string sits, and the string

SURFACE_CONTRACTS = {
    "daily": {
        "artifact_path": "data/i18n/<locale>/daily/<YYYY-MM-DD>.json",
        "translated_fields": [
            "title",
            "description",
            "intro",
            "highlights",
            "categories[].name",
            "categories[].summary",
            "categories[].articles[].title",
            "categories[].articles[].summary",
            "categories[].articles[].do_this",
        ],
        "preserve_fields": ["url", "source", "published", "slug", "story links", "topic", "do_this_quote"],
    },
    "weekly": {
        "artifact_path": "data/i18n/<locale>/weekly/<YYYY-Www>.json",
        "translated_fields": [
            "title",
            "description",
            "intro",
            "highlights",
            "categories[].name",
            "categories[].summary",
            "categories[].articles[].title",
            "categories[].articles[].summary",
            "categories[].articles[].do_this",
        ],
        "preserve_fields": ["url", "source", "published", "slug", "story links", "topic", "do_this_quote"],
    },
    "playbook": {
        "artifact_path": "data/i18n/<locale>/playbook/<YYYY-MM-DD>.json",
        "translated_fields": [
            "title",
            "intro[]",
            "cards[].title",
            "cards[].problem",
            "cards[].apply",
            "cards[].result",
            "cards[].evidence.note",
        ],
        "preserve_fields": [
            "date",
            "generated_at",
            "card_count",
            "cards[].id",
            "cards[].kind",
            "cards[].area",
            "cards[].effort",
            "cards[].source",
            "cards[].source_url",
            "cards[].source_sid",
            "cards[].published",
            "cards[].evidence.kind",
            "cards[].evidence.quote",
        ],
    },
    "story": {
        "artifact_path": "data/i18n/<locale>/story/<sid>.json",
        "translated_fields": ["title", "description", "summary", "why_it_matters"],
        "preserve_fields": ["url", "source", "published", "sid"],
    },
    "storyline": {
        "artifact_path": "data/i18n/<locale>/storyline/<slug>.json",
        # Every string of the narrative the page shows. A path must end at
        # strings: ``editorial`` alone names an object and collects nothing.
        "translated_fields": [
            "editorial.status.state", "editorial.status.detail", "editorial.status.reenable",
            "editorial.whats_new", "editorial.take_for_builders", "editorial.why_it_matters",
            "editorial.tldr",
            "editorial.beats[].kicker", "editorial.beats[].headline", "editorial.beats[].summary",
            "editorial.open_questions[]",
            "days[].items[].editor_note",
        ],
        "preserve_fields": ["slug", "member sids", "source urls", "published dates"],
    },
    "topic": {
        "artifact_path": "data/i18n/<locale>/topic/<slug>.json",
        "translated_fields": [
            "title", "question", "description", "summary", "guide.week.html", "guide.steps[].title",
            "guide.steps[].html",
            "patterns.html", "patterns.groups[].title", "patterns.groups[].html", "patterns.groups[].items[].title",
            "patterns.groups[].items[].flow[].agents[]", "patterns.groups[].items[].repeat", "patterns.groups[].items[].html",
            "sections[].html", "themes[].title", "themes[].summary", "entries[].title", "entries[].html",
        ],
        "preserve_fields": ["slug", "evidence", "related_storylines", "graph links"],
    },
    "foundations": {
        "artifact_path": "data/i18n/<locale>/foundations/<slug>.json",
        "translated_fields": ["title", "question", "description", "summary", "sections[].html"],
        "preserve_fields": ["slug", "evidence", "links", "updated"],
    },
}


def parse_path(path: str) -> list[str]:
    """``categories[].articles[].title`` as ``['categories', '[]', 'articles', '[]', 'title']``."""
    segments: list[str] = []
    for part in path.split("."):
        if part.endswith("[]"):
            segments.append(part[:-2])
            segments.append("[]")
        else:
            segments.append(part)
    return segments


def _collect(obj: Any, segments: list[str], address: Address, out: list[Entry]) -> None:
    if not segments:
        if isinstance(obj, str) and obj.strip():
            out.append((list(address), obj))
        return
    head, rest = segments[0], segments[1:]
    if head == "[]":
        if isinstance(obj, list):
            for i, item in enumerate(obj):
                _collect(item, rest, address + [i], out)
    elif isinstance(obj, dict) and head in obj:
        _collect(obj[head], rest, address + [head], out)


def entries(source: Any, fields: list[str]) -> list[Entry]:
    """Every non-empty string ``fields`` names in ``source``, with its address, in field order."""
    found: list[Entry] = []
    for path in fields:
        _collect(source, parse_path(path), [], found)
    return found


def value_at(root: Any, address: Address) -> Any:
    for key in address:
        if isinstance(key, int) and isinstance(root, list) and key < len(root):
            root = root[key]
        elif isinstance(key, str) and isinstance(root, dict) and key in root:
            root = root[key]
        else:
            return None
    return root


def set_at(root: dict[str, Any], address: Address, value: Any) -> None:
    """Set a value in a nested dict/list structure, creating containers as needed."""
    current: Any = root
    for i, key in enumerate(address[:-1]):
        following = address[i + 1]
        if isinstance(key, int):
            while len(current) <= key:
                current.append({} if isinstance(following, str) else [])
            current = current[key]
        else:
            if key not in current:
                current[key] = [] if isinstance(following, int) else {}
            current = current[key]
    last = address[-1]
    if isinstance(last, int):
        while len(current) <= last:
            current.append(None)
    current[last] = value


_TAG = re.compile(r"<[^>]*>")


_EMPHASIS = re.compile(r"</?(strong|em)>")


def markup_change(english: str, translated: str) -> str:
    """Why the page would not show ``translated`` in place of ``english`` (``same_markup``), or "" when it would."""
    def other(html: str) -> Counter:
        return Counter(tag for tag in _TAG.findall(html) if not _EMPHASIS.fullmatch(tag))

    stray = "a < outside a tag" if "<" in _TAG.sub("", translated) else ""
    if Counter(_TAG.findall(english)) == Counter(_TAG.findall(translated)):
        return stray
    wanted, got = other(english), other(translated)
    if wanted != got:
        return "; ".join(
            f"{label} {' '.join(sorted(tags.elements()))}" for label, tags in (("lost", wanted - got), ("added", got - wanted)) if tags
        )
    open_tags: list[str] = []
    for tag in _EMPHASIS.finditer(translated):
        name = tag.group(1)
        if f"<{name}>" not in english:
            return f"added <{name}>, which the English does not use"
        if not tag.group().startswith("</"):
            open_tags.append(name)
        elif not open_tags or open_tags.pop() != name:
            return f"</{name}> closes nothing"
    if open_tags:
        return f"<{open_tags[-1]}> left open"
    return stray


def same_markup(english: str, translated: str) -> bool:
    """True when the page can show ``translated`` in place of ``english``.

    A translated ``html`` field is written into the page as it is, and its text
    comes from a model that read untrusted articles. It must hold exactly the
    tags of ``english``, attributes included, in any order: word order differs
    between languages, so inline tags may move. One thing may differ: how many
    times it uses ``<strong>`` and ``<em>``, bare and then closed in order,
    where the English uses that tag too. A bold phrase often becomes two in another
    word order, and a translation refused for that was refused every night.
    """
    return not markup_change(english, translated)


def overlay(source: dict[str, Any], artifact: dict[str, Any], fields: list[str]) -> dict[str, Any]:
    """``source`` with each translated field of ``artifact`` in place of its English.

    Only the strings ``fields`` names are taken from the artifact. A field with
    no translation, or an ``html`` field whose translation changed the markup,
    stays in English.
    """
    localized = copy.deepcopy(source)
    for address, english in entries(source, fields):
        translated = value_at(artifact, address)
        if not isinstance(translated, str) or not translated.strip():
            continue
        if not shown(address, english, translated):
            continue
        set_at(localized, address, translated)
    return localized


# An artifact records, under FIELD_RECORD_KEY, the English each translated field
# came from: {"version": <field_version>, "fields": {"entries[3].html": <hash>}}.
# The translation itself stays where the renderer reads it, at that address.
FIELD_RECORD_KEY = "translated_from"
# From this length a field reads as a sentence, not a name (``is_complete``).
SENTENCE_CHARS = 40
# Surfaces whose translation the agent routine writes in the same run as the
# English one (.agents/skills/daily-summary, weekly-summary).
AGENT_TRANSLATED_SURFACES = frozenset({"daily", "weekly"})
# 64 bits: a collision inside one page (a few hundred strings) would reuse a
# wrong translation, and has a probability near 1e-15.
HASH_CHARS = 16

_PATH_SEGMENT = re.compile(r"\[(\d+)\]|\.?([^.\[\]]+)")


def field_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:HASH_CHARS]


def address_path(address: Address) -> str:
    """``['entries', 3, 'html']`` as ``entries[3].html``."""
    path = ""
    for key in address:
        path += f"[{key}]" if isinstance(key, int) else (f".{key}" if path else key)
    return path


def parse_address(path: str) -> Address:
    return [int(index) if index else key for index, key in _PATH_SEGMENT.findall(path)]


def field_record(page_entries: list[Entry], version: int) -> dict[str, Any]:
    return {"version": version, "fields": {address_path(a): field_hash(text) for a, text in page_entries}}


def stored_translations(artifact: dict[str, Any], version: int) -> dict[str, str]:
    """English hash -> translation, for every field the artifact's record lists under ``version``."""
    record = artifact.get(FIELD_RECORD_KEY)
    stored: dict[str, str] = {}
    if isinstance(record, dict) and record.get("version") == version and isinstance(record.get("fields"), dict):
        for path, digest in record["fields"].items():
            value = value_at(artifact, parse_address(path))
            if isinstance(value, str):
                stored.setdefault(digest, value)
    return stored


def shown(address: Address, english: str, translated: str) -> bool:
    """Whether the page shows ``translated`` for the field at ``address``: an
    ``html`` field only when its markup is the English one (``overlay``)."""
    return address[-1] != "html" or same_markup(english, translated)


def reusable(stored: dict[str, str], address: Address, english: str) -> str | None:
    """The stored translation of ``english`` (``stored_translations``), unless the page would not show it."""
    translated = stored.get(field_hash(english))
    return translated if translated is not None and shown(address, english, translated) else None


def is_complete(
    artifact: dict[str, Any], source: Any, fields: list[str], version: int, *, check_copies: bool = True
) -> bool:
    """False when the artifact's record misses a string ``fields`` names in ``source``,
    or holds a translation the page would not show.

    That happens when the contract gains a field, the record is of another
    version, or an ``html`` translation changed the markup. An artifact without
    a record was translated whole, by hand or by an agent, before records. It
    is complete unless a field still holds its English sentence: the contract
    has gained fields since, and such an artifact carries them as English
    copies. A short field may be a name that is the same in both languages.
    ``check_copies=False`` skips that for a surface an agent translates
    (``AGENT_TRANSLATED_SURFACES``): a recap keeps a paper's title in English
    on purpose, and no translator run would change it.
    """
    if not isinstance(artifact.get(FIELD_RECORD_KEY), dict):
        return not check_copies or not any(
            len(text) >= SENTENCE_CHARS and value_at(artifact, address) == text for address, text in entries(source, fields)
        )
    stored = stored_translations(artifact, version)
    return all(reusable(stored, address, text) is not None for address, text in entries(source, fields))
