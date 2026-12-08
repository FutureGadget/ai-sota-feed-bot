"""Replay the five editor desks against what their agent published.

Each editor desk (daily, weekly, playbook, foundations, wiki) reads an input
bundle, and an agent publishes from it. Git history holds both: the bundle
committed with the recap or edition, or with the commit that added wiki
entries or Foundations evidence. This script replays gate, order and
must_consider variants over those bundles and measures what each would have
kept, and where it would have put, the stories the agent cited.

    pairs    extract the last N bundle and output pairs per desk from git
             history into data/quality/desk_benchmark/cache/<desk>/
    run      replay variant files over the cached pairs; writes report.json
             and report.md to data/quality/desk_benchmark/runs/<name>/
    compare  print the variants of one or more runs side by side
    check    check one rebuilt bundle against the desk order and what its
             committed output cited

``--variant production`` is the desk order as shipped: ``config/decks.yaml``
``desk_order``, the same spec ``pipeline/desk_order.py`` builds bundles with.

``scripts/deck_replay.py`` replays the deck selector over a candidate pool
rebuilt from today's artifacts, for the two recap decks. This script reads
the bundles as committed, for all five desks, so it measures what the agent
was actually shown.

Nothing here calls the network. ``--trial`` lays a live trial's answers
(``data/quality/desk_trial/<name>/answers.json``) over the bundle rows it
names: judge fields, reader labels and desk fit (``--trial-blocks`` picks
which). ``--traction`` merges a later traction lookup
(``data/quality/desk_trial/<name>/traction.json``) into each row's traction.

Usage:
    python scripts/desk_replay.py pairs --last 10
    python scripts/desk_replay.py run --name baseline
    python scripts/desk_replay.py run --name trial-a --trial data/quality/desk_trial/a/answers.json \
        --traction data/quality/desk_trial/a/traction.json
    python scripts/desk_replay.py compare baseline trial-a --desk playbook --slice judged
    python scripts/desk_replay.py run --name production --variant production
    python scripts/desk_replay.py check data/daily/input/2026-12-07.json --cited-from data/daily/2026-12-07.json \
        --committed-bundle <the committed bundle, e.g. from git show>
"""

from __future__ import annotations

import argparse
import bisect
import copy
import hashlib
import json
import random
import re
import statistics
import subprocess
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import deck_bundle  # noqa: E402
import deck_candidates  # noqa: E402
import deck_quality  # noqa: E402
import deck_select  # noqa: E402
import desk_order  # noqa: E402
import judged_pool  # noqa: E402
import reader_rank  # noqa: E402
import sources_config  # noqa: E402
import story_store  # noqa: E402
import traction  # noqa: E402

DESKS = ("daily", "weekly", "playbook", "foundations", "wiki")
BENCH_DIR = ROOT / "data" / "quality" / "desk_benchmark"
CACHE_DIR = BENCH_DIR / "cache"
RUNS_DIR = BENCH_DIR / "runs"
VARIANTS_DIR = BENCH_DIR / "variants"
CACHE_SCHEMA = 1

DATE_ID = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WEEK_ID = re.compile(r"^\d{4}-W\d{2}$")
OUTPUT_IDS = {"daily": DATE_ID, "weekly": WEEK_ID, "playbook": DATE_ID}
FOUNDATIONS_INPUT = re.compile(r"^data/foundations/input/\d{4}-\d{2}-\d{2}\.json$")
FRONT_MATTER = re.compile(r"^---\n(.*?)\n---", re.S)
POOL_FIELDS = ("reader", "desk_fit", "judge_score", "judge_verdict", "judge_category", "first_seen_run", "published", "story_key")
TOP_N = 30
RECALL_AT = (10, 30, 50)
# A bundle is in the `labelled` slice when at least this share of its stories
# carry reader labels (from the bundle, the pool or a trial). Labels exist
# from 2026-12-04, so a reader order on older bundles is mostly its fallback.
LABELLED_SHARE = 0.5
SLICES = ("pre_judge", "judged", "labelled")

ORDER_BY = ("shipped", "newest", "judge_score", "reader_score", "desk_fit", "combo")
COMBO_PARTS = ("newest", "judge_score", "reader_score", "desk_fit")
THEN = ("shipped", "newest", "judge_score")
TRIAL_BLOCKS = ("gate", "reader", "desk_fit")
MC_RULES = ("shipped", "reader", "top")
WIKI_ROWS = ("story", "area")
# The retired deck_reader rule's reader_score minimum, for the experiment rule ``reader``.
READER_MIN_SCORE = 0.35
PRODUCTION = "production"

DEFAULT_SPEC: dict[str, Any] = {
    "gate": {
        "exclude_categories": [],
        "drop_verdicts": [],
        "release_exempt": False,
        "min_judge_score": None,
        "drop_unjudged": False,
        "drop_unlabelled": False,
        "exclude_filed": False,
    },
    "hn_floor": {"min_points": 0, "min_age_hours": 12, "exempt_publisher": False, "exempt_judge": None},
    "wiki_rows": "story",
    "order": {"by": "shipped", "then": "shipped", "vouch": 0.5, "stale": True, "weights": {}, "credibility": None},
    "must_consider": {
        "rule": "shipped",
        "k": None,
        "min_score": None,
        "judge_floor": None,
        "exclude_filed": False,
        "require_credible": False,
    },
}
VARIANT_KEYS = {"name", "description", "only", "desks", *DEFAULT_SPEC}


def _read(path: Path, fallback: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False))


def nearest_rank(values: list[float], q: float) -> float | None:
    """The value at ``round(q * (n - 1))`` of the sorted list."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))]


# --- story keys -------------------------------------------------------------


def row_keys(item: dict[str, Any]) -> set[str]:
    """Every id a citation can use for a bundle row: sid of the normalized URL, sha256 of the raw
    URL, the normalized URL itself, and the row's own ``sid``/``source_sid``."""
    keys: set[str] = set()
    url = item.get("url") or item.get("source_url")
    if url:
        url = str(url)
        keys |= {story_store.story_sid(url), hashlib.sha256(url.encode("utf-8")).hexdigest()[:16], judged_pool.normalize_url(url)}
    for field in ("sid", "source_sid"):
        if item.get(field):
            keys.add(str(item[field]))
    return keys


# --- git --------------------------------------------------------------------


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout


