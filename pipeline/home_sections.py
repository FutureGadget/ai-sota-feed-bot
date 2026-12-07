#!/usr/bin/env python3
"""The home page's section modules ("Beyond today"), one JSON file per language.

``build(locale, data_dir, web_dir)`` returns the payload the home page reads
after the Brief: one entry per section of ``config/home_sections.yaml``, in its
order, each holding the newest content of that part of the site. :func:`write`
writes ``web/home-sections.json`` (the default language) and
``web/home-sections-<code>.json`` (every other language), and :func:`seed_block`
returns the crawler and no-JS copy that ``render_static_pages.py`` splices into
every home page. Layout: ``docs/generated/db-schema.md``.

Every id in a section's ``tracked`` list is an id ``lib/editorial-catalog.js``
emits: a section lists only what the catalog publishes (the same slug and date
patterns, the same non-empty checks, no draft or withdrawn record).

On a non-default language an item shows its translation only when a current
translation exists for every text field the item shows; otherwise the whole
item is English and carries ``"lang": "en"``. A field a current artifact holds
in English (``translation_of``) is not a translation.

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
import community  # noqa: E402
import locales  # noqa: E402
import render_home  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
CONFIG_PATH = ROOT / "config" / "home_sections.yaml"
VERSION = 1

# The patterns of lib/editorial-catalog.js.
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,120}$")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WEEK = re.compile(r"^\d{4}-W\d{2}$")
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
# A sentence ends at . ! ? (and any closing quote or bracket) before a space, or at CJK end punctuation.
SENTENCE_END = re.compile(r"[.!?][\"'”’)\]]*(?=\s)|[。！？]")


def plain(value: Any) -> str:
    """``value`` as plain text: links, bold, emphasis and code marks removed."""
    out = text(value)
    for pattern, repl in MARKDOWN:
        out = pattern.sub(repl, out)
    return out


def sentences(value: Any, limit: int) -> str:
    """``value`` whole when it fits ``limit``, else up to its last sentence end within it.

    With no sentence end inside the limit, it is cut at a word and ends with an ellipsis.
    """
    body = text(value)
    if len(body) <= limit:
        return body
    ends = [m.end() for m in SENTENCE_END.finditer(body) if m.end() <= limit]
    return body[: ends[-1]] if ends else _render().clip(body, limit)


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


def newest(values: list[Any]) -> str | None:
    found = [v for v in values if when(v)]
    return max(found, key=when) if found else None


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
class Section:
    href: str
    updated_at: str
    tracked: list[str]
    body: dict


# --- Section builders ---------------------------------------------------------


def storylines(ctx: Context, cfg: dict) -> Section | None:
    found = []
    for entry in rows((ctx.read("storylines/index.json") or {}).get("storylines")):
        slug = entry.get("slug") if isinstance(entry, dict) else None
        source = ctx.read(f"storylines/{slug}.json") if isinstance(slug, str) and SLUG.match(slug) else None
        if not isinstance(source, dict) or source.get("slug") != slug or not rows(source.get("days")):
            continue
        editorial = source.get("editorial") if isinstance(source.get("editorial"), dict) else {}
        updated = newest([source.get("last_updated"), editorial.get("generated_at")])
        if text(source.get("label")) and updated and source.get("status") not in UNPUBLISHED:
            found.append((slug, source, editorial, entry, updated))
    items = []
    for slug, source, editorial, entry, updated in newest_first(found, lambda f: when(f[4]), lambda f: f[0])[: cfg["items"]]:
        # The catalog's summary choice: a stale narrative falls back to the newest headline.
        field = next((f for f in ("whats_new", "tldr") if not editorial.get("stale") and text(editorial.get(f))), None)
        english = {"label": text(source.get("label")), "whats_new": text(editorial.get(field)) if field else text(entry.get("latest_title"))}
        artifact = ctx.translation("storyline", slug, source)
        translated = None
        if artifact and field:
            translated = translation_of(
                english,
                {"label": text(artifact.get("label")), "whats_new": text((artifact.get("editorial") or {}).get(field))},
                ("whats_new",),
            )
        shown, lang = ctx.pick(english, translated)
        days = [d["date"] for d in rows(source.get("days")) if isinstance(d, dict) and DAY.match(str(d.get("date") or ""))]
        items.append({
            "id": f"storylines:{slug}", **ctx.links(f"/storyline/{slug}"), "label": shown["label"],
            "day_count": len(days), "item_count": int(source.get("item_count") or 0), "days": days[-cfg["days"]:],
            "whats_new": shown["whats_new"], "updated_at": updated, **lang,
        })
    if not items:
        return None
    return Section("/storylines", newest([i["updated_at"] for i in items]), [i["id"] for i in items], {"items": items})


# The scores a model row can show, preferred first: (field, score_label, source key).
SCORES = (
    ("aa_intelligence_index", "AA index", "artificial_analysis"),
    ("arena_elo_overall", "LMArena Elo", "lmarena"),
)
# Every price /models shows is an OpenRouter provider offer (pipeline/model_pricing.py).
PRICE_SOURCE = "openrouter"


def _attribution(sources: dict, used: set[str], config: dict) -> list[dict]:
    """The sources of the shown numbers, named as /models names them, linked to the sites in ``config``."""
    out = []
    for key in [s for _, _, s in SCORES] + [PRICE_SOURCE]:
        source = sources.get(key) if isinstance(sources.get(key), dict) else {}
        # "Artificial Analysis (https://artificialanalysis.ai/) - independent benchmarking" -> "Artificial Analysis"
        name = re.sub(r"\s*\(https?://[^)]*\)", "", text(source.get("attribution")).split(" - ", 1)[0])
        url = str((config.get(key) or {}).get("attribution_url") or "")
        if key in used and name and url.startswith("https://"):
            out.append({"name": name, "url": url})
    return out


def _models(ctx: Context, count: int) -> dict | None:
    from model_pricing import apply_pricing, read_prices
    import collect_models

    latest = ctx.read("models/latest.json")
    if not isinstance(latest, dict):
        return None
    config = collect_models.load_config()
    # The prices /models shows, joined the way render_static_pages.load_models_artifact joins them.
    data = apply_pricing({"sources": {}, "models": [], **latest}, read_prices(ctx.data_dir / "models" / "pricing.json"), config)
    variants: dict[str, list[dict]] = {}
    for row in rows(data.get("models")):
        if isinstance(row, dict) and DAY.match(str(row.get("release_date") or "")):
            variants.setdefault(str(row.get("base_slug") or row.get("slug")), []).append(row)

    def strength(row: dict) -> tuple:
        aa, elo = row.get("aa_intelligence_index"), row.get("arena_elo_overall")
        return (isinstance(aa, (int, float)), aa or 0, elo or 0)

    # One row per base model: its newest release date, shown with its strongest variant.
    bases = [(max(v["release_date"] for v in group), base, max(group, key=strength)) for base, group in variants.items()]
    out, used = [], set()
    for released, _, row in newest_first(bases, lambda b: b[0], lambda b: b[1])[:count]:
        field, label, source = next(((f, l, s) for f, l, s in SCORES if isinstance(row.get(f), (int, float))), (None, "", None))
        score = row.get(field) if field else None
        price = row.get("price_blended_per_1m")
        used.update(s for s in (source, PRICE_SOURCE if isinstance(price, (int, float)) else None) if s)
        slug = str(row.get("url_slug") or "")
        detail = SLUG.match(slug) and (ctx.web_dir / "models" / f"{slug}.html").is_file()
        out.append({
            "name": text(row.get("display_name") or row.get("name")), "organization": text(row.get("organization")),
            "release_date": released, "price_blended_per_1m": price,
            "score": score, "score_label": label,
            "open_weights": row["open_weights"] if isinstance(row.get("open_weights"), bool) else None,
            "href": f"/models/{slug}" if detail else "/models",
        })
    if not out:
        return None
    sources = data.get("sources") if isinstance(data.get("sources"), dict) else {}
    return {"href": "/models", "updated_at": data.get("generated_at"), "attribution": _attribution(sources, used, config.get("sources") or {}), "rows": out}


def _skills(ctx: Context, count: int) -> dict | None:
    data = ctx.read("skills/latest.json")
    if not isinstance(data, dict):
        return None
    out = []
    for row in rows((data.get("lanes") or {}).get("rising")):
        if len(out) == count:
            break
        if not isinstance(row, dict) or not SLUG.match(str(row.get("id") or "")):
            continue
        family = (ctx.web_dir / "skills" / f"{row['id']}.html").is_file()
        first_seen = row.get("first_seen")
        # No language has a translated /skills page, so the capability label is English everywhere and carries no `lang`.
        out.append({
            "id": row["id"], "lead": text(row.get("lead")), "stars": int(row.get("stars") or 0),
            "capability_label": _render()._skill_capability_label(str(row.get("dominant_capability") or "")),
            "first_seen": first_seen if DAY.match(str(first_seen or "")) else None,
            "href": f"/skills/{row['id']}" if family else "/skills",
        })
    if not out:
        return None
    return {"href": "/skills", "updated_at": data.get("generated_at"), "rows": out}


def radar(ctx: Context, cfg: dict) -> Section | None:
    parts = {k: v for k, v in (("models", _models(ctx, cfg["models"])), ("skills", _skills(ctx, cfg["skills"]))) if v}
    if not parts:
        return None
    return Section(next(iter(parts.values()))["href"], newest([p["updated_at"] for p in parts.values()]) or "", [], parts)


def _editions(ctx: Context, section: str, field: str, pattern: re.Pattern) -> Iterator[tuple[str, dict, str]]:
    """The published weekly or Playbook editions, newest first: ``(key, source, updated)``."""
    order = "end" if section == "weekly" else "date"
    entries = [e for e in rows(ctx.read(f"{section}/index.json")) if isinstance(e, dict)]
    for entry in sorted(entries, key=lambda e: str(e.get(order) or ""), reverse=True):
        key = entry.get(field)
        source = ctx.read(f"{section}/{key}.json") if isinstance(key, str) and pattern.match(key) else None
        if not isinstance(source, dict) or source.get(field) != key or not text(source.get("title")):
            continue
        if section == "playbook":
            if not rows(source.get("cards")):
                continue
        elif not any(rows(c.get("articles")) for c in rows(source.get("categories")) if isinstance(c, dict)):
            continue
        updated = next((v for v in (source.get("updated_at"), source.get("generated_at"), entry.get("generated_at")) if v), None)
        if when(updated) and source.get("status") not in UNPUBLISHED:
            yield key, source, updated


def _edition(ctx: Context, section: str, field: str, pattern: re.Pattern) -> tuple[str, dict, str] | None:
    return next(_editions(ctx, section, field, pattern), None)


def weekly(ctx: Context, cfg: dict) -> Section | None:
    found = _edition(ctx, "weekly", "week", WEEK)
    if not found:
        return None
    week, source, updated = found
    highlights = [text(h) for h in rows(source.get("highlights"))[: cfg["highlights"]]]
    english = {"title": text(source.get("title")), "highlights": highlights}
    artifact = ctx.translation("weekly", week, source)
    translated = None
    if artifact and len(rows(artifact.get("highlights"))) >= len(highlights):
        translated = complete({"title": text(artifact.get("title")), "highlights": [text(h) for h in artifact["highlights"][: len(highlights)]]})
    shown, lang = ctx.pick(english, translated)
    edition = {
        "id": f"weekly:{week}", **ctx.links(f"/weekly/{week}"), "title": shown["title"], "week": week,
        "start": source.get("start"), "end": source.get("end"),
        # The count the /weekly page states.
        "article_count": source.get("article_count") or sum(len(rows(c.get("articles"))) for c in rows(source.get("categories")) if isinstance(c, dict)),
        "highlights": shown["highlights"],
    }
    if (ctx.web_dir / "og" / f"weekly-{week}.png").is_file():
        edition["image"] = f"/og/weekly-{week}.png"
    video = source.get("video") if isinstance(source.get("video"), dict) else {}
    if video.get("youtube_id"):
        edition["video"] = {"youtube_id": video["youtube_id"], "duration_s": video.get("duration_s")}
    return Section("/weekly", updated, [edition["id"]], {"edition": {**edition, **lang}})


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


def _playbook_edition(ctx: Context, day: str, source: dict, count: int | None) -> PlaybookEdition:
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


def playbook(ctx: Context, cfg: dict) -> Section | None:
    found = _edition(ctx, "playbook", "date", DAY)
    if not found:
        return None
    day, source, updated = found
    shown = _playbook_edition(ctx, day, source, cfg["cards"])
    cards = [
        {"title": c["title"], "area": text(o.get("area")), "problem": c["problem"], "apply": c["apply"], "result": c["result"], "effort": text(o.get("effort"))}
        for o, c in shown.cards
    ]
    edition = {
        "id": f"playbook:{day}", **_playbook_links(ctx, day), "title": shown.title,
        "date": day, "card_count": len(rows(source.get("cards"))), "cards": cards, **shown.lang,
    }
    return Section("/playbook", updated, [edition["id"]], {"edition": edition})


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


def map_topics(ctx: Context, cfg: dict) -> Section | None:
    found = []
    for slug, source in _catalog_records(ctx, "wiki/index.json", "nodes"):
        entries = [e for e in rows(source.get("entries")) if isinstance(e, dict) and DAY.match(str(e.get("date") or "")) and text(e.get("title"))]
        if entries:
            found.append((slug, source, max(entries, key=lambda e: e["date"])))
    items = []
    for slug, source, latest in newest_first(found, lambda f: f[2]["date"], lambda f: f[0])[: cfg["items"]]:
        english = {"title": text(source.get("title")), "added": text(latest.get("title"))}
        artifact = ctx.translation("topic", slug, source)
        translated = None
        if artifact:
            # A translation holds each entry at the place the English topic holds it.
            place = rows(source.get("entries")).index(latest)
            entry = (rows(artifact.get("entries")) + [None] * (place + 1))[place]
            added = text(entry.get("title")) if isinstance(entry, dict) else ""
            translated = translation_of(english, {"title": text(artifact.get("title")), "added": added}, ("title", "added"))
        shown, lang = ctx.pick(english, translated)
        items.append({
            "id": f"map:{slug}", **ctx.links(f"/topic/{slug}"), "title": shown["title"], "area": text(source.get("area")),
            "added": shown["added"], "date": latest["date"],
            "entry_count": int(source.get("entry_count") or len(rows(source.get("entries")))), **lang,
        })
    if not items:
        return None
    return Section("/map", max(i["date"] for i in items), [i["id"] for i in items], {"items": items})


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


def foundations(ctx: Context, cfg: dict) -> Section | None:
    items = []
    for slug, source in _concepts(ctx)[: cfg["items"]]:
        concept, lang = _concept(ctx, slug, source)
        items.append({**concept, "updated": source["updated"], **lang})
    if not items:
        return None
    return Section("/foundations", max(i["updated"] for i in items), [i["id"] for i in items], {"items": items})


def community_thread(ctx: Context, cfg: dict) -> Section | None:
    found = []
    for row in ctx.read("community/index.json") or []:
        kind, edition = row.get("kind"), row.get("edition")
        spec = community.KINDS.get(kind)
        if not spec or not spec["id_re"].match(str(edition)):
            continue
        post = ctx.read(f"community/{kind}/{edition}.json")
        if (isinstance(post, dict) and post.get("kind") == kind and post.get("edition") == edition
                and community.thread_for(post, locales.DEFAULT) and when(post.get("generated_at"))):
            found.append((post["generated_at"], f"{kind}:{edition}", kind, edition, post))
    if not found:
        return None
    generated, _, kind, edition, post = newest_first(found, lambda f: when(f[0]), lambda f: f[1])[0]
    english = community.thread_for(post, locales.DEFAULT)

    def fields(thread: dict) -> dict:
        top = community.top_comment(thread)
        return {
            "title": text(thread.get("title")), "board": text(thread.get("board")), "score": thread.get("score"),
            "comment_count": community.comment_count(thread.get("comments")),
            **({"top_comment": {"author": text(top.get("author")), "score": top.get("score"), "body": sentences(top.get("body"), cfg["comment_chars"])}} if top else {}),
        }

    # A post carries each language's thread itself; no translation artifact is involved.
    local = community.thread_for(post, ctx.locale) if ctx.localized else None
    shown, lang = ctx.pick(fields(english), fields(local) if local else None)
    thread = {"id": f"community:{kind}:{edition}", **ctx.links(f"/community/{kind}/{edition}"), **shown, **lang}
    return Section("/community", generated, [thread["id"]], {"thread": thread})


BUILDERS: dict[str, Callable[[Context, dict], Section | None]] = {
    "storylines": storylines,
    "radar": radar,
    "weekly": weekly,
    "playbook": playbook,
    "map": map_topics,
    "foundations": foundations,
    "community": community_thread,
}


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
    for day, source, _ in _editions(ctx, "playbook", "date", DAY):
        for position, card in enumerate(_cards(source)):
            ident = card.get("id")
            if (not isinstance(ident, str) or not ident or not all(text(card.get(f)) for f in PLAYBOOK_TEXT)
                    or text(card.get("effort")).lower() in too_heavy):
                continue

            def entry(day: str = day, source: dict = source, position: int = position) -> dict:
                if day not in editions:
                    editions[day] = _playbook_edition(ctx, day, source, None)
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


def load_config(path: Path = CONFIG_PATH) -> list[dict]:
    sections = _read_config(path).get("sections") or []
    unknown = [s.get("id") for s in sections if s.get("id") not in BUILDERS]
    if unknown:
        raise ValueError(f"config/home_sections.yaml: no builder for {unknown}")
    return sections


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
    config: list[dict] | None = None,
    lesson_config: dict | None = None,
) -> dict:
    """The home sections payload for one language. A section with no content is left out, and so is an empty lesson."""
    ctx = Context(locale, Path(data_dir), Path(web_dir))
    sections = []
    for cfg in load_config() if config is None else config:
        section = BUILDERS[cfg["id"]](ctx, cfg)
        if section is not None:
            sections.append({
                "id": cfg["id"], "href": section.href, "updated_at": section.updated_at,
                "period_days": cfg["period_days"], "stale_collapses": bool(cfg["stale_collapses"]),
                "tracked": section.tracked, **section.body,
            })
    days = lesson(ctx, load_lesson_config() if lesson_config is None else lesson_config)
    return {"version": VERSION, "locale": locale, "sections": sections, **({"lesson": days} if days else {})}


def output_path(code: str, web_dir: Path = render_home.WEB_DIR) -> Path:
    return Path(web_dir) / ("home-sections.json" if code == locales.DEFAULT else f"home-sections-{code}.json")


def dumps(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def write(data_dir: Path = DATA_DIR, web_dir: Path = render_home.WEB_DIR) -> dict[str, dict]:
    """Write every language's file, each only when it changed; returns the payloads by language."""
    config, lesson_config = load_config(), load_lesson_config()
    payloads = {}
    for code in locales.LOCALES:
        payloads[code] = build(code, data_dir, web_dir, config, lesson_config)
        path, body = output_path(code, web_dir), dumps(payloads[code])
        if not path.is_file() or path.read_text(encoding="utf-8") != body:
            path.write_text(body, encoding="utf-8")
    return payloads


