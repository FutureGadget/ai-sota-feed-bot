---
name: add-source
description: Add a new content source to the ai-sota-feed-bot feed end-to-end and prove it actually reaches readers. Use whenever adding/removing/re-tuning a source in config/sources/fetched.yaml, because adding a source there alone does NOT expose it — it must clear the ranking gates (slot mapping, freshness window, pool cap, slot caps, merge, top band). Walks the gates, makes the config edits, and validates with scripts/validate_source.py.
---

You are wiring a new source into the feed. The trap this skill exists to
prevent: **adding a source to `config/sources/fetched.yaml` only makes the collector
*fetch* it — it does not put it in the feed.** A source can be collected
perfectly and still be invisible to readers because it never clears the ranking
gauntlet. (This is exactly what happened to the Google Cloud blog: its posts
were collected for weeks, but a genuinely on-mission post — "Introducing the
Open Knowledge Format" — never appeared, dropped first by the global pool cap
and then unable to win a shared "vendor" slot.)

Do the steps in order. Step 4 (validate) is mandatory — never call a source
"added" without it printing `✅ EXPOSED`.

## The exposure gauntlet (understand this first)

Every item runs this gauntlet (`pipeline/ranking.py`); any gate drops it
silently. Full reference: `docs/ranking-v2-flow.md` → "Why a source may not
reach the feed".

1. **Collection / health** — must be in `config/sources/fetched.yaml`; `source_health`
   reliability ≥ 0.3 or the circuit breaker drops it (`health_floor`).
2. **Slot mapping** — a source not listed in any `slots.*.sources` falls into
   the `overflow` slot (base_bias −0.20, max 3) and almost never surfaces.
   **Mapping to a slot is a required, separate step from `config/sources/*.yaml`.**
3. **Per-slot freshness window** (`freshness_hours`) — older items dropped
   (`freshness_window`).
4. **Candidate pool cap** (`candidate_pool_cap`) — global top-N by
   `freshness + reliability`, with **slot-scaled decay** (`freshness_hours/3`).
   Short-window slots (vendor/cloud, 96h) decay ~2.5× faster than frontier
   (240h), so fresh short-window posts can be crowded out (`pool_cap`).
5. **Slot caps** (`max_items`, `max_per_source`) — slot may be full of
   higher-scored items.
6. **Global merge** (`max_items` 24) — per-slot `min_items` floors first, then
   headroom by `global_score` (`final_score + slot_priority`).
7. **Top-band constraints** — reorders (never drops) the visible top N.

## 1. Add the source to the registry

The registry is split by who gathers the source:

- `config/sources/fetched.yaml`: the collector fetches it in the GitHub Action
  (every type in the table below).
- `config/sources/browsed.yaml`: a scheduled browsing routine gathers it and
  commits files under `data/browsed/`; the collector reads those files. Today
  this is only `x_watch` (X accounts, gathered by the `x-watch` routine). Add an
  entry `{name: x_<handle lowercase>, display_name: <name as X shows it>, type: x_watch, handle: <handle>, bio: {<code>: <line>}}`, map it
  to the `practitioner_posts` slot in step 2, and skip steps 3-4: the source has
  no items until the routine's next run. To take only some of an account's
  posts, add `kinds: [<kind>, ...]` from `post`, `thread`, `quote`, `article`
  (the collector skips the rest).
- Write the `bio` yourself in every language code in `config/locales.json`: one
  line of at most 70 characters naming what the person built or is known for
  (a project, a book, a team), not their X profile text and not a current
  employer alone. The feed shows it after the author's name on each post
  (`tests/test_browsed_sources.py` checks it).

Every source needs a `display_name`: the only name readers see for it in
bylines, on static pages and in email (`tests/test_source_display_names.py`).
Then run `python3 pipeline/render_home.py` so the home pages carry the new name.

For a fetched source, pick the `type` and required fields:

| type | fields | use for |
|---|---|---|
| `rss` | `url`; optional `extract_published_from_page` when the feed's dates are re-stamped (check that old posts carry old pubDates) | RSS/Atom feeds; GitHub releases (`.../releases.atom`); Google News search RSS |
| `sitemap` | `url`, `include_prefixes`, `extract_published_from_page`, `page_meta_cache_ttl_hours` | sites with no clean RSS (filter URLs by path prefix) |
| `arxiv_api` | `category`, `max_results` | arXiv categories |
| `youtube_channel` | `channel_id` (or `playlist_id`), optional `transcript_feed`, `include_shorts` (`display_name` is the channel name) | YouTube channels; long-form `UULF` playlist, optional companion podcast transcripts |

```yaml
  - name: my_new_source        # unique; this name is the key everywhere else
    display_name: "Example Blog"
    type: rss
    url: "https://example.com/feed.xml"
```

