# AGENTS.md

Context cache for agents working in this repo. Read this before exploring —
it should answer most "where does X live / how does Y run" questions without
trial-and-error.

## Repo Mission
Build and operate an AI Platform Engineer-focused news intelligence bot
(collect → rank → digest → publish) plus a reader-facing website at
https://www.llm-digest.com (feed, daily/weekly recaps, story permalinks,
storylines, Agent Builder Foundations).

## System At A Glance
Single-edition pipeline with a deterministic core and an optional Jev semantic gate:

```text
collectors/collect.py                  -> data/raw/YYYY-MM-DD/items.json
pipeline/source_health.py update       -> data/health/* (health, circuit breaker)
pipeline/source_alerts.py              -> degradation alert artifacts/logs; emails zero-yield sources to EMAIL_TEST_TO
pipeline/build_digest.py               -> data/processed/latest.json + data/digest/*.md
   raw -> editorial pre-ranking -> Jev gate/category -> ranking -> edition
   (pipeline/judge.py + pipeline/editorial_judge.py; incremental no-delta skip)
   after the gate, pipeline/reader_labels.py asks Jev the reader questions
   (labels that order the Brief; own request and store; fail-open)
   then pipeline/desk_fit.py asks the Playbook and Foundations desk-fit questions
   (an input to those desk orders; own request and store; fail-open)
   then pipeline/summaries.py: Haiku summary_1line + brief per edition + ledger card
   (cache data/processed/summaries.json; shared USD ledger; fail-open)
pipeline/brief_ledger.py               -> data/brief/<date>.json (24h admission ledger)
pipeline/traction.py refresh           -> data/processed/traction.json + each Brief card's `traction`
   (GitHub stars, Hugging Face upvotes, arXiv venue acceptance, HN points; rescores a card whose vouch factor moved;
   also looks up the judged pool rows a recap can take that need a vouch, so recap builds stay offline)
pipeline/story_store.py sync           -> data/stories/ (durable, append-only store)
pipeline/watch.py build                -> data/watch/index.json + web/watch-data.json (watchlist entities)
pipeline/home_sections.py record       -> data/lesson/shown.json (the home page's technique and concept of today and tomorrow)
pipeline/render_static_pages.py        -> web/{daily,weekly,story}/*.html + sitemap.xml (gitignored; every deploy builds it)
                                          + web/home-sections[-<code>].json (pipeline/home_sections.py)
pipeline/render_home.py                -> web/{index,subscribe,offline,playbook}.html + web/<locale>/{index,subscribe,offline}.html (every language, from ui/templates/; web/<locale>/playbook.html only where data/i18n/<locale>/playbook/ exists) + web/site[-<code>].webmanifest (one web app manifest per language, listing its install dialog screenshots from web/install/) + web/source-names.json (source display names for the recap shells) + web/ui-text-<code>.js (window.UI and t() for the shared scripts on generated static pages in that language)
pipeline/build_foundations.py          -> data/foundations/index.json (deterministic concept compiler)

Claude Code storyline routine (every 5h, outside GitHub Actions):
pipeline/build_storylines.py           -> data/storylines/ (deterministic threads)
storyline-scout + storyline-editor      -> links + narratives, validate, rebuild, publish
```

Feed production entry point: `skills/ai-feed-digest-local/scripts/run_full.sh`
(runs the hourly feed chain above, excluding storyline generation; prunes old
snapshots, commits `data/` + `web/`, and pushes when `AUTO_PUSH_RUNTIME=1`).

