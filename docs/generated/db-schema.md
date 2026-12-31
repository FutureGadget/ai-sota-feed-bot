# Data Schema (File-Based Store)

There is no database. All persistent state is versioned JSON/JSONL/Markdown
under `data/`, committed to git by the pipeline. This file documents the
layout (the de-facto "schema"). Vercel serverless functions in `api/` read
these files directly — only paths listed in `vercel.json` `includeFiles` are
available to each function.

## Ingestion
- `data/raw/<YYYY-MM-DD>/items.json` — collector output for the day
- `data/browsed/x/<YYYY-MM-DD>.json` — X posts saved by the `x-watch` routine
  for that UTC day: `{"posts": [{handle, url, text, published, author?, kind
  (post|quote|article)?, title? (articles), quoted?: {handle, text, url,
  author?}, link?: {title, domain}, thread?: [text, ...]}]}`.
  An X Article stores its title and at most the first 1,500 characters of its
  body. `link` is the preview card of a link the post shares (at least one of
  `title` and `domain` is non-empty). `thread` is the author's own posts that
  continue a self-thread, in order, at most 1,500 characters in total.
  `quoted.author` is the quoted account's display name. All three are
  optional; files written before them stay valid. Validated by
  `.agents/skills/x-watch/scripts/x_watch.py check`; read by the collector's
  `x_watch` sources (last 3 files), which emit items with `type: opinion`,
  `publisher_name` ("Name (@handle)"), `publisher_domain: x.com`, and a
  `summary` that holds the post text (split links and mentions rejoined) plus
  the quoted post, the link card and the thread. `type: opinion` marks these
  posts and nothing else, in every later artifact
  (normalized items: url, title, source, published, summary, …). Google News
  RSS entries may also carry optional `publisher_name` and `publisher_domain`
  values copied from the entry's `<source>` element. These are external display
  strings, not verified identity claims, and renderers must escape them.
  Items from a source configured with `fetch_content: true` also carry
  `content_excerpt`: up to 4000 characters of the article's rendered body text,
  fetched at collection time. It exists for the keyword gates (see
  `docs/ranking-v2-flow.md`), never for display — reader-facing summaries still
  come from the feed's own `summary`. Absent wherever the fetch failed or the
  source is not opted in.
  `youtube_channel` rows additionally carry `type: video`, `video_id`, and
  optional `duration_s` / `transcript_url`. The item URL is `youtu.be/<id>`,
  not `watch?v=<id>`: the pipeline canonicalises URLs by dropping the query
  string, so watch URLs would collapse every video into one item. A
  `transcript_url` points at an official companion podcast transcript
  (`podcast:transcript`), matched by normalized title; video items without one
  fall back to the video description.
- `data/cache/sitemap_meta.json` — sitemap crawl metadata cache
- `data/llm/content_cache.json` — page-body fetch cache keyed by canonical url
  (5000 chars per url), written by `pipeline/content_fetch.py`. Local only:
  gitignored, so a fresh runner refetches. Not committed and not deployed.

## Ranked snapshots
- `data/processed/latest.json` — the production feed (single edition build).
  Ranked items include score diagnostics such as `llm_score`, `source_bias`,
  `source_tune`, `topical_bias`, `editorial_penalty`, `judge_adjustment`,
  `release_boost`, `pre_decay_score`, `time_decay_factor`, `final_score`,
  `slot_priority`, and `global_score`. Editorial fields: `source_role`,
  `story_key`, `story_cluster_id`, `story_cluster_size`, `seen_count`.
  Release fields: `release_tier` (`major` = substantive release, `minor` =
  bare bump/prerelease; used only to order the Releases lane; absent on
  non-release items and older snapshots) and `release_boost` (the Stage C
  score term, 0.45 for major).
  Judge fields:
  `judge_score`, `judge_signals`, `judge_choices`, `judge_category`,
  `judge_category_confidence`, `judge_category_probabilities`,
  `judge_verdict`, `judge_model`, `judge_rubric_version`, `judge_judged_at`.
  Optional `publisher_name` and `publisher_domain` attribution fields pass
  through from collector rows for Google News items.
  Video items carry `type: video`, `video_id`, optional `duration_s`, and
  `transcript_url`. Their `content_excerpt` is a transcript-backed digest
  (show notes plus sampled transcript windows), not the watch-page HTML.
- `data/processed/judgments.json` — durable judgment store for the Jev gate:
  `entries` keyed by item identity + model + rubric + prompt fingerprint +
  evidence bucket, each with score, verdict, signals, category,
  `judge_evidence_chars`, and `judge_judged_at`. The evidence bucket is `thin`
  below `content_fetch.min_evidence_chars`, so a snippet-only judgment is not
  reused after the article body is fetched. Pruned to
  `judgment_store.ttl_days` (default 14) and `max_entries` (default 6000).
  Committed so CI reuses prior judgments and only calls Jev for missing,
  expired, or thin-evidence items.
- `data/processed/hn_signal.json` — Hacker News votes for recent HN stories
  (`pipeline/hn_signal.py`, run by `run_full.sh`): `{version, items}` keyed by HN
  item id, each `{url, posted_at, points, comments, checked_at}`. Re-read every
  hour while a story is under 24h old and every 4h until it is 72h old; entries
  older than 10 days are dropped. The daily and weekly bundle builders copy
  `points`/`comments` onto HN articles as `hn_points`/`hn_comments`, and
  `pipeline/traction.py` copies them into the `traction` of any Brief card or
  recap article whose URL or HN id matches. Not served by any API.
- `data/processed/traction.json` - outside pickup for the Brief's cards and
  the recap candidates (`pipeline/traction.py refresh`, run by `run_full.sh`
  after the edition build; it also looks up the judged pool rows of today and
  yesterday that a recap bundle can take and that need a vouch): `{version: 1,
  items}` keyed by normalized card or pool URL
  (`brief_ledger.normalize_url`), each `{github_stars?, hf_upvotes?,
  arxiv_accepted?, checked_at: {<signal>: <iso>}}`. `github_stars` is read
  for a `github.com/<owner>/<repo>` URL (not an issue, pull request or
  discussion page, which anyone can write), `hf_upvotes` for an arXiv abstract
  or PDF URL from the Hugging Face papers API, and `arxiv_accepted` (1 or 0)
  for the same URL from the arXiv API's `journal_ref` and `comment`. A signal
  with a `checked_at` and no value is a successful read of nothing known (a
  404). A URL from today's or yesterday's ledger or pool is read again when its
  signal's `checked_at` is 3 hours old (24 for `arxiv_accepted`), at most
  120 HTTP requests a run; a failed read, or a paper the arXiv answer leaves
  out, leaves the entry as it was. An entry whose newest read is more than 10
  days old is dropped. Known publishers (`score.vouch.publishers`) are read
  from the card's URL and never stored. Rewritten only when it changes. Not in the R2 allowlist and never
  read by an API.
- `data/processed/summaries.json` — durable cache of the Haiku card summaries
  (`pipeline/summaries.py`): `{version, updated_at, entries}` where `entries` is
  keyed by normalized item URL, each `{summary, brief, evidence_hash,
  evidence_chars, model, summarized_at, last_seen, title, prompt?}`. `prompt`
  is `opinion-v1` on an opinion's entry (written with the opinion prompt, never
  with a brief); an opinion entry without it is summarized once more. `summary` is `""`
  when the model's answer was rejected or the item had no evidence; the entry
  stops a retry until the evidence grows by 20%. `brief` (3 to 5 sentences) is
  written in the same call when `evidence_chars` is at least
  `translator.BRIEF_MIN_CHARS` (400), and is `""` when it was not requested or
  was rejected. Entries written before briefs have no `brief` key and are asked
  once for one. Entries unseen for `summaries.prune_days` (30) are
  dropped. Committed so CI reuses summaries. The summary replaces `summary_1line`
  and a non-empty brief sets `brief` in `latest.json`, the run snapshots and
  `data/brief/<date>.json`; the replaced teaser stays in
  `source_summary_1line`. A card with no brief has no `brief` key. Each save
  also records every brief in `data/i18n/en/briefs/` (below), so a brief
  outlives its entry.
- `data/processed/classified.json` — compact, committed judge artifact for
  editor-deck routines: model/rubric version, category and verdict counts, and
  up to 120 top-scored judged items (`story_key`, `url`, `title`, `source`,
  `published`, `judge_score`, `judge_verdict`, `judge_evidence_chars`,
  `judge_category`, `judge_category_confidence`). `pipeline/deck_quality.py` joins this file and
  `judgments.json` onto the five editor-deck input bundles, attaches the
  judge fields, and uses the judge category as the bundle's starting
  `category_hint` when an item was judged. Which judged rows a bundle keeps is
  the desk gate's call (`pipeline/desk_order.py`).
- `data/processed/editorial.json` — deterministic editorial-policy artifact
  read by `api/feed.js` and `api/rss.js`: `source_roles` (source -> role),
  `caps` (per-source caps by role), `role_totals` (cross-source totals),
  `search_quarantine` / `first_party_quarantine` (patterns + rescue keywords),
  `story_clusters.enabled`, `source_decay`, `brief_top_band` (from
  `config/editorial.yaml`: `enabled`, `top_n`, `max_research`,
  `lead_excludes_research`, `lead_excludes_video`; the top-band rules the
  feed API applies to the Brief lens of a calendar date range), `reader_rank` (from
  `config/reader_rank.yaml`: `rubric`, the label rubric version, and
  `composition`, the numbers the feed API orders the Brief with: `size`,
  `changed_seats`, `new_seats`, `account_seats`, `extra_new_decay`,
  `extra_new_floor`, `judge_floor`, `seat_floor`; `{}` when that config cannot be read, and
  the API then uses `READER_ORDER_DEFAULTS` from `lib/reader-order.js`), and
  the pipeline's editorial diagnostics. Of `reader_rank` the API reads
  `composition` only.
