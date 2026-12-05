from __future__ import annotations

import json
import math
import re
import html
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from dateutil import parser as dt_parser

try:
    from llm_label import label_items
except Exception:
    from pipeline.llm_label import label_items

try:
    from release_policy import classify_release_tier
except Exception:
    from pipeline.release_policy import classify_release_tier

try:
    from sources_config import OPINION_TYPE, is_opinion
except Exception:
    from pipeline.sources_config import OPINION_TYPE, is_opinion

try:
    import mechanical_why
except Exception:
    from pipeline import mechanical_why

ROOT = Path(__file__).resolve().parents[1]
RANKING_CFG_FILE = ROOT / "config" / "ranking.yaml"
PRESETS_DIR = ROOT / "config" / "presets"

# A substantive release earns a deterministic Stage C term. The Jev
# release_lane question scores every release as a Releases-tab item, so a
# vLLM minor release and a bare alpha bump would otherwise rank identically
# inside their slot. The slot's max_items/max_per_source still cap how many
# releases reach the edition; this only orders them.
RELEASE_MAJOR_BOOST = 0.45

_TAG_RE = re.compile(r"<[^>]+>")
# URLs and bare hostnames, which survive tag-stripping as visible link text.
# A domain is a name, not prose: "agent.datasette.io" in the body of a Datasette
# release rescued it as an agent post.
_URL_RE = re.compile(r"\b(?:[a-z][a-z0-9+.-]*://\S+|(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?)", re.I)


def _visible_text(raw: str) -> str:
    """Lowercased prose of an RSS summary, with markup and URLs removed.

    Keyword gates must not see markup or addresses: an href like
    ``/tags/wildlife``, an ``alt`` attribute, or a hostname like
    ``agent.datasette.io`` is not something the reader reads as prose, and
    matching it turns an unrelated link into a topic signal.
    """
    text = html.unescape(_TAG_RE.sub(" ", raw or ""))
    return _URL_RE.sub(" ", text).lower()


def build_relevance_floor(profile: dict[str, Any]) -> tuple[set[str], Any]:
    """Compile ``config/profile.yaml`` ``relevance_floor`` into (sources, regex).

    Used by the edition builder's Stage A prefilter; ``(set(), None)`` means
    the floor is off and ``passes_relevance_floor`` then admits everything.
    """
    floor_cfg = profile.get("relevance_floor", {}) or {}
    if not floor_cfg.get("enabled", False):
        return set(), None
    srcs = {str(s).strip() for s in (floor_cfg.get("sources", []) or []) if str(s).strip()}
    kws = [str(k).lower() for k in (floor_cfg.get("keywords", []) or []) if str(k).strip()]
    if not srcs or not kws:
        return set(), None
    # Whole words with an optional plural, so "ai" can't match inside "details"
    # and "token" still covers "tokens".
    return srcs, re.compile(r"\b(?:" + "|".join(re.escape(k) for k in kws) + r")s?\b")


def passes_relevance_floor(item: dict[str, Any], floor_sources: set[str], floor_re: Any) -> bool:
    """True unless ``item`` is from a floored source and carries no topic signal."""
    if floor_re is None or item.get("source", "") not in floor_sources:
        return True
    # content_excerpt joins the haystack where the source has `fetch_content`:
    # this gate is an allowlist, so more text can only rescue an on-topic item,
    # never drop one. Without it a teaser that happens to name no AI vocabulary
    # fails the floor even when the article is entirely about inference.
    text = _visible_text(
        f"{item.get('title', '')} {item.get('summary', '')} {item.get('content_excerpt', '')}"
    )
    return bool(floor_re.search(text))


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_ranking_config() -> dict[str, Any]:
    if not RANKING_CFG_FILE.exists():
        return {"enabled": False}
    raw = yaml.safe_load(RANKING_CFG_FILE.read_text(encoding="utf-8")) or {"enabled": False}

    preset_name = raw.get("preset")
    if not preset_name:
        return raw

    preset_file = PRESETS_DIR / f"{preset_name}.yaml"
    if not preset_file.exists():
        print(f"ranking_preset_missing name={preset_name}")
        return raw

    preset_cfg = yaml.safe_load(preset_file.read_text(encoding="utf-8")) or {}
    merged = _deep_merge(preset_cfg, raw)
    return merged


SOURCE_ADJUSTMENTS_FILE = ROOT / "data" / "feedback" / "source_adjustments.json"


