#!/usr/bin/env python3
"""Compile the agent-engineering wiki (markdown pages) into a served index.json.

This is the deterministic half of the LLM-wiki loop (Karpathy's pattern): the
``wiki-curator`` Claude Code routine writes the markdown sources under
``data/wiki/`` (the source of truth); this script reads them, validates the
schema invariants in ``config/wiki_schema.md``, symmetrizes the
obstacle<->solution edges, resolves evidence to real story titles, and emits
``data/wiki/index.json`` — the single artifact the static renderer and the
``/api/topics`` function read — plus the human catalog ``data/wiki/index.md``.
No LLM in this path.

Two kinds of source file:

- **topic pages** ``data/wiki/{obstacles,solutions}/<slug>.md`` — a short,
  word-capped overview (TL;DR, State of the art, Why it matters, Trade-offs),
  an optional ordered guide (What to do) and an optional pattern catalog
  (Patterns), whose numbers each carry a source,
  plus the page's declared ``themes``;
- **entries** ``data/wiki/entries/<slug>/<YYYY-MM-DD>-<name>.md`` — one dated,
  source-backed development filed under one theme of that topic. New sources
  become new entries; the overview is rewritten, never appended to.

Validation failures (dangling edges, unresolved evidence, over-length sections,
unknown themes) are collected and reported together; any failure exits non-zero
so a broken page is caught before publish, mirroring ``validate_narratives.py``.

    python pipeline/build_wiki.py [--check] [--slug SLUG]

``--check`` validates without writing. ``--slug`` reports only errors for that
topic (its page and its entries) — useful while other pages are mid-edit.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reader_rank  # noqa: E402
import topic_links  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
WIKI_DIR = DATA_DIR / "wiki"
ENTRIES_DIR = WIKI_DIR / "entries"
STORIES_INDEX = ROOT / "data" / "stories" / "index.json"
STORIES_DIR = ROOT / "data" / "stories"
WIKI_SOURCES = ROOT / "config" / "wiki_sources.yaml"
READER_RANK = ROOT / "config" / "reader_rank.yaml"
STORYLINES_INDEX = ROOT / "data" / "storylines" / "index.json"

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ENTRY_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-([a-z0-9][a-z0-9-]{0,80})$")
FRONT_MATTER_RE = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.DOTALL)

# Problem areas (the spine): every topic, obstacle or solution, belongs to one.
# Order is the order on /map. Keep in sync with config/wiki_schema.md.
AREAS: list[tuple[str, str]] = [
    ("evaluation", "Evals"),
    ("security", "Security"),
    ("orchestration", "Orchestration and planning"),
    ("memory", "Memory and context"),
    ("cost", "Cost"),
    ("latency", "Latency"),
    ("tool-use", "Tools and MCP"),
    ("reliability", "Reliability and scale"),
    ("observability", "Observability"),
    ("grounding", "Retrieval"),
    ("drift", "Model changes"),
]
AREA_LABELS = dict(AREAS)

# Overview sections allowed on a topic page, with their word caps. The caps keep
# a page readable in a minute; new material goes into entries, not here.
WHY_HEADING = "Why it matters for platform engineers"
GUIDE_HEADING = "What to do"
PATTERNS_HEADING = "Patterns"
SECTION_LIMITS: dict[str, int] = {
    "TL;DR": 80,
    GUIDE_HEADING: 650,
    PATTERNS_HEADING: 1700,
    "State of the art": 350,
    WHY_HEADING: 150,
    "Trade-offs": 200,
}
SECTIONS_BY_KIND = {
    "obstacle": ["TL;DR", GUIDE_HEADING, "State of the art", WHY_HEADING],
    "solution": ["TL;DR", GUIDE_HEADING, PATTERNS_HEADING, "State of the art", "Trade-offs", WHY_HEADING],
}
GUIDE_WEEK = "This week"
GUIDE_WEEK_LABELS = ["Day one", "Midweek", "End of week", "Later"]
GUIDE_WEEK_MAX_WORDS = 70
GUIDE_STOP = "When to stop"
GUIDE_LABELS = ("Do", "Saves", "Risk")
GUIDE_STEPS = (3, 8)
PATTERN_LABELS = ("How", "Use when", "Evidence", "Avoid when")
PATTERN_MAX_WORDS = 110
PATTERN_BOX_MAX_CHARS = 24
QUESTION_MAX_CHARS = 60
MAX_THEMES = 6
THEME_TITLE_MAX_CHARS = 80
THEME_SUMMARY_MAX_WORDS = 45
ENTRY_TITLE_MAX_CHARS = 110
ENTRY_BODY_MAX_WORDS = 130
ENTRY_MAX_EVIDENCE = 6
LATEST_ENTRIES = 20


class WikiError(Exception):
    """A schema/validation problem in the wiki source."""


class Errors:
    """Collects (slug, message) validation errors so a run reports them all."""

    def __init__(self) -> None:
        self.items: list[tuple[str, str]] = []

    def add(self, slug: str, message: str) -> None:
        self.items.append((slug, message))

    def for_slug(self, slug: str | None) -> list[str]:
        return [f"{s}: {m}" if s else m for s, m in self.items if slug is None or s in (slug, "")]


def split_front_matter(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    m = FRONT_MATTER_RE.match(text)
    if not m:
        raise WikiError(f"{path.name}: missing YAML front matter")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise WikiError(f"{path.name}: bad front matter: {e}") from e
    if not isinstance(meta, dict):
        raise WikiError(f"{path.name}: front matter is not a mapping")
    return meta, m.group(2)


def parse_page(path: Path) -> dict:
    """Parse one topic page into {meta..., 'sections': [(heading, body)]}."""
    meta, body = split_front_matter(path)
    meta["sections"] = parse_sections(body)
    meta["_file"] = path.name
    return meta


def parse_sections(body: str) -> list[tuple[str, str]]:
    """Split a markdown body on ``## Heading`` into ordered (heading, text)."""
    sections: list[tuple[str, str]] = []
    heading = None
    buf: list[str] = []
    for line in body.splitlines():
        h = re.match(r"^##\s+(.*)$", line)
        if h:
            if heading is not None:
                sections.append((heading, "\n".join(buf).strip()))
            heading = h.group(1).strip()
            buf = []
        elif heading is not None:
            buf.append(line)
    if heading is not None:
        sections.append((heading, "\n".join(buf).strip()))
    return sections


