"""Which Resend segment and topic deliver each email edition.

An edition is a language plus a send time: ``en`` (23:00 UTC), ``ko``, ``ru``,
``en_us`` (11:30 UTC). The free Resend plan allows three segments, so an edition
reaches readers one of two ways:

- **Own segment** (``en`` and ``ko`` today): the broadcast targets the edition's
  segment and carries the shared daily or weekly topic, as it always has.
- **Topic-routed** (``ru``, ``en_us``): the edition has no segment of its own.
  Its readers sit in the default segment, opted out of the shared daily/weekly
  topics and opted in to the edition's own pair of topics. The broadcast targets
  the default segment with the edition's topic, so only they receive it.

An edition with neither is not delivered. ``lib/email-editions.js`` applies the
same rule for signups; ``tests/fixtures/email_editions.json`` holds the cases
both must agree on.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import locales  # noqa: E402

KINDS = ("daily", "weekly")
# The shared topics every own-segment edition uses. EMAIL_TOPIC_ID is the legacy
# single topic, read only when the per-kind ids are unset.
SHARED_TOPIC_ENV = {"daily": "EMAIL_TOPIC_ID_DAILY", "weekly": "EMAIL_TOPIC_ID_WEEKLY"}
LEGACY_TOPIC_ENV = "EMAIL_TOPIC_ID"
# The US-morning send exists only for the default language.
US_SEGMENT_ENV = "EMAIL_SEGMENT_ID_EN_US"
US_TOPIC_ENV = {"daily": "EMAIL_TOPIC_ID_DAILY_EN_US", "weekly": "EMAIL_TOPIC_ID_WEEKLY_EN_US"}


@dataclass(frozen=True)
class Delivery:
    segment: str
    topic: str  # "" = no topic on the broadcast
    routed: bool  # True when the edition shares the default segment


def _read(env: Mapping[str, str], name: str | None) -> str:
    return str(env.get(name) or "").strip() if name else ""


def edition_key(locale: str, slot: str = "kst") -> str:
    return locale if slot == "kst" else f"{locale}_{slot}"


def editions() -> tuple[tuple[str, str], ...]:
    """Every (locale, slot) edition, in send order."""
    return (*((c, "kst") for c in locales.LOCALES), (locales.DEFAULT, "us"))


def own_segment(locale: str, slot: str = "kst", env: Mapping[str, str] = os.environ) -> str:
    if slot == "us":
        return _read(env, US_SEGMENT_ENV) if locale == locales.DEFAULT else ""
    names = locales.get(locale).email.get("segment_env") or ()
    return next((v for v in (_read(env, n) for n in names) if v), "")


def routed_topics(locale: str, slot: str = "kst", env: Mapping[str, str] = os.environ) -> dict[str, str]:
    """The edition's own daily and weekly topic ids, or {} unless both are set."""
    if slot == "us":
        names = US_TOPIC_ENV if locale == locales.DEFAULT else {}
    else:
        names = locales.get(locale).email.get("topic_env") or {}
    ids = {kind: _read(env, names.get(kind)) for kind in KINDS}
    return ids if all(ids.values()) else {}


def shared_topic(kind: str, env: Mapping[str, str] = os.environ) -> str:
    return _read(env, SHARED_TOPIC_ENV[kind]) or _read(env, LEGACY_TOPIC_ENV)


def delivery(kind: str, locale: str, slot: str = "kst", env: Mapping[str, str] = os.environ) -> Delivery | None:
    segment = own_segment(locale, slot, env)
    if segment:
        return Delivery(segment, shared_topic(kind, env), routed=False)
    topics = routed_topics(locale, slot, env)
    default = own_segment(locales.DEFAULT, "kst", env)
    if topics and default:
        return Delivery(default, topics[kind], routed=True)
    return None


def all_routed_topic_ids(env: Mapping[str, str] = os.environ) -> dict[str, dict[str, str]]:
    """edition key -> {kind: topic id} for every topic-routed edition configured."""
    out = {}
    for locale, slot in editions():
        if own_segment(locale, slot, env):
            continue
        topics = routed_topics(locale, slot, env)
        if topics:
            out[edition_key(locale, slot)] = topics
    return out