def load_source_tune_adjustments(cfg: dict[str, Any]) -> dict[str, float]:
    """Learned per-source deltas from pipeline/auto_tune.py, layered on top of
    the hand-tuned source_bias. Gated by auto_tune.enabled and ignored once
    the artifact is older than max_age_days so stale data stops steering."""
    tcfg = cfg.get("auto_tune", {}) or {}
    if not tcfg.get("enabled", False):
        return {}
    try:
        data = json.loads(SOURCE_ADJUSTMENTS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    try:
        generated = dt_parser.parse(str(data.get("generated_at")))
        if generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return {}
    max_age_days = float(tcfg.get("max_age_days", 14))
    if (_now_utc() - generated).total_seconds() > max_age_days * 86400:
        print("source_tune_skipped reason=stale")
        return {}
    out = {}
    for src, delta in (data.get("adjustments") or {}).items():
        try:
            out[str(src)] = float(delta)
        except (ValueError, TypeError):
            continue
    return out


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _age_hours(published_str: str) -> float:
    try:
        dt = dt_parser.parse(published_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except Exception:
        return 0.0
    return max((_now_utc() - dt).total_seconds() / 3600.0, 0.0)


def _freshness_score(published_str: str, decay_hours: float = 24.0) -> float:
    age = _age_hours(published_str)
    return math.exp(-age / max(1.0, decay_hours))


def _float_cfg(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _time_decay_cfg_for_slot(cfg: dict[str, Any], slot: str) -> dict[str, Any]:
    tcfg = cfg.get("time_decay", {}) or {}
    base = {k: v for k, v in tcfg.items() if k != "slot_overrides"}
    slot_overrides = tcfg.get("slot_overrides", {}) or {}
    override = slot_overrides.get(slot, {}) or {}
    return _deep_merge(base, override)


def time_decay_factor(published_str: str, cfg: dict[str, Any], slot: str) -> float:
    """Smoothly age down ranked items without adding source- or title-specific rules."""
    tcfg = _time_decay_cfg_for_slot(cfg, slot)
    if not tcfg.get("enabled", False):
        return 1.0

    half_life = max(1.0, _float_cfg(tcfg.get("half_life_hours"), 36.0))
    floor = _clamp(_float_cfg(tcfg.get("floor"), 0.25), 0.0, 1.0)
    start_after = max(0.0, _float_cfg(tcfg.get("start_after_hours"), 0.0))
    age = max(0.0, _age_hours(published_str) - start_after)
    return floor + (1.0 - floor) * math.pow(0.5, age / half_life)


def _build_source_slot_map(cfg: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for slot, scfg in (cfg.get("slots", {}) or {}).items():
        for s in scfg.get("sources", []) or []:
            out[s] = slot
    return out


def stage_a_prefilter(items: list[dict[str, Any]], cfg: dict[str, Any], profile: dict[str, Any], source_health: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    src_to_slot = _build_source_slot_map(cfg)
    slots = cfg.get("slots", {}) or {}
    exclude_title_regex = profile.get("selection", {}).get("exclude_title_regex", [])
    cap = int(cfg.get("candidate_pool_cap", 100))

    # Deterministic off-topic relevance gate (see config/profile.yaml off_topic).
    # Anchored-phrase blocklist with a platform-keyword rescue clause, applied to
    # title+summary. Lists are flattened once here, not per-item.
    off_cfg = profile.get("off_topic", {}) or {}
    off_phrases: list[str] = []
    rescue_re = None
    if off_cfg.get("enabled", False):
        for phrases in (off_cfg.get("categories", {}) or {}).values():
            off_phrases.extend(str(p).lower() for p in (phrases or []) if str(p).strip())
        rescue_kw = [str(k).lower() for k in (off_cfg.get("rescue_keywords", []) or []) if str(k).strip()]
        if rescue_kw:
            # Word-boundary match so short tokens (mcp, gpu) don't false-rescue
            # as substrings ("rag" inside "storage", "agent" inside text, etc.).
            rescue_re = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in rescue_kw) + r")\b")

    # Positive relevance floor (see config/profile.yaml relevance_floor). The
    # off_topic blocklist above can only drop what someone enumerated; for a
    # mixed-topic source the burden is reversed, and an item must carry an AI
    # signal to stay eligible. Opt-in per source: a dedicated source's terse
    # release notes legitimately carry no keyword at all.
    floor_sources, floor_re = build_relevance_floor(profile)
    judge_gate = cfg.get("judge_gate", {}) or {}
    judge_gate_enabled = bool(judge_gate.get("enabled", False))
    judge_drop_verdicts = {str(v) for v in (judge_gate.get("drop_verdicts") or ["drop"])}
    judge_exempt_roles = {str(v) for v in (judge_gate.get("exempt_source_roles") or [])}
    judge_exempt_categories = {str(v) for v in (judge_gate.get("exempt_categories") or [])}
    judge_weight = float((cfg.get("judge_ranking", {}) or {}).get("weight", 0.0) or 0.0)

    out: list[dict[str, Any]] = []
    reasons = defaultdict(int)

    for it in items:
        title = it.get("title", "")
        if any(re.search(pat, title) for pat in exclude_title_regex):
            reasons["hard_exclude"] += 1
            continue

        if not passes_relevance_floor(it, floor_sources, floor_re):
            reasons["no_topic_signal"] += 1
            continue

        if off_phrases:
            haystack = f"{title} {it.get('summary', '')}".lower()
            if any(ph in haystack for ph in off_phrases) and not (rescue_re and rescue_re.search(haystack)):
                reasons["off_topic"] += 1
                continue

        if judge_gate_enabled and str(it.get("judge_verdict") or "") in judge_drop_verdicts:
            exempt = (
                str(it.get("source_role") or "") in judge_exempt_roles
                or str(it.get("judge_category") or "") in judge_exempt_categories
            )
            if not exempt:
                reasons["judge_drop"] += 1
                continue

        src = it.get("source", "")
        slot = src_to_slot.get(src, "overflow")
        scfg = slots.get(slot, {})
        fresh_h = float(scfg.get("freshness_hours", 72))
        if _age_hours(it.get("published", "")) > fresh_h:
            reasons["freshness_window"] += 1
            continue

        rel = float(source_health.get(src, 1.0))
        if rel < 0.3:
            reasons["health_floor"] += 1
            continue

        item = dict(it)
        item["slot"] = slot
        item["freshness"] = round(_freshness_score(it.get("published", ""), decay_hours=max(12.0, fresh_h / 3)), 3)
        item["source_reliability"] = round(rel, 3)
        editorial_penalty = float(it.get("editorial_penalty", 0.0) or 0.0)
        judge_adj = judge_weight * float(it.get("judge_score") or 0.0)
        item["editorial_penalty"] = round(editorial_penalty, 3)
        item["judge_adjustment"] = round(judge_adj, 3)
        item["prefilter_score"] = round(item["freshness"] + rel - editorial_penalty + judge_adj, 3)
        out.append(item)

    out.sort(key=lambda x: x.get("prefilter_score", 0), reverse=True)
    eligible_count = len(out)
    out, coverage_reserved = _apply_candidate_pool_coverage(out, cfg, cap)
    if eligible_count > len(out):
        reasons["pool_cap"] += eligible_count - len(out)

    diag = {
        "prefilter_in": len(items),
        "prefilter_out": len(out),
        "prefilter_reasons": dict(reasons),
        "pool_coverage_reserved": coverage_reserved,
    }
    return out, diag


def assign_slots(candidates: list[dict[str, Any]], cfg: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    slots = {k: [] for k in (cfg.get("slots", {}) or {}).keys()}
    slots.setdefault("overflow", [])
    for it in candidates:
        slot = it.get("slot", "overflow")
        slots.setdefault(slot, []).append(it)

    for slot, arr in slots.items():
        arr.sort(key=lambda x: x.get("prefilter_score", 0), reverse=True)
    return slots


def _candidate_identity(item: dict[str, Any]) -> str:
    if item.get("id"):
        return str(item["id"])
    url = str(item.get("url") or "").split("?", 1)[0].strip().lower()
    return f"{item.get('source', '')}::{url}"


def _apply_candidate_pool_coverage(
    ranked: list[dict[str, Any]],
    cfg: dict[str, Any],
    cap: int,
) -> tuple[list[dict[str, Any]], int]:
    """Keep each configured source represented before filling the global pool.

    Stage A is intentionally cheap, but a pure global freshness cap can starve
    a source before Stage C applies source/topic quality signals. Reserve up to
    each slot's ``pool_reserve`` candidates per source (defaulting to
    ``max_per_source``), then fill the remaining capacity by the normal
    prefilter score. The reserve is allowed to exceed ``cap`` only when the
    configured source-coverage floor itself is larger than the cap.

    ``pool_reserve`` exists because the pool cap is much smaller than the
    eligible set, so the reserve is the *only* way a lane's candidates reach the
    judge: a seat-by-seat reserve means a single-source lane sends exactly one
    candidate (its freshest, not its best) and the rest are never judged. The
    reserve is how many candidates the judge should see; ``max_per_source``
    stays how many the edition may show.
    """
    coverage_cfg = cfg.get("candidate_pool_coverage", {}) or {}
    if coverage_cfg.get("enabled", True) is False:
        return ranked[:cap], 0

    reserved: list[dict[str, Any]] = []
    reserved_keys: set[str] = set()
    fixed_limit = coverage_cfg.get("per_source")

    for _slot, slot_cfg in (cfg.get("slots", {}) or {}).items():
        sources = slot_cfg.get("sources", []) or []
        if fixed_limit is None:
            reserve = slot_cfg.get("pool_reserve")
            if reserve is None:
                reserve = slot_cfg.get("max_per_source", 0)
            limit = int(reserve or 0)
        else:
            limit = int(fixed_limit)
        if limit <= 0:
            continue

        for source in sources:
            source_count = 0
            for item in ranked:
                if item.get("source") != source:
                    continue
                key = _candidate_identity(item)
                if key in reserved_keys:
                    continue
                reserved.append(item)
                reserved_keys.add(key)
                source_count += 1
                if source_count >= limit:
                    break

    if not reserved:
        return ranked[:cap], 0

    remaining = [item for item in ranked if _candidate_identity(item) not in reserved_keys]
    kept = reserved + remaining[: max(0, cap - len(reserved))]
    kept.sort(key=lambda x: x.get("prefilter_score", 0), reverse=True)
    return kept, len(reserved)


def compute_llm_score(lb: dict[str, Any]) -> float:
    fit = float(lb.get("fit_agentic_platform", 3))
    act = float(lb.get("actionability", 3))
    nov = float(lb.get("novelty", 3))
    evq = float(lb.get("evidence_quality", 3))
    hype = float(lb.get("hype_risk", 2))
    return 0.40 * fit + 0.25 * act + 0.20 * nov + 0.15 * evq - 0.25 * max(0.0, hype - 3.0)


def _to_clean_oneline(text: str, max_chars: int = 220) -> str:
    s = html.unescape(str(text or ""))
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"<[^\s]*", " ", s)  # strip dangling/incomplete HTML tags
    s = s.replace("<", " ").replace(">", " ")
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_chars:
        s = s[: max_chars - 3].rstrip() + "..."
    return s


def _summary_is_noisy(s: str) -> bool:
    t = (s or "").lower()
    return any(x in t for x in ["href=", "class=", "style=", "js-"])


def _summary_has_eval_tone(s: str) -> bool:
    t = (s or "").lower()
    markers = [
        "limited technical depth",
        "limited depth",
        "low signal",
        "high signal",
        "high relevance",
        "low relevance",
        "lacks",
        "not actionable",
        "weak evidence",
    ]
    return any(m in t for m in markers)


def _infer_item_type(item: dict[str, Any], slot: str) -> str:
    # The collector sets these before the judge because the judge needs the
    # medium, and the card/UI needs it before ranking. Do not overwrite them.
    if str(item.get("type") or item.get("content_kind") or "").lower() == "video":
        return "video"
    if is_opinion(item):
        return OPINION_TYPE
    src = str(item.get("source", "")).lower()
    title = str(item.get("title", "")).lower()
    url = str(item.get("url", "")).lower()
    summary_prefix = str(item.get("summary", ""))[:2048]
    summary = _to_clean_oneline(summary_prefix, 220).lower()

    if slot in {"agent_tooling_releases", "infra_runtime_releases", "open_weight_releases"}:
        return "release"
    if slot == "research_watch":
        return "paper" if (src.startswith("arxiv_") or "paperswithcode" in src or "arxiv.org" in url) else "research"
    # A launch title is the repo's own description; the word "version" in it
    # must not type a new repository a release note the Brief excludes.
    if slot == "skill_launches":
        return "news"

    if "release" in src or src.endswith("_releases"):
        return "release"
    if any(k in title for k in ["release", "changelog", "what's changed", "version", "sdk==", " v2.", " v1."]):
        return "release"
    if re.match(r"^release(?: notes)?:\s", summary):
        return "release"
    if src.startswith("arxiv_") or "arxiv.org" in url or "paperswithcode" in src:
        return "paper"

    return "news"


def _select_slot_items(slot: str, items: list[dict[str, Any]], scfg: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    max_items = int(scfg.get("max_items", len(items)))
    max_per_source = int(scfg.get("max_per_source", max_items))
    src_counts = defaultdict(int)
    out: list[dict[str, Any]] = []
    reject = {"source_cap": 0, "slot_cap": 0}
    for it in items:
        if len(out) >= max_items:
            reject["slot_cap"] += 1
            continue
        src = it.get("source", "unknown")
        if src_counts[src] >= max_per_source:
            reject["source_cap"] += 1
            continue
        out.append(it)
        src_counts[src] += 1
    return out, reject


def _apply_slot_judge_gate(
    slot: str,
    scored: list[dict[str, Any]],
    gate_cfg: dict[str, Any],
    gate_slots: set[str],
) -> tuple[list[dict[str, Any]], int]:
    """Drop judged-dropped items before a gated slot spends its seats.

    The judge runs after Stage A and the global gate stays off, so a dropped
    item would otherwise take a slot seat (and, in a `max_per_source: 1` lane,
    the only seat) before the merge discards it. Gating here means the lane's
    real candidate gets the seat instead. Unjudged items fail open.
    """
    if slot not in gate_slots:
        return scored, 0
    drop_verdicts = {str(v) for v in (gate_cfg.get("drop_verdicts") or ["drop"])}
    exempt_roles = {str(v) for v in (gate_cfg.get("exempt_source_roles") or [])}
    exempt_categories = {str(v) for v in (gate_cfg.get("exempt_categories") or [])}
    kept: list[dict[str, Any]] = []
    dropped = 0
    for it in scored:
        if str(it.get("judge_verdict") or "") in drop_verdicts:
            exempt = (
                str(it.get("source_role") or "") in exempt_roles
                or str(it.get("judge_category") or "") in exempt_categories
            )
            if not exempt:
                dropped += 1
                continue
        kept.append(it)
    return kept, dropped


def stage_c_score_and_select(slotted: dict[str, list[dict[str, Any]]], cfg: dict[str, Any], llm_budget: int) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    slots_cfg = cfg.get("slots", {}) or {}
    source_bias_cfg = cfg.get("source_bias", {}) or {}
    topical_cfg = cfg.get("topical_bias", {}) or {}
    pos_kw = [str(x).lower() for x in (topical_cfg.get("positive_keywords", []) or [])]
    neg_kw = [str(x).lower() for x in (topical_cfg.get("negative_keywords", []) or [])]
    pos_w = float(topical_cfg.get("positive_weight", 0.0))
    neg_w = float(topical_cfg.get("negative_weight", 0.0))
    tune_adjustments = load_source_tune_adjustments(cfg)
    judge_weight = float((cfg.get("judge_ranking", {}) or {}).get("weight", 0.0) or 0.0)
    judge_gate_cfg = cfg.get("judge_gate", {}) or {}
    judge_gate_slots = {
        str(k) for k, v in (judge_gate_cfg.get("slot_overrides") or {}).items() if v is True
    }
    selected_by_slot: dict[str, list[dict[str, Any]]] = {}
    diag_slots: dict[str, Any] = {}
    budget_used = 0

    for slot, candidates in slotted.items():
        scfg = slots_cfg.get(slot, {})
        alpha = float((scfg.get("blend", {}) or {}).get("alpha", 0.8))
        beta = float((scfg.get("blend", {}) or {}).get("beta", 0.2))

        remaining = max(0, int(llm_budget) - budget_used)
        labels, meta = label_items(candidates, budget=remaining, rubric_version="v2.1")
        budget_used += int(meta.get("llm_called", 0))

        scored = []
        for it in candidates:
            key = it.get("id") or f"{it.get('source')}::{it.get('url')}"
            item = dict(it)
            item["type"] = _infer_item_type(item, slot)
            release_tier = classify_release_tier(item)
            release_boost = RELEASE_MAJOR_BOOST if release_tier == "major" else 0.0
            lb = labels.get(key, {})
            llm_s = compute_llm_score(lb)
            src_bias = float(source_bias_cfg.get(it.get("source", ""), 0.0))
            src_tune = float(tune_adjustments.get(it.get("source", ""), 0.0))
            text = f"{it.get('title','')} {it.get('summary','')}".lower()
            matched = [k for k in pos_kw if k in text]
            # collapse substring overlaps ("agent" vs "agentic") for display
            matched = [k for k in matched if not any(k != o and k in o for o in matched)]
            topical = 0.0
            if matched:
                topical += pos_w
            if any(k in text for k in neg_kw):
                topical += neg_w
            editorial_penalty = float(it.get("editorial_penalty", 0.0) or 0.0)
            judge_adj = judge_weight * float(it.get("judge_score") or 0.0)
            pre_decay_score = (
                alpha * llm_s
                + beta * float(it.get("freshness", 0))
                + src_bias
                + src_tune
                + topical
                - editorial_penalty
                + judge_adj
                + release_boost
            )
            decay = time_decay_factor(it.get("published", ""), cfg, slot)
            fs = pre_decay_score * decay if pre_decay_score > 0 else pre_decay_score
            if release_tier:
                item["release_tier"] = release_tier
                item["release_boost"] = round(release_boost, 3)
            item["llm_label_source"] = lb.get("__label_source", "heuristic")
            item["llm_category"] = (
                "release" if item["type"] == "release" else lb.get("category", "platform")
            )
            item["llm_summary_1line"] = str(lb.get("summary_1line", "")).strip()
            item["llm_why_1line"] = lb.get("why_1line", "")
            item["llm_score"] = round(llm_s, 3)
            item["source_bias"] = round(src_bias, 3)
            item["source_tune"] = round(src_tune, 3)
            item["topical_bias"] = round(topical, 3)
            item["editorial_penalty"] = round(editorial_penalty, 3)
            item["judge_adjustment"] = round(judge_adj, 3)
            item["pre_decay_score"] = round(pre_decay_score, 3)
            item["time_decay_factor"] = round(decay, 3)
            item["final_score"] = round(fs, 3)
            # Changelog bullets beat both the LLM line and the raw release
            # notes blob ("What's changed Added ...") for release items.
            if item.get("release_highlights"):
                summary = _to_clean_oneline(" · ".join(item["release_highlights"]), 220)
            elif item["llm_summary_1line"]:
                summary = _to_clean_oneline(item["llm_summary_1line"], 220)
            else:
                summary = _to_clean_oneline(item.get("summary", "") or item.get("title", ""), 220)
            if _summary_is_noisy(summary) or _summary_has_eval_tone(summary):
                summary = _to_clean_oneline(item.get("summary", "") or item.get("title", ""), 220)
            item["summary_1line"] = summary
            item["matched_topics"] = matched[:4]
            if item["llm_why_1line"]:
                item["why_it_matters"] = item["llm_why_1line"]
            elif matched:
                item["why_it_matters"] = mechanical_why.topic_line(matched[:3])
            scored.append(item)

        scored.sort(key=lambda x: x.get("final_score", 0), reverse=True)
        scored, rejected_by_judge = _apply_slot_judge_gate(
            slot, scored, judge_gate_cfg, judge_gate_slots
        )
        picked, reject = _select_slot_items(slot, scored, scfg)
        selected_by_slot[slot] = picked
        diag_slots[slot] = {
            "candidates": len(candidates),
            "llm_scored": len(candidates),
            "cache_hits": int(meta.get("cache_hits", 0)),
            "llm_called": int(meta.get("llm_called", 0)),
            "selected": len(picked),
            "reject_source_cap": int(reject.get("source_cap", 0)),
            "reject_slot_cap": int(reject.get("slot_cap", 0)),
            "reject_judge_drop": rejected_by_judge,
        }

    return selected_by_slot, {"slots": diag_slots, "llm_budget_total": llm_budget, "llm_budget_used": budget_used}


def _is_search_item(item: dict[str, Any]) -> bool:
    role = str(item.get("source_role") or "").strip().lower()
    if role:
        return role == "search"
    return str(item.get("source") or "").startswith("search_")


def global_merge(slot_selections: dict[str, list[dict[str, Any]]], cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, float], dict[str, int]]:
    max_items = int(cfg.get("max_items", 20))
    slots_cfg = cfg.get("slots", {}) or {}
    editorial_caps = cfg.get("editorial_caps", {}) or {}
    max_search = int(editorial_caps.get("max_search_items", 0) or 0)
    judge_ranking = cfg.get("judge_ranking", {}) or {}
    judge_headroom_min = float(judge_ranking.get("headroom_min_score", 0.0) or 0.0)
    judge_drop_categories = {str(v) for v in (judge_ranking.get("headroom_drop_categories") or [])}
    judge_category_min = float(judge_ranking.get("headroom_category_min_score", 0.0) or 0.0)
    judge_gate = cfg.get("judge_gate", {}) or {}
    judge_exempt_roles = {str(v) for v in (judge_gate.get("exempt_source_roles") or [])}
    judge_exempt_categories = {str(v) for v in (judge_gate.get("exempt_categories") or [])}

    dyn = (cfg.get("dynamic_slot_rerank", {}) or {})
    dyn_enabled = bool(dyn.get("enabled", False))
    q_w = float(dyn.get("quality_weight", 0.0))
    f_w = float(dyn.get("freshness_weight", 0.0))
    base_bias = dyn.get("base_bias", {}) or {}

    slot_priority: dict[str, float] = {}
    for slot, arr in slot_selections.items():
        if not dyn_enabled:
            slot_priority[slot] = 0.0
            continue
        if not arr:
            slot_priority[slot] = float(base_bias.get(slot, 0.0))
            continue
        avg_llm = sum(float(x.get("llm_score", 0.0)) for x in arr) / max(1, len(arr))
        avg_fresh = sum(float(x.get("freshness", 0.0)) for x in arr) / max(1, len(arr))
        slot_priority[slot] = float(base_bias.get(slot, 0.0)) + q_w * avg_llm + f_w * avg_fresh

    # Build scored candidates with slot priority applied.
    by_slot_scored: dict[str, list[dict[str, Any]]] = {}
    for slot, arr in slot_selections.items():
        scored: list[dict[str, Any]] = []
        for it in arr:
            item = dict(it)
            sp = float(slot_priority.get(slot, 0.0))
            item["slot_priority"] = round(sp, 3)
            item["global_score"] = round(float(item.get("final_score", 0.0)) + sp, 3)
            scored.append(item)
        scored.sort(key=lambda x: x.get("global_score", x.get("final_score", 0)), reverse=True)
        by_slot_scored[slot] = scored

    # Strategy: fixed slot floors first, then dynamic headroom fill.
    out: list[dict[str, Any]] = []
    used = set()
    slot_counts = defaultdict(int)
    merge_diag = {
        "floor_selected": 0,
        "headroom_selected": 0,
        "skip_duplicate": 0,
        "skip_slot_max": 0,
        "skip_search_cap": 0,
        "skip_judge_low": 0,
    }
    search_count = 0

    def judge_exempt(it: dict[str, Any]) -> bool:
        return (
            str(it.get("source_role") or "") in judge_exempt_roles
            or str(it.get("judge_category") or "") in judge_exempt_categories
        )

    def judge_floor_passes(it: dict[str, Any]) -> bool:
        """Whether a floor item clears the same judge bar as headroom.

        Floors still fall back below the bar in Phase 1b when a lane has no
        eligible candidate, but they should not spend the reserved seat on
        judged-low filler while a passing candidate is available.
        """
        if judge_headroom_min <= 0 or judge_exempt(it):
            return True
        score = it.get("judge_score")
        if score is None:
            return True
        try:
            value = float(score)
        except (TypeError, ValueError):
            return True
        if value < judge_headroom_min:
            return False
        if str(it.get("judge_category") or "") in judge_drop_categories and value < judge_category_min:
            return False
        return True

    def add_floor_item(it: dict[str, Any]) -> bool:
        nonlocal search_count
        key = it.get("id") or f"{it.get('source')}::{it.get('url')}"
        if key in used:
            return False
        if max_search and _is_search_item(it) and search_count >= max_search:
            merge_diag["skip_search_cap"] += 1
            return False
        out.append(it)
        used.add(key)
        slot = it.get("slot", "overflow")
        slot_counts[slot] += 1
        if _is_search_item(it):
            search_count += 1
        merge_diag["floor_selected"] += 1
        return True

    # Phase 1: reserve minimum floors, preferring items that clear the judge
    # bar. The second pass below keeps the quiet-day fallback.
    for slot, scored in by_slot_scored.items():
        min_items = int((slots_cfg.get(slot, {}) or {}).get("min_items", 0))
        for it in scored:
            if slot_counts[slot] >= min_items or len(out) >= max_items:
                break
            if not judge_floor_passes(it):
                continue
            add_floor_item(it)

    # Phase 1b: a quiet lane still fills below the judge bar rather than
    # leaving its floor empty.
    for slot, scored in by_slot_scored.items():
        min_items = int((slots_cfg.get(slot, {}) or {}).get("min_items", 0))
        for it in scored:
            if slot_counts[slot] >= min_items or len(out) >= max_items:
                break
            add_floor_item(it)

    # Phase 2: fill remaining capacity dynamically by best global score,
    # while respecting each slot's max_items.
    remainder: list[dict[str, Any]] = []
    for slot, scored in by_slot_scored.items():
        remainder.extend(scored)
    remainder.sort(key=lambda x: x.get("global_score", x.get("final_score", 0)), reverse=True)

    for it in remainder:
        if len(out) >= max_items:
            break
        slot = it.get("slot", "overflow")
        max_slot = int((slots_cfg.get(slot, {}) or {}).get("max_items", max_items))
        key = it.get("id") or f"{it.get('source')}::{it.get('url')}"
        if key in used:
            merge_diag["skip_duplicate"] += 1
            continue
        if slot_counts[slot] >= max_slot:
            merge_diag["skip_slot_max"] += 1
            continue
        if max_search and _is_search_item(it) and search_count >= max_search:
            merge_diag["skip_search_cap"] += 1
            continue
        if judge_headroom_min > 0:
            min_items = int((slots_cfg.get(slot, {}) or {}).get("min_items", 0))
            exempt = judge_exempt(it)
            judge_score = it.get("judge_score")
            if (
                not exempt
                and slot_counts[slot] >= min_items
                and judge_score is not None
                and float(judge_score) < judge_headroom_min
            ):
                merge_diag["skip_judge_low"] += 1
                continue
            if (
                not exempt
                and slot_counts[slot] >= min_items
                and judge_score is not None
                and str(it.get("judge_category") or "") in judge_drop_categories
                and float(judge_score) < judge_category_min
            ):
                merge_diag["skip_judge_low"] += 1
                continue
        out.append(it)
        used.add(key)
        slot_counts[slot] += 1
        if _is_search_item(it):
            search_count += 1
        merge_diag["headroom_selected"] += 1

    out.sort(key=lambda x: x.get("global_score", x.get("final_score", 0)), reverse=True)
    return out[:max_items], slot_priority, merge_diag


def enforce_top_band_constraints(items: list[dict[str, Any]], cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    band_cfg = (cfg.get("top_band_constraints", {}) or {})

    band_diag = {
        "dedup_removed": 0,
        "promoted_frontier": 0,
        "promoted_anthropic_frontier": 0,
        "research_demoted": 0,
        "lead_lifted": 0,
        "video_lead_lifted": 0,
    }

    # Always dedupe final list by canonical key to prevent visible duplicates.
    deduped: list[dict[str, Any]] = []
    seen = set()
    for it in items:
        key = (it.get("url") or "").split("#")[0].strip().lower() or f"{it.get('source')}::{it.get('title')}"
        if key in seen:
            band_diag["dedup_removed"] += 1
            continue
        seen.add(key)
        deduped.append(it)

    if not band_cfg.get("enabled", False):
        return deduped, band_diag
    top_n = max(1, int(band_cfg.get("top_n", 10)))
    min_frontier = int(band_cfg.get("min_frontier_official", 0))
    judge_min = float((cfg.get("judge_ranking", {}) or {}).get("headroom_min_score", 0.0) or 0.0)
    min_anthropic = int(band_cfg.get("min_anthropic_frontier", 0))
    max_research = int(band_cfg.get("max_research_in_top_n", 99))

    out = list(deduped)
    top = out[:top_n]

    def is_frontier(x: dict[str, Any]) -> bool:
        return x.get("slot") == "frontier_official"

    def is_anth_frontier(x: dict[str, Any]) -> bool:
        s = (x.get("source") or "")
        return is_frontier(x) and s.startswith("anthropic")


    def promote(predicate, needed: int, counter_key: str):
        nonlocal out, top
        have = sum(1 for x in top if predicate(x))
        if have >= needed:
            return
        candidates = [
            x for x in out[top_n:]
            if predicate(x)
            and str(x.get("judge_verdict") or "") != "drop"
            and (
                x.get("judge_score") is None
                or judge_min <= 0
                or float(x.get("judge_score") or 0.0) >= judge_min
            )
        ]
        candidates.sort(key=lambda x: x.get("global_score", 0), reverse=True)
        while have < needed and candidates:
            cand = candidates.pop(0)
            replace_idx = None
            for i in range(top_n - 1, -1, -1):
                if not predicate(top[i]):
                    replace_idx = i
                    break
            if replace_idx is None:
                break
            old = top[replace_idx]
            top[replace_idx] = cand
            out.remove(cand)
            out.append(old)
            have += 1
            band_diag[counter_key] += 1
        top.sort(key=lambda x: x.get("global_score", 0), reverse=True)
        tail = [x for x in out if x not in top]
        tail.sort(key=lambda x: x.get("global_score", 0), reverse=True)
        out = top + tail

    promote(is_frontier, min_frontier, "promoted_frontier")
    promote(is_anth_frontier, min_anthropic, "promoted_anthropic_frontier")

    # Cap research-heavy items in visible top band.
    def is_research(x: dict[str, Any]) -> bool:
        return (x.get("slot") == "research_watch") or ((x.get("llm_category") or "") == "research")

    def is_video(x: dict[str, Any]) -> bool:
        return str(x.get("type") or x.get("content_kind") or "").lower() == "video"

    research_count = sum(1 for x in top if is_research(x))
    if research_count > max_research:
        tail_candidates = [x for x in out[top_n:] if not is_research(x)]
        tail_candidates.sort(key=lambda x: x.get("global_score", 0), reverse=True)
        i = top_n - 1
        while research_count > max_research and i >= 0 and tail_candidates:
            if is_research(top[i]):
                repl = tail_candidates.pop(0)
                old = top[i]
                top[i] = repl
                out.remove(repl)
                out.append(old)
                research_count -= 1
                band_diag["research_demoted"] += 1
            i -= 1
        top.sort(key=lambda x: x.get("global_score", 0), reverse=True)
        tail = [x for x in out if x not in top]
        tail.sort(key=lambda x: x.get("global_score", 0), reverse=True)
        out = top + tail

    # Keep the lead (position 0) off niche research. The band is sorted by
    # global_score, so a fresh arXiv paper that outscores everything would lead —
    # but a platform engineer's "read this first" should be a frontier /
    # practitioner / tooling item, not a paper. Lift the best-scoring
    # non-research item to the lead; only the lead moves, the rest keep their
    # global_score order. No-op when the whole band is research (quiet paper day).
    if band_cfg.get("lead_excludes_research", False) and top and is_research(top[0]):
        j = next((k for k, x in enumerate(top) if not is_research(x)), None)
        if j is not None and j > 0:
            top.insert(0, top.pop(j))
            band_diag["lead_lifted"] = 1
            out = top + out[top_n:]

    # A long video is a different reading commitment from a brief item. Keep
    # the "read this first" lead off the video lane; the video can still sit
    # anywhere else in the band. Run after the research lift so it cannot
    # promote a video to the lead on a research-heavy day.
    if band_cfg.get("lead_excludes_video", False) and top and is_video(top[0]):
        j = next((k for k, x in enumerate(top) if not is_video(x)), None)
        if j is not None and j > 0:
            top.insert(0, top.pop(j))
            band_diag["video_lead_lifted"] = 1
            out = top + out[top_n:]

    final: list[dict[str, Any]] = []
    seen3 = set()
    for it in out:
        key = (it.get("url") or "").split("#")[0].strip().lower() or f"{it.get('source')}::{it.get('title')}"
        if key in seen3:
            band_diag["dedup_removed"] += 1
            continue
        seen3.add(key)
        final.append(it)
    return final, band_diag


def _llm_attempt_cfgs(llm_cfg: dict[str, Any]) -> list[dict[str, Any]]:
    attempts = [dict(llm_cfg)]

    fb = llm_cfg.get("fallback") or {}
    if isinstance(fb, dict) and fb.get("enabled", False):
        merged = dict(llm_cfg)
        merged.update({k: v for k, v in fb.items() if k != "enabled"})
        attempts.append(merged)

    for fb2 in (llm_cfg.get("fallback_chain") or []):
        if not isinstance(fb2, dict) or not fb2.get("enabled", False):
            continue
        merged = dict(llm_cfg)
        merged.update({k: v for k, v in fb2.items() if k != "enabled"})
        attempts.append(merged)

    return attempts


def apply_final_prompt_rerank(items: list[dict[str, Any]], llm_cfg: dict[str, Any], top_n: int = 12) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not items:
        return items, {"applied": False, "reason": "no_items"}
    # Hard-disabled by design: keep interface/diagnostics intact, but no external LLM rerank calls.
    return items, {"applied": False, "reason": "llm_disabled_hard"}

    n = max(1, min(int(top_n), len(items)))
    head = list(items[:n])
    tail = list(items[n:])
    max_items = n

    last_err = None
    used_cfg = None
    used_attempt_idx = -1
    ordered_ids: list[str] = []
    for idx, cfg_try in enumerate(_llm_attempt_cfgs(llm_cfg)):
        try:
            provider = str(cfg_try.get("provider", "pi_oauth"))
            if provider == "openai_compatible":
                ordered_ids = call_openai_compatible(head, cfg_try, max_items)
            elif provider == "pi_oauth":
                parsed = call_bridge(
                    {
                        "cfg": cfg_try,
                        "system": load_prompt_text(),
                        "payload": {
                            "preferences": load_preferences(),
                            "max_items": max_items,
                            "candidates": [
                                {
                                    "id": c.get("id"),
                                    "title": c.get("title"),
                                    "type": c.get("type"),
                                    "source": c.get("source"),
                                    "score": c.get("global_score", c.get("final_score", c.get("score", 0))),
                                    "summary": c.get("summary_1line", c.get("summary", "")),
                                    "content_excerpt": c.get("content_excerpt", ""),
                                    "why": c.get("why_it_matters", ""),
                                }
                                for c in head
                            ],
                        },
                    },
                    cfg_try,
                )
                ordered_ids = parsed.get("ordered_ids", [])
            else:
                ordered_ids = []
            used_cfg = cfg_try
            used_attempt_idx = idx
            break
        except Exception as e:
            last_err = str(e)
            continue

    if used_cfg is None:
        return items, {"applied": False, "reason": "error", "error": str(last_err or "rerank_failed")}

    by_id = {c.get("id"): c for c in head if c.get("id")}
    reordered: list[dict[str, Any]] = []
    for oid in ordered_ids:
        if oid in by_id and by_id[oid] not in reordered:
            reordered.append(by_id[oid])
    for c in head:
        if c not in reordered:
            reordered.append(c)

    return reordered + tail, {
        "applied": True,
        "provider": str(used_cfg.get("provider", "unknown")),
        "model": str(used_cfg.get("model", "")),
        "fallback_used": used_attempt_idx > 0,
        "top_n": n,
        "reordered": sum(1 for i, c in enumerate(reordered) if i < len(head) and c != head[i]),
    }


def run_ranking(
    items: list[dict[str, Any]],
    profile: dict[str, Any],
    llm_cfg: dict[str, Any],
    source_health: dict[str, Any],
    judge_fn: Any | None = None,
    pool_sink: Any | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cfg = load_ranking_config()
    candidates, diag_a = stage_a_prefilter(items, cfg, profile, source_health)
    if judge_fn is not None:
        candidates, judge_diag = judge_fn(candidates)
        diag_a["judge"] = judge_diag
    if pool_sink is not None:
        # Hand the post-judge Stage A pool to the caller (judged_pool.py
        # persists it for the editor decks). Observation only: the list is
        # not modified and ranking continues on the same candidates.
        pool_sink(candidates)
    slotted = assign_slots(candidates, cfg)
    llm_budget = int(cfg.get("llm_budget", 40))
    selected_by_slot, diag_c = stage_c_score_and_select(slotted, cfg, llm_budget)
    top, slot_priority, merge_diag = global_merge(selected_by_slot, cfg)
    top, band_diag = enforce_top_band_constraints(top, cfg)
    top, prompt_rerank_diag = apply_final_prompt_rerank(top, llm_cfg, top_n=12)

    # Final summary enrichment for ALL presented items (~20):
    # run label pass again only on final top list so summary_1line is consistently LLM-generated.
    final_labels, final_meta = label_items(top, budget=len(top), rubric_version="v2.1-final-summary")
    for it in top:
      key = it.get("id") or f"{it.get('source')}::{it.get('url')}"
      lb = final_labels.get(key, {})
      llm_sum = str(lb.get("summary_1line", "")).strip()
      if it.get("release_highlights"):
          summary = _to_clean_oneline(" · ".join(it["release_highlights"]), 220)
      elif llm_sum:
          summary = _to_clean_oneline(llm_sum, 220)
      elif not it.get("summary_1line"):
          summary = _to_clean_oneline(it.get("summary", "") or it.get("title", ""), 220)
      else:
          summary = _to_clean_oneline(it.get("summary_1line", ""), 220)

      if _summary_is_noisy(summary) or _summary_has_eval_tone(summary):
          summary = _to_clean_oneline(it.get("summary", "") or it.get("title", ""), 220)
      it["summary_1line"] = summary

    diag = {
        **diag_a,
        **diag_c,
        "slot_priority": {k: round(v, 3) for k, v in slot_priority.items()},
        "merge": merge_diag,
        "top_band": band_diag,
        "final_prompt_rerank": prompt_rerank_diag,
        "final_summary_pass": {
            "llm_called": int(final_meta.get("llm_called", 0)),
            "cache_hits": int(final_meta.get("cache_hits", 0)),
            "items": len(top),
        },
    }
    slot_bits = []
    for k, v in (diag.get("slots", {}) or {}).items():
        slot_bits.append(f"{k}:{v.get('selected',0)}")
    sp_bits = []
    for k, v in (diag.get("slot_priority", {}) or {}).items():
        sp_bits.append(f"{k}:{v:.2f}")
    m = diag.get("merge", {}) or {}
    tb = diag.get("top_band", {}) or {}
    print(
        "ranking_stats "
        f"prefilter={diag.get('prefilter_in',0)}->{diag.get('prefilter_out',0)} "
        f"llm_used={diag.get('llm_budget_used',0)}/{diag.get('llm_budget_total',0)} "
        f"slots={'/'.join(slot_bits)} "
        f"slot_priority={'/'.join(sp_bits)} "
        f"merge=floor{m.get('floor_selected',0)}/headroom{m.get('headroom_selected',0)}/dupSkip{m.get('skip_duplicate',0)}/slotMaxSkip{m.get('skip_slot_max',0)}/judgeLow{m.get('skip_judge_low',0)} "
        f"top_band=promoteF{tb.get('promoted_frontier',0)}/promoteA{tb.get('promoted_anthropic_frontier',0)}/researchDemote{tb.get('research_demoted',0)}/leadLift{tb.get('lead_lifted',0)}/videoLead{tb.get('video_lead_lifted',0)} total={len(top)}"
    )
    return top, diag
