"""Shared helpers for the Agent Builder's Playbook feature.

Stdlib-only (like the daily/weekly recap commons) so it runs in CI jobs and
inside a Claude Code routine without extra installs.

Data model
----------
The playbook pipeline has three artifacts under ``data/playbook/``:

- ``input/<date>.json`` / ``input/latest.json``
    Machine-built bundle of recent feed articles. This is the *reading material*
    an agent (Claude Code routine) consumes. Built by ``build_playbook_input.py``.

- ``<date>.json``
    The published *edition* the agent writes: a batch of actionable cards, each
    stating the problem it solves, what to apply to your agent, and the expected
    result. Schema documented in ``PLAYBOOK_SCHEMA`` below and in
    ``.agents/skills/playbook/SKILL.md``.

- ``index.json`` / ``latest.json``
    Index of available editions + a copy of the most recent one, rebuilt from
    the ``<date>.json`` files by ``build_playbook_index.py``.

This mirrors the daily-recap feature, but the unit is an *actionable card*
(problem -> apply -> result), not a news summary, and an edition is curated from
a multi-day lookback window rather than a single calendar day.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection
from datetime import date, datetime, time, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from textwrap import shorten
from typing import Any, NamedTuple


def _find_repo_root(start: Path) -> Path:
    """Walk up from this file to the repo root (works wherever the script lives)."""
    for parent in [start, *start.parents]:
        if (parent / ".git").exists() or (parent / "data" / "processed").is_dir():
            return parent
    return start.parents[1]


ROOT = _find_repo_root(Path(__file__).resolve())
PLAYBOOK_DIR = ROOT / "data" / "playbook"
PLAYBOOK_INPUT_DIR = PLAYBOOK_DIR / "input"
PROCESSED_DIR = ROOT / "data" / "processed"
PROCESSED_RUNS_DIR = PROCESSED_DIR / "runs"
PROCESSED_RUNS_INDEX = PROCESSED_DIR / "runs_index.json"

_DECK_QUALITY = None


def _deck_quality():
    """Load the shared judge-join helper lazily (index/seed scripts skip it)."""
    global _DECK_QUALITY
    if _DECK_QUALITY is None:
        import sys

        pipeline_dir = str(ROOT / "pipeline")
        if pipeline_dir not in sys.path:
            sys.path.insert(0, pipeline_dir)
        import deck_quality

        _DECK_QUALITY = deck_quality
    return _DECK_QUALITY

# Matches a published-edition filename, e.g. ``2026-06-21.json`` (excludes
# index.json / latest.json so they are never treated as editions).
DATE_FILE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")
# Matches a bare date id, e.g. ``2026-06-21``.
DATE_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Suggested obstacle areas (aligned with the agent-engineering wiki at /map).
# The agent may introduce others; these are hints surfaced in the input bundle.
AREAS: list[str] = [
    "Memory",
    "Tool use",
    "Orchestration",
    "Evals",
    "Reliability",
    "Cost & latency",
    "Safety",
    "Retrieval",
]


def parse_ts(v: Any) -> datetime | None:
    """Parse an ISO-8601 or RFC-822 timestamp into an aware UTC datetime."""
    if not v:
        return None
    s = str(v).strip()
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        try:
            d = parsedate_to_datetime(s)
        except Exception:
            return None
    if d is None:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def load_json(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return fallback
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def date_id(d: date) -> str:
    return d.isoformat()


def fmt_day(d: date) -> str:
    """Human date like ``Jun 21, 2026``."""
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def norm_url(value: Any) -> str:
    """Normalize a URL for dedup comparison (strip + drop a trailing slash)."""
    s = str(value or "").strip()
    return s[:-1] if s.endswith("/") and len(s) > 1 else s


def source_sid(url: Any) -> str:
    """Return the durable story id used throughout the repository."""
    normalized = norm_url(url)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16] if normalized else ""


def clean_article(item: dict[str, Any], quality=None) -> dict[str, Any]:
    """Project a processed feed item down to the fields the routine needs."""
    summary, summary_source = _deck_quality().deck_summary(item)
    article = {
        "id": item.get("id") or item.get("url") or item.get("title"),
        "title": str(item.get("title") or "Untitled").strip(),
        "url": item.get("url") or "",
        "source_sid": source_sid(item.get("url")),
        "source": item.get("source") or "unknown",
        "type": str(item.get("type") or "news").lower(),
        "summary": summary,
        "published": item.get("published") or item.get("collected_at"),
    }
    if summary:
        article["summary_source"] = summary_source
    for field in ("in_brief", "brief_admitted_at"):
        value = item.get(field)
        if value not in (None, "", False):
            article[field] = value
    if quality is not None:
        quality.annotate(article)
    return article


def judge_category_hint(articles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return _deck_quality().judge_category_hint(articles)


def deck_quality_summary(articles: list[dict[str, Any]]) -> dict[str, Any]:
    return _deck_quality().quality_summary(articles)


def edition_card_urls(exclude_date: str | None = None) -> set[str]:
    """Collect every card source URL from already-published editions.

    Used to keep a learning that lingers in the feed from being re-published in
    a later edition. Scans ``data/playbook/<date>.json`` (skipping
    ``exclude_date``) and returns the set of normalized card URLs.
    """
    urls: set[str] = set()
    if not PLAYBOOK_DIR.is_dir():
        return urls
    for path in PLAYBOOK_DIR.glob("*.json"):
        if not DATE_FILE_RE.match(path.name):
            continue
        data = load_json(path, None)
        if not isinstance(data, dict):
            continue
        if exclude_date and data.get("date") == exclude_date:
            continue
        for card in data.get("cards", []) or []:
            if not isinstance(card, dict):
                continue
            source_url = card.get("source_url")
            if source_url:
                urls.add(norm_url(source_url))
            elif str(card.get("url") or "").startswith(("http://", "https://")):
                urls.add(norm_url(card["url"]))
    return urls


def collect_articles(
    start: datetime,
    end: datetime,
    *,
    require_published_in_window: bool = True,
    exclude_urls: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Deduped list of unique articles seen in [start, end], newest-first.

    Walks the processed run snapshots, dedupes by URL (falling back to id), and
    keeps the richest copy. Mirrors the daily recap collector.
    """
    index = load_json(PROCESSED_RUNS_INDEX, [])
    if not isinstance(index, list):
        return []

    quality = _deck_quality().load_quality_index(PROCESSED_DIR)
    exclude_urls = exclude_urls or set()
    by_key: dict[str, dict[str, Any]] = {}
    for row in index:
        run_at = parse_ts(row.get("run_at"))
        if not run_at or run_at < start or run_at > end:
            continue
        rel = row.get("path") or row.get("file")
        if not rel:
            continue
        run = load_json(PROCESSED_RUNS_DIR / rel, None)
        items = run.get("items") if isinstance(run, dict) else run
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            cleaned = clean_article(it, quality)
            key = cleaned["url"] or cleaned["id"] or cleaned["title"]
            if not key:
                continue
            if require_published_in_window:
                pub = parse_ts(cleaned.get("published"))
                if pub is None or pub < start or pub > end:
                    continue
            if exclude_urls and norm_url(cleaned["url"]) in exclude_urls:
                continue
            prev = by_key.get(key)
            if prev is None or len(cleaned["summary"]) > len(prev["summary"]):
                by_key[key] = cleaned

    articles = list(by_key.values())
    articles.sort(
        key=lambda a: parse_ts(a.get("published")) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    return articles


def rank_desk(articles, start, end, now):
    """Stamp, gate, HN floor, the desk order and ``must_consider`` (``desk_order.rank_bundle``).

    Returns (articles, must_consider, diagnostics). Fails open on any error but
    a missing module.
    """
    _deck_quality()  # puts pipeline/ on sys.path
    import desk_order

    return desk_order.rank_bundle("playbook", articles, start, end, now=now, pool_dir=ROOT / "data" / "quality" / "pool")


def day_window(day_id: str) -> tuple[datetime, datetime]:
    """Return the [00:00:00, 23:59:59.999999] UTC datetimes for a day id."""
    d = date.fromisoformat(day_id)
    return (
        datetime.combine(d, time.min, tzinfo=timezone.utc),
        datetime.combine(d, time.max, tzinfo=timezone.utc),
    )


def slugify(value: str) -> str:
    out = "".join(c.lower() if c.isalnum() else "-" for c in value)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-") or "card"


# Minimal description of the published edition schema, surfaced in errors + docs.
PLAYBOOK_SCHEMA = {
    "date": "calendar date id, e.g. 2026-06-21 (the edition's id + filename)",
    "title": "string headline, e.g. \"Agent Builder's Playbook — Jun 21, 2026\"",
    "generated_at": "ISO-8601 timestamp",
    "intro": "optional: array of paragraph strings (a plain string also works)",
    "card_count": "int, number of cards in this edition",
    "cards": [
        {
            "id": "stable card id, e.g. 'pb-cache-tool-schemas'",
            "kind": "'source-backed' or 'evergreen'",
            "title": "verb-first actionable headline, e.g. 'Cache tool schemas to cut latency'",
            "area": "optional: obstacle area, e.g. 'Memory', 'Tool use', 'Evals'",
            "problem": "the problem this solves for an agent builder",
            "apply": "the concrete change to make to your agent",
            "result": "the expected result / payoff",
            "effort": "optional: 'low' | 'medium' | 'high'",
            "source": "source name",
            "source_url": "required for source-backed cards; copied verbatim from the bundle",
            "source_sid": "required for source-backed cards; sha256(normalized source_url)[:16]",
            "topic_url": "required: '/topic/<slug>' of the Agent Know-How topic the card helps with",
            "evidence": {
                "kind": "'source-measured' | 'source-claimed' | 'editorial-inference'",
                "note": "short explanation of the evidence basis",
                "quote": "required from 2026-12-26: the source's supporting sentence, word for word",
            },
            "published": "optional: ISO-8601 timestamp",
            "tags": "optional: array of short tag strings",
        }
    ],
}

REQUIRED_CARD_FIELDS = ("id", "kind", "title", "problem", "apply", "result")
VALID_EFFORT = {"low", "medium", "high"}
VALID_CARD_KINDS = {"source-backed", "evergreen"}
CARD_ID_RE = re.compile(r"^pb-[a-z0-9][a-z0-9-]*$")
VALID_EVIDENCE_KINDS = {
    "source-measured",
    "source-claimed",
    "editorial-inference",
}
NUMERIC_RESULT_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*%|\b\d+(?:\.\d+)?\s*[x×]\b|"
    r"\b\d+(?:\.\d+)?\s*(?:ms|milliseconds?|seconds?|minutes?|hours?|"
    r"tokens?|points?|requests?/s|req/s)\b)",
    re.IGNORECASE,
)
CLAIM_WORDING_RE = re.compile(
    r"\b(?:source|author|vendor|project|company|paper|release)\b.*"
    r"\b(?:claim|claims|claimed|report|reports|reported|say|says|said)\b|"
    r"\b(?:claim|claims|claimed|report|reports|reported)\b",
    re.IGNORECASE,
)