def md_inline(text: str) -> str:
    """Escape, then apply a tiny inline-markdown subset: links + bold + italic + code."""
    out = escape(text)
    out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?![*\w])", r"<em>\1</em>", out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return out


def md_plain(text: str) -> str:
    """The text ``md_inline`` would show: link text, and no emphasis or code marks.

    Line breaks stay, so a text without marks compiles to the same string as
    before and its translations stay current.
    """
    out = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", text)
    out = re.sub(r"\*\*([^*]+)\*\*", r"\1", out)
    out = re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?![*\w])", r"\1", out)
    return re.sub(r"`([^`]+)`", r"\1", out)


def md_to_html(text: str) -> str:
    """Render a section body: blank-line paragraphs + ``- ``/``* `` bullet lists."""
    blocks: list[str] = []
    para: list[str] = []
    items: list[str] = []

    def flush_para() -> None:
        if para:
            blocks.append("<p>" + md_inline(" ".join(para)) + "</p>")
            para.clear()

    def flush_list() -> None:
        if items:
            lis = "".join(f"<li>{md_inline(i)}</li>" for i in items)
            blocks.append(f"<ul>{lis}</ul>")
            items.clear()

    for line in text.splitlines():
        stripped = line.strip()
        bullet = re.match(r"^[-*]\s+(.*)$", stripped)
        if bullet:
            flush_para()
            items.append(bullet.group(1))
        elif not stripped:
            flush_para()
            flush_list()
        elif items and line.startswith((" ", "\t")):
            items[-1] += " " + stripped  # wrapped continuation of a bullet
        else:
            flush_list()
            para.append(stripped)
    flush_para()
    flush_list()
    return "\n".join(blocks)


LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
# A guide sentence ends before a capital, so "GPT-6.3 Astra" and "vs. 27" stay whole.
SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+(?=[\"*\[(`]*[A-Z])|\n\s*(?:\n|[-*]\s)")


def numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER_RE.findall(text)}


def parse_guide(slug: str, body: str, errors: Errors) -> list[dict]:
    """The blocks of a ``## What to do`` body: an optional ``### This week``,
    then ``### 1. Title`` ... ``### When to stop``."""
    lead, *blocks = re.split(r"^###\s+", body, flags=re.MULTILINE)
    where = f"'## {GUIDE_HEADING}'"
    if lead.strip():
        errors.add(slug, f"{where} starts with text before its first '###' heading")
    steps = []
    for block in blocks:
        heading, _, text = block.partition("\n")
        m = re.match(r"^(\d+)\.\s+(.+)$", heading.strip())
        steps.append({"n": int(m.group(1)) if m else None, "title": m.group(2) if m else heading.strip(), "body": text.strip()})
    week = steps[0] if steps and steps[0]["n"] is None and steps[0]["title"] == GUIDE_WEEK else None
    if week:
        labels = re.findall(r"^- \*\*([^*]+):\*\*\s+\S", week["body"], re.MULTILINE)
        if labels != GUIDE_WEEK_LABELS or len(re.findall(r"^\S", week["body"], re.MULTILINE)) != len(labels):
            errors.add(slug, f"'### {GUIDE_WEEK}' must be the bullets " + ", ".join(f"**{label}:**" for label in GUIDE_WEEK_LABELS) + ", in that order")
        if word_count(week["body"]) > GUIDE_WEEK_MAX_WORDS:
            errors.add(slug, f"'### {GUIDE_WEEK}' is {word_count(week['body'])} words (max {GUIDE_WEEK_MAX_WORDS})")
    numbered = steps[1:] if week else steps
    numbered, last = numbered[:-1], numbered[-1] if numbered else None
    if last is None or last["n"] is not None or last["title"] != GUIDE_STOP or not last["body"]:
        errors.add(slug, f"{where} must end with '### {GUIDE_STOP}' and its text")
        numbered = [s for s in steps if s is not week]
    if [s["n"] for s in numbered] != list(range(1, len(numbered) + 1)):
        errors.add(slug, f"{where} steps must be numbered 1, 2, 3 in order, got {[s['n'] for s in numbered]}")
    if not GUIDE_STEPS[0] <= len(numbered) <= GUIDE_STEPS[1]:
        errors.add(slug, f"{where} has {len(numbered)} steps ({GUIDE_STEPS[0]}-{GUIDE_STEPS[1]})")
    for step in numbered:
        missing = [label for label in GUIDE_LABELS if not re.search(rf"^\*\*{label}:\*\*\s+\S", step["body"], re.MULTILINE)]
        if missing:
            errors.add(slug, f"{where} step {step['n']} needs a line for " + ", ".join(f"**{label}:**" for label in missing))
    return steps


