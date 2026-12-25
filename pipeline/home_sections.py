#!/usr/bin/env python3
"""The home page's row of problems, its topic search and its lesson, one JSON file per language.

``build(locale, data_dir, web_dir)`` returns ``problems`` ("What are you trying
to fix?": one Agent Know-How topic per problem area, :data:`PROBLEMS`),
``topics`` (every topic, for the page's search) and ``lesson`` (the technique
and the concept of each day in the rail).
:func:`write` writes ``web/home-sections.json`` (the default language) and
``web/home-sections-<code>.json`` (every other language), and :func:`seed_block`
returns the markup that ``render_static_pages.py`` splices into every home page:
the row every reader sees, and a copy of the lesson for crawlers and no-JS
readers. Layout: ``docs/generated/db-schema.md``.

Both are joined from the published artifacts at every render, so a card or a
topic a routine adds shows up on the next one with no step of its own.

On a non-default language a lesson item shows its translation only when a
current translation exists for every text field the item shows; otherwise the
whole item is English and carries ``"lang": "en"``. A field a current artifact
holds in English (``translation_of``) is not a translation.

The output holds no build clock: an unchanged repository writes the same bytes.

    python3 pipeline/home_sections.py          # rewrite the JSON files only
    python3 pipeline/home_sections.py record   # record today's and tomorrow's lesson (the hourly run)
"""

from __future__ import annotations

import html
import json
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import i18n_fields  # noqa: E402
import locales  # noqa: E402
import render_home  # noqa: E402
import topic_links  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
CONFIG_PATH = ROOT / "config" / "home_sections.yaml"
VERSION = 2

# The patterns of lib/editorial-catalog.js.
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,120}$")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
UNPUBLISHED = ("draft", "withdrawn")


def _render():
    import render_static_pages  # lazy: render_static_pages imports this module

    return render_static_pages


def text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


MARKDOWN = (
    (re.compile(r"\[([^\]]+)\]\([^)]*\)"), r"\1"),
    (re.compile(r"\*\*(.+?)\*\*"), r"\1"),
    (re.compile(r"\*(\S(?:.*?\S)?)\*"), r"\1"),
    (re.compile(r"`([^`]+)`"), r"\1"),
)


def plain(value: Any) -> str:
    """``value`` as plain text: links, bold, emphasis and code marks removed."""
    out = text(value)
    for pattern, repl in MARKDOWN:
        out = pattern.sub(repl, out)
    return out


def rows(value: Any) -> list:
    return value if isinstance(value, list) else []


def when(value: Any) -> datetime | None:
    """The instant ``Date.parse`` reads, for the date formats the data uses."""
    try:
        parsed = datetime.fromisoformat(value.strip()) if isinstance(value, str) else None
    except ValueError:
        return None
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def newest_first(records: list, key: Callable[[Any], Any], ident: Callable[[Any], str]) -> list:
    """``records`` by ``key`` descending, ties by ``ident``."""
    return sorted(sorted(records, key=ident), key=key, reverse=True)


def complete(fields: dict) -> dict | None:
    """``fields`` when every text in it, nested lists included, is non-empty."""

    def filled(value: Any) -> bool:
        if isinstance(value, list):
            return all(filled(v) for v in value)
        if isinstance(value, dict):
            return all(filled(v) for v in value.values())
        return bool(value)

    return fields if filled(fields) else None


def translation_of(english: dict, translated: dict, prose: tuple[str, ...]) -> dict | None:
    """``translated`` when every text in it is filled and no ``prose`` field is the English text.

    The translator copies a field it was not asked to translate, so an
    artifact that is current for its source can still hold English there.
    A name (a storyline's label) may be the same in both languages; a
    sentence is not.
    """
    if complete(translated) is None or any(translated[key] == english[key] for key in prose):
        return None
    return translated


