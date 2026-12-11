# How-To: Add Data Sources and Debug Filtering

This guide explains how to add new ingestion sources safely and how to debug where items are being dropped in the ranking pipeline.

## 1) Add a new source

Edit: `config/sources/fetched.yaml`

Every source needs a `display_name`. It is the only name readers see for the
source: card bylines, static pages and email all show it. After adding or
renaming one, run `python3 pipeline/render_home.py` so the home pages carry it.

Example (RSS):
```yaml
- name: example_source
  display_name: "Example Blog"
  type: rss
  url: "https://example.com/feed.xml"
  weight: 1.0
```

Example (sitemap):
```yaml
- name: example_docs
  display_name: "Example Docs"
  type: sitemap
  url: "https://example.com/sitemap.xml"
  include_prefixes:
    - "https://example.com/research/"
  # Optional: regexes for pages outside a common folder (OR-ed with prefixes).
  include_patterns:
    - '^https://example\.com/launch-[a-z0-9-]+$'
  # Optional: index pages whose matching links are collected first, so a
  # post appears before the sitemap lists it. A failed fetch is ignored.
  index_pages:
    - "https://example.com/news"
  # Optional: keep only the URLs the index pages link (a source defined by
  # an index page inside a shared folder). An index outage yields no items.
  index_only: false
  # Optional: drop the URLs these pages link, so a sibling source that
  # uses them with `index_only` does not collect them twice.
  exclude_linked_from:
    - "https://example.com/engineering"
  weight: 1.1
```

Example (YouTube channel):
```yaml
- name: example_channel
  display_name: "Example Channel"
  type: youtube_channel
  channel_id: UCg3pI4p6OKSFrDVZcwRIx8A
  # Long-form playlist: excludes Shorts at the source.
  playlist_id: UULFg3pI4p6OKSFrDVZcwRIx8A
  include_shorts: false
  # Optional: the same show's podcast RSS, which publishes official
  # `podcast:transcript` VTT files and full show notes.
  transcript_feed: "https://rss.buzzsprout.com/2375985.rss"
```

`youtube_channel` uses `youtu.be/<id>` as the item URL. Do not switch it to
`youtube.com/watch?v=<id>`: every canonicaliser in the pipeline strips query
strings, so all videos would collapse into one item. The collector prefers the
channel's `UULF` long-form playlist and falls back to the channel feed with a
`/shorts/` filter. When `transcript_feed` is set, the judge gets the official
transcript digest (matched by normalized title); unmatched extras fall back to
the video description. Add the source to the `video_watch` slot in both
`config/ranking.yaml` and `config/presets/balanced.yaml`.

Example (arXiv API):
```yaml
- name: arxiv_cs_ai
  type: arxiv_api
  category: cs.AI
  max_results: 40
  weight: 0.85
```

Example (OpenReview accepted venue):
```yaml
- name: openreview_iclr_accepted
  type: openreview_venue
  venue_id: ICLR.cc/2026/Conference
  accepted_only: true
  max_results: 100
  page_size: 100
  poll_interval_minutes: 360
```

`openreview_venue` uses the public API v2 submissions endpoint. With
`accepted_only: true`, it accepts a note whose `content.venueid` matches the
configured venue, or a public Decision reply whose value starts with
`Accept`. It uses the acceptance `pdate` or Decision timestamp as `published`
and skips records without one, so polling an old conference cannot make its
papers appear newly fresh. The emitted URL is the stable OpenReview forum URL.

### Source naming conventions
- Use stable snake_case names.
- Source name is used in slot mapping (`config/ranking.yaml`) and diagnostics.

### Per-source title exclusion (`exclude_title_regex`)

Optional on any source type. Titles matching a pattern are dropped at
collection, so they never enter `data/raw/`; the count is reported as
`excluded_title` in `data/health/ingest_runs.jsonl`.

```yaml
- name: example_source
  type: rss
  url: "https://example.com/feed.xml"
  exclude_title_regex:
    - "(?i)^what (is|are)\\b"
```

Use it when a site-wide feed is the only machine-readable option and it carries
a recurring non-editorial series (`databricks_blog`'s "Data + AI Foundations"
SEO glossary posts). Prefer, in order:

1. a category/tag-scoped feed URL, or several via `urls:` (`cloudflare_blog`) —
   the slice is taken at the source and nothing is guessed from titles;
2. `exclude_title_regex` on the one source that has the problem;
3. `profile.selection.exclude_title_regex` — global, matched against *every*
   source's titles, so reserve it for content that is off-mission everywhere.

Anchor patterns tightly (`^`, `\b`, multi-word phrases). An invalid regex raises
and the source is recorded as `status: error` for that run rather than silently
collecting the titles it was meant to drop.

### Per-source summary blanking (`exclude_summary_regex`)

Optional on any source type. A summary matching a pattern is replaced with an
empty string at collection; the item is kept. Use it when every page of a site
carries the same description (`warp_blog`: each post's meta description is the
Warp tagline), which would otherwise give every post the same summary and the
same topic keywords. Pair it with `fetch_content: true` so the judge and the
summary writer read the article body instead.

```yaml
  exclude_summary_regex:
    - '^Warp is an open platform for building software with agents\b'
```

---

## 2) Presets and overrides

