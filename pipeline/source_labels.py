"""Reader-facing names for feed source slugs.

Each source's name is its ``display_name`` in ``config/sources/*.yaml``. The
static pages and the email read it here; ``render_home.py`` embeds the same map
in the home page for the feed's script.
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
