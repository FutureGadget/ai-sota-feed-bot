# Ranking Flow (Current Production Path)

The unified ranking pipeline lives in `pipeline/ranking.py` and is configured
by `config/ranking.yaml` (historically called "ranking v2"; the v1 path and
the `ranking_v2.yaml` filename are gone — this is the only path).

Config layering: `config/ranking.yaml` names a `preset:` (e.g. `balanced`),
which loads `config/presets/<name>.yaml` as the base; top-level keys in
`ranking.yaml` deep-merge over the preset.

## Quick answer: does `prefilter ... -> 140` mean 140 LLM calls?
No.

- `prefilter=589->140` means **589 raw candidates were reduced to 140
  prefilter candidates** (`candidate_pool_cap: 140`).
- The Jev gate runs on that Stage A pool after the prefilter. It can make up to
  140 decisions, but the durable judgment store
  (`data/processed/judgments.json`) is checked first, so unchanged candidates
  make no API call. Only missing or expired entries call Jev.
- The legacy ranking LLM is separate and still disabled
  (`config/llm.yaml -> enabled: false`). Its `llm_budget: 8` is inert; the Jev
  gate has its own `openrouter.max_items`, `max_workers`, and time budget.

---

## End-to-end flow

```text
[collectors/collect.py] -> data/raw/<date>/items.json
  - per-source title blocklist (sources.yaml `exclude_title_regex`) drops
    matches before they reach data/raw (`excluded_title` in ingest_runs.jsonl)
      |
      v
Editorial policy (pipeline/editorial.py, config/editorial.yaml)
  - source roles: first_party / practitioner / aggregator / community / search
  - search quarantine: business/gossip/SEO patterns, title-only engineering
    rescue, at most 2 candidates per query
  - first-party quarantine: ads/customer stories/partnerships/appointments,
    title-only engineering rescue
  - story clusters: one representative per event, with also_covered echoes;
    release versions and product/variant tokens must match, coverage spans at
    most 14 days, and a recent member is preferred as the card
  - seen-memory: recent processed editions retire repeats and add an
    editorial_penalty to the rest
  - writes data/processed/editorial.json for the feed/RSS APIs
      |
      v
Stage A: prefilter (ranking.stage_a_prefilter)
  - `editorial_penalty` is subtracted from the prefilter score
  - title regex excludes (selection.exclude_title_regex)
  - positive relevance floor (profile.relevance_floor): for the mixed-topic
    sources listed there, title+summary (HTML and URLs stripped) must carry at
    least one AI/ML keyword (prefilter_reasons.no_topic_signal). Opt-in per
    source: a dedicated source's terse release notes carry no keyword at all.
  - off-topic relevance gate (profile.off_topic): anchored-phrase blocklist
    over title+summary, with a word-boundary platform rescue clause
    (prefilter_reasons.off_topic)
  - per-slot freshness window
  - source health floor
  - reserve up to each configured source's `pool_reserve` candidates
    (`candidate_pool_coverage`; defaults to the slot's `max_per_source`)
  - fill the remaining pool by prefilter score up to `candidate_pool_cap` (140)
      |
      v
Jev gate + category (pipeline/editorial_judge.py, config/judge.yaml)
  - runs on the Stage A candidate pool, not raw items and not the final 24
  - fetches paragraph excerpts for candidates whose feed teaser is too short
  - one OpenRouter System One request per item:
      keep, platform_relevant, release_lane, corporate_marketing (noul)
      category (choice with criteria)
  - hybrid score: `keep` is primary; release/marketing highs and low
    platform relevance clamp it; the category and verdict are joined into the
    editor-deck input bundles by `pipeline/deck_quality.py`
  - an X post (`type: opinion`) is asked the opinion rubric instead
    (`rubrics.opinion`): keep, filler, platform_relevant (noul), no
    category; a high `filler` clamps it to a drop
  - durable judgment store `data/processed/judgments.json`, keyed by item
    identity + model + rubric + prompt fingerprint; only missing or expired
    items call Jev
  - fail-open: missing key, timeout, or malformed response leaves the item
    unjudged and the deterministic ranking continues
  - writes data/processed/classified.json (compact, committed) and
    data/quality/classified/<date>.json (full local pool)
  - reader labels (`pipeline/reader_labels.py`): the same judge step
    then asks Jev four reader questions (`config/reader_rank.yaml`) for every
    item the gate scored, in a separate request with its own store
    (`data/processed/reader_labels.json`). The answers ride on the item as
    `reader`. Stage C, the merge and the top band do not read them. The Brief
    ledger turns them into `reader_score` on its cards, which is the card's
    admission utility and orders the served Brief. The score's vouch factor
    counts a story from an open route (Hacker News, arXiv, Papers with Code)
    at half until its `traction` reaches a threshold
    (`docs/product-specs/live-feed.md`, "Reader labels";
    `docs/product-specs/reader-order.md`)
  - desk fit (`pipeline/desk_fit.py`): after the reader pass, one more request
    per gate-scored item asks the Playbook and Foundations desk questions
    (`config/desk_fit.yaml`), with its own store
    (`data/processed/desk_fit.json`). The answers ride on the item and its
    judged pool row as `desk_fit`. Ranking does not read them; only the
    Playbook and Foundations desk orders do (`docs/product-specs/desk-order.md`)
  - `run_ranking(pool_sink=...)` hands the post-judge pool to the caller;
    after the run snapshot, `pipeline/judged_pool.py` merges it with the
    edition into data/quality/pool/<run-date>.json (committed, 14 days,
    `judged_pool written=... items=... in_edition=...` log line). Observation
    only: ranking is unchanged
      |
      v
Stage B: slot assignment (ranking.assign_slots)
  - frontier_official (engineering/research voices)
  - frontier_corporate (newsroom/policy/partnership, max 1)
  - agent_tooling_releases
  - infra_runtime_releases
  - open_weight_releases
  - vendor_general_updates
  - cloud_platform_updates
  - practitioner_analysis
  - video_watch (long-form YouTube; `youtu.be/<id>` identity)
  - practitioner_posts (practitioners' X posts from the x-watch routine; max 3, one per account, 72h)
  - community_signal
  - research_watch
  - overflow
      |
      v
Stage C: in-slot scoring + selection (ranking.stage_c_score_and_select)
  - legacy ranking LLM labeling (off; `llm_budget` inert)
  - heuristic scoring for the deterministic features
  - judge_score adds a continuous semantic weight
  - release tier (pipeline/release_policy.py): `major` adds a bounded
    `RELEASE_MAJOR_BOOST` (0.45) so a substantive changelog outranks a bare
    bump from the same release source; `minor` gets no boost. The tier travels
    on the item as `release_tier` to order the Releases lane; the default
    Brief excludes every release item.
  - pre-decay score = alpha*llm_score + beta*freshness
                      + source_bias + source_tune + topical_bias
                      - editorial_penalty
                      + judge_weight * judge_score
                      + release_boost
    (source_tune = learned feedback/CTR adjustment from
     data/feedback/source_adjustments.json via pipeline/auto_tune.py,
     gated by auto_tune.enabled + max_age_days staleness cutoff)
  - final slot score = pre-decay score * time_decay_factor
    (`time_decay_factor` is a smooth half-life multiplier from
    `time_decay.*`, with optional per-slot overrides and a floor)
  - enforce slot max_items and max_per_source
    (community_signal allows 3 candidates from one source inside its 4-item lane)
      |
      v
Global merge (ranking.global_merge)
  - dynamic slot meta-rerank (slot priority) when enabled
  - merge slot picks, trim to max_items (24)
  - slot floors prefer judge-passing items; below-bar filler is used only when
    a lane would otherwise be empty
  - `editorial_caps.max_search_items` caps the search signal across slots
  - headroom skips judged-low items (`judge_ranking.headroom_min_score`) and
    low off-topic categories
      |
      v
Top-band constraints (ranking.enforce_top_band_constraints)
  - e.g. min frontier_official items and max research items in the top 10
  - `min_anthropic_frontier` now counts only frontier_official (engineering);
    frontier_corporate cannot satisfy it
  - promotion skips `judge_verdict: drop` and low-score candidates
  - lead rule: position 1 is never a research paper when a non-research item
    exists (the best-scoring non-research item is lifted to the lead)
  - video rule: position 1 is never a long-form video when a non-video item
    exists (`lead_excludes_video`)
      |
      v
Final feed list (data/processed/latest.json)
      |
      +--> data/digest/YYYY-MM-DD.md
      +--> story store / storylines / static pages (downstream of latest.json)
```

