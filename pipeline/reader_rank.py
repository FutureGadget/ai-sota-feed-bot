"""Reader-question ranking for the Brief: the labels and the score.

The quality judge answers four questions about an item from the point of view
of one reader (an engineer who uses or builds AI agent tools). The answers are
the item's reader labels: ``job`` and ``distance`` are one word each,
``measured`` and ``actionable`` are probabilities. ``reader_score`` is a
product of the labels, the judge score, a stale-on-arrival factor and a vouch
factor. Every one of those but the vouch factor reads the item's own text,
which its author controls. The vouch factor reads something outside it: a
story from an open-submission route (``score.vouch.roles``) counts at
``score.vouch.unvouched`` until its ``traction`` (Hacker News points, GitHub
stars, Hugging Face upvotes, venue acceptance) reaches a threshold or its URL
is on a known publisher's own site. The Brief ledger admits a
card at that score, and the feed API serves the Brief in the order it
composes from those scores. ``lib/reader-order.js`` owns that
rule, and a tool that needs the order asks the feed handler. Everything here
is a pure function of ``config/reader_rank.yaml``.

A labelled Brief card carries (``card_fields``)::

    "reader": {"job": "proven", "distance": "core", "measured": 0.96, "actionable": 0.41,
               "rubric": "reader-v1"},
    "reader_score": 0.5512

``reader.stale`` and ``reader.vouch`` are added when their factor is under 1.
A card that was not labelled has neither field.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "reader_rank.yaml"
DECIMALS = 4
QUESTION_PREFIX = "reader_"
CHOICE = "choice"
NOUL = "noul"
COMPOSITION_KEYS = (
    "size", "changed_seats", "new_seats", "account_seats", "extra_new_decay", "extra_new_floor", "judge_floor",
    "seat_floor",
)

Labels = dict[str, Any]
# Hosts where anyone can publish under the name, so the name vouches for
# nothing. A publisher's own subdomain of one is allowed (microsoft.github.io).
SHARED_HOSTS = frozenset({
    "github.com", "github.io", "gist.github.com", "gitlab.com", "codeberg.org", "huggingface.co", "hf.space",
    "google.com", "apple.com", "amazon.com", "stripe.com", "vercel.app", "netlify.app", "pages.dev", "workers.dev",
    "substack.com", "medium.com", "dev.to", "hashnode.dev", "wordpress.com", "blogspot.com", "notion.site", "x.com",
    "twitter.com", "youtube.com", "youtu.be", "reddit.com", "linkedin.com", "news.ycombinator.com", "npmjs.com",
    "pypi.org", "crates.io", "arxiv.org", "zenodo.org", "lesswrong.com",
})
_PUBLISHER = re.compile(r"^(?!www\.)[a-z0-9-]+(?:\.[a-z0-9-]+)+$")


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_config(cfg: Any) -> dict[str, Any]:
    """``cfg`` itself when it has every key the functions below read; ValueError otherwise."""
    if not isinstance(cfg, dict) or not str(cfg.get("version") or "").strip():
        raise ValueError("reader_rank config needs a version")
    if not str(cfg.get("reader") or "").strip():
        raise ValueError("reader_rank config needs the reader sentence")
    labels = cfg.get("labels")
    if not isinstance(labels, dict) or not labels:
        raise ValueError("reader_rank config needs labels")
    score = cfg.get("score") if isinstance(cfg.get("score"), dict) else {}
    for name, spec in labels.items():
        kind = spec.get("type") if isinstance(spec, dict) else None
        if kind not in (CHOICE, NOUL) or not str(spec.get("asks") or "").strip():
            raise ValueError(f"reader_rank label {name} needs a type (choice or noul) and its question")
        if kind == NOUL:
            term = score.get(name)
            if not isinstance(term, dict) or not _number(term.get("base")) or not _number(term.get("weight")):
                raise ValueError(f"reader_rank score.{name} needs a base and a weight")
            continue
        values = spec.get("values")
        if not isinstance(values, dict) or not values:
            raise ValueError(f"reader_rank label {name} needs values")
        for word, value in values.items():
            if not isinstance(value, dict) or not _number(value.get("weight")) or not str(value.get("means") or "").strip():
                raise ValueError(f"reader_rank label {name}.{word} needs a weight and its meaning")
    judge = score.get("judge")
    if not isinstance(judge, dict) or not all(_number(judge.get(key)) for key in ("base", "weight", "unjudged")):
        raise ValueError("reader_rank score.judge needs base, weight and unjudged")
    stale = score.get("stale")
    if not isinstance(stale, dict) or not _number(stale.get("floor")):
        raise ValueError("reader_rank score.stale needs a floor")
    for key in ("grace_hours", "half_life_hours"):
        table = stale.get(key)
        if not isinstance(table, dict) or not all(_number(hours) and hours > 0 for hours in table.values()):
            raise ValueError(f"reader_rank score.stale.{key} needs positive hours per job")
    vouch = score.get("vouch")
    roles = vouch.get("roles") if isinstance(vouch, dict) else None
    publishers = vouch.get("publishers") if isinstance(vouch, dict) else None
    signals = vouch.get("signals") if isinstance(vouch, dict) else None
    unvouched = vouch.get("unvouched") if isinstance(vouch, dict) else None
    if (
        not isinstance(roles, list)
        or not all(isinstance(role, str) and role.strip() for role in roles)
        or not isinstance(publishers, list)
        or not isinstance(signals, dict)
        or not signals
        or not all(isinstance(name, str) and _number(value) and value > 0 for name, value in signals.items())
        or not _number(unvouched)
        or not 0 < unvouched <= 1
    ):
        raise ValueError(
            "reader_rank score.vouch needs roles and publishers (lists), signals (a positive threshold each) "
            "and unvouched in (0, 1]"
        )
    _check_publishers(publishers)
    composition = cfg.get("composition")
    if not isinstance(composition, dict) or not all(_number(composition.get(key)) for key in COMPOSITION_KEYS):
        raise ValueError(f"reader_rank composition needs a number for each of {', '.join(COMPOSITION_KEYS)}")
    return cfg


def load_config(path: Path | None = None) -> dict[str, Any]:
    return validate_config(yaml.safe_load((path or CONFIG_PATH).read_text(encoding="utf-8")))


def _line(text: Any) -> str:
    return " ".join(str(text).split())


def judge_questions(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The labels as the judge's System One questions: ``reader_job``, ``reader_distance``, ..."""
    reader = _line(cfg["reader"])
    questions: dict[str, dict[str, Any]] = {}
    for name, spec in cfg["labels"].items():
        asks = _line(spec["asks"])
        question: dict[str, Any] = {
            "type": spec["type"],
            "instructions": f"{reader} {asks}" if spec.get("names_reader") else asks,
        }
        if spec["type"] == CHOICE:
            question["criteria"] = {str(word): _line(value["means"]) for word, value in spec["values"].items()}
        questions[f"{QUESTION_PREFIX}{name}"] = question
    return questions