- `data/processed/reader_labels.json` - durable store of the judge's answers
  to the reader questions (`pipeline/reader_labels.py`). `entries` are keyed
  like `judgments.json` (item identity + model + rubric version + question
  wording + evidence bucket). Each holds `labels` (`job`, `distance`,
  `measured`, `actionable`), `rubric`, `model`, `evidence_chars`, the item's
  `url`, `title` and `source`, and `judge_judged_at` (when it was asked).
  Pruned to `reader_labels.store.ttl_days` (14) and `max_entries` (6000) in
  `config/judge.yaml`, and rewritten only when a build adds or prunes an
  entry. Not in the R2 allowlist and never read by an API.
- `data/processed/desk_fit.json` - durable store of the judge's desk-fit
  answers (`pipeline/desk_fit.py`), keyed like `reader_labels.json` (item
  identity + model + `config/desk_fit.yaml` version + question wording +
  evidence bucket). Each entry holds `desk_fit` (`playbook`, `foundations`:
  the probability of yes, 0 to 1), `version`, `model`, `evidence_chars`, the
  item's `url`, `title` and `source`, and `judge_judged_at`. Pruned to
  `desk_fit.store.ttl_days` (14) and `max_entries` (6000) in
  `config/judge.yaml`. Not in the R2 allowlist and never read by an API.
- `data/processed/runs/<Y>/<M>/<run_id>.json` + `runs_index.json`
  — per-run history (retention ~45d)
- `data/quality/benchmark/` — offline Jev/decision-model benchmark:
  `items.json` (58 stratified items with title, source, excerpt, expected
  label, rationale), `labels.md` (review table), `video_items.json` (the
  frozen 8-item video slice, built from real YouTube/podcast feeds),
  `opinion_items.json` (labeled X posts for the opinion rubric, built by
  `scripts/build_opinion_benchmark.py`; `items` are labeled, `unlabeled`
  wait for a label, each row carries its `current_judge` verdict),
  `content_cache.json` (fetched excerpts), `fixture_scores.json` (synthetic
  harness validation only), and generated `runs/`. Not read by any API or the
  static build.
- `data/quality/transcript_cache.json` - transcript digests keyed by
  `transcript_url`, plus short-lived failure records for a blocked or
  unavailable host. Local only (gitignored); the durable judgment store is
  what CI reuses.
- `data/quality/cache/` — cached judge responses keyed by payload hash, so
  threshold sweeps and reruns do not make new API calls.
- `data/quality/classified/<date>.json` — full local judged candidate pool for
  the edition (all Stage A candidates), with signals, category probabilities,
  and diagnostics. Gitignored; the compact `data/processed/classified.json`
  is the shared artifact.
- `data/quality/content_cache.json` — paragraph-extraction cache for the judge
  (canonical URL -> article paragraphs). Gitignored.
- `data/quality/pool/<run-date>.json` — committed per-day judged candidate
  pool for the editor decks, written by `pipeline/judged_pool.py` after every
  edition build. Top level: `date`, `schema_version`, `runs`, `updated_at`,
  `item_count`, `items` (keyed by normalized URL). Each row carries the item
  identity (`id`, `title`, `url`, `source`, `source_role`, `publisher_name`,
  `type`, `published`, `story_key`, `story_cluster_id`), the latest judge fields
  (`judge_score`, `judge_verdict`, `judge_category`,
  `judge_category_confidence`, `judge_signals`, `judge_evidence_chars`,
  `judge_error`, model/rubric/judged_at), `reader` when the judge answered the
  reader questions (`job`, `distance`, `measured`, `actionable`, `rubric`; a
  later run without labels keeps it), `desk_fit` when the judge answered the
  desk questions (`playbook`, `foundations`, `version`; kept the same way; on
  a past day's row it may come from the one-off backfill
  `scripts/desk_fit_backfill.py`, the same request and version),
  `prefilter_score`, `source_tune`,
  `type` and `release_tier` (derived with the Stage C rules for items outside
  the edition), `summary` (280 chars), `excerpt` (400 chars), `echo_count`/`source_count`
  for clustered stories, `summary_1line`, `why_it_matters`, `llm_category`,
  `matched_topics`, `freshness`, `time_decay_factor`, `image_url`, compact
  `also_covered` entries, `slot`, and run counters (`first_seen_run`,
  `last_seen_run`, `runs_seen`, `edition_runs`, `best_edition_rank`,
  `edition_slot`). Unjudged items are included without a score. Keyed by UTC
  run date, so a deck reads the run dates covering its published window and
  filters by `published`. Retention 14 days (`prune_runtime_data.py
  --pool-days`). A day that has a `daily-<date>.json` label file is kept for
  the `data/processed` window (45 days) instead, so the Brief scorecard can
  still replay a day the owner graded. Not read by any API or the static build.
- `data/quality/deck_benchmark/labels/<deck>-<window>.json` — committed owner
  grades for the deck selector benchmark and the Brief rank scorecard, written
  by `scripts/deck_replay.py --packet` and `scripts/feed_replay.py packet`
  (same format; the Brief packet's `picked_by` is its sampling stratum:
  variant/boundary/recap_outside/front): `deck`, `window`, `guide`, and `stories`
  keyed by `story_id` (`grade` 0/1/2 or null, `same_as`, `note`, `picked_by`
  published/selector/both, `title`, `url`, `source`, `judge_score`,
  `judge_category`, `summary`, `silver`). Reruns append and never change a
  grade. `runs/<deck>-<stamp>/report.{md,json}` are generated and gitignored.
- `data/quality/reader_trial/<name>/` - committed results of a live reader
  label trial (`scripts/reader_label_trial.py`): `round-<n>.json` (the model,
  the rubric version, the usage totals the API reported and the labels per
  reference card) and `report.{md,json}` (label distributions, the distance
  of labels and scores from the reference, stability across rounds). No raw
  API response is stored. Offline only.
- `data/quality/desk_trial/<name>/` - committed results of a live Jev desk
  trial (`scripts/desk_jev_trial.py`). `rows.json` (gitignored; `select`
  rebuilds it from git history): `bundles` (keyed
  `<desk>/<id>`: `ref` commit or `worktree`, `date`, `path`, `rows`) and
  `rows` keyed by normalized URL (`url`, `title`, `source`, `source_role`,
  `type`, `published`, `summary`, optional `content_excerpt`,
  `evidence_complete`, `transcript_url`, `video_id`, plus `bundles` and
  `evidence_from` `raw`/`bundle`). `answers.json`: `name`, `created_at`,
  `rubrics` (`gate`, `reader`, `desk_fit`) and `rows` keyed by normalized URL,
  each with `gate` (`score`, `verdict`, `category`), `reader` (`job`,
  `distance`, `measured`, `actionable`, `rubric`), `desk_fit` (probability per
  desk), `evidence_chars` and `error`; a null block was not asked or not
  answered. `report.md` summarizes it. `traction.json`: `checked_at`, `rows`
  keyed by normalized URL with the counts that apply to the URL
  (`hn_points`, `hn_comments`, `github_stars`, `hf_upvotes`, `arxiv_accepted`
  0 or 1; null is a read of nothing known) and `errors` (the failed reads by
  field, read again on the next run). `data/quality/desk_trial/desk_fit.yaml`
  holds the desk questions; `config/desk_fit.yaml` ships its `playbook` and
  `foundations` questions word for word. `<name>/cache/` (answer log, fetched
  text, raw responses) is gitignored. Offline only.
- `data/quality/desk_benchmark/` - the desk replay (`scripts/desk_replay.py`).
  `variants/*.yaml` (committed): replay variants, one mapping with `name` or
  `defaults` plus a `variants` list, per-desk overrides of `gate`,
  `hn_floor`, `wiki_rows`, `order` and `must_consider`; `variants/experiments/`
  holds grids outside the default run. `decisions-2026-12-08.md` (committed):
  the settled `desk_order` with its evidence and commands;
  `decisions-2026-12-08-round2.md` (committed): round 2 of the same rule.
  `cache/<desk>/`
  (bundle and output pairs from git history) and `runs/<name>/`
  (`report.json`, `report.md`) are gitignored. Offline only.