---

## Editorial policy (pre-ranking)

File: `config/editorial.yaml`, implementation: `pipeline/editorial.py`.

This is deterministic bookkeeping, not the LLM ranking layer:

- `source_roles` / `source_role_prefixes`: classify every source. Search
  queries are quarantined; first-party blogs get a marketing filter; practitioner
  and release sources keep their own caps.
- `search_quarantine`: drops obvious gossip/business/SEO titles from search
  results unless the title carries a concrete engineering signal.
- `first_party_quarantine`: drops ads, customer stories, partnerships, and
  appointments from first-party blogs unless the title carries an engineering
  signal.
- `story_clusters`: collapses the same event reported under different headlines
  into one representative and records the echoes in `also_covered`. Release
  versions must match (including prerelease suffixes), and `max_days_apart` /
  `rep_freshness_hours` keep a stale original from hiding fresh coverage.
- `seen.max_editions`: retires an item after a bounded number of recent
  editions; `editorial_penalty` softens the rest. `source_overrides` gives
  corporate newsroom posts a shorter run.
- `caps` / `role_totals`: the per-source and per-role flood guards the API
  uses to order the top of every view except the 24-hour Brief: All, News,
  Platform, Research, Releases and Opinions, every calendar date range and
  RSS. Cap-compliant stories lead; over-cap stories stay in the response
  after them with `beyond_cap: true`, so a refresh never drops an admitted
  story. `community` is 4 in both maps (matching the ranking slot's
  `max_items`), so a community-only window keeps its depth while the top
  stays mixed. An opinion (`type: opinion`, a watched X account's post) is
  capped as its own `opinion` role, not as a practitioner blog: one per
  account and two in all (`lib/editorial.js` `orderWithEditorialCaps`). The
  24-hour Brief has no caps: `lib/reader-order.js` orders it
  (`docs/product-specs/reader-order.md`).
- `brief_top_band`: the top-band rules the API applies to the Brief lens of a
  calendar date range, on top of the caps: at most 3 research items in the
  top ten and no paper or video lead (`api/feed.js` `applyTopBandRules`),
  then at most 3 cards per source in the top five (`balanceTopBand`). A range
  orders many editions by score, where an arXiv paper scores as high as
  anything. `tests/test_brief_top_band.py` keeps the rules equal to
  `config/ranking.yaml` `top_band_constraints`. The 24-hour Brief does not
  use them.

The pipeline writes `data/processed/editorial.json` (roles, caps, quarantine
patterns, `source_decay`, `brief_top_band`, the reader order's
`reader_rank.composition`, diagnostics) so `api/feed.js` and `api/rss.js` apply the same policy
without a YAML parser. `data/processed/**` is already bundled into the feed
function.

## Served Brief admission ledger (post-ranking)

`build_digest.py` writes the ranked 24-item edition, then `brief_ledger.py`
reads the day's full judged pool (`data/quality/pool/<UTC date>.json`) and
writes `data/brief/<UTC date>.json`. This is the reader-facing admission set
for the rolling 24h Brief; the edition is now a view, not the serving pool.

- **Gate:** a judge score at or above 0.35 (keep band), unjudged with >= 300
  chars of evidence; releases by tier; off-topic rejected. The review band is
  below the keep threshold, so it is not admitted. An unjudged row with thin
  evidence is admitted only when it won an edition seat
  (`unjudged.admit_edition_picks`); a judged drop never is. An opinion has its
  own gate (`opinion` in `config/brief.yaml`): it is admitted unless its
  verdict is drop or its score is under 0.40 (the opinion rubric asks no
  category, so the off-topic rule never applies), so review-band
  posts reach the Opinions view; an unjudged opinion fails open with no
  evidence floor.
- **Utility:** a non-release story with reader labels is admitted at its
  `reader_score` (`utility_basis: reader`); one without labels at 0
  (`unlabelled`), in first-sighting order; a release at its tier's value in
  `config/brief.yaml` `release` (`release:<tier>`; major 1.55 sits above
  every reader score; unknown 0.03 and minor 0.02 sit with the noise
  stories). Candidates are admitted in utility order. While labels are
  missing, admission under the role caps is first come, first served.
- **Flood guards:** the per-role daily caps and the per-source guard (5 in
  any six-hour window) hold and count only releases, unlabelled stories and
  `new` or `noise` stories; a `changed` or `proven` story passes both. The
  120 per UTC day counts every story. These are admission limits, not display
  limits. Opinions count only against `opinion.per_day` (40), and stories
  never count against it. The ledger's diagnostics add
  `source_quota_exempted`, `role_quota_exempted` and `rejected_quota_jobs`.
- **Append-only:** a later build adds stories and updates coverage, but never
  removes an admitted story. A card admitted unlabelled takes its
  `reader_score` as utility the first time labels reach it. A labelled card
  is rescored only when its vouch factor moves: after the edition build,
  `pipeline/traction.py` stamps `traction` (GitHub stars, Hugging Face
  upvotes, HN points) on today's and yesterday's cards and rescores the ones
  whose pickup crossed a threshold. Each run stamps late labels before it admits, and stamps
  yesterday's file too, so a card admitted before midnight takes labels that
  arrive after it.
- **Once:** a story gets one card. A story or article URL already in a
  retained ledger is skipped (`prior_story`, `duplicate_url`), and a story the
  pool first saw more than `admission.max_hours_since_first_sighting` (48h)
  ago is skipped (`stale_story`). The first sighting is the minimum
  `first_seen_run` over the retained pool days, because a pool row's own
  `first_seen_run` restarts every UTC day.
- **Serving:** the default `window=arrival` `/api/feed` path reads the ledger
  in utility order, newest admission first on ties. The Brief lens is served
  in the reader order (`lib/reader-order.js`): at most twelve composed seats
  by `reader_score` (a card under the 0.25 seat floor takes none), then every
  other labelled card by score, then the unlabelled cards newest first. While
  fewer than twelve cards hold a seat, the newest unlabelled cards take the
  free places first. The home page ends the Brief at the first card with no
  place. It
  has no source or role cap, and its lead
  is never a paper or a video. The other lenses take the display caps. `Last 3d/7d/30d`,
  explicit dates, and the missing-ledger fallback read the accumulated run
  pool; the calendar ranges are capped on every lens, and their Brief lens
  also gets the top-band rules (`brief_top_band`) at serving time.
- **Decks:** `deck_candidates.py` joins the ledger as `in_brief`; the pool
  remains the recall superset for the daily/weekly/Playbook/wiki/Foundations
  selectors.

## Key config knobs

File: `config/ranking.yaml` (over `config/presets/<preset>.yaml`)

- `preset`: base preset to layer under local overrides
- `candidate_pool_cap`: normal max items after prefilter stage (140); source
  coverage reserves can make the pool larger only when their configured reserve
  cannot fit inside this value
- `candidate_pool_coverage.enabled`: preserve configured source representation
  before the global cap (true in production)
- `candidate_pool_coverage.per_source`: optional fixed reserve per source;
  omitted means each slot's `pool_reserve`, which in turn defaults to
  `max_per_source`
- `slots.<slot>.pool_reserve`: how many of a slot's candidates Stage A
  reserves for the judge pool, separately from `max_per_source` (how many the
  edition may show). Set it for single-source lanes: a lane with one source and
  `max_per_source: 1` reserves exactly one candidate, so only its newest item is
  ever judged
- `llm_budget`: legacy ranking LLM calls (8; inert while `config/llm.yaml` is disabled)
- `judge_ranking.weight`: continuous Stage A/C judge-score weight
- `judge_ranking.headroom_min_score`: minimum judge score for discretionary headroom
- `judge_ranking.headroom_drop_categories` / `headroom_category_min_score`:
  stronger bar for off-topic categories
- `judge_gate.enabled`: optional hard drop (off by default; release items exempt)
- `judge_gate.slot_overrides`: per-slot opt-in to the same hard drop while the
  global gate stays off. `video_watch` uses it because the lane has exactly one
  seat per channel.
- `max_items`: final feed target size before downstream constraints (24)
- `slots.community_signal.max_per_source`: 3, so the edition can carry the
  day's best Hacker News discussion when it is the only fresh source. The
  slot's `max_items: 4` still caps the lane.
- `slot_merge_strategy`: `floor_then_dynamic`
- `slots.*.sources / min_items / max_items / max_per_source / freshness_hours`
- `slots.*.blend.alpha / beta` (llm-or-heuristic score vs freshness)
- `time_decay.*`: smooth age-down multiplier applied after normal Stage C
  scoring (`half_life_hours`, `floor`, `start_after_hours`, optional
  `slot_overrides`)
- `dynamic_slot_rerank.*`: slot priority weights and per-slot base bias
- `top_band_constraints.*`: composition floors/caps for the top N
  (incl. `lead_excludes_research`: keep position 1 off niche research papers;
  `lead_excludes_video`: keep it off long-form videos too)
- `source_bias`, `topical_bias`: static score adjustments
- `auto_tune.*`: gates for the learned `source_tune` adjustment

### Jev gate knobs (`config/judge.yaml`)

- `enabled`: gate on/off; fail-open without `OPENROUTER_API_KEY`
- `openrouter.model`, `endpoint`, `api_key_env`: OpenRouter System One target
- `openrouter.questions`: `keep`, `platform_relevant`, `release_lane`,
  `corporate_marketing`, plus the `category` choice
- `openrouter.hybrid`: primary score and gate thresholds
- `content_fetch.*`: paragraph-fetch budget for short teasers
- `judgment_store.path`, `ttl_days`, `max_entries`: durable judgment reuse
- `ranking.drop_below`, `keep_at`, `max_drop_share`: verdict thresholds and
  the batch safety cap

---

## Why a source may not reach the feed (exposure gates)

A source can be collected fine and still never appear. Every item runs this
gauntlet, and any gate can silently drop it. Use the `add-source` skill
(`.agents/skills/add-source/`) and its `validate_source.py` to see exactly
which gate a source dies at.

1. **Collection / health** — the source must be in `config/sources/fetched.yaml`, and
   its `source_health` reliability must stay ≥ 0.3 (the circuit breaker can
   disable a flaky source; `prefilter_reasons.health_floor`). A source-scoped
   `exclude_title_regex` (used where only a site-wide feed exists, e.g.
   `databricks_blog`) drops matching titles here, before `data/raw` — so an
   item filtered at this gate never appears in any later diagnostic.
2. **Slot mapping** — a source not listed in any `slots.*.sources` falls into
   the `overflow` slot (base_bias −0.20, `max_items` 3, `freshness_hours` 72)
   and almost never surfaces. **Adding a source to `config/sources/*.yaml` is not
   enough — map it to a slot.**
3. **Per-slot freshness window** (`freshness_hours`) — items older than the
   window are dropped (`prefilter_reasons.freshness_window`). Low-volume
   sources can be perpetually stale against a short window.
4. **Candidate pool cap** (`candidate_pool_cap`, 140) — reserve each configured
   source's `pool_reserve` candidates first (default: the slot's
   `max_per_source`), then fill the remaining pool by global
   `freshness + reliability` score. The freshness decay is **slot-scaled**
   (`freshness_hours/3`). Sources in short-window slots (vendor/cloud, 96h)
   decay ~2.5× faster than frontier (240h), so fresher short-window posts can
   be crowded out of the pool by older long-window posts
   (`prefilter_reasons.pool_cap`). `pool_coverage_reserved` reports the
   reserved count. This prevents an individual source from disappearing before
   its source and topical scoring signals are applied.

   The reserve is the **only** way a lane's candidates reach the judge, because
   the cap is far smaller than the eligible set. A single-source lane with
   `max_per_source: 1` therefore reserves one candidate and everything else in
   the lane dies at `pool_cap`, unjudged. That is why `video_watch` sets
   `pool_reserve: 8`: the reserve is "how many candidates the judge reads",
   `max_per_source` stays "how many the edition shows".