- Base preset files live in `config/presets/*.yaml` (e.g., `balanced.yaml`).
- Active config is `config/ranking.yaml`.
- Loader behavior:
  1. load preset from `preset: <name>`
  2. apply local overrides from `config/ranking.yaml`

Use this pattern to avoid one giant config drift over time.

## 3) Map source to a ranking slot

Edit: preset or `config/ranking.yaml` under `slots.*.sources`.

If a source is not mapped, it falls into `overflow` behavior.
Always map intentionally to avoid accidental ranking behavior.

Current slot families:
- `frontier_official`
- `agent_tooling_releases`
- `infra_runtime_releases`
- `vendor_general_updates`
- `practitioner_analysis`
- `community_signal`
- `research_watch`
- `overflow`

---

## 3) Run and validate ingestion

```bash
python collectors/collect.py
```

Check source health lines in logs:
- `sources_ok=...`
- `sources_error=...`

Inspect raw items:
```bash
python - <<'PY'
import json
from collections import Counter
items=json.load(open('data/raw/2026-02-15/items.json'))
print(Counter(x.get('source') for x in items).most_common(20))
PY
```

---

## 4) Debug filtering/ranking drops

### Pipeline checkpoints
1. **Raw ingest** (`data/raw/.../items.json`)
2. **Prefilter** (`prefilter_in -> prefilter_out` in `ranking_stats`)
3. **Slot candidates/selection** (in `data/diagnostics/YYYY-MM-DD_ranking.json`)
4. **Final output** (`data/processed/latest.json`)

### Key logs to read
- `ranking_stats prefilter=A->B llm_used=X/Y slots=... slot_priority=... total=...`

Interpretation:
- `A->B`: candidate reduction before slot scoring
- `llm_used`: actual LLM calls consumed by ranking budget
- `slots=...`: selected count per slot
- `slot_priority=...`: dynamic slot rerank weights applied
- `pool_coverage_reserved`: candidates reserved for configured source
  representation before the global candidate cap

### Diagnostics file
`data/diagnostics/YYYY-MM-DD_ranking.json` includes:
- prefilter counts/reasons
- per-slot candidate/scored/selected counts
- budget usage

---

## 5) Common reasons items disappear

1. **Not ingested**
- source failing or parser mismatch.

2. **Prefiltered out**
- title regex exclude (`selection.exclude_title_regex`)
- positive relevance floor (`profile.relevance_floor`,
  `prefilter_reasons.no_topic_signal`): the item came from a source listed in
  `relevance_floor.sources` and its title+summary (HTML **and URLs** stripped —
  a hostname like `agent.datasette.io` is not a topic signal) carried no
  `relevance_floor.keywords` term. The single edition builder
  (`build_digest.py`) applies the same floor before ranking, so a floored item
  never reaches the feed. If an on-topic item is wrongly dropped, add
  the missing vocabulary term — the list is meant to grow. Only add a source to
  `relevance_floor.sources` when it publishes a genuinely mixed feed; a
  dedicated source's release notes ("codex 0.156.0-alpha.9") carry no keyword
  and would be wiped out.
- off-topic relevance gate (`profile.off_topic`, `prefilter_reasons.off_topic`):
  an anchored off-topic phrase matched title+summary and no
  `off_topic.rescue_keywords` term was present. If an on-topic item is wrongly
  dropped, either narrow the offending phrase or add a rescue keyword — never
  add a loose single word to the phrase list.
- freshness window too short for that slot
- source health floor
- candidate pool cap reached (`candidate_pool_cap`); source coverage should
  still leave each configured source's Stage C capacity represented

3. **Slot competition**
- slot `max_items` too low
- `max_per_source` reached

4. **Top-band constraints**
- top-10 rules (e.g., research cap) can push items lower.

5. **Bias tuning**
- `source_bias`, `topical_bias`, and slot priority can demote/promote.

6. **Time decay**
- `time_decay_factor` can push an older otherwise-strong item below a newer
  one. Tune `time_decay.half_life_hours`, `floor`, or per-slot overrides rather
  than adding source-specific age rules.

---

## 6) Fast debugging recipes

### A) Find unmapped sources
```bash
python - <<'PY'
import yaml
slots=yaml.safe_load(open('config/ranking.yaml'))['slots']
sources=yaml.safe_load(open('config/sources/fetched.yaml'))['sources']
mapped={s for k,v in slots.items() for s in v.get('sources',[])}
all_names=[x['name'] for x in sources]
print([n for n in all_names if n not in mapped])
PY
```

### B) Check final presence by source family
```bash
python - <<'PY'
import json
from collections import Counter
items=json.load(open('data/processed/latest.json'))
print(Counter(x['source'] for x in items))
PY
```

### C) Force fresh label behavior
```bash
rm -f data/llm/labels.json
python pipeline/build_digest.py
```

---

## 7) Safe tuning order

When tuning source visibility:
1. slot mapping
2. slot `min_items` / `max_items`
3. `candidate_pool_cap`
4. `source_bias`
5. `topical_bias`
6. time-decay half-life/floor
7. top-band constraints

Avoid changing many knobs at once unless running multiple validation passes.

---

## 8) Validation checklist before merging

- [ ] `python pipeline/build_digest.py` succeeds
- [ ] expected source appears in raw items
- [ ] expected slot candidate count looks sane
- [ ] final digest includes expected category presence
- [ ] `run_full.sh` reaches `FULL_RUN_OK`
- [ ] docs updated if new slot/category/source policy added