def parse_patterns(slug: str, body: str, errors: Errors) -> dict:
    """A ``## Patterns`` body: a lead, then ``### Group`` blocks of ``#### Pattern``.

    ``**Flow:** Lead → Worker + Worker → Lead`` becomes the boxes of the
    pattern's drawing: ``→`` separates steps, ``+`` separates agents that run
    side by side. The optional ``**Repeat:**`` line is the loop's exit rule.
    ``**Checked:**`` is the day someone last opened every source of the pattern.
    """
    where = f"'## {PATTERNS_HEADING}'"
    lead, *blocks = re.split(r"^###\s+", body, flags=re.MULTILINE)
    if not lead.strip():
        errors.add(slug, f"{where} must open with which pattern to start with")
    groups, seen = [], set()
    for block in blocks:
        head, *items = re.split(r"^####\s+", block, flags=re.MULTILINE)
        title, _, intro = head.partition("\n")
        group = {"title": title.strip(), "body": intro.strip(), "items": []}
        if not group["body"] or not items:
            errors.add(slug, f"{where} group {group['title']!r} needs a sentence and at least one '#### <pattern>'")
        for item in items:
            name, _, text = item.partition("\n")
            name = name.strip()
            fields = dict(re.findall(r"^\*\*(Flow|Repeat|Checked):\*\*[ \t]+(.+)$", text, re.MULTILINE))
            text = re.sub(r"^\*\*(?:Flow|Repeat|Checked):\*\*.*\n?", "", text, flags=re.MULTILINE).strip()
            flow = [[box.strip() for box in step.split("+")] for step in fields.get("Flow", "").split("→")]
            pid = "pattern-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            at = f"{where} pattern {name!r}"
            if pid in seen:
                errors.add(slug, f"{at} is there twice")
            seen.add(pid)
            if len(flow) < 2 or not all(box and len(box) <= PATTERN_BOX_MAX_CHARS for step in flow for box in step):
                errors.add(slug, f"{at} needs '**Flow:** A → B + C → D' with names of 1-{PATTERN_BOX_MAX_CHARS} chars")
            checked = fields.get("Checked", "").strip()
            if not is_past_day(checked):
                errors.add(slug, f"{at} needs '**Checked:** YYYY-MM-DD', the day its sources were last opened (not a future day)")
            missing = [label for label in PATTERN_LABELS if not re.search(rf"^\*\*{label}:\*\*\s+\S", text, re.MULTILINE)]
            if missing:
                errors.add(slug, f"{at} needs a line for " + ", ".join(f"**{label}:**" for label in missing))
            if word_count(text) > PATTERN_MAX_WORDS:
                errors.add(slug, f"{at} is {word_count(text)} words (max {PATTERN_MAX_WORDS})")
            group["items"].append({"id": pid, "title": name, "flow": flow, "repeat": fields.get("Repeat", "").strip(), "checked": checked, "body": text})
        groups.append(group)
    if not groups:
        errors.add(slug, f"{where} has no '### <group>'")
    return {"body": lead.strip(), "groups": groups}


def pattern_blocks(patterns: dict) -> list[dict]:
    """Every text of a catalog that ``check_sources`` reads, with its place."""
    blocks = [{"where": f"'## {PATTERNS_HEADING}' lead", "title": "", "body": patterns["body"]}]
    for group in patterns["groups"]:
        for part in (group, *group["items"]):
            text = f"{part['body']}\n\n{part.get('repeat', '')}".strip()
            blocks.append({"where": f"'## {PATTERNS_HEADING}' {part['title']!r}", "title": part["title"], "body": text})
    return blocks


def is_past_day(value: str) -> bool:
    """True for a YYYY-MM-DD that is today or earlier, anywhere on Earth."""
    try:
        return date.fromisoformat(value) <= (datetime.now(timezone.utc) + timedelta(hours=14)).date()
    except ValueError:
        return False