# Editions from this date on quote their source; earlier ones were written without quotes.
QUOTE_REQUIRED_FROM = "2026-12-26"
QUOTE_JOINER = " … "

_SCALE = {
    "k": 1e3, "K": 1e3, "thousand": 1e3, "M": 1e6, "mn": 1e6, "million": 1e6,
    "B": 1e9, "bn": 1e9, "billion": 1e9, "T": 1e12, "trillion": 1e12,
}
_SECONDS = {
    **dict.fromkeys(("ms", "msec", "millisecond", "milliseconds"), 1e-3),
    **dict.fromkeys(("s", "sec", "secs", "second", "seconds"), 1.0),
    **dict.fromkeys(("min", "mins", "minute", "minutes"), 60.0),
    **dict.fromkeys(("h", "hr", "hrs", "hour", "hours"), 3600.0),
    **dict.fromkeys(("day", "days"), 86400.0),
    **dict.fromkeys(("week", "weeks"), 7 * 86400.0),
    **dict.fromkeys(("month", "months"), 30 * 86400.0),
    **dict.fromkeys(("year", "years"), 365 * 86400.0),
}
_PERCENT = {"%", "percent", "pct"}
_TIMES = {"x", "X", "×", "times", "fold"}
_NOT_A_COUNT = {"st", "nd", "rd", "th", "D", "xx"}
_ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORD_VALUES = {w: i for i, w in enumerate(_ONES, 1)} | {w: 10 * i for i, w in enumerate(_TENS, 2)}
_NUMBER_WORD_RE = re.compile(
    rf"\b(?:({'|'.join(_TENS)})[- ]({'|'.join(_ONES[:9])})|({'|'.join(sorted(_WORD_VALUES, key=len, reverse=True))}))\b",
    re.IGNORECASE,
)
# What a quote says in a word and a card may write as a number.
_WORD_FIGURES = (
    (r"half|halv\w+", "50% 2x"), (r"doubl\w+|twice", "2x 100%"), (r"tripl\w+", "3x 200%"),
    (r"thirds?", "33%"), (r"quarter", "25%"), (r"tenfold|order of magnitude", "10x"),
    (r"eightfold", "8x"), (r"zero|no", "0"), (r"a hundred", "100"), (r"a million", "1000000"),
)
_DATE_OR_RELEASE_RE = re.compile(r"\b\d{4}-\d{2}(?:-\d{2})?\b|\b\d+(?:\.\d+){2,}\b|\b24/7\b")
_NUMBER_RE = re.compile(r"(?P<usd>\$)?(?<![\w.@^])(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)")
_SUFFIX_RE = re.compile(r"\+?[\s-]{0,2}([A-Za-z]+|[%×])")
_RANGE_RE = re.compile(r"\s?(?:-|–|—|to)\s?(?=\$?\d)")
# A digit joined to a name (GPT-6.1, Qwen2.5-7B) is part of the name; "sub-100ms" is a figure.
_JOINED_TO_NAME_RE = re.compile(r"(?<![\w.-])(?!sub-)[A-Za-z][\w.-]*-$")
_NAME_BEFORE_RE = re.compile(r"(?:^|[\s(\"'])([\w.-]*[A-Z][\w.-]*|version|python|release)\s$")
_SIZED_MODEL_RE = re.compile(r"[A-Z][\w.-]*\s\d+(?:\.\d+)?\s$")  # the "8B" of "Granite 4.1 8B"
# Capitalized only because they open a sentence, so a digit after them is a figure.
_OPENERS = frozenset(
    "A About Across After All An And Around At Average Before Between But By Cut Cuts Each Every Fewer For From In It "
    "Its Just Keep Median Nearly Of On Only Or Over Roughly Run Runs Start Than That The Their These They This Those To "
    "Top Under Up Use Uses Using With Within".split()
)