- `data/quality/desk_fit_backfill/<name>/` - gitignored state of a desk-fit
  backfill run (`scripts/desk_fit_backfill.py`; a run reads every other run
  directory's store and page text and writes only its own): `store.json` (its answers,
  keyed like `data/processed/desk_fit.json`, 30 days, 50,000 entries;
  `store-fixture.json` for a fixture run), `cache/evidence.json` (fetched page
  text and the evidence floor per item, the desk trial's layout),
  `cache/responses-<provider>/` (raw responses) and `log.jsonl` (one line per
  batch: `labelled`, `cached`, `failed`, `skipped`, `usd`, `at`). The pool
  files it stamps are the only output that is committed.

- `data/brief/<YYYY-MM-DD>.json` - the served Brief admission ledger, written
  by `pipeline/brief_ledger.py` after every feed build. Top level:
  `schema_version`, `date` (UTC), `timezone`, `updated_at`, `items` (keyed by
  story id) and `diagnostics` (gate/quota counters, plus
  `source_quota_exempted` and `role_quota_exempted`, the day's `changed` or
  `proven` stories the per-source guard or a role cap would have held had it
  counted every card, each summed over the day's runs;
  `stamped_previous_day`, the cards of yesterday's file the last run stamped
  with labels; and `rejected_quota_jobs`, each quota's rejections keyed
  `<quota>:<job>`, for example `source_quota:new`, where the job is a reader
  job, `release` or `unlabelled`). Each item carries the
  feed card fields (`id`, `title`, `url`, `source`, `source_role`, `type`,
  `published`, `summary_1line`, `why_it_matters`, `content_excerpt`,
  `llm_category`, `v2_slot`, `slot`, `also_covered`, `source_count`,
  `publisher_name` when the collector set one, and `brief` once
  `pipeline/summaries.py` wrote one; an opinion never has `brief`), the
  judge fields, the admission fields (`admitted_at`, `first_seen`, `last_seen`,
  `seen_count`, `utility`, `utility_basis`, `admission_rank`,
  `score_at_first_seen`, `rank_at_first_seen`), and `release_tier` for
  releases. `utility_basis` is `reader` (a non-release card with reader
  labels: `utility` and `score_at_first_seen` equal `reader_score`),
  `unlabelled` (utility 0) or `release:<tier>` (the tier's value in
  `config/brief.yaml` `release`: major 1.55, unknown 0.03, minor 0.02).
  Cards written before 2026-12-05 that are still unlabelled carry the old
  utility, an older `utility_basis` value and `freshness_at_admission` until
  they age out. One that already carries `reader_score` takes it as `utility`
  with `utility_basis: reader` on the first run of this code. A card whose pool row has reader labels also
  carries `reader` (`job`: changed, proven, new or noise; `distance`: core,
  adjacent or far; `measured` and `actionable`: probabilities from 0 to 1;
  `rubric`; `stale`, the stale-on-arrival factor, and `vouch`, the vouch
  factor, each only when it is under 1) and `reader_score` (0 to 1). Both are
  stamped once, at admission or on the first later run that finds labels, and
  rescored only when the vouch factor moves (below). A card can also carry
  `traction`: `{hn_points?, hn_comments?, github_stars?, hf_upvotes?,
  arxiv_accepted?}`,
  non-negative integers, absent when nothing is known, set by
  `pipeline/traction.py` on today's and yesterday's file every hourly run.
  When a labelled non-release card's vouch factor changes with it,
  `reader_score`, `utility` and `score_at_first_seen` take the new score
  (`brief_ledger.set_traction`). Each run stamps the day's file before it
  admits, and also stamps yesterday's file, so a card admitted late in the UTC
  day takes labels that reach the pool after midnight. A non-release card stamped after
  admission takes `reader_score` as its `utility` and `score_at_first_seen`
  and `utility_basis: reader` on that run. `reader_score` orders the Brief
  (`docs/product-specs/reader-order.md`) and `reader.job` decides whether the
  per-source admission guard and the role caps count the card
  (`docs/product-specs/live-feed.md`, "Reader labels"). A card that was not
  labelled has neither. `admitted_at` is the run timestamp of the build
  that admitted the story; a backfilled ledger reconstructs it from the pool
  `first_seen`. The writer never removes an item, skips a story already
  admitted within the previous 24h (including the previous two day files), and
  updates `last_seen`/coverage in place. Retention 3 days
  (`prune_runtime_data.py --brief-days`). The default `window=arrival`
  `/api/feed` path reads all retained files, keeps the latest admission for a
  story, and sorts the cards by `utility`, then newest admission first. The
  Brief lens then takes the reader order; every other lens takes the display
  caps. `pipeline/deck_candidates.py` joins it as `in_brief`.

## Feed API (`/api/feed`)
Response fields served from the admission ledger (rolling 24h) or the
accumulated ranked pool (calendar ranges):
- `filters.window` - `arrival` (rolling 24h by `first_seen`, served from the
  admission ledger when one exists, otherwise the run-pool fallback) or
  `published` (calendar ranges). The default client preset sends `arrival`;
  explicit `from`/`to` ranges and wider presets send `published`.
- `ledger` - present on the `window=arrival` path: `{files, updated_at,
  admitted}` describing the retained ledger files and the pre-window item
  count. Diagnostic only; the client does not render it.
- `label_counts` - per-section story counts for the homepage tabs:
  `{brief, platform, research, release, news}` (present on both the normal
  history path and the no-runs `mode: "latest"` fallback). Each value counts
  items inside the request's date/arrival window matching that one section lens
  (`brief` = everything except releases, mirroring the default tab), computed
  from the same pool as `items` before any reader-selected `label=` filter is
  applied - so tabs show what each section WOULD hold. Reflects the date
  window only, never search or client-side state.
- `items[].sid` - the story id (sha256 of the normalized URL, first 16 hex
  characters, `lib/story-sid.js`), the same id as `/story/<sid>`; the card's
  share link is `/s/<sid>`. Present on every card with a URL.
- `items[].beyond_cap` - `true` on a story kept in the window but outside the
  cap-compliant top mix of a capped view (every view except the 24-hour
  Brief; with it, `cap_reason`: `source` or `role`). These stories are still
  returned in `items` below the primary cards. The primary slice never
  removes a story to make room for a newer one. A Brief card never has it.
- `items[].score_at_first_seen` / `rank_at_first_seen` - the admission-time
  score and rank. On a run-pool view the score is the ranking score from the
  run when the story first entered the pool, and the API sorts by it, so a
  refresh cannot reshuffle an already-visible story; the card's
  ranked-because line displays it. On a ledger card the score is the
  admission utility, and the page shows no ranked-because line.
- `items[].reader` / `items[].reader_score` - the Brief ledger card's reader
  labels and score, passed through unchanged. Absent on a card that was not
  labelled. `reader_score` orders the Brief. `reader.vouch` is present when
  the vouch factor is under 1.
- `items[].traction` - the ledger card's outside pickup, passed through
  unchanged: `hn_points`, `hn_comments`, `github_stars`, `hf_upvotes`,
  `arxiv_accepted`. Absent
  when nothing is known.
- `items[].reader_seat` - Brief only: `changed`, `new`, `proven` or `fill`
  for a seated card, `ranked` for a labelled card after them,
  `unlabelled` for a card without labels (`lib/reader-order.js`).
- `items[].reader_held` - Brief only, on a `ranked` card that outscored the
  last of twelve full seats: `account`, `changed_limit`, `new_limit` or
  `judge`, the rule that kept it out. With a seat still free, only `account`
  can appear (a second post from one X account).
- `reader_labelled` - Brief only: how many of the window's cards are
  labelled, counted before `limit`.
- `reader_tuning` - the reader-tuning summary for the banner. Null on the
  Brief and on every ledger-served view; present only on run-pool views.
- `items[].also_covered` - up to 4 cross-source coverage entries
  `{source, url, title<=160}` per item, deduped by (source, normalized URL
  sans query/trailing slash), same-source and self-referencing entries
  excluded. Two sources feed it: pipeline enrichment (`pipeline/enrich.py`,
  max 4, excludes arxiv<->arxiv pairs) and server-side normalized-title
  clustering (`api/feed.js::clusterCoverage`) over the cached run pool -
  groups of 2-8 items sharing a normalized title of >=30 chars across >=2
  distinct sources (arxiv<->arxiv excluded there too), candidates sorted by
  `global_score ?? v2_final_score ?? final_score ?? score_at_last_seen ??
  score`. The cluster merge happens
  only on the English path, AFTER the localized (ko) snapshot overlay: the
  overlay's `source_hash` pins pooled items' own `also_covered`
  (tests/test_feed_api.mjs), so clustered entries must never leak into that
  hash or into the pooled objects themselves.

## Digest + publishing
- `data/digest/<YYYY-MM-DD>.md` — versioned daily digest markdown

## Durable reader-facing stores
- `data/stories/<YYYY-MM>.json` — append-only story store (only
  `config/removed_stories.json` takes a story out) keyed by
  `sid = sha256(normalized url)[:16]`; `data/stories/index.json` is the
  compact index bundled into the share endpoint
- `data/storylines/<slug>.json` + `index.json` — cross-day threads. When an
  agent-written narrative exists, `build_storylines.py` overlays an `editorial`
  block (`tldr` / `whats_new` / `why_it_matters` / `stale`) onto the detail file
  and a `{tldr, stale}` teaser onto the index row, plus a per-item `editor_note`
- `data/storylines/narratives/<slug>.json` — durable agent-written narrative
  sidecar (the editorial source of truth; never written by the pipeline, only
  overlaid). Carries a `covers_last_updated` + `covers_member_sids` staleness
  snapshot and a `coherent` bool. `coherent: false` with a `reason` is a veto:
  no narrative fields, and the build drops every cluster that shares 80% of its
  members with it. Written by the `storyline-editor` routine
- `data/storylines/rejected/grown.json` - `{<veto sidecar slug>: [sid, ...]}`,
  the members a rejected thread gained after its verdict and that are still in
  the window. Written by `build_storylines.py`; never served
- `data/storylines/input/latest.json` — bundle of storylines needing a narrative
  (new or stale), each with its timeline and prior narrative; what the agent
  reads on the inline path (excluded from deploys)
- `data/storylines/input/manifest.json` — the same rows without timelines or
  prior narratives (slug, label, counts, reason, `input_path`); what a fan-out
  orchestrator reads instead of `latest.json` (excluded from deploys)
- `data/storylines/input/by-slug/<slug>.json` — one self-contained work item
  (`{generated_at, window_days, storyline}`) per storyline needing a narrative;
  what a per-slug subagent reads. Cleared of no-longer-needed slugs on every
  builder run (excluded from deploys)
- `data/storylines/scout/candidates.json` — machine-built recall candidates
  (near-miss anchors + co-mention buckets) the `storyline-scout` routine reads;
  includes a `window_sids` validation allowlist so accepted links remain valid
  after they stop appearing as candidates
- `data/storylines/scout/links.json` — agent-confirmed thread links
  (`members` sids + `label_hint`). `build_storylines.py` applies each as a
  synthetic candidate through the same MIN_ITEMS/DAYS/SOURCES floor; a surfaced
  thread is flagged `via_scout`. Both scout files are excluded from deploys
- `data/daily/<YYYY-MM-DD>.json`, `data/weekly/<YYYY-Www>.json` — agent-written
  recaps; `index.json` + `latest.json` per dir; `input/` holds the article
  bundles the agent reads (excluded from deploys). Recap input and output
  articles preserve optional `publisher_name` and `publisher_domain` fields so
  renderers can credit the syndicated outlet instead of the aggregator feed.
  An output article may also carry `do_this`, `do_this_quote` and `topic`
  (`pipeline/recap_fields.py`; rules in
  `docs/product-specs/recap-playbook-integration.md`). An input bundle offers
  the slugs in `topics[]` (`topic`, `area`, `title`, `summary`), marks an
  article one of the last three recaps carried with `previously_covered` (the
  recap id) and `previous_title`, and counts those in its own
  `previously_covered`.
  Input bundles carry `late_arrivals` (articles flagged `late_arrival: true`:
  published up to 3 days before the window and first seen in a feed run the
  previous bundle did not read, which is a run after its `runs_through`,
  echoed as `late_arrival_cutoff`), `runs_through` (`run_at` of the newest run
  snapshot the bundle read; a bundle without it is cut at `generated_at`) and
  `deck_filters` (`types_dropped`, `hn_annotated`, and `hn_floor` with
  `min_points`, `min_age_hours`, `exempt_publisher`, `exempt_judge`,
  `dropped`, `exempted`, and `gate` with `removed_by`, counts by
  `category:<c>`, `filed`, `verdict:<v>` and `floor`). The `news` type admits by source
  role (`deck_quality.deck_admits`), so first-party posts typed `research` or
  `release` are in. All five desk bundles (daily, weekly, Playbook,
  Foundations, wiki) are gated and ordered by `pipeline/desk_order.py`
  (`config/decks.yaml` `desk_order`; `docs/product-specs/desk-order.md`).
  Every row carries `credible` (bool, the site's vouch rule: a source role
  outside `score.vouch.roles`, a URL on a `score.vouch.publishers` site, or a
  `traction` number at its threshold) and, when the stores know them,
  `traction` (as on a Brief card: the hourly traction run looks up every recap
  candidate that needs a vouch while it is in today's or yesterday's pool, and
  the builders read only the store), `hn_points` and `hn_comments`. A row whose
  judged pool row (`data/quality/pool/<date>.json`) has them takes its
  `story_key` and, when it had none, its `judge_score`. On daily and weekly a
  row whose pool row carries reader labels also gets `reader` (`job`,
  `distance`, `measured`, `actionable`, `rubric`, and `stale` and `vouch` when
  under 1) and `reader_score`, computed as on a Brief ledger card. Desk fit is
  joined from the pool row as an order input and never written into a bundle.
  Rows are in the desk order: the mean of the within-bundle percentiles of the
  desk's parts (daily and weekly `judge_score` and `reader_score`; Playbook
  and Foundations `judge_score`, desk fit and recency; wiki `judge_score` and
  recency), times the desk's factor for a row that is not credible, ties
  newest first; rows with no part last, newest first. `must_consider` lists
  the top of that order (`{url, title, source, judge_category, credible}`,
  plus `reasons` on a labelled daily or weekly entry: first `k` rows with a
  score, `judge_score` at least `desk_order.judge_floor` or unjudged, credible
  where the desk requires it, one per `event_group`, `story_key` or URL and
  per X account). The `desk_order` block reports `desk`, `pool_days`,
  `rows_in`, `rows_out`, `rubric`, `event_groups`, `labelled`, `desk_fit`,
  `credible`, `order` (`parts`, `credibility`), `errors` and
  `build_seconds`. When the step fails, `must_consider` is `[]`, rows carry no
  stamped fields and come newest first, and `desk_order.errors` says why.
  Input bundles also carry the joined judge fields described above, a
  `summary_source`, `deck_category`, `judge_category_hint`, and a `quality`
  audit block. By default (`config/decks.yaml` `decks.<deck>.bundle`, off
  with `--no-pool`) the builders append judged keeps for the window that no
  feed edition held (`pipeline/deck_bundle.py`); those articles carry
  `from_pool: true`, and the bundle's `pool_additions` object reports
  `enabled`, `added`, `capped`, `capped_by_type`, `verdicts`,
  `pool_candidates`, `from_pool_files`, `by_type`, `by_role`, `excluded_by_role`
  (or `error`). Articles whose titles name exactly one configured model family
  at the same version share an `event_group` (`kimi|3.1`;
  `config/decks.yaml` `collapse.event_models`; release items are never
  grouped). With additions off (`--no-pool` or config) the bundle has no
  `pool_additions`; `event_group` is set either way. With `--selector`, a bundle also carries `selection`
  (`pipeline/deck_select.py`): `deck`, `budget`, `min_utility`, `candidates`,
  `stories`, `eligible`, `shortlist` and `bench` cards (`story_id`, `url`,
  `title`, `source`, `source_role`, `type`, `published`, judge fields,
  `category`, `utility`, `utility_parts`, `source_count`, `member_urls`; bench
  cards add `bench_reason`), `by_category`, `by_role`, `by_source`, `window`
  and `candidate_diag`. The recap skills do not read it yet.
  A daily or weekly recap may also carry `video: {youtube_id, title?, duration_s?}`
  (written by the `daily-video` / `weekly-video` routine after a successful YouTube
  upload; `youtube_id` is the 11-character id). Only the id is stored, never the
  video file. Both validators enforce the id; the weekly index does not carry it.