def site(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def story_urls(sids: set[str], stories: dict) -> dict[str, str]:
    """sid -> URL, from the month files that hold ``sids``."""
    found: dict[str, str] = {}
    for month in sorted({str(stories[sid].get("month")) for sid in sids if sid in stories}):
        path = STORIES_DIR / f"{month}.json"
        for sid, story in (json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}).items():
            if sid in sids:
                found[sid] = str(story.get("url") or "")
    return found


def check_credible(slug: str, patterns: dict, entries: dict[str, list[dict]], cards: dict[str, dict], stories: dict, errors: Errors) -> dict[str, list[str]]:
    """Refuse a catalog link that rests on a site outside ``config/wiki_sources.yaml``
    and the owner's known publishers. Returns pattern id -> the sites it rests on.

    An entry or a card is as good as the pages behind it, so all of them count.
    """
    allowed = yaml.safe_load(WIKI_SOURCES.read_text(encoding="utf-8"))
    vouch = yaml.safe_load(READER_RANK.read_text(encoding="utf-8"))["score"]["vouch"]
    credible = [*allowed["papers"], *allowed["publishers"], *vouch["publishers"]]
    by_link = {f"/topic/{topic}#{e['id']}": e["evidence"] for topic, items in entries.items() for e in items}
    card_urls = {f"{card['topic_url']}#{card_id}": str(card.get("source_url") or "") for card_id, card in cards.items()}
    parts = [("", f"'## {PATTERNS_HEADING}' lead", patterns["body"])]
    for group in patterns["groups"]:
        parts.append(("", f"'## {PATTERNS_HEADING}' {group['title']!r}", group["body"]))
        parts += [(item["id"], f"'## {PATTERNS_HEADING}' {item['title']!r}", item["body"]) for item in group["items"]]
    links = {part: [href for _, href in LINK_RE.findall(body)] for _, part, body in parts}
    urls = story_urls({sid for hrefs in links.values() for href in hrefs for sid in by_link.get(href, [])}, stories)
    sites: dict[str, list[str]] = {}
    for pid, where, body in parts:
        found = []
        for href in links[where]:
            behind = [urls.get(sid, "") for sid in by_link[href]] if href in by_link else [card_urls[href]] if href in card_urls else [href] if href.startswith("http") else []
            for url in behind:
                if not reader_rank.known_publisher(url, credible):
                    errors.add(slug, f"{where}: {href} rests on {site(url) or 'no known page'}, which is not a paper or a publisher in config/wiki_sources.yaml or config/reader_rank.yaml")
                elif site(url) not in found:
                    found.append(site(url))
        evidence = re.search(r"^\*\*Evidence:\*\*(.*?)(?=^\*\*|\Z)", body, re.MULTILINE | re.DOTALL)
        if pid and not (evidence and any(href.startswith("http") or href in by_link or href in card_urls for _, href in LINK_RE.findall(evidence.group(1)))):
            errors.add(slug, f"{where}: **Evidence:** needs a link to its source")
        if pid:
            sites[pid] = found
    return sites


def compiled_patterns(patterns: dict, sites: dict[str, list[str]]) -> dict:
    return {
        "html": md_to_html(patterns["body"]),
        "groups": [
            {
                "title": group["title"],
                "html": md_to_html(group["body"]),
                "items": [
                    {
                        "id": item["id"],
                        "title": item["title"],
                        "flow": [{"agents": step} for step in item["flow"]],
                        **({"repeat": item["repeat"]} if item["repeat"] else {}),
                        "html": md_to_html(item["body"]),
                        "checked": item["checked"],
                        "sites": sites[item["id"]],
                    }
                    for item in group["items"]
                ],
            }
            for group in patterns["groups"]
        ],
    }


def check_sources(slug: str, blocks: list[dict], anchors: set[str], entries: dict[str, list[dict]], cards: dict[str, dict], pages: dict, errors: Errors) -> None:
    """Check each link and number of a guide's or a catalog's ``blocks`` ({where, title, body}).

    A number needs a source link in its own sentence. When the sentence links
    only to entries and cards, one of them must also state the number.
    ``anchors`` are the places on the page itself that a block may link to.
    """
    texts = {f"/topic/{topic}#{e['id']}": f"{e['title']} {e['body']}" for topic, items in entries.items() for e in items}
    for card_id, card in cards.items():
        texts[f"{card['topic_url']}#{card_id}"] = " ".join(str(card.get(k) or "") for k in ("title", "problem", "apply", "result"))
    for block in blocks:
        where = block["where"]
        if numbers(block["title"]):
            errors.add(slug, f"{where}: a title holds no numbers; put them in the text next to a source link")
        for sentence in filter(None, (s.strip() for s in SENTENCE_END_RE.split(block["body"]) if s)):
            sources = []
            for _, href in LINK_RE.findall(sentence):
                if href in texts or re.match(r"^https?://[^\s/]+\.[^\s]+$", href):
                    sources.append(href)
                elif href not in anchors and not (href.startswith("/topic/") and href.removeprefix("/topic/") in pages):
                    errors.add(slug, f"{where}: {href} is not a wiki entry (/topic/<its topic>#<entry id>), a published Playbook card (/topic/<its topic>#<card id>), a topic page, a step (#step-<n>), a pattern (#pattern-<name>) or an http(s) source")
            stated = numbers(re.sub(r"`[^`]*`", "", LINK_RE.sub(r"\1", sentence)))
            if not stated:
                continue
            if not sources:
                errors.add(slug, f"{where}: a number has no source link in its sentence: \"{sentence[:90]}\"")
            elif all(href in texts for href in sources):
                unknown = stated - set().union(*(numbers(texts[href]) for href in sources))
                if unknown:
                    errors.add(slug, f"{where}: {', '.join(sorted(unknown))} is in none of {', '.join(sources)}")