class _Figure(NamedTuple):
    text: str
    number: float  # as written, with its scale: "2.5 million" is 2_500_000
    kind: str | None  # "percent", "times", "time", "usd", or None when no unit says
    unit: float  # seconds per unit for a time, else 1
    tolerance: float  # half of the last digit written

    def is_in(self, other: "_Figure") -> bool:
        if self.kind and other.kind and self.kind != other.kind:
            return False
        ours, theirs, slack = self.number, other.number, self.tolerance
        if self.kind == other.kind == "time":
            ours, theirs, slack = ours * self.unit, theirs * other.unit, slack * self.unit
        return abs(ours - theirs) <= max(min(slack, 0.05 * abs(ours)), 1e-9)


def _plain(text: str) -> str:
    text = _DATE_OR_RELEASE_RE.sub(" ", re.sub("[\u2010\u2011\u2212]", "-", text))
    return re.sub("[\u00a0\u2009\u202f]", " ", text)


def _figures(text: str, *, skip_names: bool) -> list[_Figure]:
    """The numbers ``text`` states. ``skip_names`` drops a number that follows a name ("Opus 4.8")."""
    text = _plain(text)
    figures: list[_Figure] = []
    following: tuple[int, str | None, float] | None = None  # start, kind and unit of the number to the right
    for match in reversed(list(_NUMBER_RE.finditer(text))):
        written, end = match["num"], match.end()
        number = float(written.replace(",", ""))
        tolerance = 0.5 * 10.0 ** -len(written.partition(".")[2])
        kind, unit = ("usd" if match["usd"] else None), 1.0
        suffix = _SUFFIX_RE.match(text, end)
        glued = bool(suffix) and suffix.start(1) == end
        if glued and suffix[1] in _NOT_A_COUNT:
            continue
        if suffix and suffix[1] in _SCALE:
            number, tolerance, end = number * _SCALE[suffix[1]], tolerance * _SCALE[suffix[1]], suffix.end()
            suffix = _SUFFIX_RE.match(text, end)
        if suffix and not kind:
            word = suffix[1]
            if word in _PERCENT:
                kind = "percent"
            elif word in _TIMES:
                kind = "times"
            elif word in _SECONDS:
                kind, unit = "time", _SECONDS[word]
        joined = _RANGE_RE.match(text, end)
        if kind is None and joined and following and joined.end() == following[0]:
            kind, unit = following[1:]
        following = (match.start(), kind, unit)
        if kind is None and re.fullmatch(r"(?:19|20)\d\d", written):
            continue
        before = text[: match.start()]
        if _JOINED_TO_NAME_RE.search(before):
            continue
        name = _NAME_BEFORE_RE.search(before)
        if skip_names and kind in (None, "time") and name and name[1] not in _OPENERS:
            continue
        if skip_names and text[match.end() : end] == "B" and _SIZED_MODEL_RE.search(before):
            continue
        if suffix and kind in ("percent", "times", "time"):
            end = max(end, suffix.end())
        figures.append(_Figure(text[match.start() : end].strip(), number, kind, unit, tolerance))
    return figures[::-1]


