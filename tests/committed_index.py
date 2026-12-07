"""Compile a committed index again from the story titles and storyline labels it cites.

The wiki and Foundations builders read those from ``data/stories/index.json``
and ``data/storylines/index.json``, which the hourly feed and the storyline
routine change. The deploy publishes the committed index as it is, so the
check is whether the committed pages and builder give that index.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any, Callable
from unittest.mock import patch


def cited(value: Any, keys: tuple[str, str]) -> dict[str, str]:
    """Every ``{keys[0]: ..., keys[1]: ...}`` pair anywhere in ``value``."""
    found: dict[str, str] = {}
    if isinstance(value, dict):
        if isinstance(value.get(keys[0]), str) and isinstance(value.get(keys[1]), str):
            found[value[keys[0]]] = value[keys[1]]
        for item in value.values():
            found.update(cited(item, keys))
    elif isinstance(value, list):
        for item in value:
            found.update(cited(item, keys))
    return found


def recompiled(builder: Any, compile_index: Callable[[], tuple[dict, Any]], committed: dict) -> tuple[dict, Any]:
    """``compile_index()`` with ``builder``'s two stores replaced by what ``committed`` cites."""
    with tempfile.TemporaryDirectory() as tmp:
        stories, storylines = Path(tmp) / "stories.json", Path(tmp) / "storylines.json"
        stories.write_text(json.dumps({sid: {"title": title} for sid, title in cited(committed, ("sid", "title")).items()}))
        storylines.write_text(json.dumps({"storylines": [
            {"slug": slug, "label": label} for slug, label in cited(committed, ("slug", "label")).items()
        ]}))
        with patch.object(builder, "STORIES_INDEX", stories), patch.object(builder, "STORYLINES_INDEX", storylines):
            compiled, errors = compile_index()
    compiled = json.loads(json.dumps(compiled))
    compiled.pop("generated_at", None)
    return compiled, errors