def word_count(text: str) -> int:
    plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text or "")
    return len(plain.split())


def as_list(value) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return [str(v) for v in value]


def as_date(value) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    return str(value or "").strip()


def load_pages(errors: Errors) -> dict[str, dict]:
    pages: dict[str, dict] = {}
    for sub in ("obstacles", "solutions"):
        d = WIKI_DIR / sub
        if not d.is_dir():
            continue
        for path in sorted(d.glob("*.md")):
            try:
                page = parse_page(path)
            except WikiError as e:
                errors.add(path.stem, str(e))
                continue
            slug = str(page.get("slug") or "")
            if not SLUG_RE.match(slug):
                errors.add(path.stem, f"{path.name}: invalid slug {slug!r}")
                continue
            if slug != path.stem:
                errors.add(path.stem, f"{path.name}: slug {slug!r} != filename stem")
                continue
            if slug in pages:
                errors.add(slug, f"duplicate slug {slug!r}")
                continue
            kind = page.get("kind")
            expected = "obstacle" if sub == "obstacles" else "solution"
            if kind != expected:
                errors.add(slug, f"{path.name}: page under {sub}/ must be kind: {expected}")
                continue
            if page.get("area") not in AREA_LABELS:
                errors.add(slug, f"`area:` {page.get('area')!r} is not one of {', '.join(AREA_LABELS)}")
            validate_page_body(slug, page, errors)
            page["_themes"] = parse_themes(slug, page.get("themes"), errors)
            pages[slug] = page
    return pages


def validate_page_body(slug: str, page: dict, errors: Errors) -> None:
    allowed = SECTIONS_BY_KIND[page["kind"]]
    seen: set[str] = set()
    for heading, body in page["sections"]:
        if heading not in allowed:
            errors.add(
                slug,
                f"section '## {heading}' is not allowed on a {page['kind']} page "
                f"(allowed: {', '.join(allowed)}); new developments go in entries",
            )
            continue
        if heading in seen:
            errors.add(slug, f"duplicate section '## {heading}'")
        seen.add(heading)
        n = word_count(body)
        if n > SECTION_LIMITS[heading]:
            errors.add(
                slug,
                f"'## {heading}' is {n} words (max {SECTION_LIMITS[heading]}); "
                "rewrite it tighter and move specifics into entries",
            )
    if not any(h == "TL;DR" and b for h, b in page["sections"]):
        errors.add(slug, "missing required TL;DR section")
    page["_question"] = " ".join(str(page.get("question") or "").split())
    if len(page["_question"]) > QUESTION_MAX_CHARS:
        errors.add(slug, f"`question:` is {len(page['_question'])} chars (max {QUESTION_MAX_CHARS})")
    guide = next((b for h, b in page["sections"] if h == GUIDE_HEADING), None)
    page["_guide"] = parse_guide(slug, guide, errors) if guide is not None else []
    patterns = next((b for h, b in page["sections"] if h == PATTERNS_HEADING), None)
    page["_patterns"] = parse_patterns(slug, patterns, errors) if patterns is not None else None
    if guide is not None and not page["_question"]:
        errors.add(slug, f"a page with '## {GUIDE_HEADING}' needs `question:`, the problem as a builder would search for it")


def parse_themes(slug: str, raw, errors: Errors) -> list[dict]:
    themes: list[dict] = []
    if not raw:
        errors.add(slug, "front matter needs at least one theme under `themes:`")
        return themes
    if not isinstance(raw, list):
        errors.add(slug, "`themes:` must be a list of {key, title, summary}")
        return themes
    if len(raw) > MAX_THEMES:
        errors.add(slug, f"{len(raw)} themes (max {MAX_THEMES}); merge related themes")
    keys: set[str] = set()
    for t in raw:
        if not isinstance(t, dict):
            errors.add(slug, f"theme {t!r} must be a mapping with key/title/summary")
            continue
        key = str(t.get("key") or "")
        title = " ".join(str(t.get("title") or "").split())
        summary = " ".join(str(t.get("summary") or "").split())
        if not SLUG_RE.match(key):
            errors.add(slug, f"theme key {key!r} must match {SLUG_RE.pattern}")
            continue
        if key in keys:
            errors.add(slug, f"duplicate theme key {key!r}")
            continue
        keys.add(key)
        if not title:
            errors.add(slug, f"theme {key!r} needs a title")
        elif len(title) > THEME_TITLE_MAX_CHARS:
            errors.add(slug, f"theme {key!r} title is {len(title)} chars (max {THEME_TITLE_MAX_CHARS})")
        if not summary:
            errors.add(slug, f"theme {key!r} needs a one-sentence summary")
        elif word_count(summary) > THEME_SUMMARY_MAX_WORDS:
            errors.add(
                slug,
                f"theme {key!r} summary is {word_count(summary)} words (max {THEME_SUMMARY_MAX_WORDS})",
            )
        themes.append({"key": key, "title": title, "summary": summary})
    return themes


