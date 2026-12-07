#!/usr/bin/env python3
"""Translate i18n candidates with Claude (pipeline/translator.py).

Usage:
    # Translate all missing/stale daily pages for Korean:
    python scripts/translate.py --locale ko --surface daily

    # Translate a specific page:
    python scripts/translate.py --locale ko --surface daily --id 2026-07-05

    # Translate up to 5 candidates across all surfaces:
    python scripts/translate.py --locale ko --limit 5

    # Dry run (show what would be translated, and how many fields each page
    # reuses or sends, without calling the API):
    python scripts/translate.py --locale ko --surface daily --dry-run

    # Every non-English language in config/locales.json, one after another:
    python scripts/translate.py --limit 400 --days 2 --max-minutes 30

    # In CI, push the run's checkpoint as pages finish (the run id comes from
    # `persist_static_i18n.py prepare`):
    python scripts/translate.py --limit 400 --checkpoint actions-123-1

Prerequisites:
    - Anthropic credentials in the environment (workload identity in CI)

A page whose artifact records the English each field came from sends only the
fields whose English changed; the rest are reused (see "Field reuse" below).
Spend is metered in USD by the ledger shared with the live feed
(data/i18n/translation_spend.json). Each page is saved as soon as it is
translated, so a stop at the API limit keeps everything done so far. With
--checkpoint finished pages are also pushed to the run's checkpoint branch
every 20 seconds, so a runner that dies loses at most that much work.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

# ---------------------------------------------------------------------------
# Allow importing from pipeline/
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import export_i18n_candidates as exporter  # noqa: E402
import i18n_fields  # noqa: E402
import locales  # noqa: E402
import translator  # noqa: E402
from i18n_fields import Entry  # noqa: E402
import persist_static_i18n as persistence  # noqa: E402

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
# Longest stretch of finished pages a dead runner can lose. A push to GitHub
# takes over a second, so one per page cost a fifth of the 2026-12-06 run.
CHECKPOINT_SECONDS = 20


# ---------------------------------------------------------------------------
# Merge & validation helpers
# ---------------------------------------------------------------------------

def _deep_merge(source: Any, translated: Any) -> Any:
    """Recursively merge translated fields on top of the original source."""
    if isinstance(source, dict) and isinstance(translated, dict):
        result = source.copy()
        for k, v in translated.items():
            if k in result:
                result[k] = _deep_merge(result[k], v)
            else:
                result[k] = v
        return result
    elif isinstance(source, list) and isinstance(translated, list):
        result = []
        for idx, item in enumerate(source):
            if idx < len(translated):
                result.append(_deep_merge(item, translated[idx]))
            else:
                result.append(item)
        return result
    else:
        return translated


def _validate_translation(
    translated: dict[str, Any],
    contract: dict[str, Any],
    surface: str,
) -> list[str]:
    """Perform basic schema validations on the translated JSON."""
    warnings = []
    # Ensure all target top-level keys exist
    for field_path in contract["translated_fields"]:
        top_key = field_path.split("[")[0].split(".")[0]
        if top_key not in translated:
            warnings.append(f"Missing translated field: {top_key}")

    # Basic content checks
    if surface in ("daily", "weekly"):
        cats = translated.get("categories", [])
        if not isinstance(cats, list) or len(cats) == 0:
            warnings.append("categories array is empty or missing")
        for i, cat in enumerate(cats):
            if not isinstance(cat, dict):
                continue
            if not cat.get("name"):
                warnings.append(f"categories[{i}].name is empty")
            articles = cat.get("articles", [])
            if not isinstance(articles, list) or len(articles) == 0:
                warnings.append(f"categories[{i}].articles is empty")

    return warnings


# ---------------------------------------------------------------------------
# Artifact assembly
# ---------------------------------------------------------------------------

def _assemble_artifact(
    candidate: dict[str, Any],
    translated: dict[str, Any],
    model_name: str,
    record: dict[str, Any],
) -> dict[str, Any]:
    """Build the final translation artifact JSON."""
    artifact: dict[str, Any] = {
        "locale": candidate["locale"],
        "source_path": candidate["source_path"],
        "source_hash": candidate["source_hash"],
        "translated_at": datetime.now(timezone.utc).isoformat(),
        "model": model_name,
        "review_status": "machine",
    }
    # Merge translated fields recursively on top of the original source
    merged = _deep_merge(candidate.get("source", {}), translated)
    artifact.update(merged)
    artifact[i18n_fields.FIELD_RECORD_KEY] = record
    return artifact


# ---------------------------------------------------------------------------
# Field reuse
# ---------------------------------------------------------------------------
#
# An artifact records, under i18n_fields.FIELD_RECORD_KEY, the English each translated field
# came from: {"version": <field_version>, "fields": {"entries[3].html": <hash>}}.
# The translation itself stays where the renderer reads it, at that address.
# The next run looks each current English string up by hash, never by address,
# because adding an entry shifts every later index (pipeline/i18n_fields.py).

@dataclass(frozen=True)
class PagePlan:
    reused: dict[int, str]  # entry index -> translation carried over from the old artifact
    queued: list[int]  # entry indexes whose English has no stored translation


def plan_page(old_artifact: dict[str, Any] | None, entries: list[Entry], version: int) -> PagePlan:
    """Which current fields keep their stored translation and which go to the model.

    A stored translation is reused when the old artifact's record has the same
    ``version`` and lists a field with the same English hash, and the page
    would show it (``i18n_fields.reusable``). Without a record, under another
    version, or when a retired translator wrote the artifact
    (``translator.retired_translators``), every field is queued.
    """
    if str((old_artifact or {}).get("model") or "") in translator.retired_translators():
        old_artifact = None
    stored = i18n_fields.stored_translations(old_artifact or {}, version)
    reused: dict[int, str] = {}
    queued: list[int] = []
    for i, (address, text) in enumerate(entries):
        value = i18n_fields.reusable(stored, address, text)
        if value is None:
            queued.append(i)
        else:
            reused[i] = value
    return PagePlan(reused=reused, queued=queued)


def _old_artifact(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _rebuild_playbook_i18n_index(locale: str) -> None:
    """Rebuild index.json, latest.json for localized playbook."""
    import shutil
    i18n_playbook_dir = ROOT / "data" / "i18n" / locale / "playbook"
    if not i18n_playbook_dir.is_dir():
        return

    edition_files = sorted(
        p for p in i18n_playbook_dir.glob("*.json")
        if p.name not in ("index.json", "latest.json", "source-index.json")
    )

    entries = []
    for path in edition_files:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            cards = data.get("cards", [])
            entries.append({
                "date": data["date"],
                "title": data["title"],
                "generated_at": data.get("generated_at"),
                "card_count": len(cards),
                "path": path.name,
            })
        except Exception as e:
            print(f"  Error indexing localized playbook {path.name}: {e}")

    entries.sort(key=lambda e: str(e.get("date")), reverse=True)

    # Write index.json
    index_path = i18n_playbook_dir / "index.json"
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
        f.write("\n")

    # Write latest.json
    if entries:
        latest_src_path = i18n_playbook_dir / entries[0]["path"]
        latest_dest_path = i18n_playbook_dir / "latest.json"
        try:
            shutil.copy2(latest_src_path, latest_dest_path)
            print(f"  Rebuilt localized playbook index and latest.json at {i18n_playbook_dir.relative_to(ROOT)}")
        except Exception as e:
            print(f"  Error copying latest localized playbook: {e}")


# ---------------------------------------------------------------------------
# Main translation loop
# ---------------------------------------------------------------------------

def _candidate_entries(candidate: dict[str, Any]) -> list[tuple[list[Any], str]]:
    """The exact translated strings and addresses, excluding source metadata."""
    return i18n_fields.entries(candidate.get("source", {}), candidate["contract"]["translated_fields"])


def _candidate_payload_hash(candidate: dict[str, Any]) -> str:
    payload = json.dumps(
        [candidate["locale"], _candidate_entries(candidate)],
        ensure_ascii=False, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def page_job(candidate: dict[str, Any], entries: list[Entry], indexes: list[int]) -> translator.Job:
    """One job per page: the queued strings keyed by their index in ``entries``."""
    return translator.Job(
        key=f"{candidate['surface']}/{candidate['id']}",
        fields={str(i): entries[i][1] for i in indexes},
        context=candidate.get("title", ""),
    )


def _translated_fields(entries: list[Entry], values: dict[int, str]) -> dict[str, Any]:
    """The translated strings placed at their source addresses."""
    translated: dict[str, Any] = {}
    for i, (address, _) in enumerate(entries):
        i18n_fields.set_at(translated, address, values[i])
    return translated


@dataclass
class RunReport:
    """One language's run, or the sum of several."""

    candidates: int = 0
    translated: int = 0
    failed: int = 0
    skipped: int = 0  # paid output unavailable
    fields_reused: int = 0
    fields_sent: int = 0
    stopped: str = ""  # "api_limit", "time_budget", "receipts", "checkpoint", or "" when every candidate was tried

    @property
    def not_tried(self) -> int:
        return self.candidates - self.translated - self.failed - self.skipped

    @property
    def exit_code(self) -> int:
        # Reaching the API limit or the time budget is a normal stop: finished
        # pages are kept and the rest wait for the next run.
        return 0 if self.failed == 0 else 1

    def add(self, other: "RunReport") -> None:
        for name in ("candidates", "translated", "failed", "skipped", "fields_reused", "fields_sent"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        self.stopped = self.stopped or other.stopped

    def log_fields(self) -> str:
        return (
            f"candidates={self.candidates} translated={self.translated} failed={self.failed} "
            f"skipped={self.skipped} not_tried={self.not_tried} "
            f"fields_reused={self.fields_reused} fields_sent={self.fields_sent} stopped={self.stopped or 'none'}"
        )


def translate_candidates(
    *,
    locale: str,
    surfaces: set[str] | None,
    target_id: str | None,
    limit: int,
    dry_run: bool,
    include_fresh: bool,
    days: int | None = None,
    max_minutes: float | None = None,
    checkpoint_run: str | None = None,
    checkpoint_seconds: float = CHECKPOINT_SECONDS,
    workers: int = 1,
    client=None,
) -> RunReport:
    """Translate one language's candidates and write artifact files.

    ``workers`` pages are translated at once. With ``checkpoint_run`` (a run
    ``persist_static_i18n.py prepare`` started), the run's checkpoint is pushed
    whenever a page finishes and ``checkpoint_seconds`` have passed since the
    last push, and once more when the language ends.
    """
    report = RunReport()
    if surfaces is None:
        # Recap routines write their own Korean recaps; only an explicit
        # --surface daily/weekly sends a recap to the translator.
        surfaces = set(exporter.SURFACE_ORDER) - i18n_fields.AGENT_TRANSLATED_SURFACES
        configured = translator.default_surfaces("static")
        if configured is not None:
            surfaces &= set(configured)
    payload = exporter.build_export(
        locale=locale,
        surfaces=surfaces,
        include_fresh=include_fresh,
        include_source=True,  # We need the source to translate
        limit=limit if target_id is None else None,
        days=days,
    )
    items = payload.get("items", [])

    if target_id is not None:
        items = [it for it in items if it["id"] == target_id]
        if not items:
            print(f"ERROR: No candidate found with id '{target_id}'", file=sys.stderr)
            report.failed = 1
            return report

    print(f"\n=== {locale}: {len(items)} candidate(s) ===")
    report.candidates = len(items)
    version = translator.field_version("static")

    def stored(path: Path) -> dict[str, Any] | None:
        # --include-fresh asks for a new translation, so nothing is reused.
        return None if include_fresh else _old_artifact(path)

    if dry_run:
        print("DRY RUN - would translate:\n")
        for it in items:
            entries = _candidate_entries(it)
            plan = plan_page(stored(ROOT / it["artifact_path"]), entries, version)
            sent_chars = sum(len(entries[i][1]) for i in plan.queued)
            print(
                f"  [{it['status']:>7}] {it['surface']:>12} / {it['id']}  "
                f"fields={len(entries)} reused={len(plan.reused)} sent={len(plan.queued)} sent_chars={sent_chars}"
            )
            report.fields_reused += len(plan.reused)
            report.fields_sent += len(plan.queued)
        return report

    if not items:
        return report

    # The ledger records after every call, so a crash or cancelled run never
    # loses metering. Each page is written as soon as it is translated: a
    # failure or a stop never discards finished pages.
    ledger = translator.Ledger(ROOT / "data" / "i18n" / "translation_spend.json")
    spent_before = ledger.spent
    print(f"translate_static_spend locale={locale} usd_month={spent_before:.4f}")
    model = translator.model_for("static")
    deadline = None if max_minutes is None else time.monotonic() + max_minutes * 60
    clients = _Clients(client)
    last_saved = time.monotonic()

    def saved(*, due_only: bool) -> bool:
        """Push the checkpoint. False stops the run: nothing more is paid for that could be lost."""
        nonlocal last_saved
        if checkpoint_run is None or (due_only and time.monotonic() - last_saved < checkpoint_seconds):
            return True
        try:
            persistence.checkpoint(ROOT, checkpoint_run)
        except persistence.PersistenceError as exc:
            print(f"  STOP: the checkpoint was not saved: {exc}", file=sys.stderr)
            report.failed += 1
            report.stopped = "checkpoint"
            return False
        last_saved = time.monotonic()
        return True

    # Pages are independent, so ``workers`` of them wait on the API at once.
    # This thread alone starts pages, counts results and pushes checkpoints.
    queue = iter(enumerate(items, 1))
    running: set[Future[PageResult]] = set()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            while not report.stopped and len(running) < workers:
                if deadline is not None and time.monotonic() > deadline:
                    print(f"  STOP: the {max_minutes:g}-minute budget for {locale} is used; the rest wait for the next run")
                    report.stopped = "time_budget"
                    break
                following = next(queue, None)
                if following is None:
                    break
                number, candidate = following
                running.add(pool.submit(
                    _translate_page, candidate, f"[{number}/{len(items)}]",
                    locale=locale, version=version, model=model, old_artifact=stored(ROOT / candidate["artifact_path"]),
                    clients=clients, ledger=ledger,
                ))
            if not running:
                break
            finished, running = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                result = future.result()
                for line, is_error in result.lines:
                    print(line, file=sys.stderr if is_error else sys.stdout)
                # A page that failed in part still wrote the fields that were answered.
                report.fields_reused += result.reused
                report.fields_sent += result.sent
                if result.outcome == "written":
                    report.translated += 1
                elif result.outcome == "skipped":
                    report.skipped += 1
                elif result.outcome == "failed":
                    report.failed += 1
                elif result.outcome == "receipts":
                    report.failed += 1
                    report.stopped = report.stopped or "receipts"
                else:  # "api_limit": the page was not finished and is not a failure
                    report.stopped = "api_limit"
            if not saved(due_only=True):
                break
    if report.stopped != "checkpoint":
        saved(due_only=False)

    # `usd` is this language's part of the run; the ledger holds the whole month, every surface.
    print(
        f"translate_static_locale_done locale={locale} {report.log_fields()} "
        f"usd={max(0.0, ledger.spent - spent_before):.4f} usd_month={ledger.spent:.4f}"
    )
    if report.translated > 0:
        _rebuild_playbook_i18n_index(locale)
    return report


class _Clients:
    """One Anthropic client for the run, built on first use: a run that reuses every field needs no credentials."""

    def __init__(self, client=None):
        self._client = client
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            if self._client is None:
                self._client = translator.make_client()
            return self._client


@dataclass
class PageResult:
    outcome: str  # "written", "failed", "skipped", "api_limit" or "receipts"; "failed" and "api_limit" may have written some fields
    lines: list[tuple[str, bool]]  # the page's log, in order: (text, goes to stderr)
    reused: int = 0
    sent: int = 0


def _translate_page(
    candidate: dict[str, Any], label: str, *, locale: str, version: int, model: str,
    old_artifact: dict[str, Any] | None, clients: _Clients, ledger: translator.Ledger,
) -> PageResult:
    """Translate one page and write its artifact. Runs on a worker thread and prints nothing."""
    surface, ident, status = candidate["surface"], candidate["id"], candidate["status"]
    lines: list[tuple[str, bool]] = [
        (f"\n{label} {surface}/{ident} ({status})", False),
        (f"  Title: {candidate.get('title', '')[:60]}", False),
    ]

    def done(outcome: str, **counts: int) -> PageResult:
        return PageResult(outcome, lines, **counts)

    # An acknowledged lost output was already paid for. A later scheduled run
    # must not silently buy the identical text after metadata-only rebuilds.
    try:
        lost_run = persistence.lost_output_run(
            ROOT, candidate["artifact_path"], candidate["source_hash"],
            _candidate_payload_hash(candidate),
        )
    except persistence.PersistenceError as exc:
        lines.append((f"  STOP: unreadable persistence receipt: {exc}", True))
        return done("receipts")
    if lost_run:
        lines.append((f"  SKIP: paid output unavailable run={lost_run} source_hash={candidate['source_hash']}", False))
        return done("skipped")

    if not candidate.get("source"):
        lines.append(("  SKIP: No source data available", False))
        return done("failed")

    artifact_path = ROOT / candidate["artifact_path"]
    entries = _candidate_entries(candidate)
    plan = plan_page(old_artifact, entries, version)
    page_log = (
        f"translate_static_page locale={locale} surface={surface} id={ident} status={status} "
        f"fields={len(entries)} reused={len(plan.reused)} sent={len(plan.queued)}"
    )
    values = dict(plan.reused)
    cost = 0.0
    outcome = "written"
    if plan.queued:
        asked = f"  Translating {len(plan.queued)} of {len(entries)} fields via {model}..."
        start = time.monotonic()
        try:
            [result] = translator.translate(
                [page_job(candidate, entries, plan.queued)], locale, "static", client=clients.get(), ledger=ledger
            )
            answered, cost = result.fields, result.cost_usd
            lines.append((f"{asked} done ({time.monotonic() - start:.1f}s)", False))
        except translator.PartialTranslation as exc:
            # Some parts were paid for and answered: they are written below,
            # and the next run asks only for the rest.
            answered, cost = exc.fields, exc.cost_usd
            outcome = "api_limit" if any(translator.is_api_limit(cause) for cause in exc.causes) else "failed"
            lines.append((f"{asked} PARTLY FAILED ({time.monotonic() - start:.1f}s)", False))
            lines.append((f"  Error: {exc}", True))
            if outcome == "api_limit":
                lines.append(("  STOP: the API key reached its limit; not trying remaining candidates", True))
        except Exception as exc:
            if translator.is_api_limit(exc):
                lines.append((f"{asked} STOPPED", False))
                lines.append((f"  STOP: the API key reached its limit ({exc}); not trying remaining candidates", True))
                return done("api_limit")
            lines.append((f"{asked} FAILED ({time.monotonic() - start:.1f}s)", False))
            lines.append((f"  Error: {exc}", True))
            lines.append((f"{page_log} result=failed", False))
            return done("failed")
        values |= {j: answered[str(j)] for j in plan.queued if str(j) in answered}

    # A field with no translation, or with one the page would not show, is not
    # recorded: the English stands in, the record leaves the field out, and
    # the next run asks again.
    unanswered = {j for j in plan.queued if j not in values}
    refused = {j for j in plan.queued if j in values and not i18n_fields.shown(entries[j][0], entries[j][1], values[j])}
    for j in sorted(refused):
        change = i18n_fields.markup_change(entries[j][1], values[j])
        lines.append((f"  WARNING: translation changed the markup, kept English: {i18n_fields.address_path(entries[j][0])} ({change})", False))
    for j in unanswered | refused:
        values[j] = entries[j][1]
    page_log += f" refused={len(refused)} unanswered={len(unanswered)}"

    translated = _translated_fields(entries, values)
    for w in _validate_translation(translated, candidate["contract"], surface):
        lines.append((f"  WARNING: {w}", False))

    recorded = [entry for j, entry in enumerate(entries) if j not in unanswered | refused]
    artifact = _assemble_artifact(candidate, translated, model, i18n_fields.field_record(recorded, version))
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(artifact, ensure_ascii=False, indent=2) + "\n"
    temporary_path = artifact_path.with_name(artifact_path.name + ".tmp")
    temporary_path.write_text(text, encoding="utf-8")
    temporary_path.replace(artifact_path)
    lines.append((f"  Written: {artifact_path.relative_to(ROOT)}", False))
    lines.append((f"{page_log} result={'written' if outcome == 'written' else 'partial'} usd={cost:.4f}", False))
    return done(outcome, reused=len(plan.reused), sent=len(plan.queued) - len(unanswered))


def translate_locales(locales_to_run: Sequence[str], **options: Any) -> int:
    """Translate each language in turn. Return the exit code of the whole run.

    A language that fails, even with an unexpected error, does not stop the
    next one; the run still exits 1. Reaching the API limit stops the run,
    since every later language would be refused too, and so does a checkpoint
    that cannot be saved.
    """
    total = RunReport()
    code = 0
    for locale in locales_to_run:
        try:
            report = translate_candidates(locale=locale, **options)
        except Exception as exc:
            print(f"translate_static_locale_failed locale={locale} error={exc!r}", file=sys.stderr)
            code = 1
            continue
        total.add(report)
        code |= report.exit_code
        if report.stopped in ("api_limit", "checkpoint"):
            break
    print(f"\ntranslate_static_run_done locales={','.join(locales_to_run)} {total.log_fields()}")
    return code


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Translate i18n candidates with Claude.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--locale", action="append", choices=locales.others(locales.DEFAULT),
        help="Target language; repeat for several (default: every non-English language in config/locales.json)",
    )
    parser.add_argument(
        "--surface", action="append",
        choices=sorted(exporter.SURFACE_ORDER),
        help="Limit to surface type; repeat for multiple (default: all)",
    )
    parser.add_argument(
        "--id", dest="target_id",
        help="Translate only the candidate with this exact id (date, slug, sid)",
    )
    parser.add_argument(
        "--limit", type=int, default=10,
        help="Max candidates to translate per language (default: 10)",
    )
    parser.add_argument(
        "--days", type=int,
        help="Limit dated candidates (stories, recaps, playbook) to those within N days of today",
    )
    parser.add_argument(
        "--max-minutes", type=float,
        help="Start no new page in a language after this many minutes (default: no limit)",
    )
    parser.add_argument(
        "--checkpoint", dest="checkpoint_run", metavar="RUN_ID",
        help="Push this run's checkpoint branch as pages finish (see scripts/persist_static_i18n.py prepare)",
    )
    parser.add_argument(
        "--workers", type=int,
        help="Pages translated at once (default: surfaces.static.workers in config/translation.json)",
    )
    parser.add_argument(
        "--include-fresh", action="store_true",
        help="Also translate fresh pages, and send every field instead of reusing stored translations",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show candidates and how many fields each would reuse or send, without translating",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    return translate_locales(
        args.locale or locales.others(locales.DEFAULT),
        surfaces=set(args.surface or []) or None,
        target_id=args.target_id,
        limit=args.limit,
        dry_run=args.dry_run,
        include_fresh=args.include_fresh,
        days=args.days,
        max_minutes=args.max_minutes,
        checkpoint_run=args.checkpoint_run,
        workers=args.workers or translator.workers_for("static"),
    )


if __name__ == "__main__":
    raise SystemExit(main())