5. **Slot caps** (`max_items`, `max_per_source`) — the slot may already be full
   of higher-scored items (`reject_slot_cap` / `reject_source_cap`).
6. **Time decay** (`time_decay`) — after normal relevance/source/topic scoring,
   older items are multiplied down by a smooth half-life factor. This lets the
   7-day live feed remain available while repeated two-hour builds gradually make
   room for newer stories. Strong evergreen items can still compete above the
   configured floor, but they no longer keep their day-one score all week.
7. **Global merge** (`max_items` 24) — per-slot `min_items` floors are reserved
   first, preferring judged-ok items; below-bar filler is used only when a
   lane would otherwise be empty. Remaining capacity fills by `global_score`
   (`final_score + slot_priority`).
8. **Top-band constraints** — frontier/research promotion/demotion can reorder
   (but not drop) the visible top N. Includes the **lead rule**
   (`lead_excludes_research`): the band is sorted by `global_score`, so a fresh
   high-quality arXiv paper can outscore everything and land at position 1; this
   lifts the best-scoring non-research item to the lead instead (only the lead
   moves; no-op when the whole band is research). `lead_excludes_video` does
   the same for a 40-55 minute talk, which is a different reading commitment
   from a brief item. The daily email renders position 1 as a hero, so a niche
   paper or a long video leading is especially costly.