def load_entries(pages: dict[str, dict], errors: Errors) -> dict[str, list[dict]]:
    """Read data/wiki/entries/<slug>/*.md into {slug: [entry, ...]}."""
    out: dict[str, list[dict]] = {slug: [] for slug in pages}
    if not ENTRIES_DIR.is_dir():
        return out
    for topic_dir in sorted(p for p in ENTRIES_DIR.iterdir() if p.is_dir()):
        slug = topic_dir.name
        if slug not in pages:
            errors.add(slug, f"entries/{slug}/ has no matching topic page")
            continue
        theme_keys = {t["key"] for t in pages[slug]["_themes"]}
        for path in sorted(topic_dir.iterdir()):
            rel = f"entries/{slug}/{path.name}"
            if path.suffix != ".md" or not path.is_file():
                errors.add(slug, f"{rel}: only <YYYY-MM-DD>-<name>.md entry files belong here")
                continue
            fm = ENTRY_FILE_RE.match(path.stem)
            if not fm:
                errors.add(slug, f"{rel}: filename must be <YYYY-MM-DD>-<name>.md")
                continue
            try:
                meta, body = split_front_matter(path)
            except WikiError as e:
                errors.add(slug, f"{rel}: {e}")
                continue
            entry_date = as_date(meta.get("date"))
            title = " ".join(str(meta.get("title") or "").split())
            theme = str(meta.get("theme") or "")
            body = body.strip()
            if not DATE_RE.match(entry_date):
                errors.add(slug, f"{rel}: `date:` must be YYYY-MM-DD")
            elif entry_date != fm.group(1):
                errors.add(slug, f"{rel}: filename date {fm.group(1)} != date {entry_date}")
            if not title:
                errors.add(slug, f"{rel}: missing title")
            elif len(title) > ENTRY_TITLE_MAX_CHARS:
                errors.add(slug, f"{rel}: title is {len(title)} chars (max {ENTRY_TITLE_MAX_CHARS})")
            if theme not in theme_keys:
                errors.add(slug, f"{rel}: theme {theme!r} is not declared on the {slug} page")
            if not body:
                errors.add(slug, f"{rel}: empty body")
            elif re.search(r"^#{1,6}\s", body, re.MULTILINE):
                errors.add(slug, f"{rel}: entry bodies are plain paragraphs/bullets, no headings")
            elif word_count(body) > ENTRY_BODY_MAX_WORDS:
                errors.add(
                    slug, f"{rel}: body is {word_count(body)} words (max {ENTRY_BODY_MAX_WORDS})"
                )
            evidence = as_list(meta.get("evidence"))
            if not evidence:
                errors.add(slug, f"{rel}: needs at least one evidence sid")
            elif len(evidence) > ENTRY_MAX_EVIDENCE:
                errors.add(slug, f"{rel}: {len(evidence)} evidence sids (max {ENTRY_MAX_EVIDENCE})")
            also = as_list(meta.get("also"))
            for other in also:
                if other == slug or other not in pages:
                    errors.add(slug, f"{rel}: `also` names unknown or own topic {other!r}")
            out[slug].append(
                {
                    "id": path.stem,
                    "topic": slug,
                    "date": entry_date,
                    "title": title,
                    "theme": theme,
                    "body": body,
                    "evidence": evidence,
                    "also": [o for o in also if o != slug and o in pages],
                }
            )
    for slug, entries in out.items():
        entries.sort(key=lambda e: (e["date"], e["id"]), reverse=True)
        used = {e["theme"] for e in entries}
        for t in pages[slug]["_themes"]:
            if t["key"] not in used:
                errors.add(slug, f"theme {t['key']!r} has no entries; remove it or file one")
    return out


def symmetrize(pages: dict[str, dict], errors: Errors) -> None:
    """Make obstacle.solutions <-> solution.obstacles consistent; reject dangling."""
    sol_of: dict[str, set[str]] = {s: set() for s in pages}
    obs_of: dict[str, set[str]] = {s: set() for s in pages}
    for slug, p in pages.items():
        for other in as_list(p.get("solutions")):
            if other not in pages or pages[other]["kind"] != "solution":
                errors.add(slug, f"links to unknown solution {other!r}")
                continue
            sol_of[slug].add(other)
            obs_of[other].add(slug)
        for other in as_list(p.get("obstacles")):
            if other not in pages or pages[other]["kind"] != "obstacle":
                errors.add(slug, f"links to unknown obstacle {other!r}")
                continue
            obs_of[slug].add(other)
            sol_of[other].add(slug)
    for slug, p in pages.items():
        p["_solutions"] = sorted(sol_of[slug])
        p["_obstacles"] = sorted(obs_of[slug])