- `data/i18n/ko/daily/<YYYY-MM-DD>.json`, `data/i18n/ko/weekly/<YYYY-Www>.json` —
  Korean recap translations, now written by the recap agent routines with
  `pipeline/recap_i18n.py` (same artifact format as the other surfaces:
  `locale`, `source_path`, `source_hash`, `translated_at`, `model`,
  `review_status`, `title`, `description`, `intro`, `highlights`,
  `categories[].{name,summary,articles[].{url,title,summary,do_this?}}`). Read by the
  `/ko/` recap pages and the Korean email edition. `source_hash` ignores the
  recap's `video` field.
- `data/community/daily/<YYYY-MM-DD>.json`, `data/community/weekly/<YYYY-Www>.json` —
  agent-written Community posts, one per published recap: `{kind, edition,
  generated_at, source_generated_at, threads: {en: {style: "reddit", …}, ko:
  {style: "dcinside", …}}}`. Each thread has `board`, `title`, `author`, optional
  `tag`/`score`, `body`, `refs` (recap article URLs only), and `comments[]`
  (`author`, `tag?`, `score?`, `body`, `refs?`, `is_op?`, one level of
  `replies`). Validated and rendered by `pipeline/community.py`; not synced to R2. Spec:
  `docs/product-specs/community.md`
