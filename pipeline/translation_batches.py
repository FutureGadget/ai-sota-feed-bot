#!/usr/bin/env python3
"""Half-price translation through Anthropic's Message Batches API.

A batch answers within 24 hours, usually within one, so a translation nobody
is waiting for goes here and the caller collects it on a later run:

1. ``submit`` sends the jobs as one batch and at once saves a record of it: a
   commit on the branch ``i18n-batch/<batch id>`` of origin. A run that dies
   afterwards has lost nothing, because the next one finds the record.
2. ``load`` returns the records the ledger has not settled. ``collect`` reads
   the ones that have ended.
3. The caller stores the translations, then calls ``Collected.settle``. It
   writes the cost and the batch id into the spend ledger, which reaches main
   in the same commit as the translations. Until then every run collects the
   batch again, at no cost.
4. ``prune`` (this file's command, run hourly) deletes the branches of batches
   main's ledger has settled.

A job that a batch did not answer (an error, an expired batch, an unreadable
reply) is reported as incomplete. Callers translate it at once instead of
batching it again, so one bad batch costs a text one delay, not many.

Only a run whose data reaches main may batch: the production workflows set
``TRANSLATION_BATCHES=1``. Everything else translates immediately.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))

import translator  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BRANCHES = "refs/heads/i18n-batch/"
RECORD_FILE = "batch.json"
LEDGER = "data/i18n/translation_spend.json"
PUSH_ATTEMPTS = 3


def enabled() -> bool:
    return os.environ.get("TRANSLATION_BATCHES") == "1"


@dataclass(frozen=True)
class BatchJob:
    key: str  # translator.Job.key
    source: Any  # the caller's fingerprint of the English that was sent (JSON)
    parts: list[list[str]]  # the field names each request asked for


@dataclass(frozen=True)
class Record:
    batch_id: str
    kind: str  # which caller collects it: "feed", "updates" or "static"
    locale: str
    surface: str  # policy and ledger surface
    model: str
    submitted_at: str
    jobs: list[BatchJob]


@dataclass(frozen=True)
class Answer:
    record: Record
    job: BatchJob
    fields: dict[str, str]
    cost_usd: float

    @property
    def complete(self) -> bool:
        return set(self.fields) == {name for part in self.job.parts for name in part}

    @property
    def result(self) -> translator.Result:
        return translator.Result(self.job.key, self.fields, self.cost_usd)


@dataclass
class Collected:
    answers: list[Answer] = field(default_factory=list)
    waiting: list[Record] = field(default_factory=list)  # not ended yet, or not readable right now
    ended: list[Record] = field(default_factory=list)

    def in_flight(self) -> set[tuple[str, str]]:
        """(key, source) of every job still waiting, for callers whose source is a string."""
        return {(job.key, job.source) for record in self.waiting for job in record.jobs}

    def settle(self, ledger: translator.Ledger) -> None:
        """Account for the ended batches. Call it only after their translations are stored."""
        for record in self.ended:
            costs = [(a.job.key, a.cost_usd) for a in self.answers if a.record is record and a.cost_usd]
            ledger.settle_batch(record.batch_id, costs, surface=record.surface)


# --- Records on origin ----------------------------------------------------------

def _git(root: Path, *args: str, stdin: str | None = None) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], input=stdin, capture_output=True, text=True, check=True
    ).stdout


def _save(root: Path, record: Record) -> None:
    """Push the record as a commit of its own, without parents: it is data, not history."""
    text = json.dumps(asdict(record), ensure_ascii=False)
    blob = _git(root, "hash-object", "-w", "--stdin", stdin=text).strip()
    tree = _git(root, "mktree", stdin=f"100644 blob {blob}\t{RECORD_FILE}\n").strip()
    commit = _git(root, "commit-tree", tree, "-m", f"i18n: batch {record.batch_id}").strip()
    for attempt in range(1, PUSH_ATTEMPTS + 1):
        try:
            _git(root, "push", "origin", f"{commit}:{BRANCHES}{record.batch_id}")
            return
        except subprocess.CalledProcessError:
            if attempt == PUSH_ATTEMPTS:
                raise
            time.sleep(2 * attempt)


def _saved(root: Path) -> list[str]:
    """The batch ids that have a branch on origin, after fetching them."""
    _git(root, "fetch", "--prune", "origin", f"+{BRANCHES}*:{BRANCHES}*")
    refs = _git(root, "for-each-ref", "--format=%(refname)", BRANCHES).split()
    return [ref.removeprefix(BRANCHES) for ref in refs]


def load(root: Path, kind: str, ledger: translator.Ledger) -> list[Record]:
    """The caller's batches that are not settled yet, oldest first."""
    settled = ledger.settled_batches
    records = []
    for batch_id in _saved(root):
        if batch_id in settled:
            continue
        raw = json.loads(_git(root, "show", f"{BRANCHES}{batch_id}:{RECORD_FILE}"))
        if raw["kind"] == kind:
            records.append(Record(**{**raw, "jobs": [BatchJob(**job) for job in raw["jobs"]]}))
    return sorted(records, key=lambda record: record.submitted_at)


