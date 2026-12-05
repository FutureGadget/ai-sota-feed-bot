"""Reader-facing email copy: one dictionary per language, ``config/email/<code>.json``.

Each file holds the same groups and keys as English (``tests/test_email_copy.py``),
except the ``DEFAULT_ONLY`` groups, which only the default language carries
because only its editions use them. ``lib/email-copy.js`` serves the same files
to the Worker's welcome email.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import locales  # noqa: E402

COPY_DIR = ROOT / "config" / "email"
# us_morning: the 11:30 UTC send exists only for the default language
# (email_editions.editions). follow, skill_lab: those emails and blocks render
# in English only.
DEFAULT_ONLY = ("us_morning", "follow", "skill_lab")

COPY: dict[str, dict] = {
    code: json.loads((COPY_DIR / f"{code}.json").read_text(encoding="utf-8")) for code in locales.LOCALES
}


def _t(locale: str, key: str, group: str = "digest", **kw) -> str:
    text = COPY[locale][group][key]
    return text.format(**kw) if kw else text