def _quote_figures(quote: str) -> list[_Figure]:
    def digits(match: re.Match) -> str:
        tens, ones, single = match.groups()
        return str(_WORD_VALUES[single.lower()] if single else _WORD_VALUES[tens.lower()] + _WORD_VALUES[ones.lower()])

    extra = " ".join(figures for pattern, figures in _WORD_FIGURES if re.search(rf"\b(?:{pattern})\b", quote, re.IGNORECASE))
    return _figures(_NUMBER_WORD_RE.sub(digits, quote), skip_names=False) + _figures(extra, skip_names=False)


def quote_errors(card: dict[str, Any]) -> list[str]:
    """What keeps a source-backed card from saying only what its source says."""
    evidence = card.get("evidence")
    quote = str((evidence if isinstance(evidence, dict) else {}).get("quote") or "").strip()
    if not quote:
        return [
            "needs 'evidence.quote': open source_url and copy, word for word, the sentence that supports the card; "
            "if the page cannot be opened or no sentence supports the card, remove the card"
        ]
    quoted = _quote_figures(quote)
    fields = ["title", "result"]
    if evidence.get("kind") == "editorial-inference":
        fields.append("problem")
    errors = []
    for field in fields:
        missing = [f.text for f in _figures(str(card.get(field) or ""), skip_names=True) if not any(f.is_in(q) for q in quoted)]
        if missing:
            errors.append(
                f"'{field}' states {', '.join(missing)}, which evidence.quote does not. Add the source's sentence with "
                f"that number to the quote, word for word (join passages with '{QUOTE_JOINER}'), write the number and "
                f"unit as the source does, or remove the number from '{field}'"
            )
    return errors