def build_index(
    pages: dict[str, dict], entries: dict[str, list[dict]], errors: Errors
) -> dict:
    stories = json.loads(STORIES_INDEX.read_text()) if STORIES_INDEX.exists() else {}
    sl_index = json.loads(STORYLINES_INDEX.read_text()) if STORYLINES_INDEX.exists() else {}
    sl_labels = {
        str(s.get("slug")): s.get("label") or s.get("slug")
        for s in (sl_index.get("storylines") or [])
        if isinstance(s, dict) and s.get("slug")
    }

    def title_of(slug: str) -> str:
        return str(pages[slug].get("title") or slug)

    def resolve(slug: str, sids: list[str], where: str) -> list[dict]:
        out = []
        for sid in sids:
            rec = stories.get(sid)
            if rec is None:
                errors.add(slug, f"{where}: evidence sid {sid} not in stories index")
                continue
            out.append({"sid": sid, "title": rec.get("title") or sid})
        return out

    compiled: dict[str, list[dict]] = {}
    for slug, items in entries.items():
        compiled[slug] = [
            {
                "id": e["id"],
                "topic": slug,
                "date": e["date"],
                "title": e["title"],
                "theme": e["theme"],
                "html": md_to_html(e["body"]),
                "evidence": resolve(slug, e["evidence"], f"entries/{slug}/{e['id']}.md"),
                "also": [{"slug": o, "title": title_of(o)} for o in e["also"]],
            }
            for e in items
        ]

    cross: dict[str, list[dict]] = {slug: [] for slug in pages}
    for slug, items in compiled.items():
        for e in items:
            for o in e["also"]:
                cross[o["slug"]].append(
                    {
                        "id": e["id"],
                        "topic": slug,
                        "topic_title": title_of(slug),
                        "date": e["date"],
                        "title": e["title"],
                    }
                )

    cards = topic_links.published_cards(DATA_DIR)
    nodes: dict[str, dict] = {}
    for slug, p in pages.items():
        own = compiled.get(slug, [])
        storylines = []
        for sl in as_list(p.get("related_storylines")):
            if sl not in sl_labels:
                errors.add(slug, f"related storyline {sl!r} not in index")
                continue
            storylines.append({"slug": sl, "label": sl_labels[sl]})

        # Node evidence = overview sources, then every entry's sources (newest
        # first), de-duplicated: the full ledger behind the page.
        evidence: list[dict] = []
        seen: set[str] = set()
        for ev in resolve(slug, as_list(p.get("evidence")), "page evidence") + [
            ev for e in own for ev in e["evidence"]
        ]:
            if ev["sid"] not in seen:
                seen.add(ev["sid"])
                evidence.append(ev)

        sections = [(h, b) for h, b in p.get("sections", []) if b and h not in (GUIDE_HEADING, PATTERNS_HEADING)]
        guide = {}
        if p["_guide"]:
            steps = [{**s, "where": f"'## {GUIDE_HEADING}' step {s['n'] or repr(s['title'])}"} for s in p["_guide"]]
            check_sources(slug, steps, {f"#step-{s['n']}" for s in steps if s["n"]}, entries, cards, pages, errors)
            blocks = [{"n": s["n"], "title": s["title"], "html": md_to_html(s["body"])} for s in p["_guide"]]
            week = {"week": {"html": blocks.pop(0)["html"]}} if blocks[0]["title"] == GUIDE_WEEK else {}
            guide["guide"] = {**week, "steps": blocks}
        if p["_patterns"]:
            anchors = {f"#{item['id']}" for group in p["_patterns"]["groups"] for item in group["items"]}
            check_sources(slug, pattern_blocks(p["_patterns"]), anchors, entries, cards, pages, errors)
            guide["patterns"] = compiled_patterns(p["_patterns"], check_credible(slug, p["_patterns"], entries, cards, stories, errors))
        if p["_question"]:
            guide["question"] = p["_question"]
        summary = md_plain(next((b for h, b in sections if h == "TL;DR"), ""))
        latest = own[0]["date"] if own else ""
        page_updated = as_date(p.get("updated"))
        themes = []
        for t in p["_themes"]:
            ids = [e["id"] for e in own if e["theme"] == t["key"]]
            themes.append(dict(t, count=len(ids)))
        cross_entries = sorted(
            cross.get(slug, []), key=lambda e: (e["date"], e["id"]), reverse=True
        )
        nodes[slug] = {
            "slug": slug,
            "kind": p["kind"],
            "title": title_of(slug),
            "area": p.get("area"),
            "status": p.get("status") or "active",
            "summary": summary,
            **guide,
            "sections": [{"heading": h, "html": md_to_html(b)} for h, b in sections],
            "themes": themes,
            "entries": own,
            "cross_entries": cross_entries,
            "entry_count": len(own),
            "latest_entry_date": latest or None,
            "solutions": [{"slug": s, "title": title_of(s)} for s in p["_solutions"]],
            "obstacles": [{"slug": s, "title": title_of(s)} for s in p["_obstacles"]],
            "related_storylines": storylines,
            "evidence": evidence,
            "updated": max(page_updated, latest),
        }

    areas = []
    for area, label in AREAS:
        obstacles, solutions = (
            sorted(s for s, n in nodes.items() if n["kind"] == kind and n["area"] == area)
            for kind in ("obstacle", "solution")
        )
        if obstacles or solutions:
            areas.append({"area": area, "label": label, "obstacles": obstacles, "solutions": solutions})

    all_entries = [e for items in compiled.values() for e in items]
    all_entries.sort(key=lambda e: (e["date"], e["topic"], e["id"]), reverse=True)
    latest_entries = [
        {
            "id": e["id"],
            "topic": e["topic"],
            "topic_title": title_of(e["topic"]),
            "kind": pages[e["topic"]]["kind"],
            "date": e["date"],
            "title": e["title"],
        }
        for e in all_entries[:LATEST_ENTRIES]
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "areas": areas,
        "latest_entries": latest_entries,
        "nodes": nodes,
    }