def git_show(sha: str, path: str) -> str | None:
    result = subprocess.run(["git", "-C", str(ROOT), "show", f"{sha}:{path}"], capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def git_json(sha: str, path: str) -> Any:
    text = git_show(sha, path)
    return json.loads(text) if text else None


def front_matter(text: str | None) -> dict[str, Any]:
    match = FRONT_MATTER.match(text or "")
    data = yaml.safe_load(match.group(1)) if match else None
    return data if isinstance(data, dict) else {}


def changed_files(sha: str, diff_filter: str | None = None) -> list[str]:
    args = ["show", "--name-status", "--format="] + ([f"--diff-filter={diff_filter}"] if diff_filter else []) + [sha]
    return [line.split("\t")[-1] for line in git(*args).splitlines() if line.strip()]


def commits(path: str, subject_prefix: str) -> Iterator[tuple[str, str]]:
    """(sha, committer time) of commits touching ``path`` whose subject starts with the prefix, newest first."""
    for line in git("log", "--format=%H %cI %s", "--", path).splitlines():
        sha, at, subject = (line.split(" ", 2) + [""])[:3]
        if subject.startswith(subject_prefix):
            yield sha, at


# --- pairs ------------------------------------------------------------------


def recap_candidates(desk: str) -> Iterator[dict[str, Any]]:
    """Daily, weekly and Playbook: each output file's first commit, with the bundle committed beside it."""
    pattern = OUTPUT_IDS[desk]
    ids = sorted((p.stem for p in (ROOT / "data" / desk).glob("*.json") if pattern.match(p.stem)), reverse=True)
    for rid in ids:
        path = f"data/{desk}/{rid}.json"
        added = git("log", "--diff-filter=A", "--format=%H %cI", "--", path).split()
        if not added:
            continue
        sha = added[-2]

        def load(sha: str = sha, rid: str = rid, path: str = path) -> dict[str, Any] | None:
            bundle, output = git_json(sha, f"data/{desk}/input/{rid}.json"), git_json(sha, path)
            if not bundle or not output:
                return None
            if desk == "playbook":
                cited = [row_keys(card) for card in output.get("cards") or [] if card.get("source_url") or card.get("source_sid")]
            else:
                cited = [row_keys(a) for category in output.get("categories") or [] for a in category.get("articles") or []]
            return {"bundle": bundle, "rows": bundle.get("articles") or [], "cited": cited}

        yield {"id": rid, "sha": sha, "at": added[-1], "load": load}


def foundations_candidates() -> Iterator[dict[str, Any]]:
    """``foundations:`` commits: the dated bundle they carry, and the evidence they added to concept pages."""
    for sha, at in commits("data/foundations/input/", "foundations:"):
        files = changed_files(sha)
        inputs = [path for path in files if FOUNDATIONS_INPUT.match(path)]
        if not inputs:
            continue

        def load(sha: str = sha, files: list[str] = files, bundle_path: str = inputs[-1]) -> dict[str, Any] | None:
            bundle = git_json(sha, bundle_path)
            if not bundle:
                return None
            new: list[dict[str, Any]] = []
            for path in files:
                if not (path.startswith("data/foundations/concepts/") and path.endswith(".md")):
                    continue
                before = {e.get("id") for e in front_matter(git_show(f"{sha}^", path)).get("evidence") or [] if isinstance(e, dict)}
                after = front_matter(git_show(sha, path)).get("evidence") or []
                new += [e for e in after if isinstance(e, dict) and e.get("id") not in before]
            cited = [row_keys(e) for e in new if e.get("url") or e.get("sid")]
            return {"bundle": bundle, "rows": bundle.get("candidate_stories") or [], "cited": cited}

        yield {"id": Path(inputs[-1]).stem, "sha": sha, "at": at, "load": load}


def wiki_candidates() -> Iterator[dict[str, Any]]:
    """``wiki:`` commits: the bundle they carry and the evidence sids of the entries they added.

    Rows are ``bundle_rows``: the flat ``stories``, or for a bundle built before 2026-12-08 the
    per-area lists in bundle order, one row per area copy (``_area``).
    """
    seen: set[str] = set()
    for sha, at in commits("data/wiki/input/latest.json", "wiki:"):
        rid = at[:10] if at[:10] not in seen else f"{at[:10]}-{sha[:7]}"
        seen.add(rid)

        def load(sha: str = sha) -> dict[str, Any] | None:
            bundle = git_json(sha, "data/wiki/input/latest.json")
            if not bundle:
                return None
            cited: list[set[str]] = []
            for path in changed_files(sha, "A"):
                if path.startswith("data/wiki/entries/") and path.endswith(".md"):
                    evidence = front_matter(git_show(sha, path)).get("evidence") or []
                    cited += [{str(sid)} for sid in ([evidence] if isinstance(evidence, str) else evidence)]
            return {"bundle": bundle, "rows": bundle_rows("wiki", bundle), "cited": cited}

        yield {"id": rid, "sha": sha, "at": at, "load": load}


def bundle_rows(desk: str, bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """A bundle's rows in bundle order."""
    if desk == "foundations":
        return bundle.get("candidate_stories") or []
    if desk == "wiki":
        if "stories_by_area" in bundle:
            return [dict(row, _area=area) for area, stories in (bundle.get("stories_by_area") or {}).items() for row in stories]
        return bundle.get("stories") or []
    return bundle.get("articles") or []


def candidates(desk: str) -> Iterator[dict[str, Any]]:
    """Pair references, newest first. ``load()`` reads the bundle and citations, None when the commit lacks one."""
    if desk == "foundations":
        return foundations_candidates()
    if desk == "wiki":
        return wiki_candidates()
    return recap_candidates(desk)


def _store_at(sha: str, path: str) -> dict[str, Any]:
    data = git_json(sha, path)
    items = data.get("items") if isinstance(data, dict) else None
    return {"version": 1, "items": items if isinstance(items, dict) else {}}


def is_judged(rows: list[dict[str, Any]]) -> bool:
    return any(key.startswith("judge_") for row in rows for key in row)


def build_pair(
    desk: str, ref: dict[str, Any], found: dict[str, Any], pool: dict[str, dict[str, Any]], pool_as_of: str | None
) -> dict[str, Any]:
    """One cached pair: the bundle rows as shipped, the citations, and the joins a replay needs offline.

    ``pool`` holds the reader labels and first sightings of the judged pool at
    HEAD (labels exist from 2026-12-04, inside its retention). ``traction`` is
    what the traction and HN stores held at the pair's own commit.
    """
    sha = ref["sha"]
    traction_store = _store_at(sha, "data/processed/traction.json")
    hn_store = _store_at(sha, "data/processed/hn_signal.json")
    rows, pool_rows, known = [], {}, {}
    for raw in found["rows"]:
        row = dict(raw, _chars=_size({k: v for k, v in raw.items() if k != "_area"}))
        rows.append(row)
        url = judged_pool.normalize_url(row.get("url"))
        if not url:
            continue
        if url in pool:
            pool_rows[url] = {field: pool[url].get(field) for field in POOL_FIELDS if pool[url].get(field) is not None}
        if url not in known:
            found_traction = traction.card_traction(row, traction_store, hn_store)
            if found_traction:
                known[url] = found_traction
    bundle = found["bundle"]
    return {
        "schema": CACHE_SCHEMA,
        "desk": desk,
        "id": ref["id"],
        "sha": sha,
        "committed_at": ref["at"],
        "generated_at": bundle.get("generated_at"),
        "slice": "judged" if is_judged(found["rows"]) else "pre_judge",
        "bundle_chars": _size(bundle),
        "rows": rows,
        "cited": [sorted(keys) for keys in found["cited"]],
        "must_consider": bundle.get("must_consider") or [],
        "pool": pool_rows,
        "pool_as_of": pool_as_of,
        "traction": known,
    }


def _head_pool() -> tuple[dict[str, dict[str, Any]], str | None]:
    days = sorted(p.stem for p in judged_pool.POOL_DIR.glob("*.json") if DATE_ID.match(p.stem))
    return judged_pool.load_pool_days(days), (days[-1] if days else None)


def cmd_pairs(args: argparse.Namespace) -> None:
    pool: tuple[dict[str, dict[str, Any]], str | None] | None = None
    for desk in args.desk or DESKS:
        directory = CACHE_DIR / desk
        names: list[str] = []
        for ref in candidates(desk):
            if len(names) >= args.last:
                break
            name = f"{ref['id']}@{ref['sha'][:12]}.json"
            path = directory / name
            if args.refresh or not path.exists():
                found = ref["load"]()
                if found is None:
                    print(f"desk_pairs_skip desk={desk} id={ref['id']} sha={ref['sha'][:8]} reason=no_bundle_in_commit", file=sys.stderr)
                    continue
                pool = pool or _head_pool()
                _write(path, build_pair(desk, ref, found, *pool))
            pair = _read(path)
            names.append(name)
            print(
                f"desk_pair desk={desk} id={pair['id']} sha={pair['sha'][:8]} slice={pair['slice']} "
                f"rows={len(pair['rows'])} citations={len(pair['cited'])} labelled_urls="
                f"{sum(1 for p in pair['pool'].values() if p.get('reader'))}"
            )
        _write(directory / "index.json", {"desk": desk, "pairs": names, "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        print(f"desk_pairs_done desk={desk} pairs={len(names)} cache={directory.relative_to(ROOT)}")


def load_pairs(desk: str) -> list[dict[str, Any]]:
    """The cached pairs of a desk, oldest first."""
    index = _read(CACHE_DIR / desk / "index.json", {}) or {}
    pairs = [_read(CACHE_DIR / desk / name) for name in index.get("pairs") or []]
    return sorted((p for p in pairs if p and p.get("schema") == CACHE_SCHEMA), key=lambda p: deck_candidates.parse_ts(p["committed_at"]))


# --- variants ---------------------------------------------------------------


def deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """``over`` laid on ``base``: mappings merge, anything else (lists, ``order.weights``) is replaced."""
    out = copy.deepcopy(base)
    for key, value in over.items():
        merge = key != "weights" and isinstance(value, dict) and isinstance(out.get(key), dict)
        out[key] = deep_merge(out[key], value) if merge else copy.deepcopy(value)
    return out


def _check(spec: dict[str, Any], defaults: dict[str, Any], where: str) -> None:
    for key, value in spec.items():
        if key not in defaults:
            raise ValueError(f"{where}: unknown key {key}")
        if isinstance(defaults[key], dict) and key != "weights":
            if not isinstance(value, dict):
                raise ValueError(f"{where}.{key} must be a mapping")
            _check(value, defaults[key], f"{where}.{key}")


def resolve(variant: dict[str, Any], desk: str) -> dict[str, Any]:
    """The full spec a variant gives one desk: defaults, then the variant, then its ``desks.<desk>``."""
    spec = deep_merge(DEFAULT_SPEC, {k: v for k, v in variant.items() if k in DEFAULT_SPEC})
    spec = deep_merge(spec, (variant.get("desks") or {}).get(desk) or {})
    order, mc = spec["order"], spec["must_consider"]
    problems = []
    if order["by"] not in ORDER_BY:
        problems.append(f"order.by must be one of {ORDER_BY}")
    if order["then"] not in THEN:
        problems.append(f"order.then must be one of {THEN}")
    if not 0 < float(order["vouch"]) <= 1:
        problems.append("order.vouch must be in (0, 1]")
    if order["credibility"] is not None and not 0 < float(order["credibility"]) <= 1:
        problems.append("order.credibility must be null or in (0, 1]")
    if order["by"] == "combo" and (not order["weights"] or set(order["weights"]) - set(COMBO_PARTS)):
        problems.append(f"order.weights needs parts from {COMBO_PARTS}")
    if mc["rule"] not in MC_RULES:
        problems.append(f"must_consider.rule must be one of {MC_RULES}")
    if spec["wiki_rows"] not in WIKI_ROWS:
        problems.append(f"wiki_rows must be one of {WIKI_ROWS}")
    if problems:
        raise ValueError(f"variant {variant['name']} ({desk}): " + "; ".join(problems))
    return spec


def load_variants(paths: list[Path]) -> list[dict[str, Any]]:
    """Variant files: one variant (a mapping with ``name``), or ``defaults`` plus a ``variants`` list."""
    out: list[dict[str, Any]] = []
    for path in paths:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        listed = data.get("variants") if "variants" in data else [data]
        for raw in listed:
            variant = deep_merge(data.get("defaults") or {}, raw) if "variants" in data else raw
            if not variant.get("name"):
                raise ValueError(f"{path}: every variant needs a name")
            unknown = set(variant) - VARIANT_KEYS
            if unknown:
                raise ValueError(f"{path}: variant {variant['name']} has unknown keys {sorted(unknown)}")
            for part in [variant, *(variant.get("desks") or {}).values()]:
                if "hn_floor" in part and part["hn_floor"] in (None, False, "off"):
                    part["hn_floor"] = {"min_points": 0}
            _check({k: v for k, v in variant.items() if k in DEFAULT_SPEC}, DEFAULT_SPEC, f"{path}:{variant['name']}")
            for desk, over in (variant.get("desks") or {}).items():
                if desk not in DESKS:
                    raise ValueError(f"{path}:{variant['name']}: unknown desk {desk}")
                _check(over, DEFAULT_SPEC, f"{path}:{variant['name']}.desks.{desk}")
            for desk in DESKS:
                resolve(variant, desk)
            out.append({**variant, "file": str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)})
    names = [v["name"] for v in out]
    duplicates = sorted(n for n, c in Counter(names).items() if c > 1)
    if duplicates:
        raise ValueError(f"variant names used twice: {duplicates}")
    return out


# --- trial overlay ----------------------------------------------------------


def load_trials(paths: list[str], blocks: tuple[str, ...] = TRIAL_BLOCKS) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Trial answers keyed by normalized URL, only the ``blocks`` asked for. A later file replaces a
    block an earlier one gave; ``desk_fit`` merges per desk. A missing or null block was not asked
    and is skipped."""
    merged: dict[str, dict[str, Any]] = {}
    meta = []
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = data.get("rows") if isinstance(data, dict) else None
        if not isinstance(rows, dict):
            raise ValueError(f"{path}: rows must be an object keyed by normalized URL")
        meta.append(
            {"path": str(path), "name": data.get("name"), "created_at": data.get("created_at"), "rubrics": data.get("rubrics"), "rows": len(rows), "blocks": list(blocks)}
        )
        for url, answer in rows.items():
            if not isinstance(answer, dict):
                continue
            slot = merged.setdefault(judged_pool.normalize_url(url), {})
            for block in ("gate", "reader"):
                if block in blocks and isinstance(answer.get(block), dict):
                    slot[block] = answer[block]
            if "desk_fit" in blocks and isinstance(answer.get("desk_fit"), dict):
                slot.setdefault("desk_fit", {}).update(answer["desk_fit"])
    return merged, meta


def load_traction(path: str | None) -> tuple[dict[str, dict[str, float]], dict[str, Any] | None]:
    """A traction lookup's ``rows`` keyed by normalized URL, numeric signals only (nulls dropped)."""
    if not path:
        return {}, None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(rows, dict):
        raise ValueError(f"{path}: rows must be an object keyed by URL")
    out: dict[str, dict[str, float]] = {}
    for url, signals in rows.items():
        if not isinstance(signals, dict):
            continue
        clean = {k: v for k, v in signals.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
        if clean:
            out.setdefault(judged_pool.normalize_url(url), {}).update(clean)
    errors = data.get("errors")
    return out, {"path": str(path), "checked_at": data.get("checked_at"), "rows": len(out), "errors": len(errors) if isinstance(errors, (dict, list)) else errors}


def merge_traction(known: dict[str, Any], later: dict[str, float] | None) -> dict[str, Any]:
    """``known`` with a later lookup's signals: the larger of the two counts where both have one
    (votes, stars and acceptance only grow)."""
    out = dict(known)
    for field, value in (later or {}).items():
        current = out.get(field)
        out[field] = max(current, value) if isinstance(current, (int, float)) and not isinstance(current, bool) else value
    return out


# --- prepared pairs ---------------------------------------------------------


def credible(role: str, url: Any, known: dict[str, Any], reader_cfg: dict[str, Any]) -> bool:
    """The site's vouch rule: a source role that needs no vouch, a known publisher's own site, or
    traction at a vouch threshold (``reader_rank.vouch_factor`` is 1)."""
    return desk_order.is_credible({"source_role": role, "url": url, "traction": known}, reader_cfg)


def _hours(later: datetime | None, earlier: datetime | None) -> float | None:
    return (later - earlier).total_seconds() / 3600 if later and earlier else None


def prepare(
    pair: dict[str, Any], trials: dict[str, dict[str, Any]], reader_cfg: dict[str, Any], lookups: dict[str, dict[str, float]] | None = None
) -> dict[str, Any]:
    """The pair's rows with the trial overlay and the later traction ``lookups`` applied, and the
    fields every variant reads (``_`` keys)."""
    desk = pair["desk"]
    fit_version = desk_order.current_fit_version()
    rows = []
    overlay = Counter()
    for index, raw in enumerate(pair["rows"]):
        row = dict(raw)
        url = judged_pool.normalize_url(row.get("url"))
        pool = pair["pool"].get(url) or {}
        answer = (trials.get(url) or {}) if url else {}
        labels_raw = row.get("reader") or pool.get("reader")
        if answer:
            overlay["rows"] += 1
        if answer.get("gate"):
            overlay["gate"] += 1
            for field, key in (("judge_score", "score"), ("judge_verdict", "verdict"), ("judge_category", "category")):
                if key in answer["gate"]:
                    row[field] = answer["gate"][key]
        if answer.get("reader"):
            overlay["reader"] += 1
            labels_raw = answer["reader"]
        fit = (answer.get("desk_fit") or {}).get(desk)
        if fit is None:
            fit = desk_order.fit_for(pool.get("desk_fit"), desk, fit_version)
        if fit is not None:
            overlay["desk_fit"] += 1
        known = {**(pair["traction"].get(url) or {}), **(row.get("traction") if isinstance(row.get("traction"), dict) else {})}
        for field in ("hn_points", "hn_comments"):
            if isinstance(row.get(field), int) and field not in known:
                known[field] = row[field]
        if lookups and url in lookups:
            overlay["traction"] += 1
            known = merge_traction(known, lookups[url])
        role = deck_quality.resolve_role(row)
        published = deck_candidates.parse_ts(row.get("published") or pool.get("published"))
        newest = deck_candidates.parse_ts(row.get("published") or row.get("first_seen"))
        row.update(
            _i=index,
            _url=url,
            _group=url or str(row.get("sid") or f"row:{index}"),
            _keys=row_keys(row),
            _role=role,
            _traction=known,
            _credible=credible(role, row.get("url"), known, reader_cfg),
            _labels=reader_rank.clean_labels(labels_raw, reader_cfg),
            _judge=row.get("judge_score") if row.get("judge_score") is not None else pool.get("judge_score"),
            _lag=_hours(deck_candidates.parse_ts(pool.get("first_seen_run")), published),
            _ts=newest.timestamp() if newest else None,
            _fit=float(fit) if isinstance(fit, (int, float)) else None,
            _filed=bool(row.get("filed_in") or row.get("cited_in")),
            _story=row.get("story_key") or pool.get("story_key"),
        )
        rows.append(row)
    first: dict[str, int] = {}
    for row in rows:
        for key in row["_keys"]:
            first.setdefault(key, row["_i"])
    cited_groups: set[str] = set()
    outside = 0
    for keys in pair["cited"]:
        hits = [first[key] for key in keys if key in first]
        if hits:
            cited_groups.add(rows[min(hits)]["_group"])
        else:
            outside += 1
    shipped_mc = []
    for entry in pair["must_consider"]:
        hits = [first[key] for key in row_keys(entry) if key in first]
        match = rows[min(hits)] if hits else None
        if match is not None:
            shipped_mc.append({"group": match["_group"], "credible": match["_credible"], "filed": match["_filed"]})
        else:
            url = judged_pool.normalize_url(entry.get("url"))
            known = pair["traction"].get(url) or {}
            shipped_mc.append({"group": None, "credible": credible(deck_quality.resolve_role(entry), entry.get("url"), known, reader_cfg), "filed": False})
    groups = {row["_group"]: row["_labels"] is not None for row in reversed(rows)}
    coverage = {
        "judge": sum(1 for r in rows if r["_judge"] is not None),
        "labels": sum(1 for r in rows if r["_labels"] is not None),
        "traction": sum(1 for r in rows if r["_traction"]),
        "desk_fit": sum(1 for r in rows if r["_fit"] is not None),
        "credible": sum(1 for r in rows if r["_credible"]),
    }
    labelled = sum(groups.values()) / len(groups) if groups else 0.0
    slices = [pair["slice"]] + (["labelled"] if labelled >= LABELLED_SHARE else [])
    return {
        **{k: pair[k] for k in ("desk", "id", "sha", "committed_at", "generated_at")},
        "slices": slices,
        "labelled": round(labelled, 3),
        "rows": rows,
        "cited_groups": cited_groups,
        "outside": outside,
        "shipped_mc": shipped_mc,
        "overlay": dict(overlay),
        "coverage": coverage,
    }


# --- replay -----------------------------------------------------------------


def flatten(rows: list[dict[str, Any]], desk: str, mode: str) -> list[dict[str, Any]]:
    """Wiki rows: one per story (the first area copy) or one per area copy. Other desks as shipped."""
    if desk != "wiki" or mode == "area":
        return list(rows)
    seen: set[str] = set()
    out = []
    for row in rows:
        if row["_group"] not in seen:
            seen.add(row["_group"])
            out.append(row)
    return out


def is_release(row: dict[str, Any]) -> bool:
    return (
        str(row.get("type") or "").lower() == "release"
        or str(row.get("source_role") or "").lower() in deck_quality.EXEMPT_SOURCE_ROLES
        or str(row.get("judge_category") or "").lower() in deck_quality.EXEMPT_CATEGORIES
    )


def gate_reason(row: dict[str, Any], gate: dict[str, Any]) -> str | None:
    """Why the gate removes ``row``, or None when it stays. A release row is exempt from the
    verdict and score rules when ``release_exempt`` is on; unjudged rows stay unless ``drop_unjudged``.
    ``drop_unlabelled`` keeps only rows with reader labels, to compare orders on the same rows."""
    category = str(row.get("judge_category") or "").strip().lower()
    if category and category in gate["exclude_categories"]:
        return f"category:{category}"
    if gate["exclude_filed"] and row["_filed"]:
        return "filed"
    if gate["drop_unlabelled"] and row["_labels"] is None:
        return "unlabelled"
    exempt = gate["release_exempt"] and is_release(row)
    verdict = str(row.get("judge_verdict") or "").strip().lower()
    if verdict and verdict in gate["drop_verdicts"] and not exempt:
        return f"verdict:{verdict}"
    score = row.get("judge_score")
    if score is None:
        return "unjudged" if gate["drop_unjudged"] else None
    if gate["min_judge_score"] is not None and float(score) < float(gate["min_judge_score"]) and not exempt:
        return "floor"
    return None


def hn_floor_exempt(row: dict[str, Any], floor: dict[str, Any], reader_cfg: dict[str, Any]) -> bool:
    """A row the floor never removes: a URL on a known publisher's site (``exempt_publisher``), or a
    judge_score at or above ``exempt_judge``."""
    if floor.get("exempt_publisher") and reader_rank.known_publisher(row.get("url"), reader_cfg["score"]["vouch"]["publishers"]):
        return True
    bar, score = floor.get("exempt_judge"), row.get("judge_score")
    return bar is not None and isinstance(score, (int, float)) and float(score) >= float(bar)


def hn_floor_kept(rows: list[dict[str, Any]], floor: dict[str, Any], now: datetime, reader_cfg: dict[str, Any] | None = None) -> set[int]:
    """Indices ``deck_bundle.apply_hn_floor`` keeps, with points from each row's traction, plus the exempt rows."""
    proxies = [
        {"_i": i, "hn_points": row["_traction"].get("hn_points"), "source_role": row["_role"], "published": row.get("published")}
        for i, row in enumerate(rows)
    ]
    kept, _ = deck_bundle.apply_hn_floor(proxies, int(floor["min_points"]), float(floor["min_age_hours"]), now)
    out = {proxy["_i"] for proxy in kept}
    if reader_cfg is not None:
        out |= {i for i, row in enumerate(rows) if hn_floor_exempt(row, floor, reader_cfg)}
    return out


def reader_cfg_for(reader_cfg: dict[str, Any], vouch: float) -> dict[str, Any]:
    out = copy.deepcopy(reader_cfg)
    out["score"]["vouch"]["unvouched"] = float(vouch)
    return out


def reader_score_of(row: dict[str, Any], cfg: dict[str, Any], stale: bool) -> float | None:
    labels = row["_labels"]
    if labels is None:
        return None
    card = {"source_role": row["_role"], "url": row.get("url"), "traction": row["_traction"]}
    # Rounded as reader_rank.card_fields stores it, so the replay ties where production does.
    score = reader_rank.reader_score(labels, row["_judge"], cfg, row["_lag"] if stale else None, reader_rank.vouch_factor(card, cfg))
    return round(score, reader_rank.DECIMALS)


def part_score(row: dict[str, Any], part: str, cfg: dict[str, Any], stale: bool) -> float | None:
    if part == "newest":
        return row["_ts"]
    if part == "judge_score":
        value = row.get("judge_score")
        return float(value) if isinstance(value, (int, float)) else None
    if part == "reader_score":
        return reader_score_of(row, cfg, stale)
    if part == "desk_fit":
        return row["_fit"]
    raise ValueError(part)


def order_rows(rows: list[dict[str, Any]], order: dict[str, Any], cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], list[float | None]]:
    """The rows in the variant's order and each one's ordering score (None: no score, placed after
    the scored rows by ``then``). ``shipped`` scores a row by its position percentile."""
    by, stale = order["by"], bool(order["stale"])
    if by == "shipped":
        ordered = sorted(rows, key=lambda r: r["_i"])
        n = len(ordered)
        return ordered, [1.0 - i / (n - 1) if n > 1 else 1.0 for i in range(n)]
    if by == "combo":
        # A row is scored on the parts it has: an unlabelled row's combo of judge_score and
        # reader_score is its judge_score percentile, not half of it.
        weights = {part: float(w) for part, w in order["weights"].items()}
        raw = {part: [part_score(r, part, cfg, stale) for r in rows] for part in weights}
        columns = {part: desk_order.percentiles(values) for part, values in raw.items()}
        scores: list[float | None] = []
        for i in range(len(rows)):
            present = [p for p in weights if raw[p][i] is not None]
            total = sum(weights[p] for p in present)
            scores.append(sum(weights[p] * columns[p][i] for p in present) / total if total else None)
    else:
        scores = [part_score(r, by, cfg, stale) for r in rows]
    if order.get("credibility") is not None:
        # On the percentile scale, so the factor means the same for every order: a row that is not
        # credible keeps that share of its score.
        factor = float(order["credibility"])
        scale = scores if by == "combo" else desk_order.percentiles(scores)
        scores = [None if s is None else p * (1.0 if r["_credible"] else factor) for r, s, p in zip(rows, scores, scale)]

    def then(row: dict[str, Any]) -> tuple:
        if order["then"] == "newest":
            return (-(row["_ts"] or 0.0), str(row.get("url") or ""))
        if order["then"] == "judge_score":
            js = row.get("judge_score")
            return (js is None, -(float(js) if js is not None else 0.0))
        return ()

    keyed = sorted(range(len(rows)), key=lambda i: (scores[i] is None, -(scores[i] or 0.0), *then(rows[i]), rows[i]["_i"]))
    return [rows[i] for i in keyed], [scores[i] for i in keyed]


def event_keys(row: dict[str, Any]) -> set[tuple[str, str]]:
    keys = {("url", row["_group"])}
    for kind, value in (("event_group", row.get("event_group")), ("story_key", row["_story"])):
        if value:
            keys.add((kind, str(value)))
    if sources_config.is_opinion(row):
        keys.add(("account", str(row.get("source") or "")))
    return keys


def pick_must_consider(
    ordered: list[dict[str, Any]],
    scores: list[float | None],
    spec: dict[str, Any],
    defaults: dict[str, Any],
    cfg: dict[str, Any],
) -> list[dict[str, Any]]:
    """The first rows of the order that pass the rule, one per event and per X account.

    ``reader`` takes the retired deck_reader rules: labelled, not ``noise``,
    judge score at least the floor or unjudged, reader score at least
    ``min_score`` (default ``READER_MIN_SCORE``). ``top`` takes any row with an
    ordering score, under the same judge floor and ``min_score`` on that
    score: the production rule (``desk_order.must_consider``).
    """
    mc, stale = spec["must_consider"], bool(spec["order"]["stale"])
    k = int(mc["k"] if mc["k"] is not None else defaults["k"])
    floor = float(mc["judge_floor"] if mc["judge_floor"] is not None else defaults["judge_floor"])
    min_score = mc["min_score"] if mc["min_score"] is not None else (READER_MIN_SCORE if mc["rule"] == "reader" else None)
    picks: list[dict[str, Any]] = []
    taken: set[tuple[str, str]] = set()
    for row, order_score in zip(ordered, scores):
        if len(picks) >= k:
            break
        if mc["rule"] == "reader":
            if row["_labels"] is None or row["_labels"]["job"] == "noise":
                continue
            score = reader_score_of(row, cfg, stale)
        else:
            score = order_score
            if score is None:
                continue
        judge = row.get("judge_score")
        if judge is not None and float(judge) < floor:
            continue
        if min_score is not None and (score is None or score < float(min_score)):
            continue
        if (mc["exclude_filed"] and row["_filed"]) or (mc["require_credible"] and not row["_credible"]):
            continue
        keys = event_keys(row)
        if keys & taken:
            continue
        taken |= keys
        picks.append({"group": row["_group"], "credible": row["_credible"], "filed": row["_filed"]})
    return picks


def replay_rows(
    prepared: dict[str, Any], spec: dict[str, Any], defaults: dict[str, Any], reader_cfg: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], Counter, list[dict[str, Any]], list[float | None], list[dict[str, Any]]]:
    """Gate, floor, order and must_consider for one bundle: (rows, kept, removed, ordered, scores, must_consider)."""
    desk = prepared["desk"]
    rows = flatten(prepared["rows"], desk, spec["wiki_rows"])
    removed: Counter = Counter()
    kept = []
    for row in rows:
        reason = gate_reason(row, spec["gate"])
        if reason:
            removed[reason] += 1
        else:
            kept.append(row)
    if int(spec["hn_floor"].get("min_points") or 0) > 0:
        now = deck_candidates.parse_ts(prepared["generated_at"]) or deck_candidates.parse_ts(prepared["committed_at"])
        stay = hn_floor_kept(kept, spec["hn_floor"], now, reader_cfg)
        removed["hn_floor"] += len(kept) - len(stay)
        kept = [row for i, row in enumerate(kept) if i in stay]
    cfg = reader_cfg_for(reader_cfg, spec["order"]["vouch"])
    ordered, scores = order_rows(kept, spec["order"], cfg)
    if spec["must_consider"]["rule"] == "shipped":
        mc = prepared["shipped_mc"]
    else:
        mc = pick_must_consider(ordered, scores, spec, defaults, cfg)
    return rows, kept, removed, ordered, scores, mc


def replay_bundle(prepared: dict[str, Any], spec: dict[str, Any], defaults: dict[str, Any], reader_cfg: dict[str, Any]) -> dict[str, Any]:
    """``replay_rows`` and the raw counts the pooled metrics sum."""
    rows, kept, removed, ordered, scores, mc = replay_rows(prepared, spec, defaults, reader_cfg)
    cited = prepared["cited_groups"]
    best: dict[str, int] = {}
    for rank, row in enumerate(ordered, start=1):
        if row["_group"] in cited:
            best.setdefault(row["_group"], rank)
    by_group = {row["_group"]: row for row in reversed(rows)}
    top = ordered[:TOP_N]
    return {
        "id": prepared["id"],
        "sha": prepared["sha"][:12],
        "slices": prepared["slices"],
        "rows_total": len(rows),
        "rows_kept": len(kept),
        "chars_total": sum(row["_chars"] for row in rows),
        "chars_kept": sum(row["_chars"] for row in kept),
        "removed_by": dict(removed),
        "cited": len(cited),
        "outside": prepared["outside"],
        "lost": len(cited) - len(best),
        "ranks": sorted(best.values()),
        "pos": [s for row, s in zip(ordered, scores) if s is not None and row["_group"] in cited],
        "neg": [s for row, s in zip(ordered, scores) if s is not None and row["_group"] not in cited],
        "mc_size": len(mc),
        "mc_cited": sum(1 for entry in mc if entry["group"] in cited),
        "mc_credible": sum(1 for entry in mc if entry["credible"]),
        "mc_filed": sum(1 for entry in mc if entry["filed"]),
        "top_n": len(top),
        "top_credible": sum(1 for row in top if row["_credible"]),
        "cited_credible": sum(1 for group in cited if by_group.get(group, {}).get("_credible")),
        "overlay": prepared["overlay"],
    }


# --- metrics ----------------------------------------------------------------


def mann_whitney(pos: list[float], neg_sorted: list[float]) -> float:
    """Pairs (p, n) with p above n, ties counted half."""
    total = 0.0
    for p in pos:
        lo, hi = bisect.bisect_left(neg_sorted, p), bisect.bisect_right(neg_sorted, p)
        total += lo + 0.5 * (hi - lo)
    return total


def u_matrix(bundles: list[dict[str, Any]]) -> list[list[float]]:
    """``U[a][b]``: cited rows of bundle a above uncited rows of bundle b. Any resample's AUC is a
    sum over this matrix, so the bootstrap never re-sorts rows."""
    negs = [sorted(b["neg"]) for b in bundles]
    return [[mann_whitney(a["pos"], neg) for neg in negs] for a in bundles]


def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def summarize(bundles: list[dict[str, Any]], idx: list[int], umat: list[list[float]]) -> dict[str, float | None]:
    """Pooled metrics over the bundles at ``idx`` (a resample may repeat one)."""
    pick = [bundles[i] for i in idx]

    def total(field: str) -> int:
        return sum(b[field] for b in pick)

    ranks = [r for b in pick for r in b["ranks"]]
    cited = total("cited")
    pos = [len(bundles[i]["pos"]) for i in idx]
    neg = [len(bundles[i]["neg"]) for i in idx]
    within = sum(umat[i][i] for i in idx)
    across = sum(umat[a][b] for a in idx for b in idx)
    metrics: dict[str, float | None] = {
        "rows_kept": _ratio(total("rows_kept"), total("rows_total")),
        "chars_kept": _ratio(total("chars_kept"), total("chars_total")),
        "cited_share": _ratio(cited, total("rows_total")),
        "lost": _ratio(total("lost"), cited),
        "median_rank": statistics.median(ranks) if ranks else None,
        "p90_rank": nearest_rank(ranks, 0.9),
    }
    for k in RECALL_AT:
        metrics[f"recall@{k}"] = _ratio(sum(1 for r in ranks if r <= k), cited)
    metrics.update(
        auc=_ratio(within, sum(p * n for p, n in zip(pos, neg))),
        auc_pooled=_ratio(across, sum(pos) * sum(neg)),
        mc_size=_ratio(total("mc_size"), len(pick)),
        mc_precision=_ratio(total("mc_cited"), total("mc_size")),
        mc_recall=_ratio(total("mc_cited"), cited),
        cred_top30=_ratio(total("top_credible"), total("top_n")),
        cred_mc=_ratio(total("mc_credible"), total("mc_size")),
        mc_filed=_ratio(total("mc_filed"), total("mc_size")),
        cred_cited=_ratio(total("cited_credible"), cited),
    )
    return metrics


def bootstrap(bundles: list[dict[str, Any]], idx: list[int], umat: list[list[float]], reps: int, seed: int) -> dict[str, list[float]]:
    """95% intervals from resampling bundles with replacement. The same seed draws the same
    resamples for every variant, so two variants' intervals come from paired draws."""
    rng = random.Random(seed)
    draws: dict[str, list[float]] = {}
    for _ in range(reps):
        sample = [idx[rng.randrange(len(idx))] for _ in idx]
        for name, value in summarize(bundles, sample, umat).items():
            if value is not None:
                draws.setdefault(name, []).append(value)
    return {name: [nearest_rank(values, 0.025), nearest_rank(values, 0.975)] for name, values in draws.items()}


def counts(bundles: list[dict[str, Any]], idx: list[int]) -> dict[str, int]:
    fields = ("rows_total", "rows_kept", "chars_total", "chars_kept", "cited", "lost", "outside", "mc_size", "mc_cited", "mc_filed")
    out = {field: sum(bundles[i][field] for i in idx) for field in fields}
    out["bundles"] = len(idx)
    out["scored_rows"] = sum(len(bundles[i]["pos"]) + len(bundles[i]["neg"]) for i in idx)
    out["removed_by"] = dict(sum((Counter(bundles[i]["removed_by"]) for i in idx), Counter()))
    return out


def bundle_metrics(bundle: dict[str, Any]) -> dict[str, Any]:
    umat = [[mann_whitney(bundle["pos"], sorted(bundle["neg"]))]]
    public = {k: v for k, v in bundle.items() if k not in ("pos", "neg")}
    return {**public, "metrics": summarize([bundle], [0], umat)}


def score_desk(bundles: list[dict[str, Any]], reps: int, seed: int) -> dict[str, Any]:
    """Pooled metrics, intervals and counts for every bundle and for each slice with bundles."""
    umat = u_matrix(bundles)
    slices = {"all": list(range(len(bundles)))}
    for name in SLICES:
        members = [i for i, b in enumerate(bundles) if name in b["slices"]]
        if members and len(members) < len(bundles):
            slices[name] = members
    return {
        "slices": {
            name: {"metrics": summarize(bundles, idx, umat), "ci": bootstrap(bundles, idx, umat, reps, seed), "counts": counts(bundles, idx)}
            for name, idx in slices.items()
        },
        "bundles": [bundle_metrics(b) for b in bundles],
    }


# --- reports ----------------------------------------------------------------

COLUMNS = (
    ("rows kept", "rows_kept", "pct", False),
    ("chars kept", "chars_kept", "pct", False),
    ("cited share", "cited_share", "pct1", False),
    ("lost", "lost", "lost", False),
    ("median rank", "median_rank", "num", True),
    ("p90 rank", "p90_rank", "num", False),
    ("R@10", "recall@10", "pct", False),
    ("R@30", "recall@30", "pct", True),
    ("R@50", "recall@50", "pct", False),
    ("AUC", "auc", "auc", True),
    ("AUC pooled", "auc_pooled", "auc", False),
    ("MC n", "mc_size", "num1", False),
    ("MC prec", "mc_precision", "pct", True),
    ("cred top30", "cred_top30", "pct", True),
    ("cred MC", "cred_mc", "pct", False),
    ("cred cited", "cred_cited", "pct", False),
)


def fmt(value: float | None, kind: str) -> str:
    if value is None:
        return "-"
    if kind == "pct":
        return f"{value:.0%}"
    if kind == "pct1":
        return f"{value:.1%}"
    if kind == "auc":
        return f"{value:.3f}"
    if kind == "num1":
        return f"{value:.1f}"
    return f"{value:g}"


def cells(block: dict[str, Any], with_ci: bool = True) -> list[str]:
    out = []
    for _, key, kind, show_ci in COLUMNS:
        if kind == "lost":
            out.append(f"{block['counts']['lost']}/{block['counts']['cited']}")
            continue
        text = fmt(block["metrics"].get(key), kind)
        ci = block["ci"].get(key)
        if with_ci and show_ci and ci and text != "-":
            text += f" [{fmt(ci[0], kind)}, {fmt(ci[1], kind)}]"
        out.append(text)
    return out


def table(rows: list[tuple[str, dict[str, Any]]], first: str = "variant") -> list[str]:
    header = [first] + [label for label, *_ in COLUMNS]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join([name] + cells(block)) + " |" for name, block in rows]
    return lines


def render(report: dict[str, Any]) -> str:
    lines = [
        f"# Desk replay: {report['name']}",
        "",
        f"Generated {report['created_at']}. Bootstrap: {report['reps']} resamples of bundles, seed {report['seed']}; "
        "[lo, hi] is the 95% interval.",
        "",
        "Cited = a story the agent published from the bundle (recap card, Playbook card, new Foundations evidence, "
        "new wiki entry evidence). Rank = position of a cited story in the variant's order after its gate. "
        "R@K = cited stories ranked within K over all cited stories, so a gate's losses count as misses. "
        "AUC = the ordering score of cited against uncited rows within each bundle, over the rows the order scores; "
        "AUC pooled compares rows across bundles. "
        "MC = must_consider. Credible = the site's vouch rule: a source role that needs no vouch, a known publisher's site, or traction at a vouch threshold.",
        "",
    ]
    if report["trials"]:
        lines += ["Trials: " + ", ".join(f"{t['name']} ({t['rows']} rows, blocks {'/'.join(t.get('blocks') or TRIAL_BLOCKS)}, {t['path']})" for t in report["trials"]), ""]
    if report.get("traction"):
        t = report["traction"]
        lines += [f"Traction lookup: {t['rows']} URLs checked {t['checked_at']} ({t['path']}), merged into each row's traction.", ""]
    for desk, results in report["results"].items():
        pairs = report["pairs"][desk]
        listed = ", ".join(f"{p['id']} ({', '.join(p['slices'])}; {p['labelled']:.0%} labelled)" for p in pairs)
        lines += [f"## {desk}", "", f"{len(pairs)} bundles: {listed}", ""]
        if all(p.get("coverage") for p in pairs):
            lines += [
                "Coverage (rows with judge_score / reader labels / any traction / desk fit / credible): "
                + "; ".join(f"{p['id']}: " + "/".join(str(p["coverage"][k]) for k in ("judge", "labels", "traction", "desk_fit", "credible")) + f" of {p['rows']}" for p in pairs),
                "",
            ]
        slice_names = list(next(iter(results.values()))["slices"]) if results else []
        for slice_name in slice_names:
            if len(slice_names) > 1:
                lines += [f"### {desk}: {slice_name}", ""]
            lines += table([(name, result["slices"][slice_name]) for name, result in results.items()])
            lines.append("")
        lines += [f"### {desk}: per bundle (median rank / R@30 / rows kept)", ""]
        ids = [p["id"] for p in pairs]
        lines += ["| variant | " + " | ".join(ids) + " |", "|" + "---|" * (len(ids) + 1)]
        for name, result in results.items():
            row = []
            for bundle in result["bundles"]:
                m = bundle["metrics"]
                row.append(f"{fmt(m['median_rank'], 'num')} / {fmt(m['recall@30'], 'pct')} / {bundle['rows_kept']}")
            lines.append(f"| {name} | " + " | ".join(row) + " |")
        overlay = [(b["id"], b["overlay"]) for b in next(iter(results.values()))["bundles"] if b["overlay"]] if results else []
        if overlay:
            lines += ["", "Trial overlay per bundle: " + "; ".join(f"{i}: {dict(o)}" for i, o in overlay)]
        lines.append("")
    return "\n".join(lines)


def desk_defaults(desk: str, decks_cfg: dict[str, Any]) -> dict[str, Any]:
    """The must_consider size and judge floor the desk uses today, for a variant that leaves them unset."""
    spec = desk_order.load_config(decks_cfg)
    return {"k": int(spec["desks"][desk]["must_consider"]["k"]), "judge_floor": float(spec["judge_floor"])}


def production_variant(decks_cfg: dict[str, Any], reader_cfg: dict[str, Any]) -> dict[str, Any]:
    """The desk order as shipped (``config/decks.yaml`` ``desk_order``) as a replay variant."""
    spec = desk_order.load_config(decks_cfg)
    desks = {}
    for desk, entry in spec["desks"].items():
        floor = {"min_age_hours": 12, "exempt_publisher": False, "exempt_judge": None, **entry["hn_floor"]}
        desks[desk] = {
            "wiki_rows": entry.get("rows", "story"),
            "gate": {key: entry["gate"][key] for key in desk_order.GATE_KEYS},
            "hn_floor": floor,
            "order": {
                "by": "combo",
                "weights": {part: 1 for part in entry["order"]["parts"]},
                "then": "newest",
                "vouch": float(reader_cfg["score"]["vouch"]["unvouched"]),
                "stale": True,
                "credibility": entry["order"].get("credibility"),
            },
            "must_consider": {
                "rule": "top",
                "k": int(entry["must_consider"]["k"]),
                "judge_floor": float(spec["judge_floor"]),
                "require_credible": bool(entry["must_consider"].get("require_credible")),
                "exclude_filed": bool(entry["must_consider"].get("exclude_filed")),
            },
        }
    variant = {"name": PRODUCTION, "description": "The desk order as shipped (config/decks.yaml desk_order).", "desks": desks}
    for desk in DESKS:
        resolve(variant, desk)
    return {**variant, "file": "config/decks.yaml"}


def cmd_run(args: argparse.Namespace) -> None:
    reader_cfg = reader_rank.load_config()
    decks_cfg = deck_select.load_config()
    named = args.variant or []
    variant_paths = [Path(p) for p in named if p != PRODUCTION] if named else sorted(VARIANTS_DIR.glob("*.yaml"))
    variants = load_variants([p if p.is_absolute() else Path.cwd() / p for p in variant_paths])
    if PRODUCTION in named:
        variants.append(production_variant(decks_cfg, reader_cfg))
    blocks = tuple(b.strip() for b in (args.trial_blocks or ",".join(TRIAL_BLOCKS)).split(",") if b.strip())
    if set(blocks) - set(TRIAL_BLOCKS):
        raise SystemExit(f"--trial-blocks takes {','.join(TRIAL_BLOCKS)}")
    trials, trial_meta = load_trials(args.trial or [], blocks)
    lookups, traction_meta = load_traction(args.traction)
    report: dict[str, Any] = {
        "name": args.name,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "reps": args.reps,
        "seed": args.seed,
        "trials": trial_meta,
        "traction": traction_meta,
        "variants": [{"name": v["name"], "description": v.get("description"), "file": v["file"]} for v in variants],
        "pairs": {},
        "results": {},
    }
    for desk in args.desk or DESKS:
        pairs = load_pairs(desk)
        prepared = [prepare(pair, trials, reader_cfg, lookups) for pair in pairs]
        if trials and args.min_trial_coverage > 0:
            prepared = [p for p in prepared if p["overlay"].get("rows", 0) >= args.min_trial_coverage * len(p["rows"])]
        if args.last_bundles:
            prepared = prepared[-args.last_bundles :]
        if not prepared:
            print(f"desk_replay_skip desk={desk} reason=no_cached_pairs (run the pairs command)")
            continue
        report["pairs"][desk] = [
            {k: p[k] for k in ("id", "sha", "slices", "labelled", "committed_at", "overlay", "coverage")} | {"rows": len(p["rows"])} for p in prepared
        ]
        defaults = desk_defaults(desk, decks_cfg)
        results = {}
        for variant in variants:
            if variant.get("only") and desk not in variant["only"]:
                continue
            spec = resolve(variant, desk)
            bundles = [replay_bundle(p, spec, defaults, reader_cfg) for p in prepared]
            results[variant["name"]] = {"spec": spec, **score_desk(bundles, args.reps, args.seed)}
            m = results[variant["name"]]["slices"]["all"]["metrics"]
            print(
                f"desk_replay desk={desk} variant={variant['name']} bundles={len(bundles)} rows_kept={fmt(m['rows_kept'], 'pct')} "
                f"median_rank={fmt(m['median_rank'], 'num')} recall@30={fmt(m['recall@30'], 'pct')} auc={fmt(m['auc'], 'auc')}"
            )
        report["results"][desk] = results
    out_dir = Path(args.out) if args.out else RUNS_DIR / args.name
    _write(out_dir / "report.json", report)
    (out_dir / "report.md").write_text(render(report), encoding="utf-8")
    print(f"desk_replay_report path={(out_dir / 'report.md')}")


# --- check ------------------------------------------------------------------

# A rebuilt bundle must reach these shares (decisions-2026-12-08.md, "The replay check").
MIN_JUDGE_SHARE = 0.9
MIN_LABEL_SHARE = 0.9
DESK_FIT_EXPECTED = 0.8


def bundle_desk(path: Path) -> str | None:
    """``data/<desk>/input/<id>.json`` -> desk."""
    parts = path.resolve().parts
    return parts[-3] if len(parts) >= 3 and parts[-2] == "input" and parts[-3] in DESKS else None


def cited_from(paths: list[Path]) -> list[set[str]]:
    """Citations of committed outputs: a recap's articles, a Playbook edition's cards, or the
    ``evidence`` of wiki entries and Foundations concept pages (markdown front matter)."""
    cited: list[set[str]] = []
    for path in paths:
        if path.suffix == ".md":
            evidence = front_matter(path.read_text(encoding="utf-8")).get("evidence") or []
            for entry in [evidence] if isinstance(evidence, str) else evidence:
                if isinstance(entry, dict) and (entry.get("url") or entry.get("sid")):
                    cited.append(row_keys(entry))
                elif isinstance(entry, str):
                    cited.append({entry})
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("cards") is not None:
            cited += [row_keys(card) for card in data["cards"] if card.get("source_url") or card.get("source_sid")]
        else:
            cited += [row_keys(a) for category in data.get("categories") or [] for a in category.get("articles") or []]
    return cited


def pair_from_bundle(desk: str, bundle: dict[str, Any], cited: list[set[str]], pool: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """A pair built from a bundle file: its rows carry their own traction."""
    rows = [dict(row, _chars=_size(row)) for row in bundle_rows(desk, bundle)]
    joined = {}
    for row in rows:
        url = judged_pool.normalize_url(row.get("url"))
        if url in pool:
            joined[url] = {field: pool[url].get(field) for field in POOL_FIELDS if pool[url].get(field) is not None}
    return {
        "schema": CACHE_SCHEMA,
        "desk": desk,
        "id": str(bundle.get("date") or bundle.get("week") or bundle.get("generated_at") or "bundle"),
        "sha": "0" * 40,
        "committed_at": bundle.get("generated_at"),
        "generated_at": bundle.get("generated_at"),
        "slice": "judged" if is_judged(rows) else "pre_judge",
        "rows": rows,
        "cited": [sorted(keys) for keys in cited],
        "must_consider": bundle.get("must_consider") or [],
        "pool": joined,
        "pool_as_of": None,
        "traction": {},
    }


def _position_auc(groups: list[str], cited: set[str]) -> float | None:
    """AUC of the cited rows against the rest, by position (first is best)."""
    n = len(groups)
    scores = [1.0 - i / (n - 1) if n > 1 else 1.0 for i in range(n)]
    pos = [score for group, score in zip(groups, scores) if group in cited]
    neg = sorted(score for group, score in zip(groups, scores) if group not in cited)
    return mann_whitney(pos, neg) / (len(pos) * len(neg)) if pos and neg else None


def check_bundle(
    desk: str,
    bundle: dict[str, Any],
    cited: list[set[str]],
    pool: dict[str, dict[str, Any]],
    reader_cfg: dict[str, Any],
    decks_cfg: dict[str, Any],
    committed: dict[str, Any] | None = None,
    desk_fit_settled: bool = False,
) -> list[tuple[str, Any, bool]]:
    """(name, value, ok) for each assertion of the replay check on a rebuilt bundle.

    Desk-fit coverage is only reported until ``desk_fit_settled`` (the hourly pass has covered the
    window); from then on it must reach ``DESK_FIT_EXPECTED``.
    """
    spec = resolve(production_variant(decks_cfg, reader_cfg), desk)
    prepared = prepare(pair_from_bundle(desk, bundle, cited, pool), {}, reader_cfg)
    rows, _, removed, ordered, _, mc = replay_rows(prepared, spec, desk_defaults(desk, decks_cfg), reader_cfg)
    groups = [row["_group"] for row in rows]
    same_order = groups == [row["_group"] for row in ordered] and not sum(removed.values())
    picks = [entry["group"] for entry in mc]
    same_picks = picks == [judged_pool.normalize_url(entry.get("url")) for entry in bundle.get("must_consider") or []]
    n = len(rows) or 1
    judge_share = prepared["coverage"]["judge"] / n
    credible_share = sum(1 for row in rows if "credible" in row) / n
    no_importance = "importance" not in bundle and not any("importance" in row for row in rows)
    out: list[tuple[str, Any, bool]] = [
        ("order_matches", same_order, same_order),
        ("must_consider_matches", same_picks, same_picks),
        ("judge_share", round(judge_share, 3), judge_share >= MIN_JUDGE_SHARE),
        ("credible_share", round(credible_share, 3), credible_share == 1.0),
        ("no_importance", no_importance, no_importance),
    ]
    if desk == "daily":
        share = sum(1 for row in rows if row.get("reader")) / n
        out.append(("label_share", round(share, 3), share >= MIN_LABEL_SHARE))
    if desk in ("playbook", "foundations"):
        share = prepared["coverage"]["desk_fit"] / n
        out.append(("desk_fit_share", round(share, 3), share >= DESK_FIT_EXPECTED or not desk_fit_settled))
    if desk == "wiki":
        sids = [row.get("sid") for row in rows]
        checks = {
            "wiki_one_row_per_story": len(sids) == len(set(sids)),
            "wiki_no_filed_row": not any(row.get("filed_in") for row in rows),
            "wiki_rows_have_areas": all(row.get("areas") for row in rows),
        }
        out += [(name, ok, ok) for name, ok in checks.items()]
    rebuilt_auc = _position_auc(groups, prepared["cited_groups"])
    out.append(("rebuilt_auc", rebuilt_auc, True))
    if committed is not None:
        old = prepare(pair_from_bundle(desk, committed, cited, pool), {}, reader_cfg)
        old_rows = flatten(old["rows"], desk, "story")
        old_keys = {key for row in old_rows for key in row["_keys"]}
        new_keys = {key for row in rows for key in row["_keys"]}
        lost = sum(1 for keys in cited if keys & old_keys and not keys & new_keys)
        out.append(("lost", lost, lost == 0))
        old_auc = _position_auc([row["_group"] for row in old_rows], old["cited_groups"])
        better = rebuilt_auc is not None and (old_auc is None or rebuilt_auc > old_auc)
        out.append(("committed_auc", old_auc, better))
    return out


def cmd_check(args: argparse.Namespace) -> None:
    path = Path(args.bundle)
    desk = args.desk or bundle_desk(path)
    if desk is None:
        raise SystemExit("name the desk with --desk (the bundle is not under data/<desk>/input/)")
    bundle = json.loads(path.read_text(encoding="utf-8"))
    committed = None
    if args.committed_bundle:
        committed = json.loads(Path(args.committed_bundle).read_text(encoding="utf-8"))
    first, last = ((bundle.get("desk_order") or {}).get("pool_days") or [None, None])[:2]
    pool_days = []
    if first and last:
        day = date.fromisoformat(first)
        while day <= date.fromisoformat(last):
            pool_days.append(day.isoformat())
            day += timedelta(days=1)
    pool = judged_pool.load_pool_days(pool_days)
    results = check_bundle(
        desk, bundle, cited_from([Path(p) for p in args.cited_from or []]), pool,
        reader_rank.load_config(), deck_select.load_config(), committed, args.desk_fit_settled,
    )
    failed = [name for name, _, ok in results if not ok]
    for name, value, ok in results:
        print(f"desk_check desk={desk} check={name} value={value} ok={str(ok).lower()}")
    print(f"desk_check_done desk={desk} failed={','.join(failed) or 'none'}")
    if failed:
        raise SystemExit(1)


def run_report(name_or_path: str) -> dict[str, Any]:
    path = Path(name_or_path)
    path = path if path.suffix == ".json" else (path if path.is_dir() else RUNS_DIR / name_or_path) / "report.json"
    report = _read(path)
    if not report:
        raise SystemExit(f"no report at {path}")
    return report


def compare_lines(reports: list[dict[str, Any]], desks: list[str], slice_name: str, variants: list[str] | None) -> list[str]:
    lines: list[str] = []
    for desk in desks:
        rows = []
        for report in reports:
            for name, result in (report["results"].get(desk) or {}).items():
                if variants and name not in variants:
                    continue
                block = result["slices"].get(slice_name)
                if block:
                    rows.append((f"{report['name']}:{name}" if len(reports) > 1 else name, block))
        if rows:
            lines += [f"## {desk} ({slice_name})", ""] + table(rows, first="run:variant" if len(reports) > 1 else "variant") + [""]
    return lines


def cmd_compare(args: argparse.Namespace) -> None:
    reports = [run_report(name) for name in args.runs]
    print("\n".join(compare_lines(reports, args.desk or list(DESKS), args.slice, args.variant)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    pairs = sub.add_parser("pairs", help="Extract bundle and output pairs from git history into the cache.")
    pairs.add_argument("--desk", action="append", choices=DESKS, help="Desk to extract; repeatable (default all).")
    pairs.add_argument("--last", type=int, default=10, help="Pairs per desk, newest first (default 10).")
    pairs.add_argument("--refresh", action="store_true", help="Rebuild cached pairs (labels come from the pool at HEAD).")
    run = sub.add_parser("run", help="Replay variant files over the cached pairs and write a report.")
    run.add_argument("--name", default="baseline", help="Run name: the report goes to data/quality/desk_benchmark/runs/<name>/.")
    run.add_argument(
        "--variant", action="append",
        help=f"Variant file, or {PRODUCTION!r} for config/decks.yaml desk_order; repeatable (default every file in variants/).",
    )
    run.add_argument("--trial", action="append", help="Trial answers.json laid over the bundle rows; repeatable, later wins.")
    run.add_argument("--trial-blocks", help=f"Trial blocks to lay over the rows, comma-separated (default {','.join(TRIAL_BLOCKS)}).")
    run.add_argument("--traction", help="A later traction lookup (traction.json): its rows merge into each row's traction, larger count wins.")
    run.add_argument("--min-trial-coverage", type=float, default=0.0, help="Keep only bundles with at least this share of rows in the trial.")
    run.add_argument("--last-bundles", type=int, default=0, help="Replay only the newest N bundles of each desk.")
    run.add_argument("--desk", action="append", choices=DESKS, help="Desk to replay; repeatable (default all).")
    run.add_argument("--reps", type=int, default=1000, help="Bootstrap resamples (default 1000).")
    run.add_argument("--seed", type=int, default=7)
    run.add_argument("--out", help="Run directory (default data/quality/desk_benchmark/runs/<name>).")
    compare = sub.add_parser("compare", help="Print the variants of one or more runs side by side.")
    compare.add_argument("runs", nargs="+", help="Run names or directories.")
    compare.add_argument("--desk", action="append", choices=DESKS)
    compare.add_argument("--slice", default="all", choices=("all", *SLICES))
    compare.add_argument("--variant", action="append", help="Only these variant names; repeatable.")
    check = sub.add_parser("check", help="Check a rebuilt bundle against the desk order and its committed output's citations.")
    check.add_argument("bundle", help="The rebuilt bundle (data/<desk>/input/<id>.json).")
    check.add_argument("--cited-from", action="append", help="A committed output: recap or edition JSON, wiki entry or concept page; repeatable.")
    check.add_argument("--committed-bundle", help="The committed bundle of the same window, for the lost count and the AUC comparison.")
    check.add_argument("--desk", choices=DESKS, help="The desk, when the bundle is not under data/<desk>/input/.")
    check.add_argument(
        "--desk-fit-settled", action="store_true",
        help=f"The hourly desk-fit pass has covered the window: require {DESK_FIT_EXPECTED * 100:.0f}%% desk-fit coverage.",
    )
    args = parser.parse_args()
    {"pairs": cmd_pairs, "run": cmd_run, "compare": cmd_compare, "check": cmd_check}[args.command](args)


if __name__ == "__main__":
    main()
