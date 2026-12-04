"""Ranking diagnostics that ``why_it_matters`` can hold but no reader sees.

The ranking writes a matched-topics line (``Matches feed focus: agent, eval.``)
when no editorial why exists, and old snapshots carry a generic placeholder.
Readers get the localized "ranked because" line instead, so neither text is
shown or translated. ``config/mechanical_why.json`` is the one definition: this
module reads it, ``lib/mechanical-why.js`` reads it for the feed API, and
``render_home.py`` embeds it in the home pages for the feed's script.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "mechanical_why.json"
CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
TOPIC_PREFIX: str = CONFIG["topic_prefix"]
PLACEHOLDERS: frozenset[str] = frozenset(CONFIG["placeholders"])


def topic_line(topics: Iterable[str]) -> str:
    """The ranking's matched-topics line for ``why_it_matters``."""
    return f"{TOPIC_PREFIX} {', '.join(topics)}."


def is_mechanical(text: object) -> bool:
    """True for a matched-topics line or a legacy placeholder."""
    why = " ".join(str(text or "").split())
    return why in PLACEHOLDERS or why.startswith(TOPIC_PREFIX)