def render_catalog(index: dict) -> str:
    """The human catalog data/wiki/index.md (generated; do not hand-edit)."""
    nodes = index["nodes"]
    lines = [
        "# Agent Engineering Wiki — catalog",
        "",
        "Generated by `pipeline/build_wiki.py` — do not hand-edit. Topic pages live",
        "under `obstacles/` and `solutions/`; dated entries under `entries/<slug>/`.",
        "Schema: `config/wiki_schema.md`.",
        "",
        "## Topics by area",
    ]

    def topic_lines(n: dict, folder: str) -> list[str]:
        out = [
            f"- [{n['slug']}]({folder}/{n['slug']}.md) — {n['title']} "
            f"({n['entry_count']} entries, updated {n['updated'] or '—'})"
        ]
        if n["kind"] == "obstacle" and n["solutions"]:
            out.append("  → solutions: " + ", ".join(s["slug"] for s in n["solutions"]))
        for t in n["themes"]:
            out.append(f"  - theme `{t['key']}` — {t['title']} ({t['count']})")
        return out

    for area in index["areas"]:
        lines += ["", f"### {area['area']}"]
        for slug in area["obstacles"]:
            lines += topic_lines(nodes[slug], "obstacles")
        for slug in area["solutions"]:
            lines += topic_lines(nodes[slug], "solutions")
    return "\n".join(lines) + "\n"


def compile_wiki() -> tuple[dict, Errors]:
    errors = Errors()
    pages = load_pages(errors)
    entries = load_entries(pages, errors)
    symmetrize(pages, errors)
    index = build_index(pages, entries, errors)
    linked, recaps = topic_links.linked_topics(DATA_DIR), topic_links.recap_topics(DATA_DIR)
    for slug in sorted(linked.keys() | recaps.keys()):
        if slug not in pages:
            sources = linked.get(slug, []) + recaps.get(slug, [])
            errors.add(
                slug,
                f"no topic page, but {len(sources)} published item(s) link to it ({', '.join(sources[:3])}); "
                "keep the page and its slug",
            )
    return index, errors


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="validate without writing")
    ap.add_argument("--slug", default=None, help="report only errors for this topic")
    args = ap.parse_args()

    index, errors = compile_wiki()
    problems = errors.for_slug(args.slug)
    if problems:
        for msg in problems:
            print(f"WIKI_BUILD_FAIL {msg}", file=sys.stderr)
        sys.exit(1)
    if args.slug is not None:
        node = index["nodes"].get(args.slug)
        if node is None:
            print(f"WIKI_BUILD_FAIL unknown slug {args.slug!r}", file=sys.stderr)
            sys.exit(1)
        print(
            f"WIKI_BUILD_OK slug={args.slug} entries={node['entry_count']} "
            f"themes={len(node['themes'])} sources={len(node['evidence'])} (validated only)"
        )
        return
    if errors.items:  # pragma: no cover - for_slug(None) already covered these
        sys.exit(1)

    nodes = index["nodes"]
    n_obs = sum(1 for n in nodes.values() if n["kind"] == "obstacle")
    n_sol = sum(1 for n in nodes.values() if n["kind"] == "solution")
    n_entries = sum(n["entry_count"] for n in nodes.values())
    if not args.check:
        (WIKI_DIR / "index.json").write_text(
            json.dumps(index, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        (WIKI_DIR / "index.md").write_text(render_catalog(index), encoding="utf-8")
    print(
        f"WIKI_BUILD_OK nodes={len(nodes)} obstacles={n_obs} solutions={n_sol} "
        f"entries={n_entries} areas={len(index['areas'])}"
        + ("" if args.check else " -> data/wiki/index.json + index.md")
    )


if __name__ == "__main__":
    main()
