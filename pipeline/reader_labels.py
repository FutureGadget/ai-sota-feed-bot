"""Reader labels from the quality judge: the reader questions for every item the gate judged.

The gate (``editorial_judge.apply_judge``) decides what reaches the feed. This
pass runs after it and asks the same judge the reader questions from
``config/reader_rank.yaml`` about each item the gate scored, in a request of
its own. The gate's request, cache entries and judgment store are not
touched, so its scores are what they would be without this pass.

A labelled item carries ``reader``: the four labels and the rubric version.
The Brief ledger turns that into ``reader_score`` when it stamps a card
(``brief_ledger.stamp_reader_fields``). Answers are kept in their own store,
keyed like the gate's judgments (item, model, rubric version, question
wording, evidence bucket), so an item is asked once.

``apply`` never raises and never changes the items it is given. With the pass
switched off, no key, a failed request or an unusable answer, an item simply
has no ``reader``.

``ask_judged`` is the asking and storing core; the desk-fit pass
(``pipeline/desk_fit.py``) runs its own questions and store through it.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

try:
    import budgeted_pool
    import judge
    import judgment_store
    import reader_rank
except ModuleNotFoundError as exc:  # pragma: no cover - package-style import
    if exc.name not in {"budgeted_pool", "judge", "judgment_store", "reader_rank"}:
        raise
    from pipeline import budgeted_pool, judge, judgment_store, reader_rank

ROOT = Path(__file__).resolve().parents[1]
STORE_PATH = ROOT / "data" / "processed" / "reader_labels.json"
# The gate's request settings the reader request shares.
SHARED_OPENROUTER_KEYS = ("endpoint", "model", "api_key_env", "state_chars", "timeout_seconds", "max_retries", "cache_dir")
COUNTERS = ("labelled", "cached", "failed", "skipped")


def request_config(judge_cfg: dict[str, Any], reader_cfg: dict[str, Any]) -> dict[str, Any]:
    """The judge config for the reader request: the gate's model, endpoint and evidence rules,
    the reader questions, the reader rubric version.

    It has no ``rubrics`` overlay, so every item type is asked the same
    questions (the gate swaps in another rubric for opinions). It also leaves
    out the gate's own prompt, so editing the gate rubric keeps stored labels.
    """
    or_cfg = judge_cfg.get("openrouter") or {}
    questions = reader_rank.judge_questions(reader_cfg)
    return {
        "provider": judge_cfg.get("provider"),
        "model": judge_cfg.get("model"),
        "timeout_seconds": judge_cfg.get("timeout_seconds"),
        "max_retries": judge_cfg.get("max_retries"),
        "version": str(reader_cfg["version"]),
        "content_fetch": judge_cfg.get("content_fetch") or {},
        "openrouter": {
            **{key: or_cfg[key] for key in SHARED_OPENROUTER_KEYS if key in or_cfg},
            **request_limits(settings(judge_cfg)),
            "questions": questions,
            "use_holistic_keep": False,
            # The client reports one yes/no answer as its score and fails without
            # one. Nothing here reads that score.
            "score_mode": "single",
            "question_id": next(name for name, question in questions.items() if question["type"] == reader_rank.NOUL),
        },
    }


def request_limits(pass_settings: dict[str, Any]) -> dict[str, Any]:
    """A pass's own request timeout and retries.

    A request still running when the pass's time budget ends cannot be
    stopped, so its own timeout is what bounds the overrun. Jev answers in
    under a second; the gate's 60s and two retries would allow three minutes.
    """
    return {
        "timeout_seconds": float(pass_settings.get("request_timeout_seconds", 20) or 20),
        "max_retries": int(pass_settings.get("request_max_retries", 1) or 0),
    }


def settings(judge_cfg: dict[str, Any], block: str = "reader_labels") -> dict[str, Any]:
    """A pass's block in the judge config: switch, budget, request limits, store."""
    found = judge_cfg.get(block)
    return found if isinstance(found, dict) else {}


def _store_settings(pass_settings: dict[str, Any], default: Path) -> tuple[Path, float, int]:
    store = pass_settings.get("store") if isinstance(pass_settings.get("store"), dict) else {}
    path = Path(store["path"]) if store.get("path") else default
    return (path if path.is_absolute() else ROOT / path), float(store.get("ttl_days", 14) or 14), int(store.get("max_entries", 6000) or 0)


