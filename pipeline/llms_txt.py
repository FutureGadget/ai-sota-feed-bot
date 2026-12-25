"""``web/llms.txt`` and ``web/llm-guide.txt``: what the site holds, for AI assistants.

The wording is in ``ui/templates/llms.txt`` and ``ui/templates/llm-guide.txt``.
Every list, count and date in them comes from the published data at each
render, so a topic or concept a routine adds is listed on the next one. The
format of ``llms.txt`` is the one of https://llmstxt.org.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import home_sections  # noqa: E402
import locales  # noqa: E402
import render_home  # noqa: E402
import topic_links  # noqa: E402
from build_wiki import AREA_LABELS  # noqa: E402

TEMPLATES = ("llms.txt", "llm-guide.txt")
_TOKEN = re.compile(r"\{\{(\w+)\}\}")


def first_sentence(value: str, limit: int = 240) -> str:
    """The first sentence of ``value`` as plain text, cut at a word past
    ``limit``. A bare "No." takes the sentence that explains it."""
    text = home_sections.plain(value)
    end = re.compile(r"[.!?](?=\s+[A-Z])").search(text, 40)
    text = text[: end.end()] if end else text
    return text if len(text) <= limit else text[: text.rfind(" ", 0, limit)].rstrip(",;:") + "…"


def _newest(ctx: home_sections.Context, kind: str, key: str) -> str:
    return max((str(r.get(key) or "") for r in home_sections.rows(ctx.read(f"{kind}/index.json")) if isinstance(r, dict)), default="")


def values(data_dir: Path, base_url: str, models: dict) -> dict[str, str]:
    ctx = home_sections.Context(locales.DEFAULT, data_dir, render_home.WEB_DIR)
    topics = dict(sorted(((ctx.read("wiki/index.json") or {}).get("nodes") or {}).items()))
    concepts = dict(home_sections._concepts(ctx))
    others = [locales.get(code) for code in locales.others(locales.DEFAULT)]
    phrases = {p.topic: locales.ui(locales.DEFAULT)[p.phrase] for p in home_sections.PROBLEMS if p.topic in topics}

    def line(path: str, name: str, record: dict) -> str:
        return f"- [{name}]({base_url}{path}): {first_sentence(record.get('summary') or record['title'])}"

    def titled(records: dict[str, dict], path: str) -> str:
        return "\n".join(line(f"{path}/{slug}", " ".join(r["title"].split()), r) for slug, r in records.items())

    return {
        "base": base_url,
        "description": locales.ui(locales.DEFAULT)["meta.description"],
        "languages": ", ".join(f"{locale.label} ({locale.path_prefix}/)" for locale in others),
        "locales": ", ".join(f"`{code}`" for code in locales.others(locales.DEFAULT)),
        "problems": "\n".join(line(f"/topic/{slug}", f"{phrase} ({slug.replace('-', ' ')})", topics[slug]) for slug, phrase in phrases.items()),
        "topics": titled({slug: node for slug, node in topics.items() if slug not in phrases}, "/topic"),
        "concepts": titled(dict(sorted(concepts.items())), "/foundations"),
        "techniques": str(sum(topic_links.technique_counts(data_dir).values())),
        "playbook_day": _newest(ctx, "playbook", "date"),
        "models": str(len({m.get("url_slug") for m in models.get("models") or []})),
        "daily": _newest(ctx, "daily", "date"),
        "weekly": _newest(ctx, "weekly", "week"),
        "areas": ", ".join(AREA_LABELS.get(p.area, p.area) for p in home_sections.PROBLEMS),
        "topic_slugs": ", ".join(topics),
        "concept_slugs": ", ".join(sorted(concepts)),
    }


def render(data_dir: Path, base_url: str, models: dict) -> dict[str, str]:
    """Each file's text by name. ``models`` is the catalog the /models page lists."""
    data = values(data_dir, base_url, models)
    return {
        name: _TOKEN.sub(lambda m: data[m.group(1)], (render_home.TEMPLATE_DIR / name).read_text(encoding="utf-8"))
        for name in TEMPLATES
    }


def write(data_dir: Path, web_dir: Path, base_url: str, models: dict) -> None:
    for name, text in render(data_dir, base_url, models).items():
        (web_dir / name).write_text(text, encoding="utf-8")