def repeated_card_ids(editions: list[dict[str, Any]]) -> list[str]:
    """A card id is its anchor on a topic page, so a new edition may not reuse an older one."""
    first_seen: dict[str, str] = {}
    errors: list[str] = []
    for edition in sorted(editions, key=lambda row: str(row["date"])):
        for card in edition["cards"]:
            earlier = first_seen.setdefault(card["id"], edition["date"])
            if earlier != edition["date"] and edition["date"] >= QUOTE_REQUIRED_FROM:
                errors.append(
                    f"{edition['date']}: card id '{card['id']}' is already published in {earlier}. Remove the card if it "
                    "repeats that one; if it adds a new step or a stronger result, give it a new id"
                )
    return errors


def wiki_topics() -> frozenset[str]:
    """The slugs of the wiki topics that have a page at ``/topic/<slug>``."""
    index = load_json(ROOT / "data" / "wiki" / "index.json", {})
    return frozenset((index.get("nodes") or {}) if isinstance(index, dict) else ())


def topic_choices() -> list[dict[str, Any]]:
    """The topics a card's ``topic_url`` may name, each with the cards it already has, for the input bundle."""
    index = load_json(ROOT / "data" / "wiki" / "index.json", {})
    published: dict[str, list[str]] = {}
    for path in sorted(PLAYBOOK_DIR.glob("*.json"), reverse=True):
        if not DATE_FILE_RE.match(path.name):
            continue
        for card in (load_json(path, None) or {}).get("cards") or []:
            line = shorten(str(card["result"]), 140, placeholder=" …")
            published.setdefault(str(card.get("topic_url")), []).append(f"{card['id']} | {card['title']} | {line}")
    return [
        {
            "topic_url": f"/topic/{slug}", "area": node.get("area"), "title": node.get("title"), "summary": node.get("summary"),
            "published_cards": published.get(f"/topic/{slug}", []),
        }
        for slug, node in sorted((index.get("nodes") or {}).items())
    ]


def _valid_topic_url(value: Any, topics: Collection[str]) -> bool:
    url = str(value or "").strip()
    return url.startswith("/topic/") and url.removeprefix("/topic/") in topics


def _source_index_row(card: dict[str, Any], edition: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": card["id"],
        "kind": "source-backed",
        "title": card["title"],
        "area": card.get("area"),
        "problem": card["problem"],
        "apply": card["apply"],
        "result": card["result"],
        "effort": card.get("effort"),
        "source": card.get("source"),
        "source_url": card["source_url"],
        "source_sid": card["source_sid"],
        "topic_url": card.get("topic_url"),
        "evidence": card["evidence"],
        "edition_date": edition["date"],
    }