## 2. Map it to a ranking slot (the step people forget)

Edit **`config/ranking.yaml`** (authoritative; deep-merged over the preset)
**and** the active preset **`config/presets/balanced.yaml`** (keep them
coherent — `ranking.yaml` sets `preset: balanced`). Lists are overwritten, not
merged, so the source must appear in `ranking.yaml`'s slot list to count.

Add the source name to the `sources:` list of the best-fit existing slot:

- `frontier_official` — frontier-lab official blogs (OpenAI/Anthropic/DeepMind)
- `agent_tooling_releases` / `infra_runtime_releases` — GitHub release feeds
- `vendor_general_updates` — promotional vendor blogs (capped at 1; "noise" bucket)
- `cloud_platform_updates` — platform-eng vendor content (specs/standards)
- `practitioner_analysis` — practitioner blogs / analysis
- `video_watch` - long-form YouTube channels (`max_per_source: 1` per channel)
- `community_signal` — HN / news-search aggregators
- `research_watch` — arXiv / papers / research blogs

**Creating a NEW slot?** Also add a `dynamic_slot_rerank.base_bias.<slot>`
entry — a missing entry defaults to `0.0`, which out-prioritizes most existing
slots and over-exposes the source. Set `min_items`/`max_items`/`max_per_source`/
`freshness_hours`/`blend` deliberately (mirror a sibling slot).

## 3. Position it with `source_bias` (recommended)

Add `source_bias.my_new_source: <delta>` in both files. Negative pushes it down
relative to peers, positive lifts it. Look at neighbors in the same slot for
scale (typically −0.35 … +0.40).

## 4. Validate end-to-end (mandatory)

```bash
python .agents/skills/add-source/scripts/validate_source.py --source my_new_source
# Track one specific item you expect to see:
python .agents/skills/add-source/scripts/validate_source.py \
    --source my_new_source --url-contains some-article-slug
```

It reports, for the source: slot mapping (warns if UNMAPPED), collected count,
which items pass prefilter (and the exact drop reason for those that don't —
`freshness_window` / `pool_cap` / `health_floor`), and which reach the final
feed. It prints `✅ EXPOSED` (exit 0) or `❌ NOT EXPOSED` with the likely fix
(exit 1), so it can also gate CI / a pre-merge check.

It scores against the newest `data/raw/<date>/items.json` by default, so the
source's items must already be in a collected snapshot. If you just edited
`config/sources/*.yaml` and the source has never been collected, run the collector
first: `python collectors/collect.py`, or point `--items` at a snapshot that
contains it.

`validate_source.py` runs the deterministic ranking, not Jev. For a
`video_watch` source, also check a real build's `judge_stats` line
(`video_items`, `transcript_fetched`, `transcript_missing`, `verdicts`): the
validator can expose the freshest video while Jev would drop it as a demo. In
`data/diagnostics/<date>_ranking.json`, `slots.video_watch.candidates` must show
the lane's in-window videos (not just one) and
`slots.video_watch.reject_judge_drop` should account for the promos. That is why
the lane sets `pool_reserve: 8`; keep it at or above the number of videos a
channel posts inside its `freshness_hours` window.

If the verdict is `❌ NOT EXPOSED`, apply the printed fix (commonly: map it to a
slot; raise `candidate_pool_cap` or move it to a longer-window slot if it dies
at `pool_cap`; raise the slot's `max_items` / lift `source_bias` if it loses the
slot) and re-run until `✅ EXPOSED`.

## 5. Document + commit

- Add an ADR entry to `docs/design-docs/decision-log.md` (date, decision,
  rationale, impact, rollback) for any non-trivial slot/cap change.
- If you added or substantially re-tuned a slot, update `docs/ranking-v2-flow.md`.
- Commit config/docs separately from runtime data
  (`scripts/git_commit_code.sh`, not `git_commit_runtime.sh`).
- Do **not** commit the regenerated `data/` from validation runs — the hourly
  pipeline owns runtime data.

## Quick reference: symptom → gate → fix

| Symptom (from validate_source.py) | Gate | Fix |
|---|---|---|
| `slot mapping: overflow ⚠️ UNMAPPED` | 2 | add to a slot's `sources:` |
| collected 0 | 1 | check `config/sources/*.yaml` name/url/type; run collector |
| DROP `freshness_window` (all items) | 3 | raise slot `freshness_hours`; or low-volume source only shows when fresh |
| DROP `pool_cap` | 4 | raise `candidate_pool_cap`; or longer-window slot |
| DROP `health_floor` | 1 | inspect `data/health/source_health.json`; source is flaky |
| passes pool, not in feed | 5–6 | raise slot `max_items`/`max_per_source`; lift `source_bias`; or own slot |