def ask_judged(
    items: list[dict[str, Any]],
    judge_cfg: dict[str, Any],
    pass_settings: dict[str, Any],
    request_cfg: dict[str, Any],
    provider: Any,
    diag: dict[str, Any],
    *,
    default_store: Path,
    read: Callable[[dict[str, Any]], Any],
    parse: Callable[[dict[str, Any]], Any],
    record: Callable[[Any], dict[str, Any]],
) -> dict[int, Any]:
    """Ask ``request_cfg``'s questions once about every item the gate scored. Returns the answer
    by item index, from the pass's store or from the judge, and fills the counters in ``diag``.

    ``read`` takes the answer from a store entry, ``parse`` from the client's result, and
    ``record`` gives the store entry's answer fields. Each returns None for an unusable answer.
    """
    targets = [index for index, item in enumerate(items) if isinstance(item, dict) and item.get("judge_score") is not None]
    diag["judged"] = len(targets)
    if not judge_cfg.get("enabled", False) or not pass_settings.get("enabled", False):
        diag.update(reason="disabled", skipped=len(targets))
        return {}
    if str(judge_cfg.get("provider") or "openrouter").strip().lower() != "openrouter":
        diag.update(reason="provider_has_no_questions", skipped=len(targets))
        return {}

    store_path, ttl_days, max_entries = _store_settings(pass_settings, default_store)
    store = judgment_store.load_store(store_path)
    answers: dict[int, Any] = {}
    pending: list[tuple[int, str]] = []
    for index in targets:
        key = judgment_store.judgment_key(items[index], request_cfg)
        entry = judgment_store.get_entry(store, key, ttl_days)
        answer = read(entry) if entry else None
        if answer is not None:
            answers[index] = answer
        else:
            pending.append((index, key))
    diag["cached"] = len(answers)

    started = time.monotonic()
    asked: dict[int, Any] = {}
    if pending:
        provider = provider or judge.OpenRouterSystemOneProvider(request_cfg)
        if not provider.configured():
            diag["reason"] = "not_configured"
        else:
            def ask(index: int) -> Any:
                try:
                    return parse(provider.score(items[index], request_cfg))
                except Exception:
                    return None

            asked, timed_out = budgeted_pool.run_within_budget(
                ask,
                [index for index, _key in pending],
                max_workers=int(pass_settings.get("max_workers", 12) or 12),
                budget_seconds=float(pass_settings.get("time_budget_seconds", 120) or 120),
            )
            if timed_out:
                diag["reason"] = "time_budget"

    for index, key in pending:
        if index not in asked:
            diag["skipped"] += 1
        elif asked[index] is None:
            diag["failed"] += 1
        else:
            diag["labelled"] += 1
            answers[index] = asked[index]
            store.setdefault("entries", {})[key] = _entry(items[index], record(asked[index]), request_cfg)

    store, pruned = judgment_store.prune_store(store, ttl_days, max_entries)
    diag["store_entries"] = len(store.get("entries") or {})
    if diag["labelled"] or pruned:
        judgment_store.save_store(store, store_path)
    diag["seconds"] = round(time.monotonic() - started, 2)
    return answers


def _entry(item: dict[str, Any], answer: dict[str, Any], request_cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "identity": judgment_store.item_identity(item),
        "url": item.get("url"),
        "title": item.get("title"),
        "source": item.get("source"),
        **answer,
        "model": (request_cfg.get("openrouter") or {}).get("model") or request_cfg.get("model"),
        "evidence_chars": judgment_store.evidence_chars(item),
        # judgment_store reads the entry's age from this field name.
        "judge_judged_at": datetime.now(timezone.utc).isoformat(),
    }


def _apply(
    items: list[dict[str, Any]],
    judge_cfg: dict[str, Any],
    reader_cfg: dict[str, Any],
    provider: Any,
    diag: dict[str, Any],
) -> list[dict[str, Any]]:
    version = str(reader_cfg["version"])
    labels_by_index = ask_judged(
        items, judge_cfg, settings(judge_cfg), request_config(judge_cfg, reader_cfg), provider, diag,
        default_store=STORE_PATH,
        read=lambda entry: reader_rank.clean_labels(entry.get("labels"), reader_cfg),
        parse=lambda result: reader_rank.labels_from_answers(result.get("signals"), result.get("choices"), reader_cfg),
        record=lambda labels: {"labels": labels, "rubric": version},
    )
    return [
        {**item, "reader": {**labels_by_index[index], "rubric": version}} if index in labels_by_index else item
        for index, item in enumerate(items)
    ]


def apply(
    items: list[dict[str, Any]],
    judge_cfg: dict[str, Any] | None = None,
    reader_cfg: dict[str, Any] | None = None,
    *,
    provider: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Attach ``reader`` to each gate-judged item, from the store or from the judge. Never raises.

    Returns the items (the same objects where nothing was attached, a copy
    with ``reader`` otherwise) and the counters for the log line. On any
    error the items come back exactly as given.
    """
    diag: dict[str, Any] = {**{name: 0 for name in COUNTERS}, "judged": 0, "reason": "ok"}
    try:
        return _apply(items, judge_cfg or judge.load_judge_config(), reader_cfg or reader_rank.load_config(), provider, diag), diag
    except Exception as exc:
        return items, {**{name: 0 for name in COUNTERS}, "judged": diag["judged"], "reason": f"error:{type(exc).__name__}"}


def log_line(diag: dict[str, Any] | None, name: str = "reader_labels") -> str:
    diag = diag or {}
    return (
        f"{name} "
        + " ".join(f"{name}={diag.get(name, 0)}" for name in COUNTERS)
        + f" judged={diag.get('judged', 0)} store_entries={diag.get('store_entries', 0)}"
        + f" seconds={diag.get('seconds', 0)} reason={diag.get('reason', 'not_run')}"
    )


def after_gate(gate: Callable[[list[dict[str, Any]]], tuple[list[dict[str, Any]], dict[str, Any]]]):
    """``gate`` followed by the reader pass, as one judge step for the ranking. The reader
    counters ride in the gate's diagnostics under ``reader_labels``."""

    def judge_and_label(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        judged, diag = gate(items)
        labelled, reader_diag = apply(judged)
        return labelled, {**diag, "reader_labels": reader_diag}

    return judge_and_label