## Automation (what actually runs)
| Workflow (`.github/workflows/`) | Schedule | Does |
|---|---|---|
| `feed-full-publish.yml` | cron-job.org external ticker (every hour) | `run_full.sh` — the production pipeline |
| `feed-ops-summary.yml` | daily 12:30 UTC | `skills/ops-daily-summary/` health snapshot, including the latest Brief ledger admission/rejection block; then `publish/email_health.py` emails `EMAIL_TEST_TO` only when a newsletter send went wrong (an edition that stopped sending, a stuck broadcast, bounces, complaints or failures in the last 26 hours) |
| `feedback-sync.yml` | daily 12:45 UTC | PostHog → `feedback.py sync-posthog`, `auto_tune.py sync-ctr` + `apply`, `north_star_metric.py sync` + `summary` (the one metric - see below), `home_section_metrics.py sync` + `summary` (home section reach) |
| `email-digest.yml` | cron-job.org, one job per send time: the original daily 23:00 UTC + weekly Fri 23:00 UTC (→ 08:00 KST; Korean and English readers on that time, incl. everyone from before the choice), and the English US-morning daily 11:30 UTC + weekly Sat 12:00 UTC (`inputs.slot=us`), **paused** until a fourth Resend segment exists for `EMAIL_SEGMENT_ID_EN_US` (the free plan caps segments at 3) | `publish/publish_email.py` — finishable daily brief to the subscriber list, rendered from the **curated `/daily` recap** (`data/daily/latest.json`), NOT the raw feed (secrets-gated; the newsletter provider owns the list). Runs on its OWN schedule after the recap agent routines, NOT the two-hour feed pipeline. Weekly recap is exec-plan v2.2 Phase 4. Daily runs then send storyline follow alerts (`publish/publish_follows.py`, non-blocking step). Before the send, `publish/recap_guard.py` makes sure the due recap is on `main`: it merges the routine's recap pull request, waits for the deploy that holds the recap, and after 75 minutes without the recap emails the owner and fails the run (the sender still mails a recap that was never sent) |
| `models-refresh.yml` | GitHub `schedule:` every 6h (02/08/14/20 UTC) | `pipeline/collect_models.py collect` - joins LMArena (keyless) + Artificial Analysis (secrets-gated, no-ops without `AA_API_KEY`; paginated v2 Free endpoint) into `data/models/latest.json` for the Model Release Radar (`/models`). Exits 1 on a permanent AA error (401/403/404/410) or when the artifact is >48h old |
| `model-prices-refresh.yml` | GitHub schedule every 15 minutes | `pipeline/model_pricing.py` - OpenRouter catalog and provider offers into `data/models/pricing.json`; static rendering joins benchmark and pricing snapshots for `/models` and `/models/compare` |
| `ci.yml` | pushes to `main` and pull requests | Python and JavaScript regression suites on a clean hosted runner |
| `judge-benchmark.yml` | manual `workflow_dispatch` only | `pipeline/quality_benchmark.py run --provider openrouter` on a labeled set (default the X-post opinion set) with the `OPENROUTER_API_KEY` secret; report in the run summary and an artifact; commits nothing |
| `setwise-eval.yml` | manual `workflow_dispatch` only, from `main` | `scripts/setwise_eval.py` on the owner-graded stories with the workload-identity Anthropic credentials; per-day and pooled AUC in the run summary and the report as an artifact; commits nothing |
| `skills-refresh.yml` | cron-job.org external ticker every 6h (01:50/07:50/13:50/19:50 UTC) | `pipeline/collect_skills.py run` - Skill Radar census (repo sweeps + tree enumeration + family clustering) into `data/skills/`, then the Rising/Shelf/Practitioner board (`data/skills/latest.json`) and launch detection (`data/skills/launches.json`, read by the feed's `skill_radar_launches` source). Phase 1: no page reads it yet; the daily star snapshots are what make velocity measurable |
| `i18n-translate.yml` | a push to `main` that changes `data/wiki/index.json`, `data/foundations/index.json`, `data/storylines/*.json` or `data/playbook/*.json` (the routines' commits; the hourly feed's `GITHUB_TOKEN` pushes start nothing); GitHub `schedule:` daily 23:30 UTC as the catch-up; `workflow_dispatch` (`locale` blank = all) | `scripts/translate.py` for every non-English language in `config/locales.json`, one after another in its own `i18n-translate` queue (only its short `recover` and `publish` jobs, which push to `main`, wait in the feed's `feed-pipeline` queue): at most 400 pages and 30 minutes per language, a 2-day window for stories, only changed fields sent. Paid work goes through `scripts/persist_static_i18n.py` (recover, prepare, checkpoint, publish): several pages are translated at once (`surfaces.static.workers` in `config/translation.json`), and finished pages are pushed to the branch `i18n-checkpoint/<run id>` every 20 seconds, so a runner that dies loses at most that much work and the next run publishes the rest. Each job checks out one commit. Then a deploy, only when the run published something. Red when any page failed |
| `push-notify.yml` | `workflow_dispatch` only: the last step of every `deploy-cloudflare.yml` run starts it with the deployed commit (`dry_run=false`, `ref`); by hand it is a dry run by default | `pipeline/push_notify.py` - Web Push for the installed app: front-page, Watchlist, followed-storyline and recap events, folded to one push per reader per run led by a front-page story, quiet hours and a daily cap. Reads subscriptions and keeps its cursor in R2 `push/` (no git commits). No-ops without `VAPID_PRIVATE_KEY` |

`feed-full-publish.yml`, `email-digest.yml` and `skills-refresh.yml` have **no GitHub `schedule:`
trigger**: they are dispatched exclusively by cron-job.org external tickers
hitting their `workflow_dispatch` endpoints (see
`docs/how-to/hourly-trigger-cron-job-org.md`). `models-refresh.yml` is a
low-stakes data refresh with no publishing side effects, so it uses a plain
GitHub `schedule:` instead. Overlapping manual dispatches are
safe (lock dir + `concurrency` group + edition no-delta skip for the feed;
cursor-based idempotency guard for email; `concurrency` group for models).

All GitHub workflows use GitHub-hosted standard `ubuntu-latest` runners.
Because this repository is public, standard hosted runner usage is free and
unlimited. Each job runs on a fresh x64 VM, so scheduled publishing no longer
depends on the owner's Mac or Docker Desktop. The full-publish workflow keeps a
no-push `dry_run` input. The retired Apple-silicon runner definition and
rollback procedure remain documented in `infra/actions-runner/README.md`.

No GitHub Actions workflow builds storylines. The hourly feed workflow only
syncs `data/stories/`; the external Claude Code routine owns
`build_storylines.py`, scout/editor work, validation, and publishing every 5h.
It also renders and commits `web/storyline/`, so a new storyline never lands
on `main` without its page.

A routine that stages the English source of a rendered section (`data/daily/`,
`data/weekly/`, `data/storylines/`, `data/wiki/`, `data/foundations/`) runs
the renderer and stages that section's pages in every language
(`web/<section>/` and each `web/<code>/<section>/`). The page tests compare
committed pages with committed data, so a commit without them fails CI on
`main` until the next feed run (`tests/test_routine_staging.py`). The
scheduler must run the repository prompt, never a copy of it.

Daily/weekly recaps are produced by **agent routines** (Claude Code), not
workflows: `.agents/skills/daily-summary/` and `.agents/skills/weekly-summary/`
build an input bundle, the agent writes `data/daily/<date>.json` /
`data/weekly/<week>.json`, the index builder validates + re-renders static
pages, and committing the JSON *is* publishing. Every editor-desk bundle
(daily, weekly, Playbook, Foundations, wiki) goes through one call,
`desk_order.rank_bundle`: a per-desk gate, Hacker News floor and order
(daily/weekly by `judge_score` + `reader_score`; Playbook/Foundations by
`judge_score` + desk fit + recency; wiki by `judge_score` + recency; not-credible
rows lowered on the last three), and `must_consider`, the top of that order
(Foundations gets none).
The agent still chooses the cards (`docs/product-specs/desk-order.md`). The **Playbook**
(`.agents/skills/playbook/` → `/playbook`) follows the same shape — the agent
writes dated editions of actionable problem→apply→result cards to
`data/playbook/<date>.json`, validated by `build_playbook_index.py` (a
source-backed card needs `evidence.quote`, and the build refuses a number the
quote lacks; no static
render; the `/playbook` shell reads `/api/playbook`). The index builder also
writes `data/playbook/source-index.json`; recap renderers use it to overlay
exact-source Playbook takeaways without duplicating editorial content.

Storyline narratives work the same way (`.agents/skills/storyline-editor/`): the
agent reads the mechanically-built threads and writes a durable **narrative
sidecar** `data/storylines/narratives/<slug>.json` (TL;DR arc, what's-new,
why-it-matters, per-item notes). The 5-hour routine runs
`build_storylines.py`, which deterministically *overlays* a fresh sidecar onto
the served files. A `covers_*` snapshot in each sidecar lets the routine detect
and refresh a narrative once the thread moves on. The editor can also veto a
thread it judges to be unrelated stories (`coherent: false` + `reason`); the
build drops any candidate that shares 80% of a rejected thread's members, under
any slug, and records members it gains in `data/storylines/rejected/grown.json`. arXiv papers never seed a thread on
their own: only non-paper items count toward the clustering floor.

Storyline **recall** is a second routine (`.agents/skills/storyline-scout/`): the
precision-first clustering only links stories on a shared *rare anchor word*, so
it misses real threads (same launch under different wording; near-miss threads
under the floor). `pipeline/scout_candidates.py` emits candidates; the agent
(Haiku judges) confirms thread **links** to `data/storylines/scout/links.json`;
`build_storylines.py` applies each link as a synthetic candidate **through the
same MIN_ITEMS/DAYS/SOURCES floor** (the deterministic gate — no link bypasses
it) and badges the result `via_scout`. The agent never decides what becomes a
storyline; it only proposes links the floor then judges.

Agent Builder **Foundations** works like the wiki/playbook agent loop:
`.agents/skills/foundations-curator/` writes durable concept pages under
`data/foundations/concepts/*.md`; `pipeline/build_foundations.py` validates
evidence tiers and compiles `data/foundations/index.json`; `render_static_pages.py`
serves `/foundations` and `/foundations/<slug>`. The scheduled routine config is
`.agents/routines/foundations-curator-weekly/`.

**North star metric (2026-07-02, 60-day window):** every product decision is
judged against **weekly returning readers** and nothing else — see
`docs/status/north-star-metric.md` for the definition and
`docs/design-docs/decision-log.md` (2026-07-02) for the rationale.
`pipeline/north_star_metric.py sync` pulls `page_view` events from PostHog
(same HogQL pattern as `feedback.py`/`auto_tune.py`) into
`data/metrics/weekly_returning_readers.json`; `summary` prints the tracked
history. Runs daily inside `feedback-sync.yml`; the latest week also shows up
in `ops_daily_summary.py`'s log line. A **reader needs 2 pageviews in the
week** (`MIN_PAGEVIEWS_PER_WEEK`); single-page hits are recorded separately as
`single_page_readers`. Do not lower that floor or swap in a
`scroll_depth`/`$web_vitals` filter: a JS-rendering crawler produces those
too, and counting them as readers inflated `total_readers` 15x in October 2026
(see the 2026-10-31 ADR).

**Home section reach:** `pipeline/home_section_metrics.py sync` counts the
home page's section events (`home_section_view`, `home_section_click`) per
week into `data/metrics/home_sections.json`, with the same reader (2 pageviews
in the week) and the same PostHog read. `problems` is the row "What are you
trying to fix?"; the seven modules it replaced on 2026-12-25 stay in the
history. Three full weeks after `release_date`
(`config/home_section_metrics.yaml`), the ops summary says whether readers saw
the row and never clicked it; the owner decides.
See `docs/status/home-section-metrics.md`.

## Repository Structure Index
- `collectors/collect.py` — single ingestion job (RSS/sitemap/arXiv/GitHub
  releases/Hugging Face org listings (`hf_org_models`, first-party model-drop
  signal for open-weight labs)/YouTube channels (`youtube_channel`, long-form
  `UULF` playlist plus an optional companion podcast `transcript_feed` for
  judge evidence), normalization, dedupe, crawl cooldown per source,
  optional per-source `exclude_title_regex` title blocklist, optional
  per-source `fetch_content: true` page-body enrichment → `content_excerpt`
  for feeds that publish only a teaser, with optional `content_exclude_regex`
  to strip per-page boilerplate such as an author bio). The `x_watch` type
  reads posts the x-watch routine committed under `data/browsed/x/` and never
  contacts X, keeping only the post kinds in a source's optional `kinds`
  list; it stamps them `type: "opinion"`, the one definition being
  `sources_config.is_opinion()` in Python and `isOpinionItem()` in
  `lib/editorial.js`. Opinions stay ranked in the Brief (one of the twelve
  composed seats per X account; the Opinions view keeps its lane cap of two),
  get their own Opinions view, leave the News and Platform views, and
  every opinion card shows its `summary_1line`. The `skill_launches` type
  reads Skill Radar's committed `data/skills/launches.json` and never contacts
  GitHub: one `news` item per launch, ranked in its own judge-gated
  `skill_launches` lane)
- `pipeline/` — all processing:
  - `ranking.py` — unified ranking engine (stage A prefilter → slot assignment
    → stage C scoring → global merge → top-band constraints)
  - `editorial.py` — deterministic pre-ranking policy: source roles, search and
    first-party quarantine, story clustering, cross-edition seen-memory; writes
    `data/processed/editorial.json` for the feed/RSS APIs
  - `release_policy.py` - deterministic release significance tier: `major`
    (substantive changelog, first-party open-weight drop, or X.0.0) ranks above
    `minor` (bare bump, dependency update, prerelease, generic note) in the
    Releases lane. Stage C adds `release_boost`; the default Brief excludes
    every release item.
  - `quality_benchmark.py` — offline Jev/decision-model benchmark: stratified
    labeled sample, fixture/heuristic/Jev providers, precision/recall/F1,
    Brier/ECE, slice metrics, and an adjudication packet for owner review.
    The X-post set is `data/quality/benchmark/opinion_items.json`
    (`scripts/build_opinion_benchmark.py`); `judge-benchmark.yml` runs either
    set against live Jev on demand
  - `judge.py` — shared Jev/OpenRouter System One client, structured rubric,
    hybrid scoring, cache, and verdict/adjustment policy. `rubric_config`
    picks the rubric by item type: `rubrics.<type>` in `config/judge.yaml`
    overlays the article rubric (today only `opinion`, for X posts)
  - `editorial_judge.py` — production gate: fetches paragraph excerpts, judges
    the Stage A candidate pool (items below `content_fetch.min_evidence_chars`
    stay `unjudged` and fail open), writes `data/processed/classified.json`
    and the local `data/quality/classified/<date>.json`
  - `reader_labels.py` - reader pass after the gate: asks Jev the four reader
    questions (`config/reader_rank.yaml`) for every item the gate scored, in a
    request of its own with its own store (`data/processed/reader_labels.json`),
    and attaches `reader` to the item. Fail-open, one `reader_labels ...` log
    line per build, switch `reader_labels.enabled` in `config/judge.yaml`. The
    gate's scores, cache keys and store are the same with it on or off
  - `desk_fit.py` - desk-fit pass after the reader pass, shaped like it (shares
    `reader_labels.ask_judged`): one request per gate-scored item with the
    Playbook and Foundations yes/no questions (`config/desk_fit.yaml`), its own
    store (`data/processed/desk_fit.json`), and `desk_fit: {playbook,
    foundations, version}` on the item and its judged pool row. Read only by
    `desk_order` as an order input; never shown in a bundle. Fail-open, one
    `desk_fit ...` log line per build, switch `desk_fit.enabled` in
    `config/judge.yaml`
  - `reader_rank.py` - pure functions for the reader ranking that orders the
    Brief: label validation, the judge questions built from the config,
    `reader_score` (label weights, judge term, stale-on-arrival factor, and
    the vouch factor: a story from an open route counts at half until its
    `traction` reaches a threshold), the card fields and `rescore`, which
    rescores a card from its own fields when its vouch factor moves. It does not compose the order: the feed API does, from
    the numbers `shared_config` publishes as `reader_rank` in
    `data/processed/editorial.json`. Spec:
    `docs/product-specs/live-feed.md`, "Reader labels"
  - `site_chrome.py` - the only list of header, menu and footer links.
    `render_home.py` refreshes the hand-written shells (`SHELLS`) and
    `render_static_pages.py` every generated page;
    `tests/test_site_chrome_pages.py` names a page that lacks one
  - `page_seeds.py` - the content of `/playbook`, `/models`, `/models/compare`
    and `/storylines` in the HTML, for readers and crawlers without
    JavaScript. Its markup must equal what the page's script draws
    (`tests/test_page_seeds.py`): change both together
  - `llms_txt.py` - generates `web/llms.txt` and `web/llm-guide.txt` from the
    published data; edit the wording in `ui/templates/`, never the output
  - `recap_fields.py` - validates a recap article's optional `do_this`,
    `do_this_quote` and `topic` (daily and weekly); `source_quotes.py` - the
    number-in-the-quote check it shares with the Playbook
  - `deck_quality.py` - joins the committed judge artifacts into the five
    editor-deck input bundles, attaches verdict/category/score, and supplies
    judge category hints (the bundles' gate is `desk_order`; `is_dropped` is
    left to the deck selector). `deck_admits` is the one place that decides
    news-deck eligibility by source role, not slot type
  - `judged_pool.py` - after each edition build, merges the whole post-judge
    Stage A pool (judged and unjudged) with edition membership into the
    committed per-day `data/quality/pool/<run-date>.json`; offline input for
    the deck candidate selector (exec plan 2026-10-29), never read by an API
  - `deck_candidates.py`, `deck_select.py`, `mincostflow.py`,
    `deck_metrics.py` - editor-deck selector: judged candidates for a window
    (pool files + judgments/runs/raw backfill), one card per story (story key,
    then same model+version), utility from `config/decks.yaml`, exact
    min-cost-flow pick under budget and role/source/category caps, shortlist +
    bench with the binding constraint; must-cover recall@K and alpha-nDCG@K.
    Runs only via `scripts/deck_replay.py` or the bundle builders'
    `--selector` flag (adds `selection`; `articles` unchanged). Runbook:
    `docs/how-to/deck-selector-benchmark.md`
  - `deck_bundle.py` - recap bundle recall (on by default, `--no-pool` to
    skip): appends judged keeps for the window that no feed edition held
    (`from_pool: true`, capped per `config/decks.yaml` `bundle`), and
    `annotate_event_groups` tags articles naming the same model+version with
    `event_group`. Adds candidates only; the recap agent still chooses. Also owns the bundle
    window walk shared by both recap builders (late arrivals: items first seen
    after the previous bundle was built) and `apply_hn_floor`, the vote floor
    `desk_order` applies with each desk's settings
  - `desk_order.py` - the desk order of the five editor-desk bundles
    (`config/decks.yaml` `desk_order`, one entry per desk, a missing one is a
    config error). `rank_bundle` is the one call every desk builder makes:
    stamp (`traction` from the stores, the judged pool row's `reader`, desk fit,
    `judge_score` and `story_key`, `reader`/`reader_score` with
    `reader_rank.card_fields`, and `credible`, the site's vouch rule), gate
    (judge category, filed, verdict, judge floor; release exemption), HN floor
    (`deck_bundle.apply_hn_floor` with known-publisher and judge-score
    exemptions), order (mean of within-bundle percentiles of the desk's parts,
    a missing part skipped, a not-credible row times the desk's factor) and
    `must_consider` (first `k`, judge floor 0.6, one per event). Never goes to
    the network; fails open (newest first, `[]`, the error in `desk_order`).
    Settled by replay (`data/quality/desk_benchmark/decisions-2026-12-08.md`);
    spec `docs/product-specs/desk-order.md`
  - `recap_mix.py` - source-role caps on the cards a published recap chose
    (`config/decks.yaml` `decks.<deck>.recap`); both recap `validate_recap`s
    call it, so the index builders reject a recap over the cap
  - `build_digest.py` — the single edition builder
    (raw -> editorial -> judge -> ranking -> edition)
  - `brief_ledger.py` - the served Brief's admission ledger: reads the day's
    judged pool, applies the `config/brief.yaml` gate and quotas, and appends
    one card per admitted story to `data/brief/<UTC date>.json`. The default
    24h feed reads this ledger; calendar ranges still read the run pool. Also
    a CLI: `backfill --days N`, `prune`, `show`. A card's `utility` is its
    `reader_score` (`utility_basis: reader`), 0 while it has no labels
    (`unlabelled`), or its release tier's value (`release:<tier>`).
    `stamp_reader_fields` gives a card its `reader` labels and `reader_score`
    once, from its pool row; a card admitted unlabelled then takes the score
    as its utility. Each run stamps before it admits, and
    `stamp_previous_day` stamps yesterday's file too. The per-source six-hour
    guard and the role caps hold and count only releases, unlabelled cards
    and `new`/`noise` stories.
  - `enrich.py`, `content_fetch.py` — mechanical enrichment, page excerpts
    (`build_content_map` is called from the collector for `fetch_content`
    sources; the excerpt feeds keyword gates only, never display).
    `extract_paragraphs` (judge and summary excerpts) drops `<header>`,
    `<nav>`, `<aside>`, `<footer>` and `<dialog>`, then reads `<main>` when
    the page has one
  - `llm_label.py`, `llm_rerank.py` - legacy ranking LLM no-ops; the Jev gate
    is separate (`judge.py` / `editorial_judge.py`)
  - `story_store.py`, `build_storylines.py`, `render_static_pages.py` — durable
    stories, threads, static SEO pages (incl. pre-rendered latest `/daily` and
    `/weekly` and the crawler-visible feed seed in each home page)
  - `render_home.py` builds the home, subscribe, offline and Playbook pages
    for every language from `ui/templates/` and `config/ui/<code>.json` (the
    Playbook only in languages with translated editions)
    (`docs/how-to/add-ui-text.md`); `render_static_pages.py` calls it
  - `i18n_fields.py` - the one table of translated fields per static page
    kind (`SURFACE_CONTRACTS`) and the walk over them, shared by
    `export_i18n_candidates.py`, `scripts/translate.py` and the renderer.
    `overlay` puts an artifact's translated fields on the English source for
    localized storyline, topic and foundations pages; `same_markup` refuses a
    translated `html` field whose tags differ from the English ones (only the
    count of bare `<strong>` and `<em>` may differ);
    `is_complete` makes the exporter list an artifact again when its field
    record lacks a field the contract names
  - `home_sections.py` - the home page's row "What are you trying to fix?" and
    the rail's lesson: `build(locale)` joins `PROBLEMS` (one topic and one
    phrase per `build_wiki.AREAS` area) with the published wiki and Playbook,
    and writes `web/home-sections[-<code>].json` plus the row and a crawler
    copy of the lesson in each home page
    (`<!-- sections-seed:start/end -->`). A new area needs an entry in
    `PROBLEMS` and a `problems.*` phrase and `search.words.*` search words per language. The same payload carries `lesson`,
    the Playbook technique and the Foundations concept the rail's "Today's
    lesson" shows on each day: the days on record in `data/lesson/shown.json`,
    then the days planned after them. `record` (the hourly run, its only
    writer) puts today and tomorrow on that record; a new item shows from the
    first day a run leaves open, never by changing a recorded day. Called by
    `render_static_pages.py`
  - `recap_i18n.py` — agent recap translation helper (`skeleton`, `write`,
    `check`) and `load_localized` for the Korean email
  - `community.py` — validates agent-written Community posts against their
    recaps and renders `/community` fragments (`--check` CLI)
  - `og_cards.py` — per-edition Open Graph share cards → `web/og/*.png`
    in the Precision style (brand mark + dateline, red mono kicker, Geist
    headline, one-line summary from the page's lead bullet, counts). Needs
    Pillow and the vendored fonts in `assets/fonts/geist/`; without either
    it keeps the committed cards untouched

  - `build_wiki.py` — compiles the agent-engineering wiki markdown (topic
    pages + dated entries under `data/wiki/`) into the served
    `data/wiki/index.json` and the generated `index.md` catalog; enforces the
    overview word caps and theme/entry rules (deterministic; LLM synthesis is
    the `wiki-curator` routine's job)
  - `whats_new.py` - what counts as a new model (7 days) or skill setup (14
    days): stamps `new` on the `/models` and `/skills` rows and writes the home
    masthead's one line that counts them (`<!-- whats-new-seed -->`). Windows:
    `new` in `config/home_sections.yaml`. Spec: `docs/product-specs/whats-new.md`
  - `topic_links.py` - joins Playbook cards (`topic_url`), Foundations concepts
    (`related_topics`) and cited stories to their Agent Know-How topics at every
    render. Nothing is stored; the routines' validators refuse an item without a
    topic, `coverage` feeds the ops summary, and `tests/test_topic_links.py`
    fails on a gap (`docs/product-specs/agent-wiki.md`, "Links to the other
    sections")
  - `build_foundations.py` — compiles Agent Builder Foundations concept pages
    (`data/foundations/concepts/`) into the served `data/foundations/index.json`;
    enforces section word caps and the dated evidence-list rules
  - `summaries.py` - one-sentence English `summary_1line` per feed card, plus a
    3-5 sentence `brief` in the same call when the evidence holds 400+ characters
    (the feed shows briefs only in the open rows of the home page's short list), written
    by Claude Haiku (surface `summary`) from the evidence the build holds; run by
    `build_digest.py` on the edition and the Brief ledger cards; cache
    `data/processed/summaries.json`; calls through `translator.request_json`, so
    the same ledger and cap (see `docs/product-specs/live-feed.md`, "Card summaries").
    Each save also records every brief in `brief_archive.py`
    (`data/i18n/<locale>/briefs/`, English under `en`, never pruned), which
    the recap pages in every language and the daily email read
  - `translation_batches.py` - half-price translation through the Message
    Batches API (`TRANSLATION_BATCHES=1`, set by the feed and translation
    workflows): feed cards below the front page, Editor's Desk items and static
    pages. A pending batch is a record on the branch `i18n-batch/<batch id>` of
    origin; the ledger's `settled_batches` says which are done; `prune` (hourly)
    deletes their branches. See `docs/how-to/translation-budget-and-quota.md`, 2c
  - `translator.py` - builds every Anthropic API request and makes the
    immediate calls: `request_json` is their one call site; one
    Messages call per `Job`, or one per part when its fields are longer: a part
    carries at most `MAX_PART_CHARS` (8,000) source characters, so its output
    limit is twice its expected reply at one token per character, and a single
    longer field fails its job before any call (a reply cut off at `max_tokens`
    is never retried; a reply with a raw line break in a string or a bare
    double quote in a value is still read), cached system prompt (`config/translation/<locale>.md`
    style guide plus the `config/glossary.yaml` do-not-translate list), policy in
    `config/translation.json`, USD `Ledger` in `data/i18n/translation_spend.json`
    (a spend record; no cap, the Anthropic API key's limits bound spend). `build_localized_feed.py`
    (live `/ko/` feed, one job per card, stored per card in
    `data/i18n/<locale>/feed/cards.json`), `build_localized_updates.py` (the
    Editor's Desk items, reusing current Korean artifacts first, stored per item
    in `data/i18n/<locale>/updates/titles.json`) and `scripts/translate.py`
    (static pages, every non-English language in `config/locales.json` by
    default, one job per page holding only the fields whose English changed:
    each artifact's `translated_from` records a hash of the English behind each
    translated field, matching hashes are reused, and a page with no new English
    is refreshed with no call; `surfaces.static.field_version` in
    `config/translation.json` forces whole re-translation, and
    `retired_translators` there redoes every artifact a named translator
    wrote) share it; see
    `docs/how-to/translation-budget-and-quota.md`
  - `hn_signal.py` - re-reads points and comment counts for the last three days
    of HN stories from the HN API (the collector's `hnrss.org/newest` items all
    arrive at "Points: 1") into `data/processed/hn_signal.json`, hourly on a
    story's first day and every 4h after; the recap bundle builders add them to
    HN articles as `hn_points`/`hn_comments`, and `traction.py` to any card's
    `traction`. Fail-open step in `run_full.sh`
  - `traction.py` - outside pickup for the Brief's cards: a registry
    (`SIGNALS`) of fetched numbers, each with its batch size, refresh interval
    and request spacing: GitHub stars for a repository URL and Hugging Face
    paper upvotes for an arXiv URL (one key a request, every 3h), and venue
    acceptance for an arXiv URL (`arxiv_accepted`, 50 ids a request 3s apart,
    daily), read into `data/processed/traction.json`, at most 120 HTTP
    requests a run; `card_traction` joins them with the HN points; `refresh` stamps
    `traction` on today's and yesterday's ledger cards through
    `brief_ledger.set_traction`, which rescores a card whose vouch factor
    moved. It also looks up, without stamping, the rows of today's and
    yesterday's judged pool that a recap bundle can take
    (`deck_bundle.recap_can_take`) and that `reader_rank.needs_vouch`, so a
    recap build reads every number from the store. Fail-open step in
    `run_full.sh`, uses `GITHUB_TOKEN` when set; logs `cards=` (ledger URLs)
    and `recap=` (extra pool URLs)
  - `setwise.py` - setwise comparison scoring: deterministic groups, ranked
    groups to pairs, Bradley-Terry strengths, AUC. Offline only, used by
    `scripts/setwise_eval.py`
  - `feedback.py`, `auto_tune.py` — reader feedback loop + source weight tuning
  - `north_star_metric.py` — weekly returning readers rollup (the one metric;
    PostHog `page_view` → `data/metrics/weekly_returning_readers.json`)
  - `home_section_metrics.py` - home section reach per week and section
    (views, clicking readers, clicks, collapses, index clicks) →
    `data/metrics/home_sections.json`, plus `review_sections`, the
    seen-never-clicked review after `release_date`
  - `push_notify.py` - Web Push sender, run after each deploy by
    `push-notify.yml`: detects front-page, Watchlist, followed-storyline and
    recap events from the deployed checkout (the home feed through the real
    `api/feed.js` handler, `publish_follows.moved_*`), then `step` (pure) folds
    each reader's events into one localized push under quiet hours and the
    daily cap. Subscriptions and cursor in R2 `push/`; secrets-gated
  - `telemetry.py` — server-side operational telemetry: captures pipeline
    events to PostHog over the HTTP ingestion API (`collect_run_completed`,
    `collect_source_failed`, `feed_build_completed`, `feed_build_skipped`,
    `circuit_breaker_opened`) so the feed-pipeline health scout can see cadence,
    build-skip rate, source-failure clusters, and circuit trips. Optional +
    non-fatal (no-ops without `POSTHOG_PROJECT_API_KEY`); uses `requests` and
    the project write key (`phc_…`), NOT the personal API key the read-side
    helpers use
  - `brief_replay.py`, `brief_labels.py` - inputs of the offline Brief rank
    scorecard. `brief_replay` rebuilds the ledgers for the retained pool days
    under a `config/brief.yaml` variant (one `brief_ledger.admit_run` per
    production run, never into `data/brief`) and gets the served order from
    `api/feed.js` through `scripts/brief_order.mjs`. `brief_labels` holds the
    labels (silver: stories a daily recap carried; gold: owner grades), their
    join to Brief cards and the grading-packet sample. Used by
    `scripts/feed_replay.py`
  - `feed_metrics.py` - pure replay metrics for the served Brief: admission
    coverage vs judge keeps, gate/quota reasons (with the ledger's
    `rejected_quota_jobs`, `source_quota_exempted` and
    `role_quota_exempted`), role/source mix,
    publish-to-admission lag, top-10 Jaccard/rank displacement, and
    unexpected-eviction detection, plus the rank scorecard over the whole
    served order (recall of labeled stories in the top 5 and top 12, nDCG,
    the four ship gates, a seeded random-order noise band). Used by
    `scripts/feed_replay.py`.
  - `source_health.py`, `source_alerts.py`, `ops_daily_summary.py`,
    `prune_runtime_data.py` — ops
  - `collect_models.py` - Model Release Radar data layer: joins LMArena
    (keyless, via the HF datasets-server REST API) with optional Artificial
    Analysis (`AA_API_KEY`) into `data/models/latest.json` + dated history;
    config in `config/models.yaml`
  - `collect_skills.py` - Skill Radar census + ranking (docs/ideas/agent-skill-radar.md).
    Discovery is a union of repo-search channels (a momentum sweep of every
    repo created after `momentum.created_after` with 800+ stars, a `launch` sweep of every repo
    created in the last 14 days with 150+ stars, topics, name-family
    expansion, seeds), never one query: topic tags anti-correlate with
    traction. The two star-floored sweeps go through `enumerate_star_floor`,
    which splits the star range until each query fits GitHub's 1,000-result
    cap. The census holds only repos with a skill; a repo without one is
    remembered in `data/skills/checked.json`. A tree is fetched only when the
    repo was pushed since its last read, at most
    `discovery.max_tree_requests_per_run` a run (census repos first, then
    launch candidates, then repos never checked). Enumerates `SKILL.md` per repo via the git trees API with exact
    basename matching, dedupes per-harness vendored copies to `(repo, skill)`,
    clusters name families by skill-name containment plus explicit pointers, and
    ranks two lanes with separate models (`rising` velocity/spread, `shelf`
    adoption/fork-ratio/durability). After the board, `update_launches` flags
    young skill repos past the `launches` star and stars-a-day floors, once
    each, and holds those without forks or named like a known project, into `data/skills/launches.json` (tune with
    `scripts/skill_launch_replay.py`, live GitHub, writes nothing). `rebuild`
    replays stored artifacts offline for tuning. Config in `config/skills.yaml`
- `publish/` — `recap_guard.py` (run before each digest send: finds a recap that is due and not on `main`, adopts the routine's recap pull request when it holds only recap paths and its checks passed, waits for the deploy, else emails the owner and fails the run; numbers in `config/email.yaml` `recap_guard`), `publish_email.py` (daily email brief via Buttondown/Resend broadcast,
  in an English edition and a Korean edition sent to `EMAIL_SEGMENT_ID_KO`;
  daily renders the curated `/daily` recap `data/daily/latest.json`, weekly the
  `/weekly` recap; secrets-gated no-op; reads/advances the
  `data/email/state.json` cursor — daily guard keys off the recap's `date`; an edition whose Resend broadcast already left draft is never sent again and its cursor is recovered),
  `publish_follows.py` (storyline follow alerts: one personal email per
  follower when followed storylines move; runs after the daily digest;
  cursor `follows.sent_through`; the same email carries watchlist alerts for
  readers with `watched_topics`, cursor `follows.watch_sent_through`), `backfill_reader_ids.py` (one-off
  `reader_id` backfill for existing Resend contacts). Both publishers share
  `email_design.py` (theme and type from `config/email_theme.json`, inline
  styles, dark mode, document shell, header, button, feedback pills, footer,
  plain-text part) and `email_copy.py` (`_t`, the `config/email/<code>.json`
  dictionaries). Layout and how to add a string or a language:
  `docs/product-specs/email-digest.md`
- `api/` — request handlers imported by the Cloudflare Worker
  (`worker/src/index.js`): `feed.js`, `rss.js`, `share.js` (`/s`), `daily.js`,
  `weekly.js`, `storylines.js`, `topics.js`, `foundations.js`, `playbook.js`,
  `client-config.js`, `subscribe.js` (POST → Resend contacts for the email
  digest; reads no `data/`; also serves storyline follow-by-email and signed
  unfollow links via `lib/follow.js`), `push.js` (POST → one private R2 object
  per Web Push subscription under `push/subs/`; parses every field, rate limited
  by the `PUSH_LIMITER` binding, 503 until `VAPID_PUBLIC_KEY` is set).
  Shared JavaScript lives in the root `lib/` directory (`editorial.js`,
  `editorial-catalog.js`, `follow.js`, `reader-id.js`, `data-source.js`,
  `reader-order.js`), never under `api/`, so the Worker imports plain modules.
  `editorial.js` holds the display caps (`orderWithEditorialCaps`) for every
  view except the 24-hour Brief, and the title quarantine for all of them.
  `reader-order.js` (`readerOrder`) orders the Brief: at most twelve composed
  seats from the cards' reader labels (a card under the 0.25 seat floor takes
  none), then every other card, no source or role caps and no paper limit
  (`docs/product-specs/reader-order.md`).
  Data reaches them through `lib/data-source.js`: disk in Node/tests, R2 in the
  Worker. The R2 key allowlist is `scripts/r2_sync.py`
  (`EXACT_FILES` + `TOP_LEVEL_DIRS`) and each route's preload list in
  `worker/src/index.js`.
- `web/` — static site. Hand-edited shells: `index.html`, `daily.html`,
  `weekly.html`, `storyline.html` (now only the `/storylines` *index*; individual
  `/storyline/<slug>` is served from the static page below),
  `voices.html`, `subscribe.html`. Shared responsive navigation lives in
  top-level `site-chrome.css` + `site-chrome.js`: semantic fallback links are
  progressively moved into the menu (one sheet), while date/week/edition
  controls remain visible. Generated pages receive the same chrome through
  `pipeline/render_static_pages.py`. `site-chrome.css` is also the **only
  owner of the site theme** (the Precision palette for light/dark plus
  `--font-display`/`--font-serif`/`--font-sans`/`--font-mono`, all Geist,
  self-hosted in `web/fonts/`); pages and render templates
  consume those tokens and must not redefine them (`BroadsheetThemeTest`).
  `front-page.css` lays out the home page of every language on a 1240px
  page. The default view is the short list: the 24-hour Brief as at most twelve
  rows that open in place, one at a time, beside a rail (one Playbook
  technique, one Foundations concept, the email signup), then a link to every
  other story. The view tabs, the date range and the search are hidden there
  and show on any other view (`<html data-feed-browse>`, set by
  `syncViewControls()`). Only the watchlist module (readers who watch
  something) sits above the list. Under both comes the row
  "What are you trying to fix?", 11 problems that link to
  Agent Know-How pages (written by `pipeline/home_sections.py`, styled by
  `home-sections.css`); `home-sections.js` (ES module, loaded by the home
  pages only) hides it off the default view and draws the rail's lesson
  (`docs/product-specs/home-sections.md`). The 24-hour Brief ends at its first
  `ranked` card (a labelled story with no seat), twelve at most, so a thin day
  shows fewer than twelve. `reader-order.html` is the unlinked
  `/reader-order` page that explains the Brief's order. `nav-updates.js` (shared,
  deferred) renders published-item discovery in the Desk and section roots,
  and exposes `window.llmDigestUpdates.status(id)` plus an `editorial:state`
  event for other scripts; `editorial-state.js` tracks opened versions. A
  localized page marks its English item opened only through the
  `data-editorial-opened` attribute the i18n renderer writes while the
  translation is current. The localized Playbook, a client shell, marks its
  edition when `/api/playbook` answers `translation_current: true`.
  `updates.html` is the complete Latest/Unread collection.
  **UI framework:** Tailwind CSS v4 + Basecoat, built from `ui/site.css` into
  the committed `web/ui.css` by `npm run build:css`
  (`scripts/build_ui_css.mjs`; CI fails on a stale build). Every shell and the
  render template load `/ui.css` before `site-chrome.css`; Oat is retired.
  `ui/site.css` carries zero-specificity element defaults (headings, lists,
  buttons, inputs, tables, `details`) that pages build on; a page opts out with
  `<html data-ui-base="none">` (`subscribe.html`, which uses Basecoat classes).
  See `docs/design-docs/ui-framework-migration.md`.
  `subscribe-inline.js` (shared, deferred; loaded by `index.html` and the
  static page template) turns finish-point `a[data-subscribe-inline]` CTAs into
  an in-place email form when in-page signup is enabled.
  `reader-transfer.js` (lazy, imported by `site-chrome.js`) is the
  "Move reading data" feature: a registry of the localStorage keys that move
  between browsers and the iPhone Home Screen app, with a merge kind each
  (`docs/product-specs/reader-data-transfer.md`). The iPhone install tap copies
  them; the Home Screen app offers a Paste card. A new storage key must join
  `TRANSFER_KEYS` or `NOT_TRANSFERRED` there; `tests/test_reader_transfer_registry.py`
  fails otherwise.
  (`docs/product-specs/email-digest.md`). The API derives this
  catalog through `lib/editorial-catalog.js` from every producer's existing
  published outputs (daily, weekly, Playbook, storylines, Agent
  Know-How, Foundations, Community); no extra skill step or staging path is
  required.
  Contract: `docs/product-specs/nav-update-indicators.md`.
  **Generated, do not hand-edit:** `web/daily/`, `web/weekly/`, `web/story/`,
  `web/storyline/`, `web/topic/`, `web/foundations/`, `web/skills/`,
  `web/skills-data.json`, `web/models-data.json`, `web/map.html`,
  `web/foundations.html`, `sitemap.xml` (from
  `render_static_pages.py`). The bare `/daily` and `/weekly` URLs serve the
  pre-rendered latest edition (`web/daily/index.html`, `web/weekly/index.html`),
  not the client shells, so shares/crawlers see content. `web/index.html` and
  `web/ko/index.html` are generated from `ui/templates/index.html` (and every
  `web/**/subscribe.html` from `ui/templates/subscribe.html`, and
  `web/playbook.html` and `web/ko/playbook.html` from `ui/templates/playbook.html`) by
  `pipeline/render_home.py`: edit the template and `config/ui/*.json`, never the
  output (`tests/test_home_template.py` fails on a stale page). Each carries a
  generated `<!-- feed-seed:start/end -->` region (crawler/no-JS snapshot of the
  top ranked items) that `render_static_pages.py` owns, and a
  `<!-- sections-seed:start/end -->` region (a crawler copy of today's
  technique and concept, then the row of problems every reader sees)
  that `pipeline/home_sections.py` writes from the same payload as
  `web/home-sections*.json`. The head's inline script sets `data-scripted` on
  `<html>` and one rule hides the lesson copy from scripted readers.
  `web/og/` holds per-edition Open Graph share cards from `pipeline/og_cards.py`
  (Pillow-optional; degrades to the committed/default card where absent).
  `sw.js` is the offline-fallback service worker: page navigations only, it
  never caches a page or data, and its four offline pages are generated by
  `render_home.py` (`offline` entry, from `ui/templates/offline.html`). It also
  shows Web Push notifications and opens their page on a tap.
  `push.js` (lazy, imported by `site-chrome.js` through `window.aiFeedPush`)
  is the notifications client: the installed app's opt-in card (after the
  reading-data Paste card, never with it), the Editor's Desk Notifications
  group, and the `/api/push` record kept in step with the Watchlist and follows
  (`docs/product-specs/push-notifications.md`).
  Brand assets:
  `favicon.svg` (hand-authored rule mark), and `og-default.png`, `logo.png`
  ("LD" monogram), `icon-512/192.png`, `apple-touch-icon.png`,
  `favicon-32/16.png`, `favicon.ico` (all from `scripts/make_og_assets.py`). Also `robots.txt`, `llms.txt`, `llm-guide.txt`.
  `install/<stem>-<code>.png` - the Android install dialog screenshots each web
  app manifest lists (generated by `scripts/make_install_screenshots.py`, do
  not hand-edit; `docs/product-specs/home-screen-install.md`).
  `mascot/mascot.js` - "Bubble Buddy", the decorative WebGL/Three.js mascot
  (lazy-loaded on idle, motion-respecting, parks render loop between random
  appearances; loader snippet lives in the five shells + the
  `render_static_pages.py` template). Fully defensive: any failure no-ops.
  **Portable/modular**: a `createBubbleBuddy(options)` factory (ESM export):
  drop-in (auto floating mascot), declarative (`[data-bubble-buddy]` anchors),
  or programmatic (`mount`/`position`/`colors`/instance API). Multiple instances
  OK; Three.js imported once and shared. The floating buddy is `draggable` on
  desktop and mobile: only a transparent button over its body takes pointer
  input; a drop on empty space stores a Home in localStorage
  `bubbleBuddyHome`, a drop on a component's top edge (`perch` selector)
  seats it there to ride the page and react to it. `mascot/placement.js` is
  the pure model (Home parser, gesture reducer, perch pick, seat math;
  `tests/test_mascot_placement.mjs`), `mascot/stage.js` its DOM side. The page
  talks to it through two `document` events: `bubblebuddy:react` in (`cheer`;
  the home page sends it on a save and, with `summon`, at the end of the
  Brief) and `bubblebuddy` out (`poke`, `drop`, `dismiss`), which
  `posthog-client.js` sends as `mascot_poke`/`mascot_drop`/`mascot_dismiss`.
  Usage docs: `web/mascot/README.md`; behavior contract:
  `docs/product-specs/mascot.md`.
- `config/` — runtime knobs:
  - `email/<code>.json` - every reader-facing email string, one file per
    language with the same keys (`tests/test_email_copy.py`); read by
    `publish/email_copy.py` and, for the welcome email, `lib/email-copy.js`.
    `email_theme.json` - the emails' colour roles (light, dark) and type
    scale, read by `publish/email_design.py` and `api/subscribe.js`
  - `ranking.yaml` — canonical ranking config; `preset:` key deep-merges
    `config/presets/<name>.yaml` under local overrides
  - `sources/fetched.yaml` (sources the collector fetches in the GitHub Action)
    and `sources/browsed.yaml` (sources a browsing routine gathers into
    `data/browsed/`; today the `x_watch` X accounts). Every reader loads both
    through `pipeline/sources_config.py` `load_sources()`. Each source's
    required `display_name` is its only reader-facing name: static pages and
    email read it through `pipeline/source_labels.py`, the feed reads the copy
    `render_home.py` embeds in each home page, the `web/daily.html` and
    `web/weekly.html` fallback shells fetch the generated
    `web/source-names.json` copy, and the YouTube collector uses it
    as the channel name (`tests/test_source_display_names.py`).
  - `profile.yaml` (relevance keywords),
    `llm.yaml` (**enabled: false**), `user_preferences.yaml`, `config/prompts/`
  - `removed_stories.json` - story URLs taken off the site; `story_store.py`
    drops them and never takes them in again, and the feed API and RSS leave out
    their cards. The only way to remove a story
  - `mechanical_why.json` - the ranking diagnostics a card's `why_it_matters`
    can hold (the `Matches feed focus:` line, the legacy placeholder). Readers
    see the localized "ranked because" line instead and the feed translator
    never translates them; read by `pipeline/mechanical_why.py`,
    `lib/mechanical-why.js`, and the home pages (`render_home.py`)
  - `wiki_schema.md` — contract for the agent-engineering wiki (the 11 areas,
    page format, ingest/lint/query ops, `build_wiki.py` invariants)
  - `foundations_schema.md` — contract for Agent Builder Foundations concept
    pages, evidence tiers, and `build_foundations.py` invariants
  - `models.yaml` - Model Release Radar source config: LMArena/Artificial
    Analysis endpoints, join alias map, license classification, recency/
    max-models policy
  - `editorial.yaml` - source roles, the display caps (`caps`, `role_totals`,
    `source_decay`) for every view except the 24-hour Brief, search and
    first-party quarantine patterns, story-cluster thresholds,
    seen-memory edition caps, and `brief_top_band` (research cap and lead
    rule for the Brief lens of a calendar date range; kept equal to
    `ranking.yaml` `top_band_constraints` by `tests/test_brief_top_band.py`)
  - `decks.yaml` - `desk_order` (per desk: gate, HN floor, order parts and
    credibility factor, `must_consider`; plus the shared `judge_floor` and
    `reason_at`; pinned by `tests/test_desk_order.py`), deck selector weights,
    unjudged priors, release-tier scores, story-collapse switch, per-deck
    budget/min_utility/source, role and category caps (daily, weekly), pool
    additions (`bundle`), plus the published recap's per-role card caps (`recap`)
  - `desk_fit.yaml` - the desk-fit questions (`desk-fit-v1`): the reader
    sentence and one `noul` question each for Playbook and Foundations, word
    for word the 2026-12-08 trial's (`data/quality/desk_trial/desk_fit.yaml`,
    which also holds the unshipped wiki question). `config/judge.yaml`
    `desk_fit` holds the switch, the request budget and the store path
  - `brief.yaml` - served-Brief admission ledger: release/review/unjudged
    and opinion gates, the release tier utilities, and the flood-guard quotas
    (daily; per role and per source per six hours, both skipping `changed`
    and `proven` stories)
  - `home_section_metrics.yaml` - `release_date` of the home page's row
    of problems (null until a section ships) and `review_after_weeks`, read by
    `pipeline/home_section_metrics.py` and `ops_daily_summary.py`
  - `home_sections.yaml` - `lesson`: how many days of the rail lesson the
    payload holds, the heaviest effort a technique may carry (`max_effort`) and
    how many of the newest cards and concepts a day picks from
  - `push.yaml` - Web Push guardrails: daily cap, quiet hours, held-event
    age, TTL, front-page size, VAPID subject (the English copy names the quiet
    hours; `tests/test_push_notify.py` keeps them equal)
  - `judge.yaml` - enabled-by-default, fail-open quality judge: OpenRouter System One
    (`/api/v1/systemone`, Jev `noul` probability) or direct TypeSafe Decisions,
    feed-quality-v3 rubric, `rubrics.opinion` (opinion-quality-v1, the X-post
    question with a filler gate), evidence floor (300 chars, releases
    exempt), thresholds, cache, context budget, and the `reader_labels` and
    `desk_fit` pass settings
  - `reader_rank.yaml` - the reader ranking that orders the Brief: the reader
    sentence, the four judge questions (`job`, `distance`, `measured`,
    `actionable`) with label weights, the score terms, the stale-on-arrival
    grace and half-life per job, `score.vouch` (the open-route roles, the
    known publishers, the `traction` thresholds and the unvouched factor), and `composition`, the
    numbers `lib/reader-order.js` composes the Brief with (size, seats, judge
    floor, seat floor),
    published to the API as `reader_rank.composition` in
    `data/processed/editorial.json`.
    `config/judge.yaml` `reader_labels` holds the switch, the request budget
    and the store path
  - `skills.yaml` - Skill Radar discovery channels (momentum star floor, topics,
    family sweep stopwords), the tree request budget, the capability taxonomy with per-capability audience
    weights (the lens gate), lane weights/caps, fork-ratio cap, and hysteresis
- `scripts/` — `check_deploy_artifacts.py` (requirements.txt hygiene, Worker
  bundle size, and the Workers Assets 20,000-file ceiling; runs in CI),
  `build_site.py` (the deploy build: regenerates static pages and stages
  `public/`), `r2_sync.py` (publishes the API's data allowlist to R2),
  `build_served_data.mjs` (precomputes the expensive multi-file reads),
  `feed_replay.py` (served-Brief stability/admission scorecard; `rank`
  replays the Brief under a config variant, orders it through
  `scripts/brief_order.mjs` (each card with its `reader_seat` and
  `reader_score`), and scores its top 5 and top 12 against recap and owner
  labels, `compare` prints the four ship gates,
  `packet` writes the owner's grading sample; runbook
  `docs/how-to/feed-replay.md`),
  `persist_static_i18n.py` (paid static-output checkpoint/recovery and offline
  publication; a run's checkpoint is a commit on the branch
  `i18n-checkpoint/<run id>`, pushed every 20 seconds as pages finish and
  deleted once published; delta-merges the spend ledger with idempotent receipts in
  `data/i18n/static_runs.json`; see `docs/how-to/translation-budget-and-quota.md`),
  `git_commit_runtime.sh` (data-only commits),
  `git_commit_code.sh` (code/docs commits), `deck_replay.py` (deck selector
  replay against published recaps, label packets, labeled metrics),
  `desk_replay.py` (replays gate, order and must_consider variants over the
  five editor desks' committed bundles from git history, scored against what
  each desk's agent cited; optional live-trial overlay; runbook
  `docs/how-to/deck-selector-benchmark.md`, "Desk replay"; `--variant
  production` replays `config/decks.yaml` `desk_order`, `check` asserts a
  rebuilt bundle against it), `desk_jev_trial.py` (asks live Jev the gate,
  reader and desk-fit questions for every row of chosen desk bundles, plus a
  traction lookup, for `desk_replay.py --trial`; runbook
  `docs/how-to/jev-quality-benchmark.md`, "Desk trial"),
  `desk_fit_backfill.py` (one-off, owner-run: stamps the production desk-fit
  answers onto the gate-scored rows of past judged pool days, today-13 to
  today-1 only, with its own gitignored store under
  `data/quality/desk_fit_backfill/` and never the hourly
  `data/processed/desk_fit.json`; `estimate` makes no call, `run` needs
  `--max-usd`; runbook `docs/how-to/jev-quality-benchmark.md`, "Desk-fit
  backfill"),
  `reader_label_trial.py` (asks live Jev the reader questions for the
  2026-12-05 reference Brief and compares the answers with the labels on
  record; runbook `docs/how-to/jev-quality-benchmark.md`, "Reader labels"),
  `setwise_eval.py` (Claude ranks groups of owner-graded stories; Bradley-Terry
  AUC next to Jev's on the same grades; runbook
  `docs/how-to/deck-selector-benchmark.md`),
  `llm_bridge.mjs`, `oauth_login.sh`
  (legacy), `compare_v1_v2.py`, `make_og_assets.py` (regenerates the default
  share card, logo and icon PNGs; run only when the brand, title or tagline
  changes), `make_install_screenshots.py` (draws `web/install/`, the install
  dialog screenshots the web app manifests list; run when their copy or design
  changes, then `pipeline/render_home.py`)
- `skills/` — local run helpers: `ai-feed-digest-local/` (`run_full.sh`,
  `run_dev.sh`), `ops-daily-summary/`
- `.agents/skills/` — agent recap routines: `daily-summary/`, `weekly-summary/`,
  `storyline-editor/` (narrates cross-day threads into a sidecar the pipeline
  overlays), `storyline-scout/` (proposes thread links the clustering missed,
  applied through the deterministic floor), `wiki-curator/` (LLM-wiki routine:
  files new stories as dated, themed entries under the cross-linked
  obstacle→solution topic pages in `data/wiki/`, then `build_wiki.py` compiles
  + validates them — serves
  `/map` and `/topic/<slug>`), `playbook/` (writes dated **Playbook editions** —
  actionable problem→apply→result cards for agent builders — to
  `data/playbook/<date>.json`, validated by `build_playbook_index.py`, which
  also requires a `topic_url` naming an existing wiki topic on every card; serves
  `/playbook`), `foundations-curator/` (writes durable evidence-tiered concept
  explanations to `data/foundations/concepts/*.md`, validated by
  `build_foundations.py`; serves `/foundations`), `add-source/` (add a feed source
  end-to-end + `validate_source.py` to prove it clears the ranking exposure
  gates and reaches the feed), `add-translated-page` (explicit-request-only
  routine for publishing one pretranslated page under `data/i18n/<locale>/` by
  filtering candidates with `pipeline/export_i18n_candidates.py` first),
  `video-common/` (shared pipeline and scripts for the explainer videos: target
  picking, Gemini TTS with model fallback, timing, render, YouTube upload,
  attach), `daily-video/` and `weekly-video/` (render the narrated explainer
  video for the newest daily / weekly recap, upload it to YouTube, and record
  only the video id as `video` on the recap JSON; specs
  `docs/product-specs/daily-video.md` and `weekly-video.md`, setup
  `docs/how-to/daily-video-routine.md`),
  `recap-translation/` (step 4 of `daily-summary` and `weekly-summary`:
  translates the English recap into the `data/i18n/ko/<kind>/<id>.json`
  artifact with `pipeline/recap_i18n.py`; feeds `/ko/daily`, `/ko/weekly`, and
  the Korean email edition),
  `community-thread/` (step 5 of `daily-summary` and `weekly-summary`:
  retells the recap as an agent-written thread with comments — Reddit style in
  English, DC Inside style in Korean — into `data/community/<kind>/<id>.json`;
  `pipeline/community.py` validates it and renders `/community`, and the
  post pages; recaps and emails do not show it; spec
  `docs/product-specs/community.md`),
  `x-watch/` (reads the X accounts in `config/sources/browsed.yaml` in the
  owner's logged-in Chrome and writes `data/browsed/x/<date>.json`; the only
  routine that runs with the owner's computer, so it depends on that Mac being
  awake), `writing-style/` (no scripts — the shared prose
  contract referenced by the reader-facing content skills above: BLUF, one
  idea per paragraph, scannability, specifics over generalities)
  (SKILL.md = agent contract + recap JSON schema; some symlinked into `.claude/skills/`)
- `.agents/routines/` — repository-owned external scheduler definitions.
  Each routine directory separates scheduler-only `harness.yaml` metadata from
  the agent-visible `prompt.md`; `COMMON.md` owns shared checkout, validation,
  commit, rebase/retry, and direct-to-`main` publishing rules. Harness metadata
  must not be injected into agent context.
- `assets/fonts/geist/` — vendored Geist (SIL OFL) static instances used
  only to draw share images and icons; never staged into `public/` (the site
  serves its own variable copies from `web/fonts/`)
- `data/` — generated runtime artifacts (committed by bots; see Data Artifacts)
- `docs/` — living documentation:
  - `docs/status/` — operational snapshots (`current-system-state.md`,
    `git-hygiene.md`, `tuning-governance.md`, `north-star-metric.md`,
    `home-section-metrics.md`)
  - `docs/how-to/` — playbooks (source/filter debugging, PostHog setup)
  - `docs/deploy/` — Cloudflare deployment notes (see also
    `MIGRATION-CLOUDFLARE.md` at the repo root)
  - `docs/product-specs/` — behavior specs (feedback-loop, llm-ranking, onboarding)
  - `docs/design-docs/` — `decision-log.md` (ADR log), `core-beliefs.md`
  - `docs/ideas/` — confirmed concept one-pagers before backlog ideas become
    implementation-ready specs or execution plans
  - `docs/exec-plans/` — execution plans (`active/`, `completed/`, tech-debt tracker)
  - `docs/generated/` — derived references (`db-schema.md` = data file layout)
  - `docs/references/` — vendored third-party LLM-friendly references
  - `docs/assets/<topic>/` - images referenced from docs (UI audit screenshots,
    diagrams). Never staged into `public/`, so they ship with nothing. Keep them
    small and reference them from a doc, not only from a PR
    description (branch-relative raw URLs die when the branch is deleted).
  - root docs — `ranking-v2-flow.md` (production ranking flow), `DESIGN.md`,
    `FRONTEND.md`, `PRODUCT_SENSE.md`, `QUALITY_SCORE.md`, `RELIABILITY.md`,
    `SECURITY.md`, `PLANS.md` (current roadmap), `BACKLOGS.md` (durable,
    unscheduled product/engineering ideas with promotion criteria), scoring-v2
    plans (historical)
- Root: `Makefile` (minimal legacy targets; prefer `skills/` scripts),
  `worker/` (Cloudflare Worker + `wrangler.jsonc`), `requirements.txt` (Python
  deps: feedparser/PyYAML/dateutil/requests), `package.json` (LLM bridge dep,
  plus pinned Tailwind/Basecoat devDependencies and the `build:css` scripts),
  `ui/` (Tailwind input for `web/ui.css`; `ui/generated/` is gitignored)

## Data Artifacts (committed runtime state)
- `data/raw/<date>/items.json` — collector output
- `data/browsed/x/<UTC date>.json` - X posts the `x-watch` routine read in the
  owner's Chrome (`{"posts": [...]}`, written only by
  `.agents/skills/x-watch/scripts/x_watch.py merge`); the collector's `x_watch`
  sources read the last 3 days of files
- `data/brief/<YYYY-MM-DD>.json` - the served Brief admission ledger (UTC
  day): `items` keyed by story id, with display/judge fields, `admitted_at`,
  `first_seen`, `last_seen`, `utility`, `utility_basis` (`reader`,
  `unlabelled` or `release:<tier>`) and `also_covered`, plus `reader` (four
  labels and the rubric version, plus `stale` and `vouch` when under 1) and
  `reader_score` on a card the judge labelled; the score orders the Brief.
  `traction` (`hn_points`, `hn_comments`, `github_stars`, `hf_upvotes`,
  `arxiv_accepted`) is
  stamped by `pipeline/traction.py` on today's and yesterday's file. `diagnostics` adds
  `source_quota_exempted`, `role_quota_exempted` and `rejected_quota_jobs`. Append-only
  within the day; 3-day retention. The default 24h `/api/feed` window reads it; the
  editor-deck selector joins it as `in_brief`. Written by
  `pipeline/brief_ledger.py`, committed by `run_full.sh`, and served by the
  feed function.
- `data/processed/` — `latest.json` (the feed), `classified.json` (compact
  judge verdicts/categories for the editor decks), `judgments.json` (durable
  judge store keyed by identity + rubric + evidence bucket, pruned to 14 days /
  6000 entries), `reader_labels.json` (the judge's answers to the reader
  questions, keyed and pruned the same way; offline, not in R2),
  `desk_fit.json` (the judge's desk-fit answers, keyed and pruned the same
  way; offline, not in R2),
  `traction.json` (GitHub stars, Hugging Face upvotes and arXiv venue
  acceptance by card or recap-candidate URL with a `checked_at` per signal, 10-day retention;
  offline, not in R2), `hn_signal.json` (HN
  points by HN id),
  `editorial.json` (roles/caps, quarantine patterns and the `reader_rank`
  composition numbers shared with the APIs), `runs/`, `runs_index.json`.
  `pipeline/deck_quality.py` joins `classified.json` + `judgments.json` onto
  the five editor-deck input bundles (daily, weekly, playbook, wiki,
  foundations), attaches the judge fields, and uses judge categories as the
  starting `category_hint`; `pipeline/desk_order.py` gates and orders them.
- `data/quality/feed_benchmark/runs/` - generated `feed_replay.py` reports
  (`report.json`, `report.md`; a `rank-<name>/` run also holds its replayed
  `ledger/`); gitignored, never read at request time.
- `data/quality/benchmark/` — frozen 50-item Jev benchmark (`items.json`,
  `labels.md`, fetched `content_cache.json`, synthetic `fixture_scores.json`)
  and generated `runs/`; `data/quality/cache/` holds judge responses;
  `data/quality/content_cache.json` holds paragraph excerpts;
  `data/quality/classified/<date>.json` is the full local judged pool (not
  committed); `data/quality/pool/<run-date>.json` is the committed per-day
  judged pool with edition membership (14-day retention) for deck selection;
  `data/quality/deck_benchmark/labels/` holds committed owner grades for the
  deck selector benchmark (`runs/` reports are gitignored);
  `data/quality/desk_benchmark/variants/` holds the committed desk replay
  variant files, `decisions-2026-12-08.md`, the settled desk order and its
  evidence, and `decisions-2026-12-08-round2.md`, its second round (`cache/`
  pairs and `runs/` reports are gitignored);
  `data/quality/desk_fit_backfill/<name>/` is the gitignored store, fetched
  text and batch log of a desk-fit backfill run;
  `data/quality/desk_trial/<name>/` holds committed results of a live desk
  trial (`answers.json`, `report.md`, `traction.json`; `cache/` and the
  rebuildable `rows.json` are gitignored) and `desk_trial/desk_fit.yaml` the questions it asked;
  `data/quality/reader_trial/<name>/` holds committed results of a live
  reader-label trial (labels per card and a report, no raw API response).
  Offline only; not in the R2 allowlist and never read by an API
- `data/digest/<date>.md` — daily digest markdown
- `data/stories/<YYYY-MM>.json` + `index.json` — durable story store
- `data/storylines/<slug>.json` + `index.json` — threads (with `editorial`
  overlay when narrated, `via_scout` when surfaced by the scout);
  `narratives/<slug>.json` agent-written sidecars + `input/` bundles;
  `scout/{candidates,links}.json` recall candidates + confirmed links
- `data/wiki/` — agent-engineering knowledge wiki: `{obstacles,solutions}/*.md`
  topic pages (word-capped overview + declared themes) and
  `entries/<slug>/<YYYY-MM-DD>-<name>.md` (one dated, sourced development per
  file) — LLM-curated, the source of truth; `index.json` (compiled by
  `build_wiki.py`; the only file served/bundled), `index.md` (generated
  catalog), `log.md` (append-only activity), `input/` ingest bundles. Schema:
  `config/wiki_schema.md`
- `data/daily/`, `data/weekly/` — recap JSONs + `input/` bundles + indices
- `data/community/{daily,weekly}/<id>.json` - agent-written Community posts
  (one per recap, `en` + `ko` threads with comments), and `index.json`, the
  posts that publish (written by `render_static_pages.py` through
  `community.write_index`). Static pages read the posts; the
  editorial catalog (precomputed into `served/updates.json` at deploy) reads
  the index. Not in R2. Spec: `docs/product-specs/community.md`
- `data/foundations/` — Agent Builder Foundations: `concepts/*.md` source pages
  (agent-curated source of truth: word-capped explanation sections plus up to
  12 dated, noted evidence entries), `index.json` compiled by
  `build_foundations.py`, and `input/` bundles for the curator routine. Served at
  `/foundations` and `/foundations/<slug>`. Schema: `config/foundations_schema.md`
- `data/playbook/` — agent-written **Playbook editions** (`<date>.json`:
  actionable problem→apply→result cards) + `index.json`/`latest.json` +
  `source-index.json` (source-backed cards keyed by story sid) + `input/`
  bundles (excluded from deploys). Served at `/playbook`; source-backed cards
  may appear inline in capped daily/weekly recap overlays
- `data/i18n/<locale>/` — pre-translated static-page artifacts. Current Korean
  slice covers `daily`, `weekly`, `story`, `storyline`, `topic`, and
  `foundations`; fresh artifacts render to `web/<locale>/...`, get `hreflang`
  alternates, and expose a browser-language-matched language action.
  Feed-specific artifacts live separately under `data/i18n/<locale>/feed/`.
  `/ko/` is the English home page with Korean UI text (one template, one
  dictionary per language). It requests `/api/feed?locale=ko`, which returns the
  English home's feed with each card in Korean where
  `data/i18n/<locale>/feed/cards.json` has a current translation, English
  otherwise. The Editor's Desk panels read `/api/updates?locale=ko`,
  which overlays `data/i18n/<locale>/updates/titles.json` the same way.
  `LOCALIZED_FEED_ENABLED=0` turns both overlays off. The static-page i18n
  renderer intentionally ignores `feed/**` and `updates/**`.
  `pipeline/export_i18n_candidates.py --locale ko --include-source` emits the
  missing/stale worklist for external translation systems. A Playbook edition
  the home page's lesson picks from is a candidate at any age. Add or refresh
  translations only when the user explicitly asks for translated pages; do not
  create or refresh localized pages opportunistically during unrelated work.
  Exception: the daily and weekly recap routines write their own Korean recap
  (`.agents/skills/recap-translation/`, `pipeline/recap_i18n.py`) in the same
  run; the static translator (`scripts/translate.py`) no longer translates them.
  Use `docs/how-to/add-pretranslated-pages.md`; product contract:
  `docs/product-specs/multilingual-pretranslated-pages.md`; live-feed contract:
  `docs/product-specs/localized-live-feed.md`.
- `data/models/pricing.json` - independent OpenRouter pricing snapshot with provider offers, cache rates, context tiers and check times. Contract: `docs/product-specs/model-radar-comparison.md`.
- `data/models/` - Model Release Radar: `latest.json` (LMArena + optional
  Artificial Analysis join: model rows with price/capability/open-weights
  fields, `sources.*` availability + mandatory Artificial Analysis
  attribution) + `history/<date>.json` dated snapshots. Written by
  `pipeline/collect_models.py collect` via `models-refresh.yml` (6h). Served
  at `/models` via `/api/models`. Schema: `docs/generated/db-schema.md`
- `data/skills/` - Skill Radar census: `repos.json` (repo snapshots + deduped
  skill inventory), `families.json` (name families and ports), `history/<date>.json`
  (star snapshots for velocity), `latest.json` (the served Rising/Shelf/
  Practitioner board + capability groups), `state.json` (shelf hysteresis memory),
  `capability_cache.json`, `launches.json` (append-only new-skill launches,
  90-day retention; the collector's `skill_launches` type reads it),
  `checked.json` (repos a sweep returned that have no SKILL.md, by `pushed_at`, so
  an unchanged one is not re-fetched). Written by
  `pipeline/collect_skills.py run` via
  `skills-refresh.yml` (6h). Phase 1: no page or API reads `latest.json` yet.
  Schema: `docs/generated/db-schema.md`
- `data/lesson/shown.json` - the record of the home page's lesson: the
  Playbook card and the Foundations concept of each UTC day, and the items the
  last run knew (a recorded day never changes, 180-day retention).
  `pipeline/home_sections.py record` writes through tomorrow in the hourly
  feed run and nothing else writes it; the payload builder reads it. Offline,
  not in R2. Spec: `docs/product-specs/home-sections.md`, "Today's lesson in
  the rail"
- `data/watch/index.json` + `web/watch-data.json` - watchlist entities
  (`config/watch.yaml`) with their recent matching stories; written by
  `pipeline/watch.py build` in the feed run. The first feeds watchlist email
  alerts, the second the Watch chips and the feed's watchlist module, which a
  reader sees only once they watch something (`web/watchlist.js`).
  Spec: `docs/product-specs/watchlist.md`
- `web/home-sections.json` + `web/home-sections-<code>.json` - the row
  of problems and the rail lesson's days per language (`pipeline/home_sections.py`, config
  `config/home_sections.yaml`), written with the static pages; no build
  timestamp. Schema: `docs/generated/db-schema.md`
- `data/feedback/` — `events.jsonl`, `ctr_clicks.json`, `source_adjustments.json`
- `data/metrics/` — `weekly_returning_readers.json`: durable weekly history for
  the north-star metric (`pipeline/north_star_metric.py`). Schema/rationale:
  `docs/status/north-star-metric.md`. `home_sections.json`: weekly home
  section reach (`pipeline/home_section_metrics.py`,
  `docs/status/home-section-metrics.md`)
- `data/health/` — `source_health.json`, `circuit_breaker.json`,
  `alerts_state.json`, `ingest_runs.jsonl`
- `data/email/state.json` — email-digest send cursor (high-water marks for
  daily/storyline/wiki deltas; **no subscriber PII** — the provider owns the list)
- **Web Push state is not in `data/` or git.** Subscriptions
  (`push/subs/<sha256(endpoint)>.json`, written by `api/push.js`) and the
  sender's cursor (`push/state.json`, written by `pipeline/push_notify.py`) live
  only in the R2 bucket, under `push/`. The R2 data source reads only `data/`
  keys and `scripts/r2_sync.py` touches only `data/` keys, so no API serves them
  and no deploy overwrites them. Layout: `docs/generated/db-schema.md`
- `data/llm/labels.json` (cache), `data/cache/`, `data/diagnostics/`, `data/analysis/`
- Retention: processed 45d (daily/weekly archive tail). Env-tunable via
  `prune_runtime_data.py`, run automatically in `run_full.sh`. **Heavy runtime
  dirs stay out of the deployment by never entering `public/` or the R2
  allowlist** (`data/raw`, `data/quality`, `data/llm`, `data/health`,
  `data/digest`, `data/diagnostics`, `data/cache`, `data/analysis`). They stay in
  git for audit/replay; the deploy uploads only staged assets and the keys
  `scripts/r2_sync.py` publishes.

## Web Surface (Worker route table)
`/` feed · `/daily[/<date>]` · `/weekly[/<week>]` · `/community`
(`/community/{daily,weekly}/<id>`, agent-written recap threads) · `/storylines` ·
`/storyline/<slug>` · `/story/<sid>` (sid = sha256(url)[:16]) · `/subscribe`
(email digest signup) · `/map` (wiki index; reader-facing name "Agent
Know-How", opens with the 11 problems) · `/topic/<slug>` (wiki node) ·
`/foundations` / `/foundations/<slug>` (evidence-tiered concept explanations) ·
`/playbook` (actionable agent-builder cards; the retired `/playbook/lab/*`
Skill Lab pages 301 to `/playbook`) ·
`/models` (Model Release Radar: price/capability/community signal per model) ·
`/skills` / `/skills/<family>` (Skill Radar: agent skills ranked by momentum
and adoption, static, no API) ·
`/voices` · `/updates` · `/reader-order` (unlinked, noindex: explains the
Brief's order, the Brief with its labels and outside pickup, and the stories
that just missed) · `/s/<sid>` share link (`/s?u=<url>` still resolves) ·
`/rss.xml` · `/sitemap.xml` · `/llms.txt` ·
APIs: `/api/feed` (the Brief lens of the 24-hour arrival window is served in
the reader order, `lib/reader-order.js`; spec
`docs/product-specs/reader-order.md`), `/api/rss`, `/api/share`, `/api/daily`, `/api/weekly`,
`/api/storylines`, `/api/topics`, `/api/foundations`, `/api/playbook`,
`/api/models`, `/api/client-config`, `/api/updates`
(published editorial catalog plus compatible section freshness signals),
`/api/subscribe` (POST email → Resend global contacts; needs only EMAIL_API_KEY,
503 when unconfigured; `action: "follow"` follows a storyline by email, and
`?c=&s=&t=` GET/POST is a signed storyline unfollow link),
`/api/push` (POST a Web Push subscription or `unsubscribe`; private R2 write,
503 until `VAPID_PUBLIC_KEY` is set).

## Gotchas (cache these, they cost tokens to rediscover)
- **Python tests run only under `python -m unittest discover -s tests -p 'test_*.py'`.**
  pytest is not installed locally or in CI. Discovery skips plain module-level
  `def test_*` functions, so a file that has them ends with
  `load_tests = function_tests.load_tests_for(__name__)` (`tests/function_tests.py`).
  Use `unittest.mock.patch` and `tempfile` instead of pytest fixtures.
  `tests/test_function_tests_collected.py` fails for any uncollected function.
- **YouTube items use `youtu.be/<id>`, never `watch?v=<id>`.** Every URL
  canonicaliser in the pipeline drops the query string, so watch URLs collapse
  every video into one item before editorial clustering. The collector's
  `youtube_channel` type sets the short URL and the `video_watch` slot maps it;
  it prefers the channel's `UULF` long-form playlist (Shorts excluded at the
  source) and falls back to the channel feed with a `/shorts/` filter.
- **A single-source lane is starved by the Stage A pool reserve.** Stage A keeps
  `candidate_pool_cap` (140) of ~1,000 eligible items, and the only route in is
  the per-source reserve, so a lane with one source and `max_per_source: 1`
  sends exactly one candidate to the judge and the rest die at `pool_cap`
  unjudged. Set the slot's `pool_reserve` above that (the video lane uses 8).
  The reserve is how many candidates the judge reads; `max_per_source` stays how
  many the edition shows.
- **A judged `drop` can still take a slot seat.** The judge runs after Stage A
  and the global `judge_gate` is off, so a drop consumes `max_per_source` before
  the merge discards it at `headroom_min_score`. `judge_gate.slot_overrides`
  gates it at selection time for the lanes where that seat is scarce.
- **A run started with `GITHUB_TOKEN` emits no `workflow_run` event.** The
  hourly feed and the translation publish start their deploy with
  `gh workflow run` under `GITHUB_TOKEN`; a workflow waiting on that deploy
  through `on: workflow_run` never starts. `push-notify.yml` did that until
  2026-12-12 and followed 110 of 110 deploys a push started and 1 of 160
  others, so a front-page story waited for the next routine's push. To run
  after a workflow, have that workflow start the next one with
  `gh workflow run` (`tests/test_push_notify.py` `TriggerTest` rejects
  `workflow_run`).
- **The served Brief is append-only within its 24-hour arrival window, and
  ordered by reader score, not by caps.**
  The default `window=arrival` path reads `data/brief/<date>.json`, written by
  `pipeline/brief_ledger.py` from the day's judged pool. Admission is one card
  per story, once: a pool row's `first_seen_run` restarts every UTC day, so
  the ledger bounds admission by the earliest sighting across the retained
  pool days (`config/brief.yaml` `admission`) and never by that field alone.
  A card's utility is its `reader_score`; while labels are missing it is 0,
  and admission under the role caps is first come, first served. Quotas are
  flood guards. The Brief lens is ordered by `lib/reader-order.js`, from the
  ledger or the run-pool fallback alike: at most twelve composed seats, then
  every other card, nothing dropped, no source or role cap, no `beyond_cap`.
  While a seat is free the newest unlabelled cards fill it, and the home page
  ends the Brief at the first `ranked` card. With no
  labelled card it is every card, newest first, and no front-page push goes
  out. `caps`/`role_totals` still order every other view, calendar ranges and
  RSS (over-cap stories stay with `beyond_cap: true`). Calendar ranges read
  the accumulated run pool, ordered by `score_at_first_seen`, and their Brief
  lens also keeps the top-band rules (`brief_top_band`, `applyTopBandRules`,
  `balanceTopBand`): without them 40 of 79 replayed windows led with a paper. RSS uses
  `orderWithEditorialCaps` and keeps over-cap admitted items; do not
  reintroduce a primary-only cap that drops them. When the ledger is missing,
  or a retained or already-built day has no file, the run pool is the
  fallback. Today's file before the day's first build is not missing: the
  ledger still serves across 00:00 UTC (`ledgerCoversWindow`).
- **A story from an open route counts at half until something outside picks
  it up.** A card whose `source_role` is `community`, `research` or
  `aggregator` scores at `score.vouch.unvouched` (0.5) until something
  outside vouches for it: 10 HN points, 100 GitHub stars, 10 Hugging Face
  upvotes, acceptance at a venue (`arxiv_accepted`), or a URL on a known
  publisher's own site (`score.vouch.publishers`, the owner's list; read from
  the URL, never stored). The hourly run stamps `traction` (`pipeline/traction.py`,
  after the edition build) and rescores the card, so a new open-route card is
  admitted at the unvouched score and lifted later. The same run looks up
  every judged pool row of today and yesterday that a recap bundle can take
  and that needs a vouch, so a recap build never goes to the network: never
  add a lookup to a bundle build. A story is looked up only while it is in
  that two-day pool, so a weekly recap scores Monday's story with the numbers
  the feed last saw. An offline replay
  (`pipeline/brief_replay.py`) has no traction history, so it scores every
  open-route card as unvouched; compare replays with each other, not with the
  served Brief.
- **A desk bundle's order is measured, so replay before you change it.**
  `config/decks.yaml` `desk_order` was settled against what each desk's agent
  cited (`data/quality/desk_benchmark/decisions-2026-12-08.md` and
  `decisions-2026-12-08-round2.md`) and `tests/test_desk_order.py` pins it. Run `scripts/desk_replay.py run
  --variant production` and the changed variant side by side first. Every
  desk names its own gate and HN floor: there is no default, because the old
  default floor silently cost the wiki 27 of 165 citations. Desk fit is an
  order input only; never write it into a bundle or tell an agent to use a
  score as a relevance hint (the Playbook agent leaned on `judge_score` from
  2026-10-25 to 12-03, which biased its own benchmark).
- **The deploy publishes `data/wiki/index.json` and the Foundations index as
  committed** (`scripts/build_site.py` does not compile them). Compiled at
  deploy they took story titles and storyline labels from stores the hourly
  feed changes, so a topic's translation read as stale in production only. A
  page or builder change reaches readers with its rebuilt, committed index;
  `tests/test_wiki_build.py` compares that index with the builder's output for
  the titles it cites.
- **`data/served/` is deploy output and must never be committed.**
  `readBriefLedger`, `getRecentItems` and the updates handler return a
  `served/*.json` file when one exists, and `scripts/build_served_data.mjs`
  builds those files by calling the same functions. A checked-in copy was read
  back and rewritten unchanged on every deploy from 2026-11-02 to 2026-11-10.
  The build now empties the directory first and `.gitignore` excludes it.
- **Page routes live in one table: `worker/src/index.js` `STATIC_REWRITES`.**
  A path with no asset and no route 404s in production with no error anywhere.
  Add the route, then a test like
  `tests/test_skills_pages.py::test_skills_routes_exist_in_the_worker_table`.
- **Leaf pages are served as static assets, not by the Worker.** Every request
  the Worker runs for counts toward the Workers Free plan's 100,000 a day, and
  crawlers reading the ~11k story pages used 93% of it on 2026-12-11.
  `scripts/build_site.py` moves each `LEAF_PAGE_DIRS` page to its own URL
  (`public/story/<id>.html`), and `html_handling: auto-trailing-slash` serves
  `/story/<id>` before the Worker runs. A new one-file-per-URL page directory
  goes in `LEAF_PAGE_DIRS`; `tests/test_leaf_pages.py` checks it against the
  route table.
- **The skill census stores metadata, never skill content.** `SKILL.md` bodies
  are fetched by nothing (`collect_skills.py` reads tree listings only), and the
  committed `data/skills/repos.json` keeps a name + copy count per skill plus
  repo-level stats. Retention: repos unseen for 45 days and star snapshots older
  than 90 days are pruned, because a 6h job that only appends would grow the repo
  without bound.
- **A GitHub search returns at most 1,000 results and says nothing when it
  stops.** Hand-written star bands in the skill census outgrew that cap
  (`stars:800..1999` held 3,271 repos on 2026-12-10) and a 1,200-repo cap cut
  the rest by stars, so `google/anneal` (2,357 stars, 7 skills) was never
  read. A star-floored sweep goes through `enumerate_star_floor`
  (`pipeline/collect_skills.py`), never a fixed band or a page count. A page
  can also come back short in the middle of a list (99 of 100), so only an
  empty page or the reported total ends a query. The topic and family sweeps
  are still page-capped on purpose.
- **A video's judge evidence is its transcript, not the watch page.** The
  generic paragraph extractor returns `ytInitialPlayerResponse` JSON for a
  YouTube page, so `build_paragraph_map` routes video items to
  `transcript_url` (an official companion podcast VTT when available) and
  never falls through to HTML. Do not re-enable the generic fetch for videos.
- **The ranking LLM is disabled** (`config/llm.yaml -> enabled: false`), but
  the **Jev gate is active** (`config/judge.yaml`) and fails open without
  `OPENROUTER_API_KEY`. It also fails open per item: below 300 characters of
  evidence the item stays `unjudged` (`insufficient_evidence`) and passes the
  headroom floor, so search snippets and failed content fetches are not scored
  as junk. An item flagged `evidence_complete` (X posts from `x_watch`) is
  its own whole text: it is judged at any length and never page-fetched.
  `llm_label.py`/`llm_rerank.py` are the legacy no-op ranking
  interfaces; don't "fix" missing ranking LLM calls by wiring the Jev gate
  there.
- **There is no function cap any more.** Handlers are modules the Worker
  imports; shared JavaScript still lives in root `lib/`, never under `api/`, and
  `scripts/check_deploy_artifacts.py` rejects a nested directory there.
- The ranking engine was renamed from "v2" to the only path: module is
  `pipeline/ranking.py`, config is `config/ranking.yaml`. Any reference to
  `ranking_v2.yaml` or `pipeline/ranking_v2.py` is historical.
- `web/sitemap.xml` is gitignored: never stage it. `web/story/`, `web/daily/`, `web/weekly/` are build
  outputs of `render_static_pages.py` — regenerate, never hand-edit. So are
  `web/index.html` and `web/<locale>/index.html` (`render_home.py`).
- **An API only sees the data keys it preloads.** Add the key to
  `scripts/r2_sync.py` (`EXACT_FILES`/`TOP_LEVEL_DIRS`) AND to the route's
  `preload([...])` list in `worker/src/index.js`; the R2 source is synchronous,
  so an unpreloaded key reads as a missing file (it warns, then returns null).
- `run_full.sh` takes a lock dir (`.run_full.lock`), skips push on a dirty
  worktree, and short-circuits when the edition build reports no delta
  (`FULL_RUN_NO_DELTA_SKIP=true`) - these are intentional safety behaviors.
- Hourly data commits (`chore(data): refresh feed artifacts …`) are bot
  traffic on `main`; expect rebases when pushing. Keep code commits separate
  from runtime-data commits (`scripts/git_commit_code.sh` vs
  `scripts/git_commit_runtime.sh`; see `docs/status/git-hygiene.md`).

## Product Positioning (decided 2026-06-13; audience widened 2026-06-21; pitch changed 2026-12-06)
The target audience is **engineers who build and operate AI systems** —
**AI platform engineers and agent builders/engineers**. These overlap heavily
(the person standing up RAG, tool-calling, evals, and inference infra is usually
the same person shipping agents on top of it), and we already curate for agent
builders via the agent-engineering wiki (`/map`, `/topic/<slug>`). Danu (the
owner) is one himself and built llm-digest.com from his own need, so "would the
owner read this every morning and save time" is the primary quality bar.

This widening is a **rename of who we already serve, not a broadening of scope**.
The audience explicitly does NOT include prompt hobbyists, no-code agent users,
or general AI-news readers. Agent-builder content means the engineering of agent
systems (orchestration, tool use, evals, memory, cost/latency, safety) — never
framework churn, prompt-tip listicles, or "10 prompts" content. The quality bar
is unchanged; only the audience label is wider.

We deliberately do NOT compete with SNS/X (freshness), Google News (algorithmic
personalization), or HN/GeekNews (community). The position is built on the jobs
those products are structurally bad at:

1. **Stack changes, not news** - tell an engineer what changed in their agent
   stack so they can decide what to act on, vs. feeds that rank whatever is
   new. The Brief's order implements it (`config/reader_rank.yaml`,
   `docs/product-specs/reader-order.md`): `changed` stories (a model, API or
   tool launch, pricing or limits, a deprecation, a security advisory) take
   the first seats, then `new` work close to agents and `proven` measured
   results. Copy that lists what the site covers uses those words.
2. **Transparent / anti-hype** — one shared deterministic ranking for everyone,
   🫧 hype flagging, source reliability tracking, and visible reader-tuning
   on calendar date ranges (the Reader-boosted badge and tuning banner); the
   Brief shows one shared order that no vote or click moves. Explicitly not a personalized filter bubble; pinned
   topics are a lens, not a bubble.
3. **Memory** — storylines ("what happened next with X"), daily/weekly recaps
   ("what did I miss this week"), and durable `/story/<sid>` permalinks. This
   continuity layer is the structural moat: timelines and community threads
   forget; we don't.

Tagline shape: "What changed in your agent stack - models, prices, breaking
releases."

"Finishable" (a brief that ends, 10 minutes a day) was the first pillar until
2026-12-06 and is retired as a selling point: keep it out of reader-facing copy.
The 12-story Brief and its end-of-list markers are unchanged behavior.

English and Korean readers are promoted to together (2026-12-06). A pitch copy
change ships to every language in `config/ui/` and `config/email/` at once.

Implications for any change in this repo:
- Site copy, source selection, and ranking tuning (`config/profile.yaml`)
  optimize for the platform-/agent-engineer lens and the what-changed job — never
  for breadth, engagement, or generic AI news. Niche drift erases the advantage.
- The audience widening is **copy-only for now** (2026-06-21): no ranking or
  source re-tune was made. Adding agent-engineering sources/keywords is a
  deliberate, separate change — keep it to the engineering-of-agents lens above.
- Storylines and recap pages are the shareable growth artifacts (shared *into*
  HN/Slack/Reddit); invest there before feed features.
- Distribution targets places platform & agent engineers already are; we don't
  build community features for readers. `/community` (2026-11-19) is agent-
  written only: no reader accounts, posts, or comments.

## Working Rules
- Keep changes small and shippable.
- Prefer deterministic ranking logic before LLM layers.
- Never commit secrets or tokens (email/PostHog config comes from env/secrets).
- Add/update docs with every meaningful feature change.
- If you add a new feature or a new document category, update docs index/links
  in the same PR.
- Follow git hygiene: commit code/config/docs separately from generated runtime data.
- Keep agent-facing prompts (`.agents/routines/*/prompt.md`, `.agents/skills/*/SKILL.md`)
  imperative: state what to do, not why. Rationale belongs in
  `docs/design-docs/decision-log.md` (or a code comment next to the logic it
  explains) — not in the prompt the agent reads on every run.
- Separate routine orchestration from domain knowledge: a routine prompt
  (`.agents/routines/*/prompt.md`) stays thin — which skills to run in what
  order, stop conditions, commit/publish policy, and reporting, plus only the
  overrides it imposes (e.g. one combined commit instead of per-skill commits).
  Domain-specific task knowledge — steps, commands, schemas, thresholds,
  editorial guidance — lives in the referenced `.agents/skills/*/SKILL.md`.
  Never duplicate skill steps into a prompt: duplicated instructions drift, and
  the skill is the single place a step gets fixed.

## Documentation Contract
When implementing a feature:
1. Update architecture/flow docs if system flow/components changed
   (`ARCHITECTURE.md`, `docs/ranking-v2-flow.md` and related docs).
2. Update at least one of:
   - `docs/product-specs/*` for product behavior
   - `docs/design-docs/*` for design decisions
   - `docs/exec-plans/*` for execution tracking
   - `docs/status/*` for current operating state changes
3. If the data artifact layout changes, update `docs/generated/db-schema.md`.
4. If you add a new documentation category (new subdirectory under `docs/`),
   add it to the Repository Structure Index in this file and link it from
   README where relevant.

## Project Memory Rule (Working Directory Scope)
- While working in this repository, treat this `AGENTS.md` as mandatory context
  before making changes.
- Keep a running decision log in `docs/design-docs/decision-log.md` for
  architecture/ranking/publishing choices.
- For each non-trivial change, write a short ADR-style entry: date, decision,
  rationale, impact, rollback plan.

## Engineering Guardrails
- Keep workflows idempotent and observable (pipelines log machine-greppable
  `key=value` signals like `FULL_RUN_OK`, `v2_stats`, `runtime_commit_done`).
- Fail gracefully when optional integrations are missing (email/PostHog
  secrets) — every publish/sync step must no-op cleanly without them.
- Prefer config-driven behavior (`config/*.yaml`) over hardcoding.

## Release Rhythm
- `main` always runnable.
- The hourly `feed-full-publish` workflow must remain green.
- New features should include a validation path (local run via
  `skills/ai-feed-digest-local/scripts/run_dev.sh` or a workflow run).

## Deployment (Cloudflare Workers)
- The site auto-deploys on every push to `main` via
  `.github/workflows/deploy-cloudflare.yml`. There is no PR preview deployment;
  for UI review run `node scripts/preview_site.mjs` (static `web/` plus the real
  `api/*.js` handlers over committed `data/`, no R2 or secrets needed) and open
  the printed localhost URL. `scripts/build_site.py` stages `public/` for a
  production-shaped build.
- Stack: one Worker (`worker/src/index.js`) serving page routes plus the
  `api/*.js` handlers, Workers Assets for the staged `public/` tree, and an R2
  bucket (`llm-digest-data`) for the JSON the handlers read.
- Deploy order matters: `scripts/build_site.py` regenerates static pages and
  stages `public/`, `scripts/build_served_data.mjs` precomputes the expensive
  reads, `scripts/r2_sync.py` publishes the API data allowlist, then
  `wrangler deploy`.
- Production domain: `https://www.llm-digest.com` (apex redirects to www). The
  hourly data commits also trigger deploys, which is how fresh feed data
  reaches the site (there is no database). Full setup: `MIGRATION-CLOUDFLARE.md`.