- `data/community/index.json` - the published Community posts: those
  `community.validate()` accepts that have an English thread, as a list of
  `{kind, edition, period, generated_at}` (`period` is the daily `date` or the
  weekly recap's `end`), newest `period` first, then `kind` and `edition`
  descending. Written by `community.write_index` from
  `render_static_pages.py::render_community_pages`; an unchanged tree rewrites
  identical bytes. Read by `lib/editorial-catalog.js` and
  `pipeline/home_sections.py`; not synced to R2.
- `data/daily/state.json` — `build_daily_input.py`'s automatic-mode cursor:
  `last_checked_date` (latest UTC day published or confirmed empty) and
  `skipped_dates` (audit trail of confirmed-empty days). Only the script's
  no-`--date` mode advances it; excluded from deploys
- `data/playbook/<YYYY-MM-DD>.json` — agent-written **Playbook editions**: a
  batch of actionable cards for agent builders. Every card has
  `{id, kind, title, problem, apply, result, topic_url}`. `source-backed` cards additionally
  require `{source_url, source_sid, evidence}` and may be embedded in recaps;
  `evidence` is `{kind, note}`, plus `quote` (the source's words) in editions
  from 2026-12-26;
  `evergreen` cards remain Playbook-only. `topic_url` must name a topic in
  `data/wiki/index.json`; that topic's page lists the card
  (`pipeline/topic_links.py`). `index.json` +
  `latest.json` rebuilt by `.agents/skills/playbook/scripts/build_playbook_index.py`;
  `input/` holds the article bundles the agent reads (excluded from deploys;
  they carry `must_consider`, `desk_order` and `deck_filters` as the recap
  bundles do, plus `topics`, the `topic_url` choices, each with its `published_cards`; rows carry no `reader`
  fields). Served at `/playbook` via `/api/playbook`
- `data/playbook/source-index.json` — deterministic lookup keyed by durable
  story `source_sid`. Contains only validated source-backed cards plus their
  edition id; consumed by static and dynamic daily/weekly recap renderers.
- `data/playbook/lab/<slug>.json` - validated Agent Skill Lab pilot records.
  `state: protocol` is allowed only for edition zero and cannot contain runs or
  a verdict. `state: published` is allowed for result editions 1 through 3 and
  contains the pinned environment, exactly three comparison conditions, at
  least three raw runs per condition, artifact references, limitations, a
  verdict, and a recommendation. Published records pin the reasoning effort and
  the tested skill's public source, revision, and SHA-256 digest; the minimal
  and full instruction artifacts also carry distinct digests. Displayed success
  counts and medians are derived from the raw runs, not authored into the
  record. Artifact links must be credential-free HTTPS URLs without query or
  fragment components, or same-origin paths under `/lab-artifacts/`. Same-origin
  files live in `web/lab-artifacts/`, use only `.json`, `.jsonl`, `.md`, or
  `.txt`, and must exist when the store is built. The deploy stages only files
  referenced by validated records at the root and mirrored `/web/` paths, both
  with sandboxing and MIME-sniffing protections. Local pinned-skill and
  instruction files must match their authored SHA-256 digests.
- `data/playbook/lab/{index,latest}.json` - deterministic derived views written
  by `pipeline/build_skill_lab.py` only after every root-level Lab record passes
  validation. Each index row carries `content_sha256`, and each derived file is
  replaced atomically. The Vercel build and serving boundaries reject stale
  source/index pairs. `data/playbook/lab/drafts/` is ignored by the builder and
  excluded from deployment. Served through `/api/playbook?lab=...`; the full
  reader surface is `/playbook/lab/<slug>`.
- `data/i18n/<locale>/<surface>/<id>.json` — pre-translated static-page
  artifacts. Current surfaces are `daily`, `weekly`, `story`, `storyline`,
  `topic`, and `foundations`. Each artifact carries `{locale, source_path,
  source_hash, translated_at, model, review_status, title, description, ...}`;
  daily/weekly artifacts may also carry field-complete translated `intro`,
  `highlights`, `categories[].{name,summary}`, and
  `categories[].articles[].{title,summary}` overlays. `pipeline/render_static_pages.py`
  recomputes `source_hash` from the current English source and renders only
  fresh artifacts to `web/<locale>/...`. Artifacts written by
  `scripts/translate.py` since 2026-12-05 also carry `translated_from:
  {version, fields: {<address>: <hash>}}`: one entry per translated field, keyed
  by its address in the artifact (`title`, `entries[3].html`), with the first 16
  hex characters of the SHA-256 of the exact English it was translated from.
  `version` is `surfaces.static.field_version` in `config/translation.json`. The
  next run reuses the stored translation of every field whose English hash
  matches. The renderer, `i18n_hash_matches` and the email ignore the key; an
  artifact without it is valid and is translated whole on its next refresh.
  APIs remain English in v1. Operating
  guide: `docs/how-to/add-pretranslated-pages.md`; candidate exporter:
  `pipeline/export_i18n_candidates.py`.
- `data/i18n/<locale>/feed/cards.json` — per-card translations of the English
  home feed, separate from static-page artifacts. Shape: `{locale, updated_at,
  cards: {<translation_key>: {source_hash, model, translated_at, last_seen,
  title, summary_1line, why_it_matters, brief, brief_source, also_covered[{url,
  title}]}}}`. `brief` is the localized 3 to 5 sentence brief (`""` when the
  card's page text is under `translator.BRIEF_MIN_CHARS`), and `brief_source`
  hashes the page text it was written from.
  `translation_key` is the card URL without a trailing slash. `/api/feed?locale=`
  overlays an entry onto a live card only while `source_hash` equals the card's
  current English hash; entries unseen for 14 days are pruned. Written by
  `pipeline/build_localized_feed.py` through `pipeline/card_store.py`.
  `pipeline/render_static_pages.py` ignores `data/i18n/<locale>/feed/**`.
  `scripts/r2_sync.py` publishes `cards.json` and the Worker preloads it for
  `api/feed.js`.
- `data/i18n/<locale>/briefs/<x>.json` - durable archive of story briefs in
  every language, English included (`en`), read by the daily and weekly recap
  pages and the daily email (`pipeline/brief_archive.py`). Shape: `{<sid>:
  {brief, brief_source, written_at}}`, keyed by `story_store.story_sid` of the
  story URL and sharded by the sid's first hex digit `<x>` (`0`..`f`).
  `brief_source` hashes the text the brief was written from (the English
  `evidence_hash`, or a translated card's `brief_source`). Upsert only: entries
  are never pruned, and a shard is rewritten only when one of its briefs
  changes. English entries are written by `pipeline/summaries.py` on every
  store save, localized ones by `pipeline/build_localized_feed.py`. Committed
  by the feed run; not in the R2 allowlist (`pipeline/render_static_pages.py`
  treats `briefs/**` as a non-page surface).
- `data/i18n/<locale>/updates/titles.json` — per-item translations of the
  Editor's Desk catalog. Shape: `{locale, updated_at, items: {<catalog item id>:
  {source_hash, translated_at, title, summary, origin{title, summary}}},
  links: {<catalog item id>: "/<locale><href>"}}`. `links` lists the items whose
  page exists in the locale; the API returns it as `localized_href`.
  `source_hash` is the sha256 of the English `{summary, title}`; `origin` names
  each field's source, `artifact` (a current Korean recap, storyline, topic,
  foundation or playbook artifact) or the translator model. `/api/updates?locale=`
  overlays an entry only while `source_hash` equals the item's current English
  hash. Entries for items that left the catalog are dropped. Written by
  `pipeline/build_localized_updates.py`. `pipeline/render_static_pages.py`
  ignores `data/i18n/<locale>/updates/**`. `scripts/r2_sync.py` publishes it and
  the Worker preloads it for `api/updates.js`.
- `data/i18n/translation_spend.json` — **pipeline-only** USD ledger for every
  Claude call, shared by the live feed translation, the static-page translator
  and the card summaries (`surface` is `feed`, `static` or `summary`;
  `pipeline/translator.py` `Ledger`); never added to `vercel.json`
  `includeFiles`. Shape: `{month: "YYYY-MM", usd, history: [{at, key, surface,
  usd, batch?}], settled_batches?: [id]}`. `batch: true` marks a half-price
  batch request, and `settled_batches` the last 500 batches already counted.
  A batch not settled yet is not in `data/`: its record is `batch.json` on the
  branch `i18n-batch/<batch id>` of origin (`pipeline/translation_batches.py`).
  `usd` is the spend this UTC month and resets to 0 on rollover;
  `history[]` is a bounded (last 200 entries) audit trail of calls, not a source
  of truth. It is a record, not a cap: the Anthropic API key's limits bound
  spend. The file is re-read on every operation. See
  `docs/product-specs/localized-live-feed.md` ("Translation Spend") and
  `docs/how-to/translation-budget-and-quota.md`.
- `data/i18n/static_runs.json` — pipeline-only receipts for paid static
  translation runs (`scripts/persist_static_i18n.py`). Shape: `{static_runs:
  {"actions-<run-id>-<attempt>": {sha256, locales, at, usage}}}` (receipts
  before 2026-12-05 hold one `locale` instead of the `locales` list; receipts
  before 2026-12-06 also hold `lost_outputs` and `lost_payloads`). A receipt
  makes publishing a checkpoint again a no-op. A run that saved nothing has no
  receipt. `lost_outputs`/`lost_payloads`, added by hand in a reconciliation,
  stop `scripts/translate.py` from buying a lost output again. An unpublished
  run is not in `data/`: it is a commit on the branch
  `i18n-checkpoint/<run-id>` of origin, deleted once published. `usage` is `{spend: {period, usd}}` for new receipts;
  receipts from the Google era carry character counts. Not served or bundled.

## Agent-engineering wiki (`data/wiki/`)
LLM-curated obstacle→solution knowledge graph (Karpathy's LLM-wiki pattern).
Source of truth is markdown; `index.json` is the only file served/bundled.
- `data/wiki/obstacles/<slug>.md`, `data/wiki/solutions/<slug>.md` — topic
  pages. YAML front matter (`slug`, `kind` obstacle|solution, `title`, `area`
  (required, one of the 11 in `config/wiki_schema.md`), `status`, edge lists `solutions:`/`obstacles:`, `related_storylines:`,
  optional overview `evidence:`, `updated`, `themes: [{key,title,summary}]`) + a
  word-capped body with only `TL;DR`, `State of the art`, `Trade-offs`
  (solutions), `Why it matters for platform engineers`.
- `data/wiki/entries/<slug>/<YYYY-MM-DD>-<name>.md` — one dated development per
  file: front matter `title`, `date` (= filename date), `theme` (a key on the
  topic page), `evidence` (1-6 story sids), optional `also` (other topic slugs);
  body ≤130 words. The file stem is the entry's anchor on `/topic/<slug>`.
  Format/invariants in `config/wiki_schema.md`. A page with a `## What to do`
  guide compiles to `question` and `guide: {week?: {html}, steps: [{n,
  title, html}]}` on its node in `index.json`. A `## Patterns` catalog compiles
  to `patterns: {html, groups: [{title, html, items: [{id, title,
  flow: [{agents: [name]}], repeat?, html, checked, sites: [host]}]}]}`.
- `data/wiki/index.json` — compiled by `pipeline/build_wiki.py`: `{generated_at,
  areas:[{area,label,obstacles:[slug],solutions:[slug]}], latest_entries:[{id,topic,topic_title,
  kind,date,title}], nodes:{slug:{slug,kind,title,area,status,summary,
  sections:[{heading,html}], themes:[{key,title,summary,count}],
  entries:[{id,topic,date,title,theme,html,evidence:[{sid,title}],
  also:[{slug,title}]}], cross_entries:[{id,topic,topic_title,date,title}],
  entry_count, latest_entry_date, solutions:[{slug,title}], obstacles:[…],
  related_storylines:[{slug,label}], evidence:[{sid,title}], updated}}}`.
  `entries` are newest first; `evidence` is the de-duplicated union of overview
  and entry sources; `updated` is the later of the page's `updated` and its
  newest entry. The build symmetrizes edges and fails on any schema violation.
  Served by `/api/topics` and rendered to `web/map.html` +
  `web/topic/<slug>.html`.
- `data/wiki/index.md` — human catalog, generated by `build_wiki.py` (do not
  hand-edit). `data/wiki/log.md` — append-only activity log (one short line per
  curator run). `data/wiki/input/latest.json` — `wiki-curator` ingest bundle
  (`stories`: one row per recent story whose text matches an area,
  with `areas`, every matching area in `AREA_CUES` order, judge annotations
  and `credible`, in the desk order; stories a topic already cites are gated
  out, so rows have no `filed_in` unless the order failed open; plus `topics`,
  an optional per-topic `focus` dossier, `quality`, `must_consider`,
  `desk_order` and `deck_filters`; excluded from deploys).

## Agent Builder Foundations (`data/foundations/`)
Agent-curated concept explanations; markdown is the source of truth and
`index.json` is the only file served/bundled.
- `data/foundations/concepts/<slug>.md` — one concept. Front matter: `slug`,
  `title`, `question`, `summary` (≤45 words), `status`, `cluster`, `updated`,
  `audience`, `math_depth`, `related_topics`, `related_playbook_cards`,
  `related_storylines`, and `evidence` (1-12 entries: `id`, `kind`, `title`,
  `url`, optional `sid`, `added` date, `note` ≤80 words; `story` entries carry
  `sid`, `storyline` entries `slug`). Body: word-capped sections (no
  `Evidence` section). Contract: `config/foundations_schema.md`.
- `data/foundations/index.json` — compiled by `pipeline/build_foundations.py`:
  `{generated_at, clusters:[{slug,label,concepts}], recent_evidence:[{concept,
  concept_title,id,title,tier,kind,added}], concepts:{slug:{slug,title,
  question,summary,status,cluster,cluster_label,updated,latest_evidence_added,
  audience,math_depth,sections:[{heading,html}],evidence:[{id,kind,tier,title,
  note,added,url?,sid?,slug?}],related_topics,related_playbook_cards,
  related_storylines}}}`. Evidence is newest `added` first; `updated` is the
  later of the page's `updated` and its newest evidence. Served by
  `/api/foundations` and rendered to `web/foundations.html` +
  `web/foundations/<slug>.html`.
- `data/foundations/input/` — curator input bundles (candidate stories with
  `cited_in`, judge annotations and `credible`, in the desk order, plus
  `must_consider` (always `[]`: the desk's `k` is 0), `desk_order` and
  `deck_filters`, current concepts with
  evidence dates); excluded from deploys.

## Model Release Radar (`data/models/`)
The served copy, `web/models-data.json`, is this artifact joined with
`pricing.json`. It adds `agent_mix` (the typical agent run from
`config/models.yaml`) and `primary: true` on the one row per `url_slug` that
every page shows.

Deterministic model-release data joined from first-party announcements,
LMArena (keyless), Artificial Analysis (when `AA_API_KEY` is configured),
and DeepSWE / Datacurve
(keyless, scraped - see below). Written by `pipeline/collect_models.py
collect`; config in `config/models.yaml`.
- `data/models/latest.json` - `{generated_at, sources: {lmarena,
  artificial_analysis, first_party, deepswe}, models: [...], axis_metric_options: [...]}`.
  `sources.*` carries `{available, attribution, url, publish_date?}` per
  source (Artificial Analysis and DeepSWE attribution are mandatory wherever
  their data is displayed); `sources.artificial_analysis.url` is the public
  attribution link, and the source additionally carries `{api_url, tier,
  intelligence_index_version}` from the v2 list response (2026-10-06);
  `sources.deepswe` additionally carries
  `{generated_at, n_tasks_in_set}` - the DeepSWE leaderboard run's own
  metadata, not this collector's run time. Each model row: `{slug, name,
  base_slug, variant_label, organization, license, open_weights,
  release_date, context_window_tokens, parameters_total, parameters_active,
  price_input_per_1m, price_output_per_1m, price_blended_per_1m,
  arena_elo_overall, arena_elo_coding, arena_votes, arena_rank_overall,
  arena_rank_coding, aa_intelligence_index, aa_coding_index (retired
  2026-10-24 - still collected for history, no longer any reader surface),
  median_output_tokens_per_second (since 2026-12-10 AA's
  `performance_v3.mean_output_tokens_per_second`, a mean; the key name is
  kept), official_url, joined_sources,
  display_name, benchmarks, url_slug, frontier, deepswe_pass_at_1,
  deepswe_ci_lo, deepswe_ci_hi, deepswe_n_runs, deepswe_cost_per_task_usd,
  deepswe_median_cost_usd, deepswe_output_tokens}`.
  `url_slug` (added 2026-08-16, corrected to per-base-model grouping the
  same day - see `docs/design-docs/decision-log.md`) is the stable,
  human-readable, URL-safe identifier `/models/<slug>` detail pages and
  `api/models.js`'s `?slug=` lookup use - matches `SLUG_RE`
  (`^[a-z0-9][a-z0-9-]{0,80}$`) and is assigned ONE PER BASE MODEL
  (`base_slug` group), never per row: every reasoning-effort variant of the
  same underlying model (`"claude-opus-5-max"`, `"claude-opus-5-high"`, ...)
  shares the SAME `url_slug` (`"claude-opus-5"`), matching the one detail
  page per real model the product needs and the collapse
  `web/models.html`'s "+N variants" badge already performs. A collision
  (a numeric `-2`/`-3`/... suffix, never dropped, never random) can only
  happen between two genuinely DIFFERENT base models whose clean names
  match - not between variants of one model, which can never collide with
  each other since they already share one slug. `url_slug` is STABLE
  across refresh runs: derived purely from a `base_slug` group's own
  identity (a deterministically-chosen representative row's
  `display_name` -> `name` -> `slug` fallback chain), never from list
  position/order/run timestamp, so retiring one upstream variant never
  renumbers its surviving siblings or any unrelated model - see
  `pipeline/collect_models.py::assign_url_slugs`. Distinct from the
  existing `slug` field (a normalized JOIN key, e.g. `"claudeopus5max"`,
  one per ROW, never guaranteed human-readable or dash-separated);
  `url_slug` is the presentation/routing identifier, one per MODEL (e.g.
  `"claude-opus-5"`).
  `frontier` (added 2026-08-16, per-base-model correction same day; scope
  narrowed 2026-08-17 to metrics with a MEASURED per-task cost) is the
  server-side Pareto frontier answer, computed once so the ranked list,
  detail pages, static renderer, and chart all read one answer instead of
  independently re-deriving it (and risking disagreement) - shape:
  `{<metric_key>: {cost_field, cost_basis, on_frontier, dominated_by:
  [<url_slug>, ...]}, ...}`, one entry per BASE MODEL (one per `url_slug`,
  matching the grouping above) per metric in `config/models.yaml`'s
  `frontier_metrics` list (config-driven). `cost_field` names which model
  field was paired against that metric as its cost axis; `cost_basis` names
  what KIND of cost that is, and is now the gate on whether a metric may
  claim a frontier at all - a raw per-1M-token price is NOT a fair X axis
  for an agentic benchmark score, because the cost of running a task
  depends on how many tokens and steps a model actually spends, not just
  its per-token rate (proof from live DeepSWE data, 2026-08-16:
  claude-opus-5 costs $11.84/task at "max" reasoning effort and $3.29/task
  at "medium", yet both price identically at $10/1M tokens). As of
  2026-10-24, `frontier_metrics` names two entries: `aa_intelligence_index`
  paired with `price_blended_per_1m` under
  `cost_basis: "per_token_price_proxy"` (the token-efficiency frontier
  restored 2026-09-24), and `deepswe_pass_at_1` paired with
  `deepswe_cost_per_task_usd` under `cost_basis: "measured_per_task"`
  (DeepSWE's own real dollar cost per task - see the `deepswe_*` fields
  below). `aa_coding_index` was removed from this list on 2026-10-24: AA
  froze that field on 2026-09-11, so a coding frontier would have contained
  only pre-September models. The raw AA benchmarks were removed 2026-08-17
  and remain out. The displaced scores still display where they always have
  (the ranked list still ranks by AA intelligence index by default, and
  the detail score table still shows the AA intelligence index - see
  `pipeline/render_static_pages.py`'s `model_scores_section`);
  `aa_coding_index` is no longer rendered on any reader-facing surface.
  Coverage dropped accordingly: DeepSWE covers roughly two dozen of the
  ~150+ tracked models (verified live 2026-08-16), a smaller but honest
  frontier. The `cost_basis` machinery itself is unchanged and stays
  config-driven for exactly this reason - a future benchmark that gains a
  real per-task cost source lights up here automatically with a
  `config/models.yaml` change, never a code change. Computed in two phases:
  (1) per-variant Pareto-optimality (no OTHER row - excluding a sibling
  variant of the SAME model, which can never count as a dominator now that
  variants share a slug - is cheaper-or-equal AND at least as capable, with
  at least one strict improvement); (2) per-model aggregation, where a base
  model is `on_frontier` if ANY of its variant rows is, and `dominated_by`
  is the deduplicated, nearest-cost-first union of every non-frontier
  variant's dominators (themselves mapped to their own per-model
  `url_slug`), capped at `config/models.yaml`'s `frontier_dominated_by_cap`
  (5 today) - populated only when the model itself is off the frontier, so
  it can never name itself. A model missing either the metric or its
  paired cost field on every one of its variant rows is simply ABSENT from
  that metric's entry - never written with a null/false placeholder,
  matching the `price_blended_per_1m`/zero-price precedent below: a missing
  value is never treated as a comparable number. See
  `pipeline/collect_models.py::compute_frontier` for the full contract,
  including the documented, verified agreement with `web/models.html`'s
  client-side `paretoFrontier()` walk.
  `deepswe_pass_at_1`, `deepswe_ci_lo`, `deepswe_ci_hi`, `deepswe_n_runs`,
  `deepswe_cost_per_task_usd`, `deepswe_median_cost_usd`,
  `deepswe_output_tokens` (added 2026-08-17) are DeepSWE / Datacurve's
  measured agentic-coding-benchmark result for this model, sourced from
  `sources.deepswe` (scraped from a React Flight payload embedded in
  DeepSWE's leaderboard page HTML - no documented JSON API exists, see
  `pipeline/collect_models.py::parse_deepswe_html` and
  `config/models.yaml`'s `sources.deepswe` comment). `deepswe_pass_at_1` is
  a 0-1 fraction (DeepSWE's pass@1 on its held-out agentic coding task set);
  `deepswe_cost_per_task_usd` (DeepSWE's `mean_cost_usd`) is the ONLY
  measured-not-proxied cost field in this artifact and is what
  `frontier_metrics` pairs `deepswe_pass_at_1` against;
  `deepswe_median_cost_usd` is kept alongside it for reference.
  `deepswe_ci_lo`/`deepswe_ci_hi` are the 95% run-to-run confidence interval
  on `pass_at_1`; `deepswe_n_runs` is how many repeated whole-benchmark
  passes that interval is computed over; `deepswe_output_tokens` is
  DeepSWE's median output-token count for the task set. Joined on
  `(url_slug, variant_label)` directly against DeepSWE's own
  `(model, reasoning_effort)` values, which already match this module's
  naming conventions (verified live 2026-08-16, no normalization/alias
  layer needed, unlike the LMArena/AA join) - falling back to any DeepSWE
  row for the same model when the row's own reasoning-effort variant has no
  exact match. All seven fields are null (never invented) for a model
  DeepSWE has not measured.
  `benchmarks` (added 2026-08-16) is a dict of raw Artificial Analysis
  per-model benchmark scores (`{"livecodebench": 0.878, "tau2": 0.657, ...}`),
  stored exactly as AA reports them - purely additive alongside
  `aa_intelligence_index` (the blended composite still rendered) and the
  retired `aa_coding_index` (history only). WHICH benchmarks are persisted
  is config-driven
  (`config/models.yaml`'s `sources.artificial_analysis.benchmarks` list,
  never hardcoded in `pipeline/collect_models.py`, since AA adds/renames
  benchmarks over time) via `extract_aa_benchmarks`. A benchmark AA reports
  as null for a model is OMITTED from that model's `benchmarks` dict (never
  zero-filled or invented); a model with no benchmark data gets `{}`. The
  Artificial Analysis Free endpoint carries no per-benchmark scores, so on
  that tier every row's `benchmarks` is `{}` (2026-10-06). SCALE
  WARNING: every value in `benchmarks` is a 0-1 fraction, a completely
  different scale from the ~0-100 `aa_intelligence_index`/`aa_coding_index`
  composites. No surface renders the dict today: the model detail page's
  Artificial Analysis table lists only the intelligence index (raw
  per-benchmark rows were removed 2026-10-24 after the v2 Free migration
  left them permanently empty), and `/models` has no chart. The collection
  path stays in place as the slot a higher tier would populate.
  `axis_metric_options` (added 2026-08-16, top-level array alongside
  `models`, not per-row) is the config-driven list of capability metrics a
  chart Y-axis toggle once offered - `config/models.yaml`'s
  `axis_metric_options`, emitted verbatim by `build_output`. Each entry is
  `{key, label, source, scale}`: `source` is `"benchmarks"` for a key read
  from a model row's `benchmarks` dict; `scale` is `"index"` (~0-100) or
  `"fraction"` (0-1). The `aa_coding_index` entry was removed on
  2026-10-24 (AA froze the field on 2026-09-11). No page reads the list
  today: the `/models` ranked list has no chart, and the model detail page's
  chart is fixed to DeepSWE pass@1 vs. measured cost per task
  (`frontier_metrics`). It remains in the artifact so a future
  benchmark-backed capability selector would not need a schema change.
  `display_name` (added 2026-08-06) is the clean, human-readable BASE model
  name for presentation only - the row's `name` field is whichever source's
  raw string a collapsed row's representative happened to come from (an
  Artificial Analysis verbose variant string, or a LMArena lowercase-dashed
  slug), so a single list otherwise mixes naming conventions and repeats
  variant text the `variantCount`/`"+N variants"` presentation already
  communicates. Computed once by
  `pipeline/collect_models.py::derive_display_name`: prefers Artificial
  Analysis's own name (title-cased, human-written) when the model has any AA
  contribution, stripping only a *recognized* variant (the same
  `variant_vocabulary` match as `base_slug`/`variant_label`, so the three
  fields never disagree); otherwise conservatively titlecases a LMArena
  slug via `config/models.yaml`'s `acronym_casing` map (never a hardcoded
  Python list), never re-casing a word that already carries a capital
  letter and never losing a version number. Additive only - `name` is
  unchanged and remains the join key / raw source string; `display_name`
  falls back to `name` verbatim if the computation ever yields nothing
  usable, so it is never null while a name exists.
  `base_slug`/`variant_label` (added 2026-08-06) split a row's `name` into
  the model's identity with any reasoning-effort variant stripped
  (`base_slug`, e.g. `"gpt56sol"`) and that variant's label (e.g.
  `"medium"`, or null when the name carries no recognized variant) - see
  `pipeline/collect_models.py::derive_base_variant` and `config/models.yaml`'s
  `variant_vocabulary`. A parenthetical may also carry configuration-only
  clauses alongside the effort clause ("Claude Fable 5.1 (Adaptive Reasoning,
  High Effort, Default Fallback)"); those are dropped first via
  `variant_vocabulary.ignorable_qualifiers` (also config-driven) so the effort
  clause still matches - otherwise the whole parenthetical stays in
  `base_slug` and each effort level becomes its own "model" on `/models`.
  Every row keeps its own full identity and is still
  emitted; `web/models.html` uses these as grouping keys
  to collapse variant-spam rows to one per real model for presentation only.
  `organization` is normalized through `config/models.yaml`'s
  `organization_aliases` so the same real-world lab never splits into two
  values across the two sources. `price_input_per_1m`/`price_output_per_1m`/
  `price_blended_per_1m` are null both when a source never published a price
  AND when a source published exactly `0` (treated as "undisclosed," not
  "free" - see `zero_price_to_null`) - a price of 0 is otherwise undefined on
  the /models page's log-scale price axis. `open_weights` is null unless
  derivable (an explicit Artificial Analysis boolean, or a classifiable
  LMArena `license` string); `parameters_*` is null for undisclosed closed
  models (no rumored figures, per the anti-hype contract). `joined_sources`
  lists which source(s) contributed the row (`["lmarena"]`,
  `["artificial_analysis"]`, `["first_party"]`, or a combination) so join
  gaps stay visible. `first_party` records are derived from configured
  vendor-owned sitemap pages and provide only `release_date` and
  `official_url`; benchmark, price, and capability fields remain null until
  independent sources publish them.
- `data/models/history/<YYYY-MM-DD>.json` - one dated snapshot of the same
  shape per collector run, for score-delta tracking.

The pages read one static file, `web/models-data.json` (`{generated_at,
sources, models}` with pricing applied), written by
`render_static_pages.write_models_static_json`. No smaller slice is published.

## Skill Radar (`data/skills/`)
Census and ranking behind the planned `/skills` page
(`docs/ideas/agent-skill-radar.md`). Written by `pipeline/collect_skills.py run`
(config `config/skills.yaml`), refreshed 6-hourly by `skills-refresh.yml`.
`/skills` reads `latest.json` at build time and ships pre-rendered static pages;
no API route or R2 key is involved (see `docs/ideas/agent-skill-radar.md`).

- `data/skills/repos.json` - `{schema_version, generated_at, family_names,
  repos: {"<owner>/<repo>": {...}}}`. Repo fields: `{id, full_name, owner,
  description, stars, forks, open_issues, created_at, pushed_at, archived, fork,
  license, topics, default_branch, first_seen, discovered_via, skill_files,
  unique_skills, layouts, truncated, inventory_at, inventory_pushed_at,
  skills: [...]}`. Only repos with at least one skill are stored.
  `inventory_pushed_at` is the `pushed_at` the tree was last read at; the
  collector reads the tree again only when `pushed_at` differs from it.
  `skill_files` counts raw `SKILL.md` paths; `unique_skills` counts distinct
  skills after collapsing per-harness vendored copies (one skill was vendored 15
  times, once per harness dir); `discovered_via` records which sweeps found the
  repo (`seed|momentum|topic|family|launch`); `layouts`/`locales` describe how the repo
  ships them; `first_seen`/`last_seen` drive retention. Each skill is
  `{name, copies}` only: bodies are never fetched, and per-copy paths/shas were
  most of the artifact size with no reader. Capability is assigned in memory at
  board time, not persisted here.
  Retention: repos unseen for `discovery.retention_days` (45) and history
  snapshots older than `discovery.history_retention_days` (90) are pruned.
- `data/skills/families.json` - `{families: {"<slug>": {id, lead, members, stars,
  forks, unique_skills, created_at, pushed_at, practitioner}}}`. Membership is
  skill-name containment plus explicit pointers; a shared repo-name token is
  required before content overlap is trusted.
- `data/skills/history/<date>.json` - `{"<full_name>": {stars, forks, skills}}`
  daily snapshot. It is the only input to velocity, so it must keep accumulating
  before the Rising lane has anything real to rank.
- `data/skills/latest.json` - the board: `{lanes: {rising, shelf, practitioners},
  capabilities: [...], counts}`. Rising and Shelf are ranked by separate models
  (velocity/family-spread vs adoption/fork-ratio/durability), and a family never
  appears in both. A row of any lane is the family's whole record (`id`, `lead`,
  `members`, ...), which is what its `/skills/<id>` page is rendered from; a
  practitioner row written before 2026-12-07 holds only `family`, `setup` and
  four numbers, and gets no page and no link. Capability entries carry
  `provisional: true` when keyword matching, not the LLM pass, assigned most of
  the group.
- `data/skills/state.json` - shelf hysteresis memory (`{shelf: {"<id>": {score,
  at}}}`), so an entry leaves only after its score decays past the margin.
- `data/skills/capability_cache.json` - `{"<content_hash>": {capability, source,
  at}}`, so the optional LLM assignment pass only pays for changed skills.
- `data/skills/launches.json` - `{schema_version, generated_at, launches:
  {"<owner>/<repo>": {full_name, id, url, description, created_at, first_seen,
  detected_at, stars, forks, age_days, stars_per_day, license, skill_count,
  skills, capability, lens}}}`. One record per new skill repo the radar flagged
  as a launch (`config/skills.yaml` `launches`), with the numbers as of
  `detected_at`. Append-only: a flagged repo, or a repo with a flagged repo's
  `id`, is never flagged again or rewritten. A record goes only when it ages out
  or when neither it nor the census shows `launches.min_forks` forks. `skills` holds names only (at most
  `max_skill_names`), and `capability`/`lens` come from the board's capability
  pass. Retention: records older than `launches.retention_days` (90, always
  longer than the 14-day age window) are pruned. Read by the collector's
  `skill_launches` source (`skill_radar_launches`), never by an API.
- `data/skills/checked.json` - `{"<owner>/<repo>": "<pushed_at>"}` for the
  repos a sweep returned this run whose tree had no `SKILL.md`, from every
  channel. The next run skips the tree request for a repo whose `pushed_at` is
  unchanged. Rewritten each run with only the repos the sweeps returned, so it
  never outgrows them. Replaced `launch_checked.json` (launch candidates only)
  on 2026-12-10.

`data/skills/repos.json`, `families.json`, `history/`, `state.json`,
`launches.json`, `checked.json`, and the capability cache are not
published to R2. The build reads
`latest.json`; the one served file is `web/skills-data.json` (66 KB).

A Rising entry of the served file carries `new: {date}`, the day its oldest
repository was created, while it counts as new (`pipeline/whats_new.py`). A row
of `web/models-data.json` carries `new: {basis: "released"|"listed", date}`.

## Feedback loop
- `data/feedback/events.jsonl` — reader feedback events (PostHog sync + manual)
- `data/feedback/ctr_clicks.json` — per-source click counts (PostHog sync)
- `data/feedback/source_adjustments.json` — auto-tune output; applied as
  `source_tune` in ranking

## North star metric
- `data/metrics/weekly_returning_readers.json` — `{generated_at,
  reader_definition, weeks: [...]}`, one row per completed ISO week
  (`week_start`, `total_readers`, `returning_readers`, `new_readers`,
  `returning_rate`, `single_page_readers`, plus diagnostic `email_readers` /
  `email_returning_readers` on weeks synced since 2026-09-24), merged forward
  by `pipeline/north_star_metric.py sync` from PostHog pageview events
  (`$pageview` and legacy `page_view`). A reader needs
  `MIN_PAGEVIEWS_PER_WEEK` (2) pageviews in the week; `total_readers` counts
  only those, and `single_page_readers` records the excluded cohort (a
  JS-rendering crawler produces one pageview per fresh `distinct_id`).
  `reader_definition` states the rule that produced the file. See
  `docs/status/north-star-metric.md`.
- `data/metrics/home_sections.json` - `{generated_at, reader_definition,
  sections, weeks: [...]}`, one row per completed ISO week that had a home
  section event: `week_start`, `non_reader_events` (section events from ids
  under the north-star pageview floor, left out of every count) and
  `sections.<id>` with `view_readers`, `click_readers`, `clicks`, `collapses`
  (`collapsed: true` only) and `index_clicks` for `problems` and each retired
  section (`storylines`, `radar`, `weekly`, `playbook`, `map`, `foundations`,
  `community`). Weeks before 2026-12 may lack `problems`. Written
  by `pipeline/home_section_metrics.py sync`, which replaces the last 4
  completed weeks and keeps older rows. See
  `docs/status/home-section-metrics.md`.

## Ops
- `data/health/source_health.json` — per-source reliability scores
- `data/health/circuit_breaker.json` — open/closed circuit state per source
- `data/health/alerts_state.json`, `latest_alerts.json` — degradation alerts
- `data/health/ingest_runs.jsonl` — per-run ingest status log. One record per
  source per run: `ts`, `source`, `url`, `status` (`ok` / `error` /
  `skipped_cooldown` / `skipped_open_circuit`), `items`, plus
  `excluded_title` when a source's `exclude_title_regex` dropped titles
- `data/email/state.json` — email-digest send cursor (NOT subscriber PII; the
  provider owns the list). Keys: `daily.last_sent_date`, `weekly.last_sent_week`
  (idempotency guards; the Korean edition has its own `daily_ko.last_sent_date`
  and `weekly_ko.last_sent_week`), and `storylines.{sent_through,seen_sids}` — the
  high-water marks the **daily** brief uses to mail only storyline deltas with no
  repeats. The **weekly** recap is window-based (`[start,end]` of the recap),
  so it needs no storyline/wiki high-water mark. `follows.sent_through` is
  the storyline `last_updated` high-water mark for storyline follow alerts
  (`publish/publish_follows.py`); the follower list itself lives in Resend.
- `data/diagnostics/<date>_ranking.json` — per-day ranking diagnostics
- `data/analysis/` — one-off analysis artifacts

## Future (if a real DB is introduced)
Planned tables would mirror the above: sources, raw_items, canonical_items,
item_scores, digests, digest_items, feedback_events.

## Editorial discovery response (derived, no new persisted data file)

`GET /api/updates` retains `now`, `daily`, `weekly`, `storylines`, `playbook`,
`map`, and `foundations`, and adds `catalog_version: 1` and `items[]`.
Each item has `id`, `section`, `section_label`, `href`, `title`, `summary`,
`kind` (`article`, `edition`, `lab`), `version` (24-character content hash),
`published_at` (nullable), `updated_at`, `date_precision` (`day` or `time`),
and `period` (nullable date). It is derived from existing published artifacts
by `lib/editorial-catalog.js`; no agent-authored field is newly required.
See `docs/product-specs/nav-update-indicators.md` for source mappings, cadence,
migration, inclusion/exclusion rules and browser state.

## Lesson record (`data/lesson/`)

- `data/lesson/shown.json` - what the home page's lesson showed on each day:
  `{techniques: {shown, known}, concepts: {shown, known}}`. `shown` maps a UTC
  day (`YYYY-MM-DD`) to the list of its picks (a Playbook card id, or
  `foundations:<slug>`). A day has one pick and never changes; it gains a
  second only when the first can no longer be drawn (its edition or concept
  was withdrawn), and the last one is the pick now. `known` is the pool the
  last run saw, newest first, as `[id, own day]` pairs: days are picked from
  it, so nothing that lands between two runs moves a planned day. Days older
  than 180 days are dropped. Written only by the hourly feed run
  (`python pipeline/home_sections.py record`), which records through
  tomorrow; a file it cannot read is left alone and the step fails. Read by
  `pipeline/home_sections.py` when it builds `web/home-sections*.json`. Not in
  R2 and read by no API.

## Watchlist (`data/watch/`)

Written by `pipeline/watch.py build` in the feed run, after
`story_store.py sync`. Contract: `docs/product-specs/watchlist.md`.

- `data/watch/index.json` - `{version, window_days, updated_at, entities}`.
  Each entity: `{slug, label, kind, terms, not, sources, count, last_updated,
  items}`; `items` holds the 12 newest matching stories as `{sid, title,
  source, url, first_seen}` (UTC). Read by `publish/publish_follows.py` and
  `pipeline/push_notify.py`. Not in the R2 allowlist; no API reads it.
- `web/watch-data.json` - the same entities with 5 items each as `{sid, title,
  first_seen}`. A static asset read by `web/watchlist.js`.
- `data/email/state.json -> follows.watch_sent_through` - cursor for watchlist
  email alerts, next to `follows.sent_through`.

Neither file carries a build timestamp; both change only when a matching story
enters the store or `config/watch.yaml` changes.

## Home sections (`web/home-sections*.json`)

Written by `pipeline/home_sections.py` from `render_static_pages.py` (the feed
run and the deploy build), after every other page is rendered.
`web/home-sections.json` is the default language and
`web/home-sections-<code>.json` each other language in `config/locales.json`.
Static assets the home page reads beside the feed; not in R2, no API reads
them. No build timestamp: an unchanged repository writes the same bytes.

`{version: 2, locale, problems, topics, lesson}`.

`problems` holds the cells of the row "What are you trying to fix?", in the
order of `PROBLEMS`: `{id (the wiki area), href, localized_href?, title (the
phrase in this language), techniques (Playbook cards that name the topic)}`. A
problem whose topic is not published is left out. The renderer writes the row's
markup in each home page from the same cells.

`topics` holds every published topic for the home page's search, the ones the
row opens first: `{id (the slug), href, localized_href?, title, lang?, words}`.
`words` is the text a search matches: the area's phrase and the title, in this
language and in English, and the slug. The title is translated while it
translates today's English title; otherwise it is English with `"lang": "en"`.

In `lesson`, on a language other than the default, an item has `localized_href`
when its page exists in that language, and `"lang": "en"` when any text field
it shows has no current translation (the whole item is then English).

`lesson` (left out when both lists are empty; an empty list is left out) holds
what the rail's "Today's lesson" shows on each day. Each list has one entry
per day, the days in a row, `lesson.days` (28) of them
(`config/home_sections.yaml`): the days on record in `data/lesson/shown.json`
from the day before its last but one (yesterday), each with the last pick on
its list, then the days planned after the record (`lesson_days` in
`pipeline/home_sections.py`; the rule is in
`docs/product-specs/home-sections.md`). The page looks its day up
(`lessonOfTheDay` in `web/home-sections.js`). `day` is the day the entry
shows, not the day it was published; one item can hold several days.

- `techniques` - one Playbook card per day, from the published editions (titled,
  dated, not a draft or withdrawn, with cards): `{id (the card's own id),
  href (its edition), localized_href?, day, title, area, effort, problem,
  apply, result, lang?}`. A card without an id or with an empty text field
  never shows, nor one whose `effort` is above `lesson.max_effort` (`medium`:
  no `high` card). An edition's cards are translated only when its translation
  is current and complete for every card, else all of them are English with
  `"lang": "en"`.
- `concepts` - one published Foundations concept per day: `{id, href,
  localized_href?, question, summary, day, lang?}`, the text as the
  `foundations` section computes it.

## Web Push (`push/` in R2, never in git)

Private objects in the `llm-digest-data` bucket, beside the `data/` keys the
deploy publishes. No API route can read them (the R2 data source reads only
`data/<key>`), and `scripts/r2_sync.py` never writes or removes them. Contract:
`docs/product-specs/push-notifications.md`.

- `push/subs/<sha256(endpoint)>.json` - one per browser subscription, written by
  `POST /api/push` (`api/push.js`), deleted by its `unsubscribe` action or by
  the sender after a 404, a 410 or keys that cannot encrypt. `{v: 1, endpoint, keys: {p256dh, auth},
  locale, time_zone, prefs: {paused, front, watch, storylines, recaps},
  watch: [slug], follows: [slug], created_at, updated_at}`.
- `push/state.json` - the sender's cursor, written only by
  `pipeline/push_notify.py`: `{v: 1, updated_at, front_seen: {sid: ISO},
  watch_through, storylines_through, daily, weekly, subs: {<subscription key>:
  {day, sent, held: [note], told: {id: ISO}}}}`. `day` and `sent` are the
  reader's local date and pushes sent on it; `held` are localized notes waiting
  for quiet hours or the daily cap to end (`{id, kind, topic, rank, heading, text, url,
  at}`); `told` holds what the reader already heard, for 3 days.

In the browser, `localStorage.ai_feed_push_v1` is `{on, prefs, locale, synced}`
(`synced` is the last record posted) and `ai_feed_push_card_dismissed_v1` is a
timestamp. Neither moves with Move reading data.