def build_source_index(
    editions: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Build the exact-source lookup used by recap renderers."""
    index: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for edition in sorted(editions, key=lambda row: str(row.get("date") or "")):
        for card in edition.get("cards", []) or []:
            if not isinstance(card, dict) or card.get("kind") != "source-backed":
                continue
            sid = str(card.get("source_sid") or "")
            if sid in index:
                errors.append(
                    f"duplicate source-backed card for source_sid {sid}: "
                    f"{index[sid].get('id')} and {card.get('id')}"
                )
                continue
            index[sid] = _source_index_row(card, edition)
    if errors:
        return {}, errors
    return dict(sorted(index.items())), []


def validate_edition(data: Any, topics: Collection[str]) -> list[str]:
    """Return a list of human-readable validation errors (empty == valid).

    ``topics`` holds the wiki topic slugs a card's ``topic_url`` may name.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["edition must be a JSON object"]
    for field in ("date", "title", "cards"):
        if field not in data:
            errors.append(f"missing required field: {field}")
    if data.get("date") and not DATE_ID_RE.match(str(data["date"])):
        errors.append("'date' must be formatted YYYY-MM-DD")
    cards = data.get("cards")
    if not isinstance(cards, list) or not cards:
        errors.append("'cards' must be a non-empty array")
        return errors
    seen_ids: set[str] = set()
    for i, card in enumerate(cards):
        if not isinstance(card, dict):
            errors.append(f"cards[{i}] must be an object")
            continue
        for field in REQUIRED_CARD_FIELDS:
            if not str(card.get(field) or "").strip():
                errors.append(f"cards[{i}] missing '{field}'")
        card_id = str(card.get("id") or "")
        if card_id and not CARD_ID_RE.match(card_id):
            errors.append(f"cards[{i}] 'id' must start with 'pb-' and be URL-safe")
        if card_id in seen_ids:
            errors.append(f"cards[{i}] duplicates card id '{card_id}'")
        seen_ids.add(card_id)
        kind = str(card.get("kind") or "")
        if kind and kind not in VALID_CARD_KINDS:
            errors.append(f"cards[{i}] 'kind' must be one of {sorted(VALID_CARD_KINDS)}")
        eff = card.get("effort")
        if eff is not None and str(eff).lower() not in VALID_EFFORT:
            errors.append(f"cards[{i}] 'effort' must be one of {sorted(VALID_EFFORT)}")
        if not _valid_topic_url(card.get("topic_url"), topics):
            errors.append(
                f"cards[{i}] needs a 'topic_url' of an existing wiki topic, not {card.get('topic_url')!r}; "
                f"use /topic/ and one of: {', '.join(sorted(topics))}"
            )
        if kind != "source-backed":
            continue
        source_url = str(card.get("source_url") or "").strip()
        if not source_url.startswith(("http://", "https://")):
            errors.append(f"cards[{i}] source-backed card needs an HTTP(S) 'source_url'")
        expected_sid = source_sid(source_url) if source_url else ""
        if str(card.get("source_sid") or "") != expected_sid:
            errors.append(f"cards[{i}] 'source_sid' does not match 'source_url'")
        evidence = card.get("evidence")
        if not isinstance(evidence, dict):
            errors.append(f"cards[{i}] source-backed card needs an 'evidence' object")
            continue
        evidence_kind = str(evidence.get("kind") or "")
        if evidence_kind not in VALID_EVIDENCE_KINDS:
            errors.append(
                f"cards[{i}] evidence.kind must be one of {sorted(VALID_EVIDENCE_KINDS)}"
            )
        if not str(evidence.get("note") or "").strip():
            errors.append(f"cards[{i}] evidence needs a non-empty 'note'")
        if str(data.get("date") or "") >= QUOTE_REQUIRED_FROM:
            errors += [f"cards[{i}] ({card_id}) {error}" for error in quote_errors(card)]
        if evidence_kind == "editorial-inference" and NUMERIC_RESULT_RE.search(
            str(card.get("result") or "")
        ):
            errors.append(
                f"cards[{i}] numeric result requires source-measured or source-claimed evidence"
            )
        if evidence_kind == "source-claimed" and not CLAIM_WORDING_RE.search(
            str(card.get("result") or "")
        ):
            errors.append(f"cards[{i}] source-claimed result must be worded as a claim")
    return errors
