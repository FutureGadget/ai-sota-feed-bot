# Translation spend and credentials

How translation spend is recorded and limited, how CI authenticates to Anthropic without an API
key, how to preview translations, and how paid static outputs are saved and
recovered. Spec: `docs/product-specs/localized-live-feed.md` ("Translation
Spend"); ledger schema: `docs/generated/db-schema.md`; decision:
`docs/design-docs/decision-log.md` ("Translation moves from Google Translate to
Claude").

Every Claude caller goes through `pipeline/translator.py`, the only module that
calls the Anthropic API (`request_json` is its one call site):

| Caller | Surface in `config/translation.json` | Job |
|---|---|---|
| Live `/ko/` feed cards (`pipeline/build_localized_feed.py`, every feed run) | `feed` | one per card |
| Static pages (`scripts/translate.py`, daily workflow and local script) | `static` | one per page |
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

- `usd` is the spend this UTC month. It resets to 0 when the month changes.
- `history` keeps the last 200 calls. Use it to see which surface spent what.
- The file is re-read on every operation, so a stale view cannot undercount.

After each call the translator records the real cost from the response usage. A
retry after an unparseable reply is a second call and is recorded again. A reply
cut off at its output limit (`stop_reason: max_tokens`) is not retried, because
the same request stops at the same place; the error reads `reply hit the
N-token output limit`. A job whose fields total more than
`translator.MAX_PART_CHARS` (16,000 source characters) is sent in parts of at
most that size, so a long static page never needs a reply longer than the
16,000-token limit. Each part is one call in the history, under the page's key.
The ledger is a record, not a cap: there is no monthly cap in this repository.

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
  refusal. Each finished page is already written and committed (section 5).

Any other failure (an unparseable reply after the retry, a reply cut off at the
output limit, another API error) fails that card or page only, without
discarding finished work; the static run exits 1 after the loop. A page fails
whole when any of its parts fails.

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

`scripts/persist_static_i18n.py` owns the static workflow's persistence path:

1. Recover unacknowledged attempts before allowing another translation call.
2. Refresh main while the checkout is clean, then save the run identity and base
   commit in `$RUNNER_TEMP/static-i18n/checkpoint.json`.
3. After translation, checkpoint the changed translation JSON and the before and
   after versions of `translation_spend.json`. Save this as an Actions artifact
   named `static-i18n-<run-id>-<attempt>`, retained for 90 days, before
   rendering. These steps also run after a partial failure or cancellation.
4. Materialize the checkpoint in a disposable worktree on current main. Add the
   run's USD delta to the current ledger (so feed spend committed in the
   meantime is kept) and rebuild the website with the offline renderer. Retry a
   rejected push only when main advanced. No retry calls the translator.
5. Commit the outputs, the ledger, and a receipt together. The receipt is
   `static_runs["actions-<run-id>-<attempt>"]` in `data/i18n/static_runs.json`.
   It stores the checkpoint SHA-256, locale, timestamp, usage period and
   dollars, and any acknowledged lost outputs (paths and source hashes, plus
   fingerprints of the translated fields in `lost_payloads`). Replaying the same
   checkpoint is a no-op. Reusing an identity for different content fails.

Both paid workflows recover saved attempts from oldest to newest before
spending. If recovery fails in the feed workflow, `STATIC_I18N_RECOVERY_BLOCKED=1`
skips the localized feed builder while English collection, rendering, and
publishing continue. Feed workflow dry runs also skip that step because they
cannot durably publish usage.

A missing, incomplete, or expired checkpoint after the paid step blocks new
calls. Concurrent changes to the same translation artifact also stop publication
and preserve the checkpoint for review. A history entry already in the ledger
without a matching receipt is an accounting uncertainty and is not charged again
automatically.

For manual recovery, download the saved artifact and inspect its
`checkpoint.json`. In a clean checkout with a configured Git identity:

```bash
# Apply locally for review. This does not push, render, or call any API.
python3 scripts/persist_static_i18n.py apply --checkpoint /path/to/checkpoint.json

# After publication authorization, publish the saved outputs against fresh main.
# This renders offline and pushes; it does not call the translation API.
python3 scripts/persist_static_i18n.py publish --checkpoint /path/to/checkpoint.json
```

Counter merging follows the UTC month. Recovering an old month does not add its
usage to the current month's `usd`. The usage stays in the receipt and the
history. A runner that is destroyed before uploading a checkpoint can lose its
outputs. The following workflow then blocks instead of buying them again.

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
  Otherwise the cards are new since the last run, or a card failed and will be
  retried.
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
  (`pipeline/export_i18n_candidates.py`), inside `--days`, and under `--limit`.
  Daily and weekly recaps are written by the recap routines and are skipped unless
  you pass `--surface daily` or `weekly`.
