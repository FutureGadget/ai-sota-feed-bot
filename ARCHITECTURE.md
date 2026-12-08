# ARCHITECTURE.md

## System Overview

```text
Sources (RSS/sitemap/arXiv/GitHub releases)
   -> collectors/collect.py            (cooldown-aware crawl, normalize, dedupe)
   -> data/raw/YYYY-MM-DD/items.json
   -> pipeline/source_health.py        (health score, circuit breaker)
   -> pipeline/build_digest.py         (single edition builder:
      editorial policy -> Jev gate/category -> ranking via pipeline/ranking.py,
      incremental no-delta skip; then pipeline/summaries.py writes a Haiku
      one-sentence summary_1line for each edition and Brief ledger card,
      cached in data/processed/summaries.json; after the gate,
      pipeline/reader_labels.py asks Jev the reader questions for the gated
      items, answers stored in data/processed/reader_labels.json, and the
      Brief ledger stamps reader + reader_score on its cards; reader_score is
      the card's admission utility and orders the served Brief; then
      pipeline/desk_fit.py asks the Playbook and Foundations desk-fit
      questions, answers stored in data/processed/desk_fit.json and kept on
      the judged pool row as an input to those desk orders)
   -> pipeline/brief_ledger.py         (data/brief/<date>.json: the 24h Brief's
                                        admission ledger)
   -> pipeline/traction.py refresh     (after the edition build: GitHub stars,
                                        Hugging Face upvotes and arXiv venue
                                        acceptance into
                                        data/processed/traction.json, joined with
                                        the HN points of pipeline/hn_signal.py into
                                        each card's `traction`; a card from an open
                                        route counts at half until a number reaches
                                        its threshold, and is rescored when it does;
                                        it also looks up the judged pool rows a
                                        recap can take that need a vouch, so recap
                                        builds read the store and stay offline)
   -> api/feed.js + lib/reader-order.js (the Brief at request time: at most twelve
                                        composed seats by reader_score, then every
                                        other card; the home page ends the Brief at
                                        the last seat; docs/product-specs/reader-order.md)
   -> data/processed/latest.json       (the feed)
   -> data/processed/classified.json   (judge verdicts/categories; joined into the editor-deck input bundles by pipeline/deck_quality.py)
   -> data/quality/pool/<date>.json    (whole post-judge Stage A pool per UTC day with edition membership;
                                        pipeline/judged_pool.py, offline input for deck selection)

Editor-deck selection (offline / behind --selector, docs/how-to/deck-selector-benchmark.md):
   pipeline/deck_candidates.py   pool files + judgments/runs/raw backfill -> judged candidates per window
   pipeline/deck_select.py       story collapse -> utility (config/decks.yaml) -> min-cost flow
                                 (pipeline/mincostflow.py) -> shortlist + bench
   pipeline/deck_bundle.py       recap bundles (on by default): append judged keeps no edition held
                                 (from_pool) and tag same-release articles (event_group)
   pipeline/desk_order.py        every editor-desk bundle (daily, weekly, Playbook, Foundations, wiki):
                                 stamp from the stores, per-desk gate, HN floor, order, must_consider
                                 (config/decks.yaml desk_order; docs/product-specs/desk-order.md)
   scripts/deck_replay.py        funnel, published-vs-selector replay, label packets, metrics
                                 (pipeline/deck_metrics.py: must-cover recall@K, alpha-nDCG@K)
   scripts/desk_replay.py        desk order variants against what each desk's agent cited;
                                 --variant production, check <rebuilt bundle>
   -> data/digest/YYYY-MM-DD.md

Reader-facing derivatives (built from the durable story store):
   pipeline/story_store.py sync      -> data/stories/   (/story/<sid> permalinks)
   pipeline/watch.py build           -> data/watch/, web/watch-data.json (watchlist entities)
   pipeline/home_sections.py record  -> data/lesson/shown.json (the home page's lesson of today and tomorrow)
   pipeline/build_storylines.py      -> data/storylines/ (/storylines cross-day threads)
   pipeline/render_static_pages.py   -> web/ static pages + sitemap
   pipeline/render_home.py           -> web/index.html + web/<locale>/index.html

Agent Skill Lab editorial pilot:
   pipeline/build_skill_lab.py       -> data/playbook/lab/ (validated protocol/results)
                                     -> /api/playbook?lab=...
                                     -> Playbook, feed promotion, weekly email

Reader feedback loop (daily):
   PostHog events -> pipeline/feedback.py sync-posthog -> data/feedback/events.jsonl
                  -> pipeline/auto_tune.py (CTR + feedback)
                  -> data/feedback/source_adjustments.json
                  -> applied as source_tune in the next ranking run
                     (the edition ranking; the Brief's reader order reads no vote)
```

## Runtime
- Scheduler: GitHub Actions —
  - `feed-full-publish` (every hour): runs `skills/ai-feed-digest-local/scripts/run_full.sh`
    end-to-end (collect -> single edition build -> stories/storylines/static
    pages -> prune -> commit/push)
  - `feed-ops-summary` (daily): operational health snapshot
  - `feedback-sync` (daily): PostHog feedback/CTR sync + source auto-tuning
- Storage: Git repository (versioned data artifacts; no database)
- Delivery: Website on Cloudflare Workers + R2 (https://www.llm-digest.com),
  RSS, and the separately scheduled email digest; the Worker runs the handlers
  in `api/`, which read the JSON keys `scripts/r2_sync.py` publishes

## Current Constraints
- RSS/sitemap-heavy ingestion (API connectors pending)
- The legacy ranking LLM is disabled (`config/llm.yaml -> enabled: false`);
  ranking is deterministic + config-driven, with the old LLM interfaces kept
  as no-ops. The separate Jev decision-model gate (`config/judge.yaml`) is
  active, fail-open, and reused through `data/processed/judgments.json`.
- Feedback learning is limited to capped per-source weight adjustments
  (`pipeline/auto_tune.py`), not per-item personalization
- No persistent DB (git artifacts only; snapshots pruned on retention windows)

## Near-term Evolution
1. Tune the Jev gate and category taxonomy; re-enable the legacy ranking LLM
   separately when cost/reliability justify it
2. Deepen the feedback loop beyond per-source weights (topic/item-level signals)
3. Optional DB-backed storage (Postgres + vector index) if git artifacts stop scaling

## Editorial discovery across publishing paths

`lib/editorial-catalog.js` derives item-level metadata and content versions from
published recap/Playbook indexes and their edition records, served storylines
(including editorial overlays), compiled wiki/Foundations pages, and validated
Skill Lab records. `/api/updates` returns this catalog alongside its legacy
section signals. Its explicit R2 key allowlist is part of the producer
contract. The browser renders it in the Editor's Desk, in-feed desk inserts, section
roots and `/updates`, and stores opened item versions locally.

No producer writes a second shared manifest. Independently scheduled skill
publications reach discovery through their existing commits and deployment;
feed-only, model-refresh and email jobs keep their existing responsibilities.
See `docs/product-specs/nav-update-indicators.md` for coverage and lifecycle rules.

## Model Radar pricing

`model-prices-refresh.yml` refreshes OpenRouter catalog and provider endpoint JSON
every 15 minutes into `data/models/pricing.json`. The six-hour benchmark job
continues to write `data/models/latest.json` independently. Static rendering joins
the two, replaces served token prices, and recomputes token-price frontiers.
`/models/compare` estimates spend from user-selected token/cache volumes against
AA intelligence or coding scores. No new API function is added. See the
[pricing and comparison contract](docs/product-specs/model-radar-comparison.md).