# --- Crawler and no-JS copy -----------------------------------------------------

HEADINGS = {
    "storylines": "nav.storylines",
    "radar": "nav.models",
    "weekly": "nav.weekly",
    "playbook": "nav.playbook",
    "map": "nav.map",
    "foundations": "nav.foundations",
    "community": "nav.community",
}


def _entries(section: dict) -> list[tuple[dict, str]]:
    """(linked record, link text) for each line a section lists."""
    if "items" in section:
        return [(i, i.get("label") or i.get("title") or i.get("question")) for i in section["items"]]
    if "edition" in section:
        edition = section["edition"]
        return [(edition, card["title"]) for card in edition.get("cards") or []] or [(edition, edition["title"])]
    if "thread" in section:
        return [(section["thread"], section["thread"]["title"])]
    return [(row, row["name"]) for row in section.get("models", {}).get("rows", [])]


def _list(entries: list[tuple[dict, str]]) -> str:
    if not entries:
        return ""
    links = []
    for record, label in entries:
        href = html.escape(record.get("localized_href") or record["href"])
        lang = ' lang="en"' if record.get("lang") == "en" else ""
        links.append(f'<li><a href="{href}"{lang}>{html.escape(label, quote=False)}</a></li>')
    return f"<ul>{''.join(links)}</ul>"