def clean_labels(raw: Any, cfg: dict[str, Any]) -> Labels | None:
    """The labels as the config defines them, or None when any is missing or out of range.

    A choice label must be one of its words. A noul label must be a number
    from 0 to 1. Keys that are not labels (``rubric``, ``stale``) are dropped.
    """
    if not isinstance(raw, dict):
        return None
    out: Labels = {}
    for name, spec in cfg["labels"].items():
        value = raw.get(name)
        if spec["type"] == CHOICE:
            word = value.strip().lower() if isinstance(value, str) else None
            if word not in spec["values"]:
                return None
            out[name] = word
        elif _number(value) and 0.0 <= value <= 1.0:
            out[name] = round(float(value), DECIMALS)
        else:
            return None
    return out


def labels_from_answers(signals: Any, choices: Any, cfg: dict[str, Any]) -> Labels | None:
    """Clean labels from the judge's parsed answers (noul ``signals`` and choice ``choices``), or None."""
    signals = signals if isinstance(signals, dict) else {}
    choices = choices if isinstance(choices, dict) else {}
    raw: dict[str, Any] = {}
    for name, spec in cfg["labels"].items():
        question = f"{QUESTION_PREFIX}{name}"
        if spec["type"] == CHOICE:
            answer = choices.get(question)
            raw[name] = answer.get("choice") if isinstance(answer, dict) else None
        else:
            raw[name] = signals.get(question)
    return clean_labels(raw, cfg)


def _matches(labels: dict[str, Any], match: dict[str, Any] | None) -> bool:
    return all(labels.get(name) == word for name, word in (match or {}).items())


def stale_factor(job: str, lag_hours: float | None, cfg: dict[str, Any]) -> float:
    """1.0 for a story the feed saw within its job's grace period after publication, then a
    half-life decay down to the floor. ``lag_hours`` is first sighting minus ``published``."""
    stale = cfg["score"]["stale"]
    grace = stale["grace_hours"].get(job)
    half_life = stale["half_life_hours"].get(job)
    if lag_hours is None or grace is None or half_life is None or lag_hours <= float(grace):
        return 1.0
    return max(float(stale["floor"]), 0.5 ** ((lag_hours - float(grace)) / float(half_life)))


def _check_publishers(publishers: list[Any]) -> None:
    """Each entry a bare lowercase host (no scheme, path or leading ``www.``), once, and not a shared host."""
    seen: set[str] = set()
    for domain in publishers:
        if not isinstance(domain, str) or not _PUBLISHER.match(domain):
            raise ValueError(f"reader_rank score.vouch.publishers needs bare lowercase hosts without www.: {domain!r}")
        if domain in SHARED_HOSTS:
            raise ValueError(f"reader_rank score.vouch.publishers names a shared host anyone can publish on: {domain}")
        if domain in seen:
            raise ValueError(f"reader_rank score.vouch.publishers lists {domain} twice")
        seen.add(domain)