### Content-thin feeds (`fetch_content`)

Several of these gates score an item's **rendered text** — `relevance_floor`
(gate 1's opt-in allowlist) and the `heuristic_label` token counts that produce
`llm_score` while the ranking LLM is disabled. A feed that publishes a
one-line teaser gives them almost nothing to read: archerhume's "I probed Jev
with 10,000 API calls" names no AI vocabulary at all, so a post about
transformer serving architecture floored at `llm_score` 2.0 and would have
failed `relevance_floor` outright. The Jev gate also needs real article text
and fetches paragraph excerpts for short teasers before judging.

Setting `fetch_content: true` on a source in `config/sources/fetched.yaml` makes the
collector fetch each item's page and store up to 4000 characters of body text
as `content_excerpt`. Opt-in per source, never global — it is a network fetch
per item, and a feed that already carries full content gains nothing.

Two asymmetries keep the excerpt from moving anything it shouldn't:

- **Positive signals only.** It raises `fit_agentic_platform` and
  `evidence_quality`, and can rescue an item at `relevance_floor` (an
  allowlist). It is deliberately *not* fed to `off_topic` or `topical_bias`'s
  negative keywords, nor to `hype_risk` or `novelty` — a penalty sourced from a
  passing mention in the body is a false positive, and "new" appears in almost
  any 1200 characters of prose.
- **Whole-word matching.** Title and summary keep their historical substring
  match; the excerpt is matched whole-word, so "decoder" in the body is not
  evidence of "code". Same failure `relevance_floor` was fixed for.

Page boilerplate can defeat the excerpt in the other direction. Kun Chen's
Substack prints his bio ("...field notes about frontier agentic engineering")
on every post, so his Nix and career posts would pass `relevance_floor` on the
bio alone. A source can list `content_exclude_regex` patterns in
`config/sources/fetched.yaml`; the collector removes matches from the excerpt before
storing it.

An item with no `content_excerpt` scores exactly as it did before the feature
existed, so enabling it for one source cannot move another's ranking.

When adding a *new slot*, also add a `dynamic_slot_rerank.base_bias.<slot>`
entry — a missing entry defaults to `0.0`, which is a higher priority than most
existing slots and will over-expose the source.

---

## Runtime logs interpretation

Example:

```text
ranking_stats prefilter=589->140 llm_used=0/8 slots=frontier_official:4/... total=24
```

Means:
- 589 raw candidates entered the prefilter
- 140 survived prefilter+cap
- 0 of 8 legacy ranking LLM budget consumed (always 0 while it is disabled);
  Jev calls are reported separately as `judge_stats ...`
- slot selections shown per slot
- final merged output contains 24 items

---

## Related docs

- Operational snapshot: `docs/status/current-system-state.md`
- Tuning governance: `docs/status/tuning-governance.md`
- Historical plans: `docs/scoring-v2-plan.md`, `docs/scoring-v2-opus-plan.md`