@dataclass(frozen=True)
class Context:
    locale: str
    data_dir: Path
    web_dir: Path

    @property
    def localized(self) -> bool:
        return self.locale != locales.DEFAULT

    def read(self, relative: str) -> Any:
        try:
            return json.loads((self.data_dir / relative).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def translation(self, kind: str, ident: str, source: dict) -> dict | None:
        """``data/i18n/<locale>/<kind>/<ident>.json`` while it is current for ``source``."""
        if not self.localized:
            return None
        artifact = self.read(f"i18n/{self.locale}/{kind}/{ident}.json")
        if isinstance(artifact, dict) and _render().i18n_hash_matches(artifact.get("source_hash"), source):
            return artifact
        return None

    def links(self, href: str, localized: str | None = None) -> dict:
        """``href``, plus ``localized_href`` when that page exists in this language.

        ``localized`` names the page to look for when it is not ``href`` itself.
        """
        found = self.localized and render_home.localized_path(self.locale, localized or href, self.web_dir)
        if found and localized:
            found += href[len(localized):]
        return {"href": href, **({"localized_href": found} if found else {})}

    def pick(self, english: dict, translated: dict | None) -> tuple[dict, dict]:
        """The text fields to show and the ``lang`` mark that goes with them."""
        if translated is not None:
            return translated, {}
        return english, ({"lang": "en"} if self.localized else {})


@dataclass(frozen=True)
class Problem:
    """One cell of the row: a problem area, the topic page it opens, and the keys of its phrase and search words in ``config/ui``."""

    area: str
    topic: str
    phrase: str
    words: str


# One per area of build_wiki.AREAS, in its order. The topic is the page in the
# area that answers the phrase and has techniques to open with.
PROBLEMS = (
    Problem("evaluation", "agent-evaluation", "problems.evaluation", "search.words.evaluation"),
    Problem("security", "prompt-injection", "problems.security", "search.words.security"),
    Problem("orchestration", "agent-orchestration", "problems.orchestration", "search.words.orchestration"),
    Problem("memory", "agent-memory", "problems.memory", "search.words.memory"),
    Problem("cost", "agent-cost", "problems.cost", "search.words.cost"),
    Problem("latency", "agent-latency", "problems.latency", "search.words.latency"),
    Problem("tool-use", "tool-use", "problems.toolUse", "search.words.toolUse"),
    Problem("reliability", "agent-reliability", "problems.reliability", "search.words.reliability"),
    Problem("observability", "agent-tracing", "problems.observability", "search.words.observability"),
    Problem("grounding", "grounding", "problems.grounding", "search.words.grounding"),
    Problem("drift", "version-pinning", "problems.drift", "search.words.drift"),
)


def missing_problems(data_dir: Path) -> list[str]:
    """The problems whose topic is not published, for the daily ops summary."""
    published = {slug for slug, _ in _catalog_records(Context(locales.DEFAULT, data_dir, render_home.WEB_DIR), "wiki/index.json", "nodes")}
    return [p.area for p in PROBLEMS if p.topic not in published]


def problems(ctx: Context) -> list[dict]:
    """The row's cells. A problem whose topic is not published is left out, so the row never links a missing page."""
    missing = missing_problems(ctx.data_dir)
    counts = topic_links.technique_counts(ctx.data_dir)
    return [
        {"id": p.area, **ctx.links(f"/topic/{p.topic}"), "title": locales.ui(ctx.locale)[p.phrase], "techniques": counts.get(p.topic, 0)}
        for p in PROBLEMS
        if p.area not in missing
    ]


def _topic_title(ctx: Context, slug: str, english: str) -> str | None:
    """The topic's title in this language, while it translates today's English title."""
    artifact = ctx.read(f"i18n/{ctx.locale}/topic/{slug}.json") if ctx.localized else None
    if not isinstance(artifact, dict):
        return None
    version = (artifact.get(i18n_fields.FIELD_RECORD_KEY) or {}).get("version")
    return i18n_fields.reusable(i18n_fields.stored_translations(artifact, version), ["title"], english)


def search_topics(ctx: Context) -> list[dict]:
    """Every published topic, for the home page's search, the topics the row of problems opens first.

    ``words`` is what a search matches: the area's phrase, the area's other
    search words (``search.words.*`` in ``config/ui/<code>.json``) and the
    title, in the page's language and in English, and the slug.
    """
    keys = {p.area: (p.phrase, p.words) for p in PROBLEMS}
    row = [p.topic for p in PROBLEMS]
    out = []
    for slug, source in _catalog_records(ctx, "wiki/index.json", "nodes"):
        translated = _topic_title(ctx, slug, source["title"])
        shown, lang = ctx.pick({"title": text(source["title"])}, {"title": text(translated)} if translated else None)
        spoken = [locales.ui(code)[key] for code in (ctx.locale, locales.DEFAULT) for key in keys.get(source.get("area"), ())]
        words = dict.fromkeys([*spoken, shown["title"], text(source["title"]), slug.replace("-", " ")])
        out.append({"id": slug, **ctx.links(f"/topic/{slug}"), **shown, **lang, "words": " · ".join(words)})
    return sorted(out, key=lambda topic: (topic["id"] not in row, topic["id"]))


def _editions(ctx: Context) -> Iterator[tuple[str, dict]]:
    """The published Playbook editions, newest first: ``(day, source)``."""
    entries = [e for e in rows(ctx.read("playbook/index.json")) if isinstance(e, dict)]
    for entry in sorted(entries, key=lambda e: str(e.get("date") or ""), reverse=True):
        day = entry.get("date")
        source = ctx.read(f"playbook/{day}.json") if isinstance(day, str) and DAY.match(day) else None
        if not isinstance(source, dict) or source.get("date") != day or not text(source.get("title")) or not rows(source.get("cards")):
            continue
        updated = next((v for v in (source.get("updated_at"), source.get("generated_at"), entry.get("generated_at")) if v), None)
        if when(updated) and source.get("status") not in UNPUBLISHED:
            yield day, source


PLAYBOOK_TEXT = ("title", "problem", "apply", "result")
# `area` and `effort` are tags the reader UI labels, not text a translation carries.
PLAYBOOK_TAGS = ("area", "effort")


def _cards(record: dict) -> list[dict]:
    return [c for c in rows(record.get("cards")) if isinstance(c, dict)]


@dataclass(frozen=True)
class PlaybookEdition:
    title: str
    # (the source card, its text fields in the shown language) for each card shown.
    cards: list[tuple[dict, dict]]
    lang: dict


def playbook_edition(ctx: Context, day: str, source: dict, count: int | None) -> PlaybookEdition:
    """An edition's title and first ``count`` cards (every card for None) in the page's language.

    The translation is shown only when it is current and complete for the title and every card shown.
    """

    def card_text(record: dict) -> list[dict]:
        return [{f: text(c.get(f)) for f in PLAYBOOK_TEXT} for c in _cards(record)[:count]]

    english = {"title": text(source.get("title")), "cards": card_text(source)}
    artifact = ctx.translation("playbook", day, source)
    translated = None
    if artifact and len(card_text(artifact)) == len(english["cards"]):
        translated = complete({"title": text(artifact.get("title")), "cards": card_text(artifact)})
    shown, lang = ctx.pick(english, translated)
    return PlaybookEdition(shown["title"], list(zip(_cards(source)[:count], shown["cards"])), lang)


def _playbook_links(ctx: Context, day: str) -> dict:
    # The localized Playbook is one page that serves every edition.
    return ctx.links(f"/playbook/{day}", localized="/playbook")


def _catalog_records(ctx: Context, file: str, key: str) -> list[tuple[str, dict]]:
    """The wiki topics or Foundations concepts the catalog publishes."""
    records = (ctx.read(file) or {}).get(key)
    out = []
    for source in records.values() if isinstance(records, dict) else []:
        if not isinstance(source, dict) or not SLUG.match(str(source.get("slug") or "")) or not rows(source.get("sections")):
            continue
        if text(source.get("title") or source.get("label")) and when(source.get("updated") or source.get("generated_at")) and source.get("status") not in UNPUBLISHED:
            out.append((source["slug"], source))
    return out


def _concepts(ctx: Context) -> list[tuple[str, dict]]:
    """The published Foundations concepts with an ``updated`` day, most recently updated first."""
    found = [(slug, s) for slug, s in _catalog_records(ctx, "foundations/index.json", "concepts") if DAY.match(str(s.get("updated") or ""))]
    return newest_first(found, lambda f: f[1]["updated"], lambda f: f[0])


def _concept(ctx: Context, slug: str, source: dict) -> tuple[dict, dict]:
    """A concept's id, links, question and summary in the page's language, and the ``lang`` mark."""
    english = {"question": text(source.get("question") or source.get("title")), "summary": plain(source.get("summary"))}
    artifact = ctx.translation("foundations", slug, source)
    translated = None
    if artifact:
        # On nearly every concept the question is the title, and an artifact
        # from before `question` was translated holds the question in English.
        # There the translated title is the translated question.
        field = "title" if english["question"] == text(source.get("title")) else "question"
        translated = translation_of(
            english, {"question": text(artifact.get(field)), "summary": plain(artifact.get("summary"))}, ("question", "summary")
        )
    shown, lang = ctx.pick(english, translated)
    return {"id": f"foundations:{slug}", **ctx.links(f"/foundations/{slug}"), **shown}, lang


# --- Today's lesson -------------------------------------------------------------
# What the rail's "Today's lesson" shows on each day: one Playbook card and one
# Foundations concept. What a reader was shown cannot be worked out again from
# the catalogue, which changes under it (a concept is updated, an edition lands
# at noon), so it is recorded: data/lesson/shown.json holds the pick of every
# day. The hourly run records today and tomorrow (`record`) and is the only
# thing that changes the lesson: the payload is that record plus the days
# planned after it, both built from what the last run knew, and the page looks
# its day up (web/home-sections.js lessonOfTheDay).


# The Playbook's effort tags, lightest first.
EFFORTS = ("low", "medium", "high")
LESSON_KINDS = ("techniques", "concepts")
LESSON_LEDGER = "lesson/shown.json"
# The payload starts this many days before the last day on record, which is
# tomorrow: a reader west of UTC is still on yesterday.
LESSON_DAYS_BACK = 2
# With nothing on record the days start this long before the newest item's own.
LESSON_LEAD_DAYS = 1
LEDGER_KEEP_DAYS = 180


@dataclass(frozen=True)
class LessonItem:
    ident: str
    # Its own day: the edition's date, the concept's last update.
    day: str
    # What the payload shows for it, without the day it shows on.
    entry: Callable[[], dict]


@dataclass(frozen=True)
class Ledger:
    """One kind's record: the picks of each day, and the items the last run knew."""

    # A day's list holds one pick. It gains another only when that pick can no
    # longer be drawn (its edition was withdrawn); the last one is the pick now.
    shown: dict[str, list[str]]
    # The pool as the last run saw it: ``(ident, own day)``, newest first.
    # Days are picked from this, so nothing that lands or is updated between
    # two runs moves a day a payload has planned.
    known: tuple[tuple[str, str], ...]

    def eligible(self, pool: list[tuple[str, str]], drawable: set[str]) -> list[tuple[str, str]]:
        """What the last run knew and can still be drawn; all of ``pool`` before the first run."""
        if not self.shown and not self.known:
            return pool
        return [(ident, own) for ident, own in self.known if ident in drawable]


def next_pick(pool: list[tuple[str, str]], last_shown: dict[str, Any], day: str) -> str | None:
    """The item an open ``day`` shows, None before every item's own day.

    ``pool`` is ``(ident, own day)``, newest first. The newest item never shown
    goes first, so an edition's cards take the days after it lands, in their
    order. With none, it is the item shown longest ago.
    """
    ready = [ident for ident, own in pool if own <= day]
    fresh = next((ident for ident in ready if ident not in last_shown), None)
    if fresh is not None or not ready:
        return fresh
    return min(ready, key=lambda ident: last_shown[ident])


def last_shown(shown: dict[str, list[str]]) -> dict[str, tuple[str, int]]:
    """When each item was last the pick: the day, and its place among that day's picks."""
    return {ident: (day, place) for day in sorted(shown) for place, ident in enumerate(shown[day])}


def _days(shown: dict[str, list[str]], pool: list[tuple[str, str]], drawable: set[str], first: date, count: int) -> list[tuple[str, str, bool]]:
    """``(day, ident, on record)`` for ``count`` days from ``first``, a day with no pick left out.

    A day on record shows its last pick. Where that pick can no longer be
    drawn, and on every day after the record, the day is picked as an open
    day, each such pick counting as shown for the days after it.
    """
    seen = last_shown(shown)
    out = []
    for offset in range(count):
        iso = (first + timedelta(days=offset)).isoformat()
        recorded = shown.get(iso) or []
        if recorded and recorded[-1] in drawable:
            out.append((iso, recorded[-1], True))
            continue
        pick = next_pick(pool, seen, iso)
        if pick is not None:
            seen[pick] = (iso, len(recorded))
            out.append((iso, pick, False))
    return out


def record(ledger: Ledger, pool: list[tuple[str, str]], drawable: set[str], today: date) -> Ledger:
    """``ledger`` with every day through tomorrow on record, and ``pool`` known.

    Tomorrow is recorded with today: a reader east of UTC is already there.
    A recorded pick stays. The days are picked from what the last run knew,
    which is what the payload planned for them, so a new item shows from the
    first day this run leaves open. A pick of yesterday, today or tomorrow
    that can no longer be drawn gets a stand-in after it on its day's list.
    """
    shown = {day: list(idents) for day, idents in ledger.shown.items()}
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
    if shown:
        recorded_from, recorded_to = (date.fromisoformat(day) for day in (min(shown), max(shown)))
        first = max(recorded_from, min(yesterday, recorded_to + timedelta(days=1)))
    else:
        first = yesterday
    for iso, pick, on_record in _days(shown, ledger.eligible(pool, drawable), drawable, first, (tomorrow - first).days + 1):
        if not on_record:
            shown.setdefault(iso, []).append(pick)
    oldest = (today - timedelta(days=LEDGER_KEEP_DAYS)).isoformat()
    return Ledger({day: idents for day, idents in sorted(shown.items()) if day >= oldest}, tuple(pool))


def lesson_days(ledger: Ledger, pool: list[tuple[str, str]], drawable: set[str], length: int) -> list[tuple[str, str]]:
    """``(day, ident)`` for ``length`` days in a row: the days on record, then the days planned after them.

    The plan picks from what the last run knew, so it is what the next runs
    will record, and nothing here reads a clock: the same record and the same
    drawable items give the same days.
    """
    eligible = ledger.eligible(pool, drawable)
    if ledger.shown:
        first = date.fromisoformat(max(ledger.shown)) - timedelta(days=LESSON_DAYS_BACK)
    elif eligible:
        first = date.fromisoformat(max(own for _, own in eligible)) - timedelta(days=LESSON_LEAD_DAYS)
    else:
        return []
    days = _days(ledger.shown, eligible, drawable, first, length + LESSON_LEAD_DAYS)
    return [(day, ident) for day, ident, _ in days][:length]


def _technique_items(ctx: Context, cfg: dict) -> list[LessonItem]:
    """Every Playbook card the lesson can show, newest edition first. A card tagged above ``max_effort`` is left out, and one without an id or a text field."""
    too_heavy = EFFORTS[EFFORTS.index(cfg["max_effort"]) + 1:]
    editions: dict[str, PlaybookEdition] = {}
    items = []
    for day, source in _editions(ctx):
        for position, card in enumerate(_cards(source)):
            ident = card.get("id")
            if (not isinstance(ident, str) or not ident or not all(text(card.get(f)) for f in PLAYBOOK_TEXT)
                    or text(card.get("effort")).lower() in too_heavy):
                continue

            def entry(day: str = day, source: dict = source, position: int = position) -> dict:
                if day not in editions:
                    editions[day] = playbook_edition(ctx, day, source, None)
                original, shown = editions[day].cards[position]
                return {
                    "id": original["id"], **_playbook_links(ctx, day), "title": shown["title"],
                    **{f: text(original.get(f)) for f in PLAYBOOK_TAGS},
                    "problem": shown["problem"], "apply": shown["apply"], "result": shown["result"], **editions[day].lang,
                }

            items.append(LessonItem(ident, day, entry))
    return items


def _concept_items(ctx: Context) -> list[LessonItem]:
    """Every published Foundations concept, most recently updated first."""
    items = []
    for slug, source in _concepts(ctx):

        def entry(slug: str = slug, source: dict = source) -> dict:
            concept, lang = _concept(ctx, slug, source)
            return {**concept, **lang}

        items.append(LessonItem(f"foundations:{slug}", source["updated"], entry))
    return items


def lesson_items(ctx: Context, cfg: dict) -> dict[str, list[LessonItem]]:
    return {"techniques": _technique_items(ctx, cfg), "concepts": _concept_items(ctx)}


def _pool(items: list[LessonItem], size: int) -> list[tuple[str, str]]:
    """The newest ``size`` items: the ones an open day picks from."""
    return [(item.ident, item.day) for item in items[:size]]


class LedgerError(ValueError):
    """``data/lesson/shown.json`` is there and is not a lesson record."""


def parse_ledger(stored: Any) -> dict[str, Ledger]:
    """The record of each kind from the stored JSON; raises :class:`LedgerError` on any other shape."""
    if not isinstance(stored, dict):
        raise LedgerError("not an object")
    out = {}
    for kind in LESSON_KINDS:
        part = stored.get(kind, {"shown": {}, "known": []})
        shown, known = (part.get("shown"), part.get("known")) if isinstance(part, dict) else (None, None)
        if not isinstance(shown, dict) or not isinstance(known, list):
            raise LedgerError(f"{kind}: needs `shown` and `known`")
        for day, idents in shown.items():
            if not DAY.match(str(day)) or not isinstance(idents, list) or not idents or not all(isinstance(i, str) and i for i in idents):
                raise LedgerError(f"{kind}: {day!r} is not a day with a list of picks")
        if not all(isinstance(pair, list) and len(pair) == 2 and all(isinstance(v, str) for v in pair) for pair in known):
            raise LedgerError(f"{kind}: `known` is not a list of [id, day] pairs")
        out[kind] = Ledger(shown, tuple((ident, own) for ident, own in known))
    return out


def _ledger(ctx: Context) -> dict[str, Ledger]:
    """The record the payload is built from: nothing on record when the file is missing or unreadable."""
    try:
        return parse_ledger(ctx.read(LESSON_LEDGER))
    except LedgerError:
        return {kind: Ledger({}, ()) for kind in LESSON_KINDS}


def lesson(ctx: Context, cfg: dict) -> dict:
    """The technique and the concept of each day; a list with nothing in it is left out."""
    ledger = _ledger(ctx)
    out = {}
    for kind, items in lesson_items(ctx, cfg).items():
        by_ident = {item.ident: item for item in items}
        days = lesson_days(ledger[kind], _pool(items, cfg[kind]), set(by_ident), cfg["days"])
        if days:
            out[kind] = [{**by_ident[ident].entry(), "day": day} for day, ident in days]
    return out


def record_lesson(data_dir: Path = DATA_DIR, today: date | None = None, lesson_config: dict | None = None) -> dict[str, Ledger]:
    """Record today's and tomorrow's lesson in ``data/lesson/shown.json``; returns the record.

    The hourly run is its only writer (skills/ai-feed-digest-local/scripts/run_full.sh).
    A file that is there and cannot be read as a record is left alone and
    raises :class:`LedgerError`: writing over it would forget what readers met.
    """
    cfg = load_lesson_config() if lesson_config is None else lesson_config
    ctx = Context(locales.DEFAULT, Path(data_dir), render_home.WEB_DIR)
    today = today or datetime.now(timezone.utc).date()
    path = Path(data_dir) / LESSON_LEDGER
    if path.is_file():
        try:
            before = parse_ledger(json.loads(path.read_text(encoding="utf-8")))
        except ValueError as error:
            raise LedgerError(f"{path}: {error}") from error
    else:
        before = {kind: Ledger({}, ()) for kind in LESSON_KINDS}
    after = {}
    for kind, items in lesson_items(ctx, cfg).items():
        after[kind] = record(before[kind], _pool(items, cfg[kind]), {item.ident for item in items}, today)
    stored = {kind: {"shown": after[kind].shown, "known": [list(pair) for pair in after[kind].known]} for kind in LESSON_KINDS}
    body = json.dumps(stored, ensure_ascii=False) + "\n"
    if not path.is_file() or path.read_text(encoding="utf-8") != body:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    return after


def _read_config(path: Path) -> dict:
    import yaml

    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_lesson_config(path: Path = CONFIG_PATH) -> dict:
    """The lesson settings: the days the payload holds, the effort cap, and how many of the newest items a day picks from."""
    cfg = _read_config(path).get("lesson") or {}
    if cfg.get("max_effort") not in EFFORTS:
        raise ValueError(f"config/home_sections.yaml: lesson.max_effort must be one of {EFFORTS}")
    return {"max_effort": cfg["max_effort"], **{key: int(cfg[key]) for key in ("days", *LESSON_KINDS)}}


def build(
    locale: str,
    data_dir: Path = DATA_DIR,
    web_dir: Path = render_home.WEB_DIR,
    lesson_config: dict | None = None,
) -> dict:
    """The payload for one language. An empty lesson is left out."""
    ctx = Context(locale, Path(data_dir), Path(web_dir))
    days = lesson(ctx, load_lesson_config() if lesson_config is None else lesson_config)
    return {"version": VERSION, "locale": locale, "problems": problems(ctx), "topics": search_topics(ctx), **({"lesson": days} if days else {})}


def output_path(code: str, web_dir: Path = render_home.WEB_DIR) -> Path:
    return Path(web_dir) / ("home-sections.json" if code == locales.DEFAULT else f"home-sections-{code}.json")


def dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def write(data_dir: Path = DATA_DIR, web_dir: Path = render_home.WEB_DIR) -> dict[str, dict]:
    """Write every language's file, each only when it changed; returns the payloads by language."""
    lesson_config = load_lesson_config()
    payloads = {}
    for code in locales.LOCALES:
        payloads[code] = build(code, data_dir, web_dir, lesson_config)
        path, body = output_path(code, web_dir), dumps(payloads[code])
        if not path.is_file() or path.read_text(encoding="utf-8") != body:
            path.write_text(body, encoding="utf-8")
    return payloads


# --- Markup spliced into the home pages ------------------------------------------


def _lesson_seed(lesson: dict, code: str) -> str:
    """Today's technique and concept, whole, each under its lesson label."""
    strings = locales.ui(code)

    def esc(value: str) -> str:
        return html.escape(value, quote=False)

    def block(kind: str, label: str, record: dict, title: str, body: Callable[[str], str]) -> str:
        href = html.escape(record.get("localized_href") or record["href"])
        lang = ' lang="en"' if record.get("lang") == "en" else ""
        return (
            f'      <section class="home-lesson" data-lesson="{kind}"><h2>{esc(strings[label])}</h2>'
            f'<h3><a href="{href}"{lang}>{esc(title)}</a></h3>{body(lang)}</section>\n'
        )

    def current(entries: list[dict]) -> dict:
        # The record runs through tomorrow, so the day before the last one on it is today.
        return entries[min(LESSON_DAYS_BACK - 1, len(entries) - 1)]

    out = ""
    if lesson.get("techniques"):
        card = current(lesson["techniques"])
        labels = {"problem": "sections.problem", "apply": "sections.apply", "result": "sections.result"}
        parts = [(strings[label], card[field]) for field, label in labels.items()]
        out += block("technique", "lesson.try", card, card["title"],
                     lambda lang: "<dl>" + "".join(f"<dt>{esc(k)}</dt><dd{lang}>{esc(v)}</dd>" for k, v in parts) + "</dl>")
    if lesson.get("concepts"):
        concept = current(lesson["concepts"])
        out += block("concept", "lesson.concept", concept, concept["question"], lambda lang: f"<p{lang}>{esc(concept['summary'])}</p>")
    return out


def _problems_html(cells: list[dict], code: str) -> str:
    """The row itself: a link per problem, then the link to every topic."""
    if not cells:
        return ""
    strings = locales.ui(code)

    def esc(key: str) -> str:
        return html.escape(strings[key], quote=False)

    links = []
    for position, cell in enumerate(cells, 1):
        count = cell["techniques"]
        label = strings["problems.techniquesOne" if count == 1 else "problems.techniquesMany"].replace("{n}", str(count))
        meta = f'<span class="hp-n">{html.escape(label, quote=False)}</span>' if count else ""
        href = html.escape(cell.get("localized_href") or cell["href"])
        links.append(
            f'          <li><a href="{href}" data-problem="{cell["id"]}" data-problem-pos="{position}">'
            f'<span class="hp-t">{html.escape(cell["title"], quote=False)}</span>{meta}</a></li>\n'
        )
    every = html.escape(render_home.localize(code, "/map"))
    return (
        '      <nav class="home-problems" data-section="problems" aria-labelledby="homeProblemsHead">\n'
        f'        <h2 id="homeProblemsHead">{esc("problems.title")}</h2>\n'
        "        <ul>\n"
        + "".join(links)
        + f'          <li class="hp-all"><a href="{every}" data-problem="all" data-problem-pos="{len(cells) + 1}">{esc("problems.all")}</a></li>\n'
        "        </ul>\n"
        "      </nav>\n"
    )


def seed_block(payload: dict, code: str) -> str:
    """The lesson's crawler copy and the row of problems, markers included."""
    return (
        f"{render_home.SECTIONS_SEED_START}\n"
        "      <!-- Generated by pipeline/home_sections.py, the same data as web/home-sections*.json. Do not hand-edit between these markers. -->\n"
        + _lesson_seed(payload.get("lesson") or {}, code)
        + _problems_html(payload["problems"], code)
        + f"      {render_home.SECTIONS_SEED_END}"
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["record"]:
        ledger = record_lesson()
        today = datetime.now(timezone.utc).date().isoformat()
        picks = " ".join(f"{kind}={(ledger[kind].shown.get(today) or ['none'])[-1]}" for kind in LESSON_KINDS)
        print(f"lesson_record day={today} {picks}")
        return 0
    for code, payload in write().items():
        print(f"home_sections locale={code} problems={len(payload['problems'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