def known_publisher(url: Any, publishers: list[str]) -> bool:
    """True when ``url`` is on one of ``publishers`` (``score.vouch.publishers``) or a subdomain of one."""
    host = (urlsplit(str(url or "").strip()).hostname or "").rstrip(".").lower()
    return bool(host) and any(host == domain or host.endswith("." + domain) for domain in publishers)


def traction_vouches(traction: Any, cfg: dict[str, Any]) -> bool:
    """True when any ``traction`` signal is at or above its threshold in ``score.vouch.signals``."""
    traction = traction if isinstance(traction, dict) else {}
    return any(
        _number(traction.get(signal)) and traction[signal] >= threshold
        for signal, threshold in cfg["score"]["vouch"]["signals"].items()
    )


def needs_vouch(card: dict[str, Any], cfg: dict[str, Any]) -> bool:
    """True when only ``traction`` can lift the card's vouch factor: its ``source_role`` is in
    ``score.vouch.roles`` and its ``url`` is not on a known publisher's own site."""
    vouch = cfg["score"]["vouch"]
    return str(card.get("source_role") or "") in vouch["roles"] and not known_publisher(card.get("url"), vouch["publishers"])


def vouch_factor(card: dict[str, Any], cfg: dict[str, Any]) -> float:
    """1.0 unless the story came from an open-submission route and nothing outside it vouches for it.

    Reads the card's ``source_role``, ``url`` and ``traction``. A role in
    ``score.vouch.roles`` needs a vouch: a URL on a known publisher's own site
    (``score.vouch.publishers``, the domain or a subdomain of it), or any
    ``traction`` signal at or above its threshold in ``score.vouch.signals``.
    Without one the factor is ``score.vouch.unvouched``.
    """
    if not needs_vouch(card, cfg) or traction_vouches(card.get("traction"), cfg):
        return 1.0
    return float(cfg["score"]["vouch"]["unvouched"])


def _score(labels: Labels, judge_score: float | None, cfg: dict[str, Any], stale: float, vouch: float) -> float:
    terms = cfg["score"]
    judge = terms["judge"]
    score = float(judge["base"]) + float(judge["weight"]) * float(judge["unjudged"] if judge_score is None else judge_score)
    for name, spec in cfg["labels"].items():
        if spec["type"] == CHOICE:
            score *= float(spec["values"][labels[name]]["weight"])
        elif not (terms[name].get("skip_when") and _matches(labels, terms[name]["skip_when"])):
            score *= float(terms[name]["base"]) + float(terms[name]["weight"]) * float(labels[name])
    return score * stale * vouch


def reader_score(
    labels: Labels, judge_score: float | None, cfg: dict[str, Any], lag_hours: float | None = None, vouch: float = 1.0
) -> float:
    """The product of the label terms, the judge term, the stale factor and the vouch factor
    (``vouch_factor``). ``labels`` must be clean."""
    return _score(labels, judge_score, cfg, stale_factor(str(labels.get("job")), lag_hours, cfg), vouch)


def _with_factors(reader: dict[str, Any], stale: float, vouch: float) -> dict[str, Any]:
    out = {key: value for key, value in reader.items() if key not in ("stale", "vouch")}
    for key, factor in (("stale", stale), ("vouch", vouch)):
        if round(factor, DECIMALS) < 1.0:
            out[key] = round(factor, DECIMALS)
    return out


def card_fields(
    labels: Labels, judge_score: float | None, cfg: dict[str, Any], lag_hours: float | None = None, vouch: float = 1.0
) -> dict[str, Any]:
    """The two fields a labelled Brief card carries."""
    stale = stale_factor(str(labels.get("job")), lag_hours, cfg)
    return {
        "reader": _with_factors({**labels, "rubric": str(cfg["version"])}, stale, vouch),
        "reader_score": round(_score(labels, judge_score, cfg, stale, vouch), DECIMALS),
    }


def rescore(card: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any] | None:
    """A labelled card's ``reader`` and ``reader_score`` under its current ``source_role``, ``url`` and ``traction``.

    Reads only the card: its labels, ``judge_score``, the stored ``reader.stale``
    and the rubric it was labelled with. While the vouch factor is the one the
    card already carries, the card's own two fields come back unchanged, so a
    rescore never moves a score by rounding. None for a card without clean labels.
    """
    reader = card.get("reader")
    labels = clean_labels(reader, cfg)
    if labels is None or not _number(card.get("reader_score")):
        return None
    vouch = vouch_factor(card, cfg)
    if round(vouch, DECIMALS) == float(reader.get("vouch", 1.0)):
        return {"reader": reader, "reader_score": card["reader_score"]}
    stale = float(reader.get("stale", 1.0))
    return {
        "reader": _with_factors(reader, stale, vouch),
        "reader_score": round(_score(labels, card.get("judge_score"), cfg, stale, vouch), DECIMALS),
    }


def shared_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """What the feed build publishes for the API as ``reader_rank`` in data/processed/editorial.json:
    the rubric version and the composed order's numbers. ``lib/reader-order.js`` owns the order."""
    return {"rubric": str(cfg["version"]), "composition": dict(cfg["composition"])}