def _heading(tag: str, code: str, key: str, href: str) -> str:
    label = html.escape(locales.ui(code)[key], quote=False)
    return f'<{tag}><a href="{html.escape(render_home.localize(code, href))}">{label}</a></{tag}>'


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
        parts = [(strings[f"sections.{f}"], card[f]) for f in ("problem", "apply", "result")]
        out += block("technique", "lesson.try", card, card["title"],
                     lambda lang: "<dl>" + "".join(f"<dt>{esc(k)}</dt><dd{lang}>{esc(v)}</dd>" for k, v in parts) + "</dl>")
    if lesson.get("concepts"):
        concept = current(lesson["concepts"])
        out += block("concept", "lesson.concept", concept, concept["question"], lambda lang: f"<p{lang}>{esc(concept['summary'])}</p>")
    return out


def seed_block(payload: dict, code: str) -> str:
    """The lesson and the sections as plain text and links for crawlers and no-JS readers, markers included."""
    blocks = [_lesson_seed(payload.get("lesson") or {}, code)]
    for section in payload["sections"]:
        body = _list(_entries(section))
        skills = section.get("skills")
        if skills:
            body += _heading("h3", code, "nav.skills", skills["href"]) + _list([(row, row["lead"]) for row in skills["rows"]])
        heading = _heading("h2", code, HEADINGS[section["id"]], section["href"])
        blocks.append(f'      <section class="home-section" data-section="{section["id"]}">{heading}{body}</section>\n')
    return (
        f"{render_home.SECTIONS_SEED_START}\n"
        "      <!-- Generated by pipeline/home_sections.py, the same data as web/home-sections*.json. Do not hand-edit between these markers. -->\n"
        + "".join(blocks)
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
        print(f"home_sections locale={code} sections={len(payload['sections'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
