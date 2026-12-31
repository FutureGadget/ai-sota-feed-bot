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


def _objects(value: Any):
    """Every object anywhere in ``value``."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _objects(item)
    elif isinstance(value, list):
        for item in value:
            yield from _objects(item)


def _text(obj: dict, key: str) -> bool:
    return isinstance(obj.get(key), str)


def cited_story_titles(committed: dict) -> dict[str, str]:
    """sid -> title of every story the index cites."""
    return {obj["sid"]: obj["title"] for obj in _objects(committed) if _text(obj, "sid") and _text(obj, "title")}


def cited_storyline_labels(committed: dict) -> dict[str, str]:
    """slug -> label of every storyline the index cites.

    A related storyline is ``{slug, label}``; a Foundations evidence item of
    kind ``storyline`` is ``{kind, slug, title}`` with the label as its title.
    Other ``{slug, label}`` objects (Foundations clusters) are named here too;
    a storyline is looked up by its own slug, so an extra one changes nothing.
    """
    labels = {obj["slug"]: obj["label"] for obj in _objects(committed) if _text(obj, "slug") and _text(obj, "label")}
    labels.update({
        obj["slug"]: obj["title"] for obj in _objects(committed)
        if obj.get("kind") == "storyline" and _text(obj, "slug") and _text(obj, "title")
    })
    return labels


def _months() -> dict[str, str]:
    """sid -> the month file that holds it; the builders look a story's URL up there."""
    index = Path(__file__).resolve().parents[1] / "data" / "stories" / "index.json"
    return {sid: row.get("month") for sid, row in json.loads(index.read_text(encoding="utf-8")).items()}


def recompiled(builder: Any, compile_index: Callable[[], tuple[dict, Any]], committed: dict) -> tuple[dict, Any]:
    """``compile_index()`` with ``builder``'s two stores replaced by what ``committed`` cites."""
    with tempfile.TemporaryDirectory() as tmp:
        stories, storylines = Path(tmp) / "stories.json", Path(tmp) / "storylines.json"
        months = _months()
        stories.write_text(json.dumps({sid: {"title": title, "month": months.get(sid)} for sid, title in cited_story_titles(committed).items()}))
        storylines.write_text(json.dumps({"storylines": [
            {"slug": slug, "label": label} for slug, label in cited_storyline_labels(committed).items()
        ]}))
        with patch.object(builder, "STORIES_INDEX", stories), patch.object(builder, "STORYLINES_INDEX", storylines):
            compiled, errors = compile_index()
    compiled = json.loads(json.dumps(compiled))
    compiled.pop("generated_at", None)
    return compiled, errors