def gather(root: Path, kind: str, locale: str, ledger: translator.Ledger, *, client) -> Collected:
    """One language's batches of a caller, read as far as they have ended."""
    return collect([r for r in load(root, kind, ledger) if r.locale == locale], client=client)


def prune(root: Path) -> int:
    """Delete the branches of batches whose settlement is on main. Returns how many."""
    _git(root, "fetch", "origin", "main")
    settled = set(json.loads(_git(root, "show", f"FETCH_HEAD:{LEDGER}")).get("settled_batches", []))
    done = [batch_id for batch_id in _saved(root) if batch_id in settled]
    if done:
        _git(root, "push", "origin", "--delete", *(BRANCHES + batch_id for batch_id in done))
    return len(done)


# --- The API ----------------------------------------------------------------------

def submit(
    root: Path, kind: str, locale: str, surface: str, jobs: Iterable[tuple[translator.Job, Any]], *, client,
) -> Record | None:
    """Send the jobs, each with its source fingerprint, as one batch and save its record.

    A job with nothing to ask for, or with a field too long for a request, is
    left out: ``translator.translate`` handles both without a call. Returns
    None when no job is left. When the record cannot be saved the batch is
    canceled and the error raised.
    """
    batch_jobs: list[BatchJob] = []
    requests = []
    for job, source in jobs:
        try:
            parts = translator.batch_requests(job, locale, surface)
        except translator.TranslationError:
            continue
        if not parts:
            continue
        requests += [
            {"custom_id": f"{len(batch_jobs)}-{n}", "params": params} for n, (_, params) in enumerate(parts)
        ]
        batch_jobs.append(BatchJob(job.key, source, [names for names, _ in parts]))
    if not requests:
        return None
    # No automatic retry: one after a lost reply could pay for a second batch.
    batch = client.with_options(max_retries=0).messages.batches.create(requests=requests)
    record = Record(
        batch.id, kind, locale, surface, translator.model_for(surface),
        datetime.now(timezone.utc).isoformat(), batch_jobs,
    )
    try:
        _save(root, record)
    except subprocess.CalledProcessError:
        client.messages.batches.cancel(batch.id)
        raise
    print(f"translation_batch_submitted kind={kind} locale={locale} batch={batch.id} jobs={len(batch_jobs)}")
    return record


def _replies(record: Record, client) -> dict[str, Any] | None:
    """The batch's messages by custom id, or None while it has not ended."""
    import anthropic

    try:
        if client.messages.batches.retrieve(record.batch_id).processing_status != "ended":
            return None
        return {
            entry.custom_id: entry.result.message
            for entry in client.messages.batches.results(record.batch_id)
            if entry.result.type == "succeeded"
        }
    except anthropic.NotFoundError:
        return {}  # the API no longer has it: every job is unanswered


def collect(records: list[Record], *, client) -> Collected:
    """Read every batch that has ended. One the API cannot answer for right now counts as waiting."""
    found = Collected()
    for record in records:
        try:
            replies = _replies(record, client)
        except Exception as exc:
            print(f"translation_batch_unreadable batch={record.batch_id} error={exc!r}", file=sys.stderr)
            replies = None
        if replies is None:
            found.waiting.append(record)
            continue
        answers = [_answer(record, n, replies) for n in range(len(record.jobs))]
        found.answers += answers
        found.ended.append(record)
        print(
            f"translation_batch_collected kind={record.kind} locale={record.locale} batch={record.batch_id} "
            f"jobs={len(answers)} incomplete={sum(not a.complete for a in answers)} "
            f"usd={sum(a.cost_usd for a in answers):.4f}"
        )
    return found


def _answer(record: Record, number: int, replies: dict[str, Any]) -> Answer:
    job = record.jobs[number]
    fields: dict[str, str] = {}
    cost = 0.0
    for n, names in enumerate(job.parts):
        message = replies.get(f"{number}-{n}")
        if message is None:
            continue
        cost += translator.cost_usd(record.model, message.usage) * translator.BATCH_DISCOUNT
        fields |= translator.read_reply(message, set(names)) or {}
    return Answer(record, job, fields, cost)


if __name__ == "__main__":
    if sys.argv[1:] != ["prune"]:
        raise SystemExit("usage: translation_batches.py prune")
    print(f"translation_batches_pruned={prune(ROOT)}")
