#!/usr/bin/env python3
"""Ask live Jev the gate, reader and desk-fit questions about the rows the editor desks read.

    python scripts/desk_jev_trial.py select   --name <name> --desk playbook --until 2026-10-26 --last 5
    python scripts/desk_jev_trial.py evidence --name <name>
    python scripts/desk_jev_trial.py estimate --name <name>
    python scripts/desk_jev_trial.py run      --name <name> --max-usd 0.50
    python scripts/desk_jev_trial.py report   --name <name>
    python scripts/desk_jev_trial.py traction --name <name>

``select`` reads desk input bundles, each as the routine committed it (plus
uncommitted bundles in the working tree), joins every row to the raw item the
collector stored so the judge reads the text the feed build read, and merges
the deduplicated rows into ``data/quality/desk_trial/<name>/rows.json``.
``evidence`` fetches page text the way the gate does
(``content_fetch.build_paragraph_map`` with the gate's settings) and applies
the gate's evidence floor. ``estimate`` prints the request count and an
estimated cost per question set and calls nothing. ``run`` asks through the
production client, row by row, and stops before the running cost would pass
``--max-usd``. ``report`` rewrites ``answers.json`` and ``report.md`` from the
local cache with no call. ``traction`` reads each row's outside pickup today
(Hacker News points, GitHub stars, Hugging Face upvotes, venue acceptance)
into ``traction.json`` with the production fetchers, since the traction store
keeps ten days; it asks Jev nothing.

Question sets (``--sets``, all three by default):
  gate      the production gate request: config/judge.yaml, the rubric overlay per item type
  reader    the production reader request: reader_labels.request_config
  desk_fit  the production desk-fit request (desk_fit.request_config) with the questions
            in data/quality/desk_trial/desk_fit.yaml, which add the wiki

Answers are cached per (normalized URL, question set, rubric version and
wording) in ``<trial>/cache/``, with the fetched text and the client's raw
responses. That directory is gitignored, and so is ``rows.json``, which
``select`` rebuilds from git history. ``answers.json``, ``traction.json`` and
``report.md`` are the committed results. Runbook:
docs/how-to/jev-quality-benchmark.md ("Desk trial").
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import io
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import content_fetch  # noqa: E402
import desk_fit  # noqa: E402
import editorial  # noqa: E402
import editorial_judge  # noqa: E402
import enrich  # noqa: E402
import judge  # noqa: E402
import judged_pool  # noqa: E402
import brief_ledger  # noqa: E402
import hn_signal  # noqa: E402
import judgment_store  # noqa: E402
import reader_labels  # noqa: E402
import reader_rank  # noqa: E402
import traction  # noqa: E402

TRIAL_ROOT = ROOT / "data" / "quality" / "desk_trial"
FIT_CONFIG = TRIAL_ROOT / "desk_fit.yaml"
SETS = ("gate", "reader", "desk_fit")
# Jev 1.14 on OpenRouter bills input tokens at $0.042 per million. Both
# recorded runs match that rate exactly (2026-10-24 gate benchmark: 63,165
# input tokens for $0.0027; 2026-12-05 reader trial: 98,429 for $0.004134),
# and the reader trial's 71 payloads average 3.5 JSON characters a token.
USD_PER_INPUT_TOKEN = 0.042 / 1_000_000
CHARS_PER_TOKEN = 3.5
RECORDED_USD_PER_REQUEST = {"gate": (0.0027 / 50, "2026-10-24, 50 requests"), "reader": (0.004134 / 71, "2026-12-05, 71 requests")}
# A bundle reads items collected up to its window before the bundle date (14
# days for Foundations), plus late arrivals and a commit-timezone margin.
RAW_LOOKBACK_DAYS = 16
# arXiv announces a paper up to several days after its `published` time.
RAW_PUBLISH_LAG_DAYS = 6
FETCH_BATCH = 80
PROGRESS_EVERY = 200
DATED_ID = re.compile(r"^\d{4}-(?:\d\d-\d\d|W\d\d)$")
NAME = re.compile(r"^[A-Za-z0-9._-]+$")
ROW_FIELDS = ("url", "title", "source", "type", "published")
# Raw-item fields the gate reads besides the text: an X post is its own whole
# evidence, and a video's evidence is its transcript.
CARRIED_FIELDS = ("evidence_complete", "transcript_url", "video_id")
PROVENANCE = ("bundles", "evidence_from")


@dataclass(frozen=True)
class Desk:
    rows_key: str
    # One bundle per dated file data/<desk>/input/<id>.json; otherwise one per
    # routine commit of data/<desk>/input/latest.json.
    dated: bool
    commit_prefix: str = ""


DESKS = {
    "daily": Desk("articles", True),
    "weekly": Desk("articles", True),
    "playbook": Desk("articles", True),
    "foundations": Desk("candidate_stories", True),
    "wiki": Desk("stories", False, "wiki:"),
}


@dataclass(frozen=True)
class Bundle:
    desk: str
    id: str
    date: str  # the day the routine read it: commit date, or generated_at for a working-tree file
    path: str  # repository-relative
    ref: str | None  # the commit holding this version; None for the working tree

    @property
    def label(self) -> str:
        return f"{self.desk}/{self.id}"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def _generated_day(path: Path) -> str:
    stamp = str(json.loads(path.read_text(encoding="utf-8")).get("generated_at") or "")
    return stamp[:10] if re.match(r"\d{4}-\d\d-\d\d", stamp) else datetime.now(timezone.utc).date().isoformat()


def list_bundles(desk: str, repo: Path = ROOT) -> list[Bundle]:
    """Every bundle version the desk's routine read, newest first.

    A dated bundle is read at the commit that added it, which is the routine's
    own commit, so a later rebuild of the file does not change what the agent
    saw. A wiki bundle is ``latest.json`` at each routine commit.
    """
    spec = DESKS[desk]
    folder = f"data/{desk}/input/"
    found: dict[str, Bundle] = {}
    if spec.dated:
        log = _git(repo, "log", "--no-renames", "--diff-filter=A", "--name-only", "--format=%x00%H %cs", "--", folder)
        for block in log.split("\0")[1:]:
            head, *paths = [line for line in block.splitlines() if line.strip()]
            sha, day = head.split()
            for path in paths:
                stem = Path(path).stem
                if DATED_ID.match(stem) and stem not in found:
                    found[stem] = Bundle(desk, stem, day, path, sha)
        for path in _git(repo, "ls-files", "--others", "--exclude-standard", "--", folder).split():
            stem = Path(path).stem
            if DATED_ID.match(stem) and stem not in found:
                found[stem] = Bundle(desk, stem, _generated_day(repo / path), path, None)
    else:
        path = folder + "latest.json"
        for line in _git(repo, "log", "--format=%H %cs %s", "--", path).splitlines():
            sha, day, subject = (line.split(" ", 2) + [""])[:3]
            if subject.startswith(spec.commit_prefix):
                found[sha] = Bundle(desk, f"{day}@{sha[:8]}", day, path, sha)
        if (repo / path).exists() and _git(repo, "status", "--porcelain", "--", path).strip():
            day = _generated_day(repo / path)
            found["worktree"] = Bundle(desk, f"{day}@worktree", day, path, None)
    return sorted(found.values(), key=lambda bundle: (bundle.date, bundle.id), reverse=True)


def pick_bundles(bundles: list[Bundle], last: int = 0, since: str | None = None, until: str | None = None) -> list[Bundle]:
    kept = [b for b in bundles if (not since or b.date >= since) and (not until or b.date <= until)]
    return kept[:last] if last > 0 else kept


def read_bundle(bundle: Bundle, repo: Path = ROOT) -> dict[str, Any]:
    text = _git(repo, "show", f"{bundle.ref}:{bundle.path}") if bundle.ref else (repo / bundle.path).read_text(encoding="utf-8")
    return json.loads(text)


def bundle_rows(desk: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = payload.get(DESKS[desk].rows_key)
    if rows is None and isinstance(payload.get("stories_by_area"), dict):
        # A wiki bundle committed before 2026-12-08 groups its stories by obstacle area.
        rows = [row for area in payload["stories_by_area"].values() if isinstance(area, list) for row in area]
    return [row for row in rows or [] if isinstance(row, dict) and judged_pool.normalize_url(row.get("url"))]


def raw_days(bundles: Iterable[Bundle]) -> list[str]:
    days: set[str] = set()
    for bundle in bundles:
        end = date.fromisoformat(bundle.date)
        days.update((end - timedelta(days=n)).isoformat() for n in range(-1, RAW_LOOKBACK_DAYS + 1))
    return sorted(days)


def _raw_list(payload: Any) -> list[dict[str, Any]]:
    items = payload if isinstance(payload, list) else (payload or {}).get("items") or []
    return [item for item in items if isinstance(item, dict)]


def _match(items: list[dict[str, Any]], keys: set[str], found: dict[str, dict[str, Any]], source: str | None) -> None:
    for item in items:
        if source and item.get("source") != source:
            continue
        key = judged_pool.normalize_url(item.get("url"))
        if key in keys and key not in found:
            found[key] = item


def _days_around(published: str) -> set[str]:
    stamp = brief_ledger.parse_ts(published)  # Hacker News items carry an RFC 2822 date
    if stamp is None:
        return set()
    day = stamp.astimezone(timezone.utc).date()
    return {(day + timedelta(days=n)).isoformat() for n in range(-1, RAW_PUBLISH_LAG_DAYS + 1)}


def _cat(proc: subprocess.Popen, spec: str) -> bytes:
    """One object from a running ``git cat-file --batch``; ``[]`` for a path the commit deleted."""
    proc.stdin.write(spec.encode("utf-8") + b"\n")
    proc.stdin.flush()
    header = proc.stdout.readline().split()
    if len(header) < 3 or header[1] != b"blob":
        return b"[]"
    data = proc.stdout.read(int(header[2]))
    proc.stdout.read(1)
    return data


def _history_items(wanted: dict[str, set[str]], repo: Path, source: str | None) -> dict[str, dict[str, Any]]:
    """Look for each day's wanted keys in every committed version of that day's raw file, newest first."""
    paths = {f"data/raw/{day}/items.json": day for day in wanted}
    log = _git(repo, "log", "--format=%x00%H", "--name-only", "--", *sorted(paths))
    versions: list[tuple[str, str]] = []
    for block in log.split("\0")[1:]:
        sha, *changed = [line for line in block.splitlines() if line.strip()]
        versions += [(paths[path], f"{sha}:{path}") for path in changed if path in paths]
    found: dict[str, dict[str, Any]] = {}
    with subprocess.Popen(["git", "-C", str(repo), "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        for day, spec in versions:
            keys = wanted[day] - set(found)
            if keys:
                _match(_raw_list(json.loads(_cat(proc, spec))), keys, found, source)
        proc.stdin.close()
    return found


def raw_items(published: dict[str, str], days: list[str], repo: Path = ROOT, source: str | None = None) -> dict[str, dict[str, Any]]:
    """The raw item the collector stored for each key (a normalized URL, mapped to its ``published``),
    from any source or only from ``source``.

    The hourly collector rewrites data/raw/<day>/items.json, so a story that
    left its source feed before the day's last run (most arXiv and Hacker
    News items) is only in an earlier commit of the file. The working-tree
    files of ``days`` are read first, earliest day first; a key still missing
    is then looked for in the history of the day files around its
    ``published`` day, or of every day in ``days`` when it has none.
    """
    keys = set(published)
    found: dict[str, dict[str, Any]] = {}
    for day in sorted(days):
        path = repo / "data" / "raw" / day / "items.json"
        if keys - set(found) and path.exists():
            _match(_raw_list(json.loads(path.read_text(encoding="utf-8"))), keys, found, source)
    allowed = set(days)
    wanted: dict[str, set[str]] = {}
    for key in keys - set(found):
        for day in (_days_around(published[key]) & allowed) or allowed:
            wanted.setdefault(day, set()).add(key)
    if wanted:
        found.update(_history_items(wanted, repo, source))
    return found


def make_row(article: dict[str, Any], raw: dict[str, Any] | None, clip: int, roles: dict[str, Any]) -> dict[str, Any]:
    """A trial row: the bundle's display fields and the text the feed build judged.

    With a raw item, the text is its summary and excerpt after the build's
    mechanical enrichment, cut at the judge's state size (the judge never reads
    further). Without one, it is the bundle's shortened summary. The source
    role is the one the build stamps today (``editorial.source_role``): bundles
    from before 2026-10-27 carry none, and the rubrics asked are today's too.
    """
    row = {name: article[name] for name in ROW_FIELDS if article.get(name) not in (None, "")}
    row["url"] = str(article["url"]).strip()
    row["source_role"] = editorial.source_role(str(article.get("source") or ""), roles)
    if raw is None:
        row["summary"] = str(article.get("summary") or "").strip()
        row["evidence_from"] = "bundle"
        return row
    item = enrich.enrich_items([dict(raw)])[0]
    for name in ("summary", "content_excerpt"):
        text = str(item.get(name) or "").strip()
        if text:
            row[name] = text[:clip]
    for name in CARRIED_FIELDS:
        if item.get(name):
            row[name] = item[name]
    if "type" not in row and item.get("type"):
        row["type"] = item["type"]
    row["evidence_from"] = "raw"
    return row


@dataclass(frozen=True)
class Trial:
    dir: Path

    @property
    def name(self) -> str:
        return self.dir.name

    @property
    def rows_path(self) -> Path:
        return self.dir / "rows.json"

    @property
    def answers_path(self) -> Path:
        return self.dir / "answers.json"

    @property
    def report_path(self) -> Path:
        return self.dir / "report.md"

    @property
    def cache_dir(self) -> Path:
        return self.dir / "cache"

    @property
    def evidence_path(self) -> Path:
        return self.cache_dir / "evidence.json"

    @property
    def traction_path(self) -> Path:
        return self.dir / "traction.json"

    @property
    def log_path(self) -> Path:
        return self.cache_dir / "answers.jsonl"

    def responses_dir(self, provider: str) -> Path:
        return self.cache_dir / f"responses-{provider}"

    def load_rows(self) -> dict[str, Any]:
        if self.rows_path.exists():
            return json.loads(self.rows_path.read_text(encoding="utf-8"))
        return {"name": self.name, "updated_at": None, "bundles": {}, "rows": {}}

    def save_rows(self, state: dict[str, Any]) -> None:
        state = {**state, "bundles": dict(sorted(state["bundles"].items())), "rows": dict(sorted(state["rows"].items()))}
        before = self.load_rows()
        if (before["bundles"], before["rows"]) != (state["bundles"], state["rows"]):
            _write_json(self.rows_path, {**state, "updated_at": _now()})

    def load_evidence(self) -> dict[str, dict[str, Any]]:
        return json.loads(self.evidence_path.read_text(encoding="utf-8")) if self.evidence_path.exists() else {}

    def save_evidence(self, evidence: dict[str, dict[str, Any]]) -> None:
        _write_json(self.evidence_path, evidence)

    def load_traction(self) -> dict[str, Any]:
        if self.traction_path.exists():
            return json.loads(self.traction_path.read_text(encoding="utf-8"))
        return {"checked_at": None, "rows": {}, "errors": {}}

    def save_traction(self, state: dict[str, Any]) -> None:
        _write_json(self.traction_path, {
            "checked_at": _now(),
            "rows": {key: dict(sorted(fields.items())) for key, fields in sorted(state["rows"].items())},
            "errors": {key: dict(sorted(fields.items())) for key, fields in sorted(state["errors"].items())},
        })

    def load_log(self) -> dict[tuple[str, str, str], dict[str, Any]]:
        """The latest record per (row, set, rubric). An answer is never replaced by a later error."""
        out: dict[tuple[str, str, str], dict[str, Any]] = {}
        if not self.log_path.exists():
            return out
        for line in self.log_path.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:  # a line a crash cut short
                continue
            key = (record["key"], record["set"], record["rubric"])
            if record.get("answer") is not None or (out.get(key) or {}).get("answer") is None:
                out[key] = record
        return out

    def append_log(self, record: dict[str, Any]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    os.replace(tmp, path)


@dataclass(frozen=True)
class Selection:
    bundles: list[Bundle]
    new_rows: int
    new_from_raw: int
    total_rows: int


def select(trial: Trial, desk: str, *, last: int = 0, since: str | None = None, until: str | None = None,
           reset: bool = False, repo: Path = ROOT) -> Selection:
    """Merge the rows of the picked bundles into the trial's rows.json, one row per normalized URL."""
    picked = pick_bundles(list_bundles(desk, repo), last, since, until)
    state = {"name": trial.name, "updated_at": None, "bundles": {}, "rows": {}} if reset else trial.load_rows()
    seen: list[tuple[str, dict[str, Any]]] = []
    for bundle in picked:
        rows = bundle_rows(desk, read_bundle(bundle, repo))
        state["bundles"][bundle.label] = {
            "ref": bundle.ref or "worktree",
            "date": bundle.date,
            "path": bundle.path,
            "rows": len({judged_pool.normalize_url(row["url"]) for row in rows}),
        }
        seen += [(bundle.label, row) for row in rows]
    fresh = {judged_pool.normalize_url(row["url"]): str(row.get("published") or "") for _label, row in seen}
    fresh = {key: published for key, published in fresh.items() if key not in state["rows"]}
    raw = raw_items(fresh, raw_days(picked), repo)
    clip = int((judge.load_judge_config().get("openrouter") or {}).get("state_chars") or 6000)
    roles = editorial.load_config()
    for label, article in seen:
        key = judged_pool.normalize_url(article["url"])
        row = state["rows"].get(key) or make_row(article, raw.get(key), clip, roles)
        row["bundles"] = sorted({*row.get("bundles", []), label})
        state["rows"][key] = row
    trial.save_rows(state)
    return Selection(picked, len(fresh), sum(1 for key in fresh if key in raw), len(state["rows"]))


