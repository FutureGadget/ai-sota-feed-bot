"""Desk fit from the quality judge: does each gate-judged item fit the Playbook and Foundations desks?

Runs after the reader pass (``reader_labels``) and is shaped like it: one
request per item the gate scored, holding the yes/no questions in
``config/desk_fit.yaml``, with the reader request's model, endpoint, evidence
and limits. The gate's request, cache entries, judgment store and scores are
not touched.

An answered item carries ``desk_fit``: the judge's probability of yes per desk
and the question version, for example
``{"playbook": 0.82, "foundations": 0.11, "version": "desk-fit-v1"}``. The
judged pool keeps it on the item's row and ``desk_order`` reads it there as an
order input. Answers are kept in ``data/processed/desk_fit.json``, keyed like
the reader store (item, model, version, question wording, evidence bucket),
so an item is asked once.

``apply`` never raises and never changes the items it is given. With the pass
switched off, no key, a failed request or an unusable answer, an item simply
has no ``desk_fit``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import yaml

try:
    import judge
    import reader_labels
    import reader_rank
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {"judge", "reader_labels", "reader_rank"}:
        raise
    from pipeline import judge, reader_labels, reader_rank

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "desk_fit.yaml"
STORE_PATH = ROOT / "data" / "processed" / "desk_fit.json"
SETTINGS_BLOCK = "desk_fit"
# The question id sent to the judge is the desk name with this prefix.
PREFIX = "desk_"


def load_config(path: Path | None = None) -> dict[str, Any]:
    """The desk questions: ``version``, the ``reader`` sentence and one ``noul`` question per desk."""
    path = path or CONFIG_PATH
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    questions = cfg.get("questions")
    if not str(cfg.get("version") or "").strip() or not isinstance(questions, dict) or not questions:
        raise ValueError(f"{path} needs a version and questions")
    for name, spec in questions.items():
        if not isinstance(spec, dict) or spec.get("type") != reader_rank.NOUL or not str(spec.get("asks") or "").strip():
            raise ValueError(f"{path}: question {name} needs type noul and its question")
        if spec.get("names_reader") and not str(cfg.get("reader") or "").strip():
            raise ValueError(f"{path}: question {name} names the reader, but there is no reader sentence")
    return cfg


def questions(fit_cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The desk questions as the judge's System One questions: ``desk_playbook``, ``desk_foundations``."""
    reader = " ".join(str(fit_cfg.get("reader") or "").split())
    out = {}
    for name, spec in fit_cfg["questions"].items():
        asks = " ".join(str(spec["asks"]).split())
        out[f"{PREFIX}{name}"] = {"type": reader_rank.NOUL, "instructions": f"{reader} {asks}" if spec.get("names_reader") else asks}
    return out


def request_config(judge_cfg: dict[str, Any], reader_cfg: dict[str, Any], fit_cfg: dict[str, Any]) -> dict[str, Any]:
    """The reader request with the desk questions, the desk-fit version and this pass's limits."""
    reader_request = reader_labels.request_config(judge_cfg, reader_cfg)
    asked = questions(fit_cfg)
    return {
        **reader_request,
        "version": str(fit_cfg["version"]),
        "openrouter": {
            **reader_request["openrouter"],
            **reader_labels.request_limits(reader_labels.settings(judge_cfg, SETTINGS_BLOCK)),
            "questions": asked,
            "question_id": next(iter(asked)),
        },
    }


def clean(fit: Any, fit_cfg: dict[str, Any]) -> dict[str, float] | None:
    """The probability of yes per desk, or None unless every desk has one from 0 to 1."""
    fit = fit if isinstance(fit, dict) else {}
    out = {}
    for desk in fit_cfg["questions"]:
        value = fit.get(desk)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= value <= 1.0:
            return None
        out[desk] = round(float(value), 4)
    return out


def from_signals(signals: Any, fit_cfg: dict[str, Any]) -> dict[str, float] | None:
    """``clean`` over the judge's parsed yes/no answers (the client's ``signals``)."""
    signals = signals if isinstance(signals, dict) else {}
    return clean({desk: signals.get(PREFIX + desk) for desk in fit_cfg["questions"]}, fit_cfg)


def _apply(
    items: list[dict[str, Any]],
    judge_cfg: dict[str, Any],
    reader_cfg: dict[str, Any],
    fit_cfg: dict[str, Any],
    provider: Any,
    diag: dict[str, Any],
) -> list[dict[str, Any]]:
    version = str(fit_cfg["version"])
    fit_by_index = reader_labels.ask_judged(
        items, judge_cfg, reader_labels.settings(judge_cfg, SETTINGS_BLOCK), request_config(judge_cfg, reader_cfg, fit_cfg),
        provider, diag,
        default_store=STORE_PATH,
        read=lambda entry: clean(entry.get("desk_fit"), fit_cfg),
        parse=lambda result: from_signals(result.get("signals"), fit_cfg),
        record=lambda fit: {"desk_fit": fit, "version": version},
    )
    return [
        {**item, "desk_fit": {**fit_by_index[index], "version": version}} if index in fit_by_index else item
        for index, item in enumerate(items)
    ]


def apply(
    items: list[dict[str, Any]],
    judge_cfg: dict[str, Any] | None = None,
    reader_cfg: dict[str, Any] | None = None,
    fit_cfg: dict[str, Any] | None = None,
    *,
    provider: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Attach ``desk_fit`` to each gate-judged item, from the store or from the judge. Never raises.

    Returns the items (the same objects where nothing was attached, a copy
    with ``desk_fit`` otherwise) and the counters for the log line. On any
    error the items come back exactly as given.
    """
    diag: dict[str, Any] = {**{name: 0 for name in reader_labels.COUNTERS}, "judged": 0, "reason": "ok"}
    try:
        out = _apply(
            items,
            judge_cfg or judge.load_judge_config(),
            reader_cfg or reader_rank.load_config(),
            fit_cfg or load_config(),
            provider,
            diag,
        )
        return out, diag
    except Exception as exc:
        return items, {**{name: 0 for name in reader_labels.COUNTERS}, "judged": diag["judged"], "reason": f"error:{type(exc).__name__}"}


def log_line(diag: dict[str, Any] | None) -> str:
    return reader_labels.log_line(diag, SETTINGS_BLOCK)


def after_gate(gate: Callable[[list[dict[str, Any]]], tuple[list[dict[str, Any]], dict[str, Any]]]):
    """``gate`` followed by the desk-fit pass, as one judge step for the ranking. The desk-fit
    counters ride in the gate's diagnostics under ``desk_fit``."""

    def judge_and_fit(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        judged, diag = gate(items)
        fitted, fit_diag = apply(judged)
        return fitted, {**diag, "desk_fit": fit_diag}

    return judge_and_fit
