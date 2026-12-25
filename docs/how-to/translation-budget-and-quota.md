# Translation spend and credentials

How translation spend is recorded and limited, how CI authenticates to Anthropic without an API
key, how to preview translations, and how paid static outputs are saved and
recovered. Spec: `docs/product-specs/localized-live-feed.md` ("Translation
Spend"); ledger schema: `docs/generated/db-schema.md`; decision:
`docs/design-docs/decision-log.md` ("Translation moves from Google Translate to
Claude").

Every Claude caller goes through `pipeline/translator.py` (`request_json`, for an
immediate answer) or `pipeline/translation_batches.py` (the same requests as a
half-price batch, section 2c):

| Caller | Surface in `config/translation.json` | Job |
|---|---|---|
| Live `/ko/` feed cards (`pipeline/build_localized_feed.py`, every feed run) | `feed` | one per card |
| Static pages (`scripts/translate.py`, daily workflow and local script) | `static` | one per page, holding only the fields whose English changed |
| English card summaries (`pipeline/summaries.py`, run by `build_digest.py` on every feed run; Claude Haiku) | `summary` | one per new card |

The summaries use the same client, credentials, prompt caching, price table and
ledger as translation. Spec: `docs/product-specs/live-feed.md` ("Card
summaries"). The policy file also holds the model for each surface,
`max_context_chars`, and a `summaries` block (`max_calls_per_run` 80,
`max_evidence_chars` 3000, `prune_days` 30).
The style guide is `config/translation/<locale>.md`; the do-not-translate list is
`config/glossary.yaml`. Both go into the cached system prompt. Every model in the
policy needs a price in `translator.PRICES`, or translation raises `ValueError`.

## 1. The spend ledger

All spend goes into one file, `data/i18n/translation_spend.json`, shared by the
feed translation, the static run and the card summaries:

```json
{"month": "2026-11", "usd": 1.2345, "history": [{"at": "…", "key": "…", "surface": "feed", "usd": 0.003}]}
```

- `settled_batches` lists the last 500 message batches whose cost is counted
  (section 2c). A `history` entry from a batch has `"batch": true`.
- `usd` is the spend this UTC month. It resets to 0 when the month changes.
- `history` keeps the last 200 calls. Use it to see which surface spent what.
- The file is re-read on every operation, so a stale view cannot undercount.

After each call the translator records the real cost from the response usage. A
reply is read through three slips in its JSON before it counts as unparseable: a
line break written inside a string as it is, a remark in prose after the
object, and a bare double quote inside a
value (the keys are known, so a value is the text between its key and the next;
a reply with a key twice, a key missing or an extra key is refused, and a
reply cut off at the output limit is never repaired). The error
of a refused reply names the place the JSON broke and the text around it. A
retry after an unparseable reply is a second call and is recorded again. A reply
cut off at its output limit (`stop_reason: max_tokens`) is not retried, because
the same request stops at the same place; the error reads `reply hit the
N-token output limit`.

Parts are sized from the reply they expect, not only from the input:

- The translator expects 1 output token per English source character
  (`translator.OUTPUT_TOKENS_PER_CHAR`), for every target language. Visible
  Korean replies measured 0.33 to 0.66, but on 2026-12-04 a 15,626-character
  part of `topic/agent-evaluation` still hit a 15,626-token limit: Sonnet 5.5
  thinks by default, and thinking counts against `max_tokens`.
- A request's output limit is twice its expected reply
  (`translator.OUTPUT_HEADROOM`), within 4,096 and the SDK's non-streaming
  16,000 tokens.
- So a part carries at most `translator.MAX_PART_CHARS` (8,000) source
  characters. A field is never split. A field longer than that can never fit,
  so its page fails before any call with `field N has M characters; its reply
  cannot fit`. The largest field in the repository today is 2,442 characters.

Each part is one call in the history, under the page's key. The ledger is a
record, not a cap: there is no monthly cap in this repository.

## 2. What limits spend: the Anthropic API key

Spend is limited only by the Anthropic API key's own rate and spend limits (set in
the Anthropic Console). When the API refuses a request at a limit
(`translator.is_api_limit`: HTTP 429, or a 400/402/403 that names a rate, usage or
spend limit, a credit balance, or a quota):

- **Feed and Editor's Desk.** The builder stops that language's run, keeps what
  it already translated, writes its store, and exits 0. Untranslated cards show
  in English until a later run gets through.
- **Card summaries.** The build stops buying summaries (`summary_failed_stopping`)
  and publishes as usual; cards keep their cached summary or original
  `summary_1line`. Other limits stay: at most 80 calls per build
  (`summaries.max_calls_per_run`), none when the build cannot persist ledger
  spend (`STATIC_I18N_RECOVERY_BLOCKED=1`) or has no credentials
  (`summary_skipped reason=not_configured`).
- **Static pages.** The run stops cleanly with exit code 0 at the first limit
  refusal, and does not start the remaining languages. Each finished page is
  already written and committed (section 5).

Any other failure (an unparseable reply after the retry, a reply cut off at the
output limit, another API error) fails that card or page only, without
discarding finished work. The static run goes on to the next page and the next
language, and exits 1 at the end. An unexpected error in one language
(`translate_static_locale_failed`) also lets the next language run. A job fails when any of its
parts fails, but every part is still asked for. A static page keeps the fields
that were answered (its log line ends `result=partial`): they are written with
their record, the page counts as failed, and the next run asks only for the
rest.

## 2a. Static pages reuse what is already translated

English is the source of truth, and a page artifact is stale as soon as any of
its English changes. The unit of translation is the field, not the page:

- Every artifact written since 2026-12-05 holds `translated_from`:
  `{"version": 1, "fields": {"entries[3].html": "<hash>", ...}}`. Each key is the
  address of a translated field; each value is the first 16 hex characters of
  the SHA-256 of the exact English it was translated from. The translated text
  stays where the renderer reads it. Schema: `docs/generated/db-schema.md`.
- For a stale page, `scripts/translate.py` reads the old artifact's value at each
  recorded address and keys it by hash. A current field whose English hash is
  there reuses that translation; every other field is sent. Lookup is by hash,
  never by address, because a new topic entry shifts every later index.
- A page with no new English (a reorder, a deletion, a change to a field that
  is not translated such as `evidence`) is rewritten with its new `source_hash`
  and no call. The ledger does not change.
- An artifact without `translated_from`, or with another `version`, is
  translated whole once.

**Force a full re-translation.** After a style guide (`config/translation/<locale>.md`)
or glossary (`config/glossary.yaml`) change that should reach pages already
translated, raise `surfaces.static.field_version` in `config/translation.json`.
Every page is then translated whole once, at the catch-up cost below. The
version is global: raising it re-translates every language.

The run logs one line per page and one per language, then a total:

```text
translate_static_page locale=ko surface=topic id=agent-memory status=stale fields=283 reused=281 sent=2 result=written usd=…
translate_static_locale_done locale=ko candidates=12 translated=12 failed=0 skipped=0 not_tried=0 fields_reused=2210 fields_sent=31 stopped=none usd=… usd_month=…
translate_static_run_done locales=ko,ru,zh-tw candidates=… fields_reused=… fields_sent=… stopped=none
```

`--dry-run` prints the same reuse plan per page (`reused`, `sent`,
`sent_chars`) without calling the API.

## 2b. The scheduled run: every language, bounded in time

`i18n-translate.yml` runs when a push to `main` changes the English of a
surface it translates by default (`data/wiki/index.json`,
`data/foundations/index.json`, `data/storylines/*.json`,
`data/playbook/*.json`), and daily at 23:30 UTC to catch up. The routines push
with their own token, so their commits start a run; the pushes of this
workflow and of the hourly feed use `GITHUB_TOKEN` and start none. A push run
and the scheduled run take the same values. GitHub keeps one run waiting in the
`i18n-translate` group and cancels an older waiting one, so the several pushes
of one routine make one run, and a push can replace a waiting manual dispatch
and its inputs. A run that neither recovered nor translated anything pushes
nothing and starts no deploy.

A run translates every non-English language in `config/locales.json` (today
`ko`, `ru`, `zh-tw`), one after another. A manual dispatch can name one
language with `locale`; blank means all. Each job checks out one commit;
`scripts/persist_static_i18n.py` fetches a checkpoint branch to depth 2 in such
a checkout (`_fetch_checkpoint`), the checkpoint and the main commit it was
saved on.

The run has three jobs. `recover` publishes checkpoints an earlier run left,
`translate` does the paid work and pushes only to the run's checkpoint branch,
and `publish` renders the pages and pushes them to `main`. One run goes at a
time (the `i18n-translate` concurrency group). Only `recover` and `publish`
wait in the hourly feed's `feed-pipeline` group, for the few minutes each
takes, so translating no longer delays a feed run. The hourly feed run also
recovers left checkpoints; recovery asks GitHub whether the run that wrote a
checkpoint is still going and leaves that one to its run.

| Setting | Scheduled value | Why |
|---|---|---|
| `--limit` | 400 pages per language | High enough that the time budget, not the count, bounds a catch-up run. |
| `--max-minutes` | 30 per language | Starts no new page after 30 minutes, so the `translate` job takes at most about 1 hour 45 minutes (3 languages, plus the page in progress) on a catch-up day. |
| `--workers` | `surfaces.static.workers` in `config/translation.json`: 4 | Pages translated at once. One request at a time made the 2026-12-06 run wait 73 of its 94 minutes on the API. Lower it if a run stops with `stopped=api_limit` on a rate limit. |
| `--days` | 2 | Applies to the dated playbook, and to stories when a run names them. Storylines, foundations and topics are durable pages and ignore it. So does a Playbook edition the home page's lesson picks from (`home_playbook_editions`). |
| `retired_translators` | `google-translate-v2`, `google/gemma-4-e4b` | An artifact whose `model` is one of these is listed as `stale` and translated again, whole, though its English is unchanged. Add a name to redo a translator's work. Only artifacts a run lists are redone: one outside its surfaces or its window keeps the name. |
| surfaces | `surfaces.static.default_surfaces` in `config/translation.json`: playbook, storyline, foundations, topic | Story pages are left out: about 140 new ones a day would be about 85% of the spend. Add `story` to the list, or dispatch with `surface: story`, to translate them. |

The exporter orders candidates by surface (playbook, storyline, foundations,
topic, story), stale before missing. A new language catches up without a manual
dispatch. With the 2026-12-05 data and the throughput measured on 2026-12-04
(about 290 source characters per second on topics, about 3 seconds per
storyline):

- Durable pages for one new language: 241 storylines (121,000 characters, about
  12 minutes), 27 foundations (159,000 characters, about 9 minutes) and 25
  topics (910,000 characters, about 52 minutes). About 75 minutes in all.
- At 30 minutes a run, that is 3 scheduled runs.

Since 2026-12-06 a storyline's narrative is translated as well as its item
notes. That raises the storylines of one language from 121,000 to about 543,000
characters (243 storylines, dry run of 2026-12-06): about 30 minutes more and,
at the rate below, about 3 dollars more per language. Storylines translated
before that date are listed again as `stale`, and only their narrative is sent.

Estimated cost (an estimate, not a measurement). The 2026-12-04 run spent
$2.12 on 300,000 source characters, about $7 per million characters; a whole
50,000-character topic is about $0.40.

- One-time catch-up: about $8.40 for each new language (1,195,000 characters),
  and about $6.90 for Korean (975,000 characters: 24 topics, 191 storylines, 5
  foundations, translated whole once because no artifact has `translated_from`
  yet). About $24 in all.
- Steady state per language per day: about 10 topic edits of one entry each
  (650 characters on average, so 6,500 characters) and about 10 storyline
  changes (5,000). About 11,500 characters, or $0.08; about $0.25 a day for
  three languages. Pages whose only change is untranslated metadata cost
  nothing. With stories added (about 140 new ones a day, 550 characters each,
  77,000 characters) a language costs about $0.65 a day.
- Assumptions: the per-character price of Korean holds for Russian and
  Chinese; topic edits stay one entry.

## 2c. Half-price batches

Anthropic's [Message Batches API](https://platform.claude.com/docs/en/build-with-claude/batch-processing)
bills every token at half price and answers within 24 hours, usually within one.
The two production workflows set `TRANSLATION_BATCHES=1`; without it (local runs,
dry runs, tests) everything is translated immediately.

| Text | How it is translated |
|---|---|
| Feed cards on the front page: the short list, at most 12 (`build_localized_feed.front_page`) | Immediately, in the run that finds them |
| Every other feed card, Releases included | Batch; a later hourly run collects it, usually the next |
| Editor's Desk items | Batch, the same way |
| Playbook, storyline, foundations and topic pages | One batch per language; the run waits up to `surfaces.static.batch_wait_minutes` (120), then leaves the rest to the next run |
| English card summaries | Immediately (about a dollar a month) |
| Text a batch did not answer (error, expiry, unreadable reply) | Immediately, in the run that collects the batch |

How a batch survives a run that dies:

1. Right after sending, the run pushes a record of the batch (its texts' keys,
   hashes and languages) to the branch `i18n-batch/<batch id>` of origin. If that
   push fails, the batch is canceled.
2. Every run reads the records first. Text in a batch that has not ended is not
   sent again, except a story that reached the front page.
3. The run that collects a batch writes the translations, then its cost and its
   id (`settled_batches`) to the ledger. Both reach main together. Until then,
   each run collects the batch again, which is free: results stay for 29 days.
4. `python pipeline/translation_batches.py prune`, at the end of the hourly feed
   run, deletes the branch of every batch that main's ledger has settled.

A static answer is matched to a page by the hash of its English, so it still fits
after the page's entries have moved.

Log lines: `translation_batch_submitted`, `translation_batch_collected` (with
`incomplete=` and `usd=`), `translation_batch_unreadable`,
`translate_static_batches waiting_pages=`, `translation_batches_pruned=`.

To see what is pending: `git ls-remote origin 'refs/heads/i18n-batch/*'`. To go
back to immediate translation, remove `TRANSLATION_BATCHES` from both workflows;
answers still pending then are never collected, and their texts are translated
again.

Expected effect, an estimate from 2026-12-08 to 12-25: about $84 a month before
(feed cards and desk items $67, static pages $16, summaries $1), and $20 to $35
less with batches. It is a range because the cached system prompt is found by only
30% to 98% of a batch's requests.

## 3. Credentials: workload identity, no API key

CI holds no Anthropic API key and no secret. A workflow job that translates
exchanges its GitHub OIDC token for a short-lived Anthropic token:

- The job needs `id-token: write`. `permissions:` on a job replaces the
  defaults, so the translating jobs list `contents: write` and `actions: read`
  as well. Do not drop them.
- The job `env` carries the federation rule, organization, service account, and
  workspace ids. The values are identical in `translation-preview.yml`,
  `feed-full-publish.yml`, and `i18n-translate.yml`. They are identifiers, not
  secrets.
- `translator.make_client()` requests a new GitHub OIDC token for every token
  exchange (`translator.github_identity_token`). Anthropic accepts an identity
  token only once (a repeated `jti` gets HTTP 401), and one job runs several
  Claude callers in separate processes (card summaries, the Korean feed, the
  Editor's Desk), so a token shared through a file let only the first one in.
  Build every client with `make_client()`. A bare `anthropic.Anthropic()` in CI
  has no credentials.
- For a local run with workload identity, set `ANTHROPIC_IDENTITY_TOKEN_FILE` and
  the ids. Outside GitHub Actions `make_client()` uses the SDK's normal
  environment.
- The federation rule is pinned to `main`. A run from any other ref (a PR branch
  or a manual dispatch on a branch) can fetch a token but Anthropic refuses the
  exchange, so it cannot spend. The static workflow also refuses to publish from
  a non-main ref.
- In `feed-full-publish.yml` the token step is `continue-on-error`. If it fails,
  the card summaries log `summary_skipped reason=not_configured`, the localized
  feed step fails on its own, and English publishing continues.

To rotate or change the rule, edit the four ids in all three workflows together.

For a local run (`scripts/run_local_ko_translation.sh`, or any script that
translates), set `ANTHROPIC_API_KEY` in your shell. Local runs write to the same
ledger file, so commit it with the translations.

## 4. Preview translations before changing anything

`translation-preview.yml` is a manual workflow. It translates the English
home's current cards with Claude and writes a table of English, committed, and Claude
text to the run summary. It writes no data and commits nothing; its spend goes to
a temporary ledger.

The same script runs locally:

```bash
python3 scripts/translation_preview.py --limit 2 --dry-run   # prints the jobs, no API call
python3 scripts/translation_preview.py --limit 5             # needs credentials
```

Run it after any change to `config/translation/ko.md` or `config/glossary.yaml`.
A style rule is only done when the preview shows the behavior it asked for.

## 5. Persist paid static outputs and recover publishing failures

The 2026-10 incident: the static workflow exited non-zero on any failed
candidate, so its commit step never ran and every translation was discarded. The
same pages were translated and paid for again each day. The rule since then is to
never discard completed work on a partial failure.

`scripts/persist_static_i18n.py` owns the static workflow's persistence path.
A run's checkpoint is one commit on the branch `i18n-checkpoint/<run-id>` of
origin. Its parent is the main commit the run started from. Its tree adds the
run's changes under `data/i18n`: the translated pages and
`translation_spend.json`. Its message holds the run id, the run's languages and
the start time as JSON.

1. Recover: publish every checkpoint branch on origin, oldest first, before any
   new translation call.
2. Prepare: refresh main while the checkout is clean, then push the run's
   checkpoint branch with no changes yet. The branch exists before the first
   paid call. One branch covers every language of the run, so a language that
   fails is still checkpointed and published with the others.
3. Translate: `scripts/translate.py --checkpoint <run-id>` pushes the branch
   again when a page finishes and 20 seconds have passed since the last push
   (`CHECKPOINT_SECONDS`), and once more when each language ends. Each push
   sends only the pages written since the last one and the ledger. A checkpoint
   that cannot be pushed stops the run.
4. Checkpoint: push the branch one last time after the paid step. This also runs
   after a partial failure or a cancellation, and it fails on a change outside
   the run's translation files.
5. Publish: materialize the checkpoint in a disposable worktree on current main.
   Add the run's USD delta to the current ledger (so feed spend committed in the
   meantime is kept) and rebuild the website with the offline renderer. Retry a
   rejected push only when main advanced. No retry calls the translator.
6. Commit the outputs, the ledger, and a receipt together, then delete the
   checkpoint branch. The receipt is
   `static_runs["actions-<run-id>-<attempt>"]` in `data/i18n/static_runs.json`.
   It stores the checkpoint SHA-256, languages, timestamp, usage period and
   dollars. Publishing the same checkpoint again is a no-op. Reusing an identity
   for different content fails. A run that saved nothing leaves no receipt.

A runner that dies during the paid step loses the pages in progress and the
pages finished since the last push, 20 seconds of work at most: their calls are
not in the ledger and their text is not saved. Everything earlier is on the
checkpoint branch, and the next run of either paid workflow publishes it. A run
that dies before its first page leaves a branch with no changes, which recovery
deletes. Neither case blocks the next run.

Both paid workflows recover before spending. If recovery fails in the feed
workflow, `STATIC_I18N_RECOVERY_BLOCKED=1` skips the localized feed builder while
English collection, rendering, and publishing continue. Feed workflow dry runs
also skip that step because they cannot durably publish usage.

Recovery fails, and blocks new calls, when a checkpoint cannot be published:

- It holds a change outside the run's translation files.
- A translation artifact changed on main since the run started (`concurrent
  source artifact change`).
- A history entry is already in the ledger without a matching receipt. This is
  an accounting uncertainty and is not charged again automatically.

The branch stays for review in each case. To inspect one:

```bash
git fetch origin i18n-checkpoint/<run-id>
git show --no-patch FETCH_HEAD          # run id, languages, start time
git diff --stat FETCH_HEAD^ FETCH_HEAD  # what the run wrote
```

After fixing the cause, publish every pending checkpoint from a clean checkout
with a configured Git identity. This renders offline and pushes to main; it does
not call the translation API:

```bash
python3 scripts/persist_static_i18n.py recover
```

To discard a checkpoint instead, delete its branch
(`git push origin --delete i18n-checkpoint/<run-id>`). Its spend then stays out
of the ledger, so note the loss in this document.

Counter merging follows the UTC month. Recovering an old month does not add its
usage to the current month's `usd`. The usage stays in the receipt and the
history.

### October 9, 2026 reconciliation

[Run 37877382078](https://github.com/FutureGadget/ai-sota-feed-bot/actions/runs/37877382078)
generated three Korean storyline translations. Its local commit `43f71f7e13` was
never pushed: rebasing onto a feed commit conflicted in the shared spend file. No
recovery artifact was uploaded, so the outputs are unavailable. The receipt for
that run acknowledges the missing outputs (Qwen Image 2.1, Claude 5.5, and
Inference Serving storylines) with their source hashes and field fingerprints.
`scripts/translate.py` skips those exact texts, including under `--include-fresh`
and after metadata-only changes such as `generated_at`. Changed text has a new
fingerprint and translates normally. Buying replacements needs a separate,
explicit change to the loss acknowledgement that keeps the usage receipt. That
receipt moved from the Google-era guard ledger to
`data/i18n/static_runs.json` when Google was removed. Its character counts are from the Google era and are not
dollars.

### December 5, 2026 lost run

[Run 47479739488](https://github.com/FutureGadget/ai-sota-feed-bot/actions/runs/47479739488)
was the first scheduled run over every language. GitHub reported that the hosted
runner lost communication with the server two hours into the paid step. The
cause is unknown: the run left no log. At that time the only checkpoint was an
Actions artifact uploaded after the paid step, so every page the run translated
and all of its ledger entries were lost, and recovery then refused each later
run with `paid attempt has no recovery checkpoint`.

The spend is not in `translation_spend.json`. It was about 10 dollars, an
estimate from two hours at the 2026-12-04 rate of 2.12 dollars in 25 minutes;
the Anthropic console has the exact amount. No receipt was written, because the
run's outputs are unknown and nothing should stop them from being translated
again. The checkpoint branch replaced the artifact in response.

## Troubleshooting

- **Cards show a raw teaser or the title again.** Look in the feed run's log for
  `summary_skipped` (no credentials, or a build that cannot persist spend),
  `summary_failed_stopping` (an API limit or error), or the `summary_stats` line (`skipped_cap`,
  `skipped_no_evidence`, `rejected`). A card with no evidence beyond its title
  keeps its text until evidence appears. To see what would be summarized and what
  it costs, run `python3 pipeline/summaries.py` (no API call).

- **A localized feed shows English cards.** Look for `Translation FAILED,
  stopping` in the feed run's log. An API limit there means the key's limit was
  reached: raise it in the Anthropic Console, or wait for it to reset. Read
  `history` in `data/i18n/translation_spend.json` for which surface spent what.
  Otherwise the cards below the front page are waiting in a batch (section 2c),
  or a card failed and will be retried.
- **Turn the Korean cards off.** Set `LOCALIZED_FEED_ENABLED=0` in
  `worker/wrangler.jsonc` and deploy. `/api/feed?locale=ko` then returns plain
  English. `run_full.sh` skips the builder when `LOCALIZED_FEED_ENABLED` is not `1` in the pipeline's
  environment, which stops the spend.
- **A run says it cannot authenticate.** Check that the job has `id-token: write`
  and runs on `main`, and that the ids in the workflow match the federation rule.
  `Token exchange failed (HTTP 401)` from a caller that ran after another one in
  the same job means a reused identity token: that caller built its client
  without `translator.make_client()`.
- **`ValueError: no price for model`.** Add the model to `translator.PRICES`.
- **Static pages stay untranslated.** Candidates must be missing or stale
  (`pipeline/export_i18n_candidates.py`), inside `--days` (stories and recaps
  only), under `--limit`, and reached before `--max-minutes` runs out
  (`stopped=time_budget` in `translate_static_locale_done`). Daily and weekly
  recaps are written by the recap routines and are skipped unless you pass
  `--surface daily` or `weekly`.
- **A page keeps sending every field.** Its artifact has no `translated_from`,
  or one with another `version`. After one whole translation, later runs send
  only changed fields.
