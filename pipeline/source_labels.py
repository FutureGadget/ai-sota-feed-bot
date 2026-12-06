"""Reader-facing names for feed source slugs.

Each source's name is its ``display_name`` in ``config/sources/*.yaml``. The
static pages and the email read it here; ``render_home.py`` embeds the same map
in the home page for the feed's script.

An X account's ``bio`` (``config/sources/browsed.yaml``) is the credential line
the feed shows after the author's name; ``render_home.py`` embeds each
language's bios the same way.
"""

from __future__ import annotations

import functools
import re

from sources_config import load_sources

SOURCE_ACRONYMS = {"ai", "ml", "llm", "aws", "api", "sdk", "gpu"}


@functools.cache
def source_names() -> dict[str, str]:
    """Source slug -> ``display_name``, for every source in the registry."""
    return {str(s["name"]): str(s["display_name"]) for s in load_sources() if s.get("display_name")}


def source_bios(locale: str) -> dict[str, str]:
    """Source slug -> its ``bio`` in ``locale``, for the sources that have one (X accounts)."""
    return {str(s["name"]): str(s["bio"][locale]) for s in load_sources() if s.get("bio")}


def source_name(slug: str) -> str:
    """``hackernews_ai`` -> ``Hacker News AI``.

    A slug no longer in the registry (a removed source in old data) is
    title-cased.
    """
    s = (slug or "").strip()
    if not s:
        return "unknown"
    if s in source_names():
        return source_names()[s]
    return " ".join(
        w.upper() if w.lower() in SOURCE_ACRONYMS else w[:1].upper() + w[1:]
        for w in re.split(r"[_\s]+", s)
        if w
    )


def item_source_name(item: dict) -> str:
    """The name a card credits: the outlet a news search captured, else the source's ``display_name``.

    A search source (``display_name`` "CN Open-Weight Lab coverage") is how the
    story was found, not who published it.
    """
    for field in ("publisher_name", "publisher_domain"):
        publisher = " ".join(str(item.get(field) or "").split())
        if publisher:
            return publisher
    return source_name(str(item.get("source") or ""))