@dataclass(frozen=True)
class QuestionSet:
    name: str
    cfg: dict[str, Any]  # the request config handed to provider.score
    label: str  # the rubric named in answers.json
    parse: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]  # (client result, item) -> answer block

    def rubric(self, item: dict[str, Any]) -> str:
        """Cache key part: the version and a hash of the wording the item is asked."""
        cfg = judge.rubric_config(item, self.cfg)
        return f"{cfg.get('version')}:{judgment_store.prompt_fingerprint(cfg)}"

    def payload(self, item: dict[str, Any]) -> dict[str, Any]:
        return judge.build_systemone_payload(item, self.cfg)


def _with_cache(cfg: dict[str, Any], responses: Path) -> dict[str, Any]:
    """``cfg`` with the client's response cache in the trial. The cache directory is in neither
    the payload nor the prompt fingerprint, so the request is unchanged."""
    out = copy.deepcopy(cfg)
    out.setdefault("openrouter", {})["cache_dir"] = str(responses)
    return out


def gate_set(judge_cfg: dict[str, Any], responses: Path) -> QuestionSet:
    cfg = _with_cache(judge_cfg, responses)
    overlays = [f"{kind}:{spec.get('version')}" for kind, spec in (cfg.get("rubrics") or {}).items() if isinstance(spec, dict)]

    def parse(result: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
        ranking = judge.rubric_config(item, cfg).get("ranking") or {}
        score = float(result["score"])
        category = (result.get("choices") or {}).get("category")
        return {
            "score": round(score, 4),
            "verdict": judge.judge_verdict(score, float(ranking.get("drop_below", 0.15)), float(ranking.get("keep_at", 0.5))),
            "category": category.get("choice") if isinstance(category, dict) else None,
        }

    return QuestionSet("gate", cfg, ";".join([str(cfg.get("version"))] + overlays), parse)


def reader_set(reader_request: dict[str, Any], reader_cfg: dict[str, Any], responses: Path) -> QuestionSet:
    version = str(reader_cfg["version"])

    def parse(result: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
        labels = reader_rank.labels_from_answers(result.get("signals"), result.get("choices"), reader_cfg)
        if labels is None:
            raise ValueError("reader answers outside the label words")
        return {**labels, "rubric": version}

    return QuestionSet("reader", _with_cache(reader_request, responses), version, parse)


def load_fit_config(path: Path = FIT_CONFIG) -> dict[str, Any]:
    cfg = desk_fit.load_config(path)
    unknown = sorted(set(cfg["questions"]) - set(DESKS))
    if unknown:
        raise ValueError(f"{path}: {', '.join(unknown)} is not a desk")
    return cfg


def fit_set(judge_cfg: dict[str, Any], reader_cfg: dict[str, Any], fit_cfg: dict[str, Any], responses: Path) -> QuestionSet:
    """The production desk-fit request (``desk_fit.request_config``) with the trial's questions."""

    def parse(result: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
        answers = desk_fit.from_signals(result.get("signals"), fit_cfg)
        if answers is None:
            raise ValueError(f"no desk_fit answer for every desk in {', '.join(fit_cfg['questions'])}")
        return answers

    cfg = desk_fit.request_config(judge_cfg, reader_cfg, fit_cfg)
    return QuestionSet("desk_fit", _with_cache(cfg, responses), str(fit_cfg["version"]), parse)


def question_sets(names: Iterable[str], responses: Path, fit_path: Path = FIT_CONFIG) -> list[QuestionSet]:
    wanted = set(names)
    judge_cfg = judge.load_judge_config()
    reader_cfg = reader_rank.load_config()
    out = []
    if "gate" in wanted:
        out.append(gate_set(judge_cfg, responses))
    if "reader" in wanted:
        out.append(reader_set(reader_labels.request_config(judge_cfg, reader_cfg), reader_cfg, responses))
    if "desk_fit" in wanted:
        out.append(fit_set(judge_cfg, reader_cfg, load_fit_config(fit_path), responses))
    return out


def judge_item(row: dict[str, Any], evidence: dict[str, Any] | None) -> dict[str, Any]:
    """The item the gate would score: the row, with the fetched page text as its excerpt."""
    item = {name: value for name, value in row.items() if name not in PROVENANCE}
    text = (evidence or {}).get("content_excerpt")
    if text:
        item["content_excerpt"] = text
    return item


def evidence_record(row: dict[str, Any], texts: dict[str, str], judge_cfg: dict[str, Any]) -> dict[str, Any]:
    text = texts.get(str(row.get("url") or "").split("#")[0].strip())
    item = judge_item(row, {"content_excerpt": text})
    return {
        "content_excerpt": text or None,
        "evidence_chars": judgment_store.evidence_chars(item),
        "sufficient": editorial_judge.has_sufficient_evidence(item, judge_cfg),
    }


FetchMap = Callable[..., dict[str, str]]


def gather_evidence(trial: Trial, rows: dict[str, dict[str, Any]], judge_cfg: dict[str, Any],
                    fetch_map: FetchMap = content_fetch.build_paragraph_map, batch: int = FETCH_BATCH) -> dict[str, dict[str, Any]]:
    """Fetch page text for rows that have no evidence record yet, as the gate does, and save after each batch.

    The gate fetches for every item that is not its own whole text, with the
    settings in config/judge.yaml ``content_fetch``; ``build_paragraph_map``
    decides per item whether a fetch is worth it (arXiv papers, releases and
    search results are not fetched) and keeps its own cache of fetched pages. The
    batches stay well inside its time budget, so no row is cut off unasked.
    """
    evidence = trial.load_evidence()
    settings = judge_cfg.get("content_fetch") or {}
    todo = [key for key in rows if key not in evidence]
    for start in range(0, len(todo), batch):
        keys = todo[start : start + batch]
        to_fetch = [judge_item(rows[key], None) for key in keys if not rows[key].get("evidence_complete")]
        texts: dict[str, str] = {}
        if settings.get("enabled", True) and to_fetch:
            with contextlib.redirect_stdout(io.StringIO()):  # one stats line per source per batch
                texts = fetch_map(
                    to_fetch,
                    top_n=len(to_fetch),
                    max_chars=int(settings.get("max_chars", 2500) or 2500),
                    timeout=int(settings.get("timeout_seconds", 8) or 8),
                    workers=int(settings.get("workers", 8) or 8),
                    time_budget_seconds=int(settings.get("time_budget_seconds", 120) or 120),
                )
        for key in keys:
            evidence[key] = evidence_record(rows[key], texts, judge_cfg)
        trial.save_evidence(evidence)
        print(f"desk_trial_evidence done={min(start + batch, len(todo))}/{len(todo)} fetched={len(texts)}", flush=True)
    return evidence


def offline_evidence(saved: dict[str, dict[str, Any]], rows: dict[str, dict[str, Any]], judge_cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The saved evidence, and each other row's own text with no fetch (``--no-fetch``; never saved).
    A page fetch never shortens a row's evidence, so this is also the least a fetch can leave."""
    return {key: saved.get(key) or evidence_record(row, {}, judge_cfg) for key, row in rows.items()}


HN_FIELDS = ("hn_points", "hn_comments")
GH_GRAPHQL_BATCH = 100
TRACTION_SAVE_EVERY = 25
# Hugging Face allows 500 anonymous requests in a fixed 5-minute window and
# answers 429 with Retry-After: 60 past it; ten waits outlast the window.
RATE_LIMIT_WAITS = 10
RATE_LIMIT_DEFAULT_SECONDS = 60.0


@dataclass(frozen=True)
class Lookup:
    """One outside count the traction backfill reads for a row.

    ``key`` is what a row looks up, or None when the count does not apply to
    it. ``fetch`` reads up to ``batch`` keys in one request and returns
    ``fields`` for each key it read, a count or None for a read of nothing
    known. A key it leaves out, or a raise, is an error on each of the key's
    rows, read again on the next run. Requests start ``spacing`` seconds apart.
    """

    fields: tuple[str, ...]
    key: Callable[[dict[str, Any]], str | None]
    fetch: Callable[[list[str]], dict[str, dict[str, Any]]]
    batch: int = 1
    spacing: float = 0.0


def signal_lookup(signal: traction.Signal) -> Lookup:
    return Lookup(
        (signal.field,),
        lambda row: signal.key(str(row.get("url") or "")),
        lambda keys: {key: {signal.field: value} for key, value in signal.fetch(keys).items()},
        signal.batch,
        signal.spacing_seconds,
    )


def gh_graphql_stars(repos: list[str], run: Callable[..., Any] = subprocess.run) -> dict[str, int | None]:
    """Stars of up to 100 ``owner/repo`` names in one ``gh api graphql`` query, None for a name
    GitHub does not resolve. Unauthenticated REST allows 60 requests an hour."""
    query = " ".join(
        f"r{i}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{ stargazerCount }}"
        for i, (owner, name) in enumerate(repo.split("/", 1) for repo in repos)
    )
    proc = run(["gh", "api", "graphql", "-f", f"query={{ {query} }}"], capture_output=True, text=True, timeout=120)
    try:
        answer = json.loads(proc.stdout)
    except ValueError:
        answer = None
    data = answer.get("data") if isinstance(answer, dict) else None
    if not isinstance(data, dict):  # gh also exits 1 on a partial answer, so only a missing answer fails
        raise RuntimeError(" ".join(str(proc.stderr).split())[:200] or f"gh exited {proc.returncode}")
    unresolved = {str(error["path"][0]) for error in answer.get("errors") or [] if error.get("type") == "NOT_FOUND" and error.get("path")}
    out: dict[str, int | None] = {}
    for i, repo in enumerate(repos):
        node = data.get(f"r{i}")
        if isinstance(node, dict) and isinstance(node.get("stargazerCount"), int):
            out[repo] = node["stargazerCount"]
        elif f"r{i}" in unresolved:
            out[repo] = None
    return out


def fetch_hn_counts(ids: list[str]) -> dict[str, dict[str, int | None]]:
    out = {}
    for item_id in ids:
        counts = hn_signal.story_counts(hn_signal.fetch_item(item_id)) or {}
        out[item_id] = {"hn_points": counts.get("points"), "hn_comments": counts.get("comments")}
    return out


def hn_item_ids(rows: dict[str, dict[str, Any]], repo: Path = ROOT) -> dict[str, str | None]:
    """The Hacker News item each row Hacker News carried, keyed by row.

    A row from the Hacker News source is the story it was collected as. Any
    other row takes the collected submission of the same URL, as
    ``traction.card_traction`` joins them. The id is in the raw item's
    comments link, which the row's enriched text no longer holds. A row from
    the Hacker News source whose id is not found maps to None.
    """
    ids = {key: hn_signal.hn_id(row) for key, row in rows.items() if row.get("source") == hn_signal.SOURCE}
    wanted = {key: str(row.get("published") or "") for key, row in rows.items() if not ids.get(key)}
    days = sorted({day for published in wanted.values() for day in _days_around(published)})
    for key, item in raw_items(wanted, days, repo, source=hn_signal.SOURCE).items():
        if item_id := hn_signal.hn_id(item):
            ids[key] = item_id
    return ids


def traction_lookups(hn_ids: dict[str, str | None], github_stars: Callable[[list[str]], dict[str, int | None]] | None = None) -> tuple[Lookup, ...]:
    """The production signals, then Hacker News. ``github_stars`` replaces the one-repository REST read."""
    lookups = {signal.field: signal_lookup(signal) for signal in traction.SIGNALS}
    if github_stars is not None:
        lookups["github_stars"] = Lookup(
            ("github_stars",),
            lookups["github_stars"].key,
            lambda repos: {repo: {"github_stars": stars} for repo, stars in github_stars(repos).items()},
            GH_GRAPHQL_BATCH,
        )
    hn = Lookup(HN_FIELDS, lambda row: hn_ids.get(judged_pool.normalize_url(row.get("url"))), fetch_hn_counts)
    return (*lookups.values(), hn)


def _read(lookup: Lookup, keys: list[str], sleep: Callable[[float], None]) -> tuple[dict[str, dict[str, Any]], str]:
    """The lookup's answer for ``keys`` and the error for a key it leaves out. A rate limit
    (HTTP 429) is waited out as its Retry-After asks, then the same request is sent again."""
    waits = 0
    while True:
        try:
            return lookup.fetch(keys), "not in the answer"
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or waits == RATE_LIMIT_WAITS:
                return {}, _error_text(exc)
            waits += 1
            retry_after = str((exc.headers or {}).get("Retry-After") or "")
            seconds = float(retry_after) if retry_after.isdigit() else RATE_LIMIT_DEFAULT_SECONDS
            print(f"desk_trial_traction rate_limited fields={','.join(lookup.fields)} wait={seconds:g}", flush=True)
            sleep(seconds)
        except Exception as exc:  # one failed request must not stop the rest
            return {}, _error_text(exc)


def _record(state: dict[str, Any], row_key: str, fields: tuple[str, ...], read: dict[str, Any] | None, failure: str) -> None:
    errors = state["errors"]
    if read is None:
        errors.setdefault(row_key, {}).update(dict.fromkeys(fields, failure))
        return
    state["rows"].setdefault(row_key, {}).update({field: read.get(field) for field in fields})
    left = {field: text for field, text in errors.get(row_key, {}).items() if field not in fields}
    if left:
        errors[row_key] = left
    else:
        errors.pop(row_key, None)


def backfill_traction(
    rows: dict[str, dict[str, Any]],
    state: dict[str, Any],
    lookups: Iterable[Lookup],
    save: Callable[[dict[str, Any]], None],
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Read every count a row has no read of into ``state`` (``{"rows", "errors"}``), saving as it goes.

    One key is read once for all the rows that share it. A read clears the
    field's error; a failure leaves the field unread, so the next run reads it.
    """
    for lookup in lookups:
        due: dict[str, list[str]] = {}
        for row_key, row in rows.items():
            if all(field in state["rows"].get(row_key, {}) for field in lookup.fields):
                continue
            key = lookup.key(row)
            if key:
                due.setdefault(key, []).append(row_key)
        keys = list(due)
        requests = range(0, len(keys), max(1, lookup.batch))
        print(f"desk_trial_traction fields={','.join(lookup.fields)} keys={len(keys)} requests={len(requests)}", flush=True)
        started: float | None = None
        for done, start in enumerate(requests, 1):
            batch = keys[start : start + max(1, lookup.batch)]
            if started is not None:
                wait = lookup.spacing - (clock() - started)
                if wait > 0:
                    sleep(wait)
            started = clock()
            values, failure = _read(lookup, batch, sleep)
            for key in batch:
                for row_key in due[key]:
                    _record(state, row_key, lookup.fields, values.get(key), failure)
            if done % TRACTION_SAVE_EVERY == 0:
                save(state)
                print(f"desk_trial_traction fields={','.join(lookup.fields)} done={done}/{len(requests)} "
                      f"errors={sum(1 for e in state['errors'].values() if lookup.fields[0] in e)}", flush=True)
        save(state)


def traction_coverage(rows: dict[str, dict[str, Any]], state: dict[str, Any], lookups: Iterable[Lookup],
                      hn_ids: dict[str, str | None], reader_cfg: dict[str, Any]) -> list[str]:
    """One line per field (rows it applies to, read, with a count, errors), then the rows past each vouch threshold."""
    lines = []
    for lookup in lookups:
        keyed = [key for key, row in rows.items() if lookup.key(row)]
        for field in lookup.fields:
            read = [key for key in keyed if field in state["rows"].get(key, {})]
            lines.append(
                f"desk_trial_traction_coverage field={field} applicable={len(keyed)} read={len(read)} "
                f"with_value={sum(1 for key in read if state['rows'][key][field] is not None)} "
                f"errors={sum(1 for key in keyed if field in state['errors'].get(key, {}))}"
            )
    lines.append(f"desk_trial_traction_coverage hn_rows_without_id={sum(1 for key in rows if key in hn_ids and not hn_ids[key])}")
    vouch = reader_cfg["score"]["vouch"]
    found = {key: state["rows"].get(key, {}) for key in rows}
    open_route = [key for key, row in rows.items() if reader_rank.needs_vouch(row, reader_cfg)]
    for signal, threshold in vouch["signals"].items():
        past = {key for key, counts in found.items() if reader_rank.traction_vouches({signal: counts.get(signal)}, reader_cfg)}
        lines.append(f"desk_trial_traction_vouch signal={signal} threshold={threshold} rows={len(past)} "
                     f"open_route_rows={len(past.intersection(open_route))}")
    vouched = [key for key in open_route if reader_rank.traction_vouches(found[key], reader_cfg)]
    lines.append(f"desk_trial_traction_vouch any_signal open_route_rows={len(open_route)} vouched={len(vouched)} "
                 f"rows={sum(1 for counts in found.values() if reader_rank.traction_vouches(counts, reader_cfg))}")
    return lines


def request_usd(payload: dict[str, Any]) -> float:
    return len(json.dumps(payload, ensure_ascii=False)) / CHARS_PER_TOKEN * USD_PER_INPUT_TOKEN


def sample_order(keys: Iterable[str]) -> list[str]:
    # A hash order, so a --limit or a budget stop leaves a sample spread over
    # every source rather than the first hosts in alphabetical order.
    return sorted(keys, key=lambda key: hashlib.sha256(key.encode("utf-8")).hexdigest())


@dataclass(frozen=True)
class Task:
    key: str
    qset: QuestionSet
    item: dict[str, Any]
    rubric: str
    usd: float  # estimated cost of one attempt


def plan(rows: dict[str, dict[str, Any]], sets: list[QuestionSet], evidence: dict[str, dict[str, Any]],
         log: dict[tuple[str, str, str], dict[str, Any]], pad_chars: int = 0) -> tuple[list[Task], int]:
    """The requests still to make, row by row, and the number of rows under the evidence floor.

    A row with no evidence record yet is counted as asked, with its excerpt
    padded to ``pad_chars`` (the most a page fetch can add), so the estimate is
    an upper bound until ``evidence`` has run.
    """
    tasks: list[Task] = []
    thin = 0
    for key in sample_order(rows):
        record = evidence.get(key)
        if record is not None and not record["sufficient"]:
            thin += 1
            continue
        item = judge_item(rows[key], record)
        sized = item
        if record is None and not item.get("evidence_complete"):
            own = str(item.get("content_excerpt") or item.get("summary") or "")
            if len(own) < pad_chars:
                sized = {**item, "content_excerpt": own.ljust(pad_chars, "x")}
        for qset in sets:
            rubric = qset.rubric(item)
            if (log.get((key, qset.name, rubric)) or {}).get("answer") is None:
                tasks.append(Task(key, qset, item, rubric, request_usd(qset.payload(sized))))
    return tasks, thin


def estimate_lines(rows: dict[str, dict[str, Any]], sets: list[QuestionSet], evidence: dict[str, dict[str, Any]],
                   log: dict[tuple[str, str, str], dict[str, Any]], judge_cfg: dict[str, Any]) -> list[str]:
    """Request counts and cost per set, as low..high while some rows have no evidence record.

    Low asks each such row on its own text (rows under the floor are not
    asked); high asks every one of them with an excerpt of the most a page
    fetch can add. After ``evidence`` both are the same.
    """
    pad = int((judge_cfg.get("content_fetch") or {}).get("max_chars", 2500) or 2500)
    high, _ = plan(rows, sets, evidence, log, pad)
    low, thin = plan(rows, sets, offline_evidence(evidence, rows, judge_cfg), log)
    pending = sum(1 for key in rows if key not in evidence)
    lines = [
        f"desk_trial_estimate rows={len(rows)} evidence_known={len(rows) - pending} pending_evidence={pending} "
        f"under_evidence_floor={thin}{' (on own text)' if pending else ''}"
    ]

    def span(low_value: float, high_value: float, digits: int) -> str:
        shown = f"{low_value:.{digits}f}"
        return shown if f"{high_value:.{digits}f}" == shown else f"{shown}..{high_value:.{digits}f}"

    for qset in sets:
        mine_low = [task for task in low if task.qset.name == qset.name]
        mine_high = [task for task in high if task.qset.name == qset.name]
        usd_low, usd_high = sum(t.usd for t in mine_low), sum(t.usd for t in mine_high)
        recorded = RECORDED_USD_PER_REQUEST.get(qset.name)
        cross = (f" recorded_rate_usd={span(recorded[0] * len(mine_low), recorded[0] * len(mine_high), 4)} ({recorded[1]})"
                 if recorded else " recorded_rate_usd=none")
        lines.append(f"set={qset.name} rubric={qset.label} requests={span(len(mine_low), len(mine_high), 0)} "
                     f"estimated_usd={span(usd_low, usd_high, 4)}{cross}")
    lines.append(f"total requests={span(len(low), len(high), 0)} "
                 f"estimated_usd={span(sum(t.usd for t in low), sum(t.usd for t in high), 4)}")
    lines.append(
        "Estimate, not a quote: payload JSON characters / 3.5 a token x $0.042 per million input tokens "
        "(Jev 1.14 on OpenRouter, calibrated on the 2026-12-05 reader trial)."
        + (f" {pending} rows have no evidence record yet: low asks them on their own text, high with a "
           f"{pad}-character page excerpt each. Run `evidence` for one number." if pending else "")
    )
    return lines


@dataclass(frozen=True)
class Outcome:
    answer: dict[str, Any] | None
    error: str | None
    usd: float  # charged to the budget: the reported cost, plus the estimate for each failed attempt
    cached: bool
    signals: dict[str, Any]
    choices: dict[str, Any]


def _error_text(exc: Exception) -> str:
    return " ".join(f"{type(exc).__name__}: {exc}".split())[:240]


def ask(provider: Any, task: Task, retries: int, backoff: float) -> Outcome:
    failures = 0
    while True:
        try:
            result = provider.score(task.item, task.qset.cfg)
            answer = task.qset.parse(result, task.item)
        except Exception as exc:  # recorded on the row; a failed row is asked again on the next run
            failures += 1
            if failures > retries:
                return Outcome(None, _error_text(exc), failures * task.usd, False, {}, {})
            time.sleep(backoff * 2 ** (failures - 1))
            continue
        cached = bool(result.get("cached"))
        reported = ((result.get("raw") or {}).get("usage") or {}).get("cost")
        cost = 0.0 if cached else float(reported) if isinstance(reported, (int, float)) else task.usd
        return Outcome(answer, None, cost + failures * task.usd, cached, result.get("signals") or {}, result.get("choices") or {})


@dataclass
class Budget:
    limit: float
    spent: float = 0.0
    reserved: float = 0.0

    def reserve(self, usd: float) -> bool:
        if self.spent + self.reserved + usd > self.limit:
            return False
        self.reserved += usd
        return True

    def settle(self, reserved: float, cost: float) -> None:
        self.reserved -= reserved
        self.spent += cost


@dataclass
class RunResult:
    asked: int = 0
    answered: int = 0
    errors: int = 0
    usd: float = 0.0
    budget_stop: bool = False
    unasked: int = 0


ProviderFactory = Callable[[dict[str, Any]], Any]


def run_trial(trial: Trial, sets: list[QuestionSet], rows: dict[str, dict[str, Any]], evidence: dict[str, dict[str, Any]],
              *, max_usd: float, provider_factory: ProviderFactory, workers: int = 8, retries: int = 2,
              backoff: float = 2.0) -> RunResult:
    """Ask every unanswered (row, set) once, at most ``workers`` at a time, and log each outcome as it lands.

    A request is sent only while the cost already spent, plus the worst case
    of the requests in flight, plus its own worst case (every attempt at its
    estimate) stays within ``max_usd``.
    """
    providers = {qset.name: provider_factory(qset.cfg) for qset in sets}
    if not all(provider.configured() for provider in providers.values()):
        raise SystemExit("OPENROUTER_API_KEY is not set")
    tasks, _thin = plan(rows, sets, evidence, trial.load_log())
    budget = Budget(max_usd)
    result = RunResult()

    def settle(future: Future, task: Task) -> None:
        outcome: Outcome = future.result()
        budget.settle(task.usd * (1 + retries), outcome.usd)
        result.asked += 1
        result.answered += outcome.answer is not None
        result.errors += outcome.error is not None
        provider = providers[task.qset.name]
        trial.append_log({
            "key": task.key, "set": task.qset.name, "rubric": task.rubric, "answer": outcome.answer,
            "error": outcome.error, "usd": round(outcome.usd, 8), "cached": outcome.cached,
            "provider": provider.name, "model": provider.model, "signals": outcome.signals,
            "choices": outcome.choices, "at": _now(),
        })
        if result.asked % PROGRESS_EVERY == 0:
            print(f"desk_trial_progress asked={result.asked}/{len(tasks)} errors={result.errors} usd={budget.spent:.4f}", flush=True)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        inflight: dict[Future, Task] = {}
        for index, task in enumerate(tasks):
            if not budget.reserve(task.usd * (1 + retries)):
                result.budget_stop = True
                result.unasked = len(tasks) - index
                break
            inflight[pool.submit(ask, providers[task.qset.name], task, retries, backoff)] = task
            if len(inflight) >= max(1, workers):
                done, _pending = wait(inflight, return_when=FIRST_COMPLETED)
                for future in done:
                    settle(future, inflight.pop(future))
        for future in list(inflight):
            settle(future, inflight.pop(future))
    result.usd = budget.spent
    return result


def build_answers(trial: Trial, rows: dict[str, dict[str, Any]], evidence: dict[str, dict[str, Any]],
                  sets: list[QuestionSet], log: dict[tuple[str, str, str], dict[str, Any]]) -> dict[str, Any]:
    """The shared answers format (the replay harness reads it). A null block means not asked or not answered."""
    created = None
    if trial.answers_path.exists():
        created = json.loads(trial.answers_path.read_text(encoding="utf-8")).get("created_at")
    out_rows: dict[str, Any] = {}
    for key in sorted(rows):
        record = evidence.get(key)
        item = judge_item(rows[key], record)
        entry: dict[str, Any] = {name: None for name in SETS}
        errors = ["insufficient_evidence"] if record is not None and not record["sufficient"] else []
        for qset in sets:
            logged = log.get((key, qset.name, qset.rubric(item))) or {}
            if logged.get("answer") is not None:
                entry[qset.name] = logged["answer"]
            elif logged.get("error"):
                errors.append(f"{qset.name}: {logged['error']}")
        entry["evidence_chars"] = int(record["evidence_chars"]) if record is not None else judgment_store.evidence_chars(item)
        entry["error"] = "; ".join(errors) or None
        out_rows[key] = entry
    labels = {qset.name: qset.label for qset in sets}
    return {
        "name": trial.name,
        "created_at": created or _now(),
        "rubrics": {name: labels.get(name) for name in SETS},
        "rows": out_rows,
    }


def _spread(values: list[float]) -> str:
    if len(values) < 10:
        return f"{len(values)} answers" if values else "no answers"
    deciles = statistics.quantiles(values, n=10)
    return f"p10 {deciles[0]:.2f}, median {statistics.median(values):.2f}, p90 {deciles[-1]:.2f}"


def _counts(counter: Counter) -> str:
    return ", ".join(f"{word} {count}" for word, count in counter.most_common()) or "none"


def render_report(answers: dict[str, Any], state: dict[str, Any], evidence: dict[str, dict[str, Any]],
                  log: dict[tuple[str, str, str], dict[str, Any]]) -> str:
    rows = answers["rows"]
    rubrics = answers["rubrics"]
    records = [record for (key, _name, _rubric), record in log.items() if key in rows]
    providers = sorted({str(record.get("provider")) for record in records})
    models = sorted({str(record.get("model")) for record in records if record.get("model")})
    lines = [f"# Jev desk trial: {answers['name']}", ""]
    if providers and providers != ["openrouter"]:
        lines += [f"**Synthetic answers ({', '.join(providers)} provider): not a measurement.**", ""]
    lines += [
        f"Model {', '.join(f'`{m}`' for m in models) or 'none yet'}. Rubrics: gate `{rubrics['gate']}`, "
        f"reader `{rubrics['reader']}`, desk_fit `{rubrics['desk_fit']}`. {len(rows)} rows from "
        f"{len(state['bundles'])} bundles.",
        "",
        "| Desk | Bundles | Rows |",
        "|---|---|---|",
    ]
    for desk in DESKS:
        bundles = [label for label in state["bundles"] if label.startswith(desk + "/")]
        if bundles:
            count = sum(1 for row in state["rows"].values() if any(b.startswith(desk + "/") for b in row["bundles"]))
            lines.append(f"| {desk} | {len(bundles)} | {count} |")
    thin = sum(1 for key in rows if (evidence.get(key) or {}).get("sufficient") is False)
    fetched = sum(1 for key in rows if (evidence.get(key) or {}).get("content_excerpt"))
    from_raw = sum(1 for row in state["rows"].values() if row.get("evidence_from") == "raw")
    lines += [
        "",
        f"Evidence: {from_raw} rows read from the collected raw item, {len(rows) - from_raw} from the bundle's "
        f"shortened summary; {fetched} with fetched page text; {thin} under the gate's evidence floor (not asked); "
        f"{sum(1 for key in rows if key not in evidence)} with no evidence record.",
        "",
        "| Set | Answered | Errors |",
        "|---|---|---|",
    ]
    for name in SETS:
        answered = sum(1 for entry in rows.values() if entry[name] is not None)
        failed = sum(1 for entry in rows.values() if entry[name] is None and f"{name}: " in (entry["error"] or ""))
        lines.append(f"| {name} | {answered} | {failed} |")
    gate = [entry["gate"] for entry in rows.values() if entry["gate"]]
    reader = [entry["reader"] for entry in rows.values() if entry["reader"]]
    fit = [entry["desk_fit"] for entry in rows.values() if entry["desk_fit"]]
    lines += [
        "",
        "## Gate",
        "",
        f"Verdicts: {_counts(Counter(g['verdict'] for g in gate))}.",
        f"Categories: {_counts(Counter(g['category'] or 'none' for g in gate))}.",
        f"Score: {_spread([g['score'] for g in gate])}.",
        "",
        "## Reader",
        "",
        f"Job: {_counts(Counter(r['job'] for r in reader))}.",
        f"Distance: {_counts(Counter(r['distance'] for r in reader))}.",
        f"Measured: {_spread([r['measured'] for r in reader])}. Actionable: {_spread([r['actionable'] for r in reader])}.",
        "",
        "## Desk fit",
        "",
    ]
    questions = sorted({desk for answer in fit for desk in answer})
    if questions:
        lines += ["| Rows from | Rows | " + " | ".join(f"{q} median" for q in questions) + " |",
                  "|---|---|" + "---|" * len(questions)]
        groups = [("all rows", list(rows))] + [
            (desk, [key for key in rows if any(b.startswith(desk + "/") for b in state["rows"][key]["bundles"])])
            for desk in DESKS
        ]
        for label, keys in groups:
            answered = [rows[key]["desk_fit"] for key in keys if rows[key]["desk_fit"]]
            if answered:
                medians = [f"{statistics.median(a[q] for a in answered):.2f}" for q in questions]
                lines.append(f"| {label} | {len(answered)} | " + " | ".join(medians) + " |")
        lines.append("")
        lines += [f"- `{q}`: {_spread([a[q] for a in fit])}; {sum(a[q] >= 0.5 for a in fit)} of {len(fit)} at 0.5 or more." for q in questions]
    else:
        lines.append("No answers.")
    errors = Counter(
        part.split(": ", 1)[-1][:120] for entry in rows.values() for part in (entry["error"] or "").split("; ")
        if part and part != "insufficient_evidence"
    )
    paid = [record for record in records if not record.get("cached")]
    lines += [
        "",
        "## Errors",
        "",
        *([f"- {count} x {message}" for message, count in errors.most_common(8)] or ["None."]),
        "",
        "## Spend",
        "",
        f"{len(paid)} requests recorded in the local cache, ${sum(float(r.get('usd') or 0) for r in paid):.4f} "
        "(the cost the API reported, or the estimate where it reported none or the request failed).",
        "",
    ]
    return "\n".join(lines)


def write_outputs(trial: Trial, rows: dict[str, dict[str, Any]], evidence: dict[str, dict[str, Any]]) -> dict[str, Any]:
    log = trial.load_log()
    sets = question_sets(SETS, trial.responses_dir("report"))
    answers = build_answers(trial, rows, evidence, sets, log)
    _write_json(trial.answers_path, answers)
    trial.report_path.write_text(render_report(answers, trial.load_rows(), evidence, log), encoding="utf-8")
    return answers


class FixtureProvider(judge.OpenRouterSystemOneProvider):
    """The production client with its HTTP call replaced by deterministic synthetic answers."""

    name = "fixture"

    def configured(self) -> bool:
        return True

    def _post(self, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
        return fixture_response(payload), 0


def fixture_response(payload: dict[str, Any]) -> dict[str, Any]:
    """A System One response: each answer a hash of the question id and the state, the cost the estimate."""
    answers: dict[str, Any] = {}
    for question_id, question in payload["questions"].items():
        digest = hashlib.sha256(f"{question_id}\n{payload['state']}".encode("utf-8")).digest()
        p = round(int.from_bytes(digest[:4], "big") / 0xFFFFFFFF, 4)
        options = list(question.get("criteria") or {})
        if question.get("type") == "choice" and options:
            choice = options[int.from_bytes(digest[4:8], "big") % len(options)]
            answers[question_id] = {"type": "choice", "choice": choice, "confidence": p, "probabilities": {choice: p}}
        else:
            answers[question_id] = {"type": "noul", "noul": p}
    tokens = len(json.dumps(payload, ensure_ascii=False)) / CHARS_PER_TOKEN
    return {"answers": answers, "usage": {"input_tokens": round(tokens), "output_tokens": 0, "cost": tokens * USD_PER_INPUT_TOKEN}}


PROVIDERS: dict[str, ProviderFactory] = {"openrouter": judge.OpenRouterSystemOneProvider, "fixture": FixtureProvider}


def filtered_rows(trial: Trial, desk: str | None, limit: int) -> dict[str, dict[str, Any]]:
    rows = trial.load_rows()["rows"]
    if desk:
        rows = {key: row for key, row in rows.items() if any(b.startswith(desk + "/") for b in row["bundles"])}
    keys = sample_order(rows)[:limit] if limit > 0 else list(rows)
    return {key: rows[key] for key in keys}


def _sets_arg(value: str) -> list[str]:
    names = [name.strip() for name in value.split(",") if name.strip()]
    unknown = sorted(set(names) - set(SETS))
    if unknown or not names:
        raise argparse.ArgumentTypeError(f"--sets takes a comma list of {', '.join(SETS)}")
    return names


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def trial_args(sub: argparse.ArgumentParser, rows: bool = True) -> None:
        sub.add_argument("--name", required=True, help="trial directory under data/quality/desk_trial/")
        sub.add_argument("--root", type=Path, default=TRIAL_ROOT, help=argparse.SUPPRESS)
        if rows:
            sub.add_argument("--desk", choices=sorted(DESKS), help="only rows from this desk's bundles")
            sub.add_argument("--limit", type=int, default=0, help="only the first N rows in hash order")

    sel = commands.add_parser("select", help="merge desk bundle rows into rows.json")
    trial_args(sel, rows=False)
    sel.add_argument("--desk", required=True, choices=sorted(DESKS))
    sel.add_argument("--last", type=int, default=0, help="the N newest bundles after --since/--until (0: all)")
    sel.add_argument("--since", help="bundles read on or after this day (YYYY-MM-DD)")
    sel.add_argument("--until", help="bundles read on or before this day (YYYY-MM-DD)")
    sel.add_argument("--reset", action="store_true", help="start rows.json over instead of merging")
    trial_args(commands.add_parser("evidence", help="fetch page text and apply the evidence floor (no Jev call)"))
    est = commands.add_parser("estimate", help="print request counts and estimated cost (no call)")
    trial_args(est)
    est.add_argument("--sets", type=_sets_arg, default=list(SETS))
    run = commands.add_parser("run", help="ask Jev")
    trial_args(run)
    run.add_argument("--sets", type=_sets_arg, default=list(SETS))
    run.add_argument("--max-usd", type=float, required=True, help="stop before the running cost would pass this")
    run.add_argument("--provider", choices=sorted(PROVIDERS), default="openrouter")
    run.add_argument("--workers", type=int, default=8)
    run.add_argument("--retries", type=int, default=2, help="attempts after the first, per request")
    run.add_argument("--backoff", type=float, default=2.0, help="seconds before the first retry, doubling")
    run.add_argument("--no-fetch", action="store_true", help="fetch nothing: rows with no saved evidence are asked on their own text")
    trial_args(commands.add_parser("report", help="rewrite answers.json and report.md from the cache"), rows=False)
    trial_args(commands.add_parser("traction", help="read each row's HN points, GitHub stars, HF upvotes and venue acceptance (no Jev call)"))
    args = parser.parse_args(argv)

    if not NAME.match(args.name):
        raise SystemExit("--name takes letters, digits, '.', '_' and '-' only")
    trial = Trial(args.root / args.name)
    judge_cfg = judge.load_judge_config()

    if args.command == "select":
        picked = select(trial, args.desk, last=args.last, since=args.since, until=args.until, reset=args.reset)
        print(" ".join(bundle.label for bundle in picked.bundles) or "no bundles")
        print(f"desk_trial_select desk={args.desk} bundles={len(picked.bundles)} new_rows={picked.new_rows} "
              f"new_from_raw={picked.new_from_raw} total_rows={picked.total_rows} path={trial.rows_path}")
        return
    if args.command == "report":
        rows = trial.load_rows()["rows"]
        write_outputs(trial, rows, trial.load_evidence())
        print(trial.report_path.read_text(encoding="utf-8"))
        return

    rows = filtered_rows(trial, args.desk, args.limit)
    if args.command == "traction":
        hn_ids = hn_item_ids(rows)
        lookups = traction_lookups(hn_ids, None if traction.github_token() else gh_graphql_stars)
        backfill_traction(rows, trial.load_traction(), lookups, trial.save_traction)
        print("\n".join(traction_coverage(rows, trial.load_traction(), lookups, hn_ids, reader_rank.load_config())))
        return
    if args.command == "evidence":
        evidence = gather_evidence(trial, rows, judge_cfg)
        thin = sum(1 for key in rows if not evidence[key]["sufficient"])
        print(f"desk_trial_evidence rows={len(rows)} fetched={sum(1 for k in rows if evidence[k]['content_excerpt'])} "
              f"under_evidence_floor={thin}")
        return
    if args.command == "estimate":
        sets = question_sets(args.sets, trial.responses_dir("estimate"))
        print("\n".join(estimate_lines(rows, sets, trial.load_evidence(), trial.load_log(), judge_cfg)))
        return

    used = {str(record.get("provider")) for record in trial.load_log().values()}
    if used - {args.provider}:
        raise SystemExit(f"trial {trial.name} holds {', '.join(sorted(used))} answers; use another --name for {args.provider}")
    evidence = offline_evidence(trial.load_evidence(), rows, judge_cfg) if args.no_fetch else gather_evidence(trial, rows, judge_cfg)
    sets = question_sets(args.sets, trial.responses_dir(args.provider))
    outcome = run_trial(trial, sets, rows, evidence, max_usd=args.max_usd, provider_factory=PROVIDERS[args.provider],
                        workers=args.workers, retries=args.retries, backoff=args.backoff)
    write_outputs(trial, trial.load_rows()["rows"], {**trial.load_evidence(), **evidence})
    print(f"desk_trial_run provider={args.provider} asked={outcome.asked} answered={outcome.answered} "
          f"errors={outcome.errors} usd={outcome.usd:.4f} budget_stop={int(outcome.budget_stop)} "
          f"unasked={outcome.unasked} answers={trial.answers_path}")


if __name__ == "__main__":
    main()
