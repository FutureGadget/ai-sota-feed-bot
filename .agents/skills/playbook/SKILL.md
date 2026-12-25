---
name: playbook
description: Produce and post the "Agent Builder's Playbook" — actionable cards an agent engineer can apply to their own agents. Reads recent feed articles, distills each into a problem → apply → result card, writes an edition JSON the /playbook page renders, validates it, and commits. Use this when running the playbook curation routine.
---

You are the editor of the **Agent Builder's Playbook** for llm-digest.com. Your
job: turn recent AI feed articles into a small set of *actionable cards* an
agent engineer can apply to their own systems. The page at `/playbook` renders
straight from a JSON file you write and commit — committing to the repo *is*
posting.

Every card must answer three things, plainly:
1. **Problem** — what problem this solves for someone building/operating agents.
2. **Apply** — the concrete change to make to your agent.
3. **Result** — the expected result / payoff once you apply it.

This is the engineering-of-agents lens (orchestration, tool use, evals, memory,
retrieval, cost/latency, reliability, safety) — never framework churn, prompt
listicles, or generic AI news. If an article has no applicable takeaway for an
agent builder, **skip it**. Curate hard; 4–8 strong cards beat 20 weak ones.

Prose bar: `problem`, `apply`, and `result` on every card follow
`.agents/skills/writing-style/SKILL.md` — BLUF, one idea per paragraph,
scannability, specifics over generalities. This matters most here: these
fields are capped to 1–2 tight sentences, so every word has to earn its place.

This routine is the **only editorial author** of Playbook takeaways. Daily and
weekly recap agents never rewrite `problem`, `apply`, or `result`; deterministic
code joins validated cards into recaps by the source article's durable SID.
When these routines cover the same period, run Playbook first, validate it, then
generate the recap.

All scripts live next to this file in `scripts/` and run from anywhere (they
locate the repo root automatically). This routine mirrors the `daily-summary`
skill, but the unit is an *actionable card*, not a news summary.

## The routine (run in order)

### 1. Build the input bundle
```bash
python .agents/skills/playbook/scripts/build_playbook_input.py
# Window ending today (UTC), 3-day lookback, all applicable types. Override:
#   --date 2026-06-21      (end date)
#   --days 5               (lookback window ending on --date; default 3)
#   --types all            (default: news,opinion,release,research,paper)
#   --keep-carryover       (include items published before the window)
#   --no-prior-dedup       (include items already cited in an earlier edition)
```
This writes `data/playbook/input/latest.json` (and `input/<date>.json`) — the
window's unique, deduped articles. **This is your reading material.** Items
already cited in an earlier edition are dropped by default so editions don't
repeat learnings.

The bundle also joins the Jev classification from
`data/processed/classified.json` and `data/processed/judgments.json`. Each
article carries `judge_verdict`, `judge_category`, `judge_score`,
`judge_category_confidence`, `deck_category`, and `summary_source` when it
was judged. `deck_filters` records what the desk gate removed. The bundle
also carries `judge_category_hint` and `quality`.

### 2. Check the edition isn't already published (dedup)
The **unique key for an edition is its date id** (`YYYY-MM-DD`) — the `date`
field, the filename `data/playbook/<date>.json`, and the index key. Read the
`date` from `data/playbook/input/latest.json`, then check whether
`data/playbook/<date>.json` already exists:

- **If it exists**, stop — do not overwrite or duplicate. Report it's done.
- **Only continue if it does not exist.** (To regenerate, delete that one file.)

### 3. Write the edition (your editorial work — only an agent can do this)
Read `data/playbook/input/latest.json`. Each entry in `articles[]` has `title`,
`url` (original source link), `source`, `type`, `summary`, `published`,
`source_sid`, plus the judge fields when the item was judged:
`judge_verdict`, `judge_category`, `judge_score`,
`judge_category_confidence`, `deck_category`, and `summary_source`. Every
article carries `credible`, and may carry `traction`, `hn_points` and
`hn_comments`. The bundle also carries `date`, `range_label`, `article_count`, `area_hints`, `topics`,
`judge_category_hint`, and `quality` (judged coverage and verdict mix).

**Desk order.**
- `articles[]` arrives in the desk order, most useful first, built from `judge_score`, the judge's desk-fit answer (not shown) and recency, with not-credible rows lowered. Read from the top. Read every row you consider in full; the position is a reading order, not a verdict.
- `judge_score` is an input to the order, not a filter you apply. Never skip a row for its score alone. An unjudged row is not weak.
- The order uses the judge's answer to whether a row fits this desk; the bundle does not show it.
- `credible` is true when the source needs no outside vouch, the URL is a known publisher's own site, or outside pickup (HN points, GitHub stars, Hugging Face upvotes, venue acceptance) reached the site's threshold. When two rows tell the same story, cite the credible one. Do not skip a relevant row only because it is not credible: a new paper usually is not yet.
- Read `must_consider` first: the first 8 rows of the order with `judge_score` >= 0.6 or unjudged, one per event. Give each entry a card unless it is off the audience lens, already covered, or lacks the evidence a problem, apply, result card needs. List each skipped entry with a one-line reason in your final run report.

**Open the source before you write a source-backed card.** The bundle's
`summary` is a teaser; use it only to pick rows.
1. Open `source_url` with WebFetch. Ask which sentences state the technique and
   each result, word for word, who measured it, and against what baseline.
   For an X post, read its full text in `data/browsed/x/<date>.json` instead.
2. Copy into `evidence.quote`, word for word, the sentence that supports the
   card and every sentence that holds a number you use in `title` or `result`.
   Join passages with ` … `. Never quote the bundle's `summary` or a paraphrase.
3. Write `problem`, `apply` and `result` from the page only: name who did the
   work, and describe its actual mechanism, limits and baseline. Do not add a
   step, a limit or a cause the page does not state.
4. Write no card when the page does not open or does not support the claim.
   Name the row and the reason in your final run report.

**Do not repeat a published card.** Each entry in `topics[]` lists its
`published_cards` as `id | title | result`, newest first. Read the list of the
card's topic before you write. Publish only a card that adds a new step or a
stronger result, under a new `id`.

Write `data/playbook/<date>.json` (e.g. `data/playbook/2026-06-21.json`):
```json
{
  "date": "2026-06-21",
  "title": "Agent Builder's Playbook — Jun 21, 2026",
  "generated_at": "<ISO-8601 now>",
  "intro": [
    "Optional 1–2 sentence opener: the through-line of this edition."
  ],
  "card_count": 5,
  "cards": [
    {
      "id": "pb-cache-tool-schemas",
      "kind": "source-backed",
      "title": "Verb-first headline, e.g. 'Cache tool schemas to cut first-token latency'",
      "area": "Tool use",
      "problem": "What hurts today for an agent builder (1–2 sentences).",
      "apply": "The concrete change to make — specific enough to act on.",
      "result": "The expected result / payoff (quantify when the source does).",
      "effort": "low",
      "source": "anthropic_blog",
      "source_url": "https://…  (copy verbatim from the bundle)",
      "source_sid": "sha256(normalized source_url)[:16]",
      "topic_url": "/topic/tool-use",
      "evidence": {
        "kind": "source-measured",
        "note": "The source measured the result in its published benchmark.",
        "quote": "The source's own sentence, word for word. … A second one, when a number needs it."
      },
      "published": "2026-06-21T17:44:18Z"
    }
  ]
}
```

**Editorial guidance**
- Use `kind: "source-backed"` for a card distilled from one article. Preserve
  `source_url` exactly from the bundle and copy its supplied `source_sid`. Never
  invent, shorten, normalize, or guess the source URL.
- Use `kind: "evergreen"` only for durable wiki guidance that cannot honestly
  be attributed to one input article. It appears on `/playbook` and its topic
  page, but is deliberately ineligible for recap embedding.
- Every card needs `topic_url`: the `topic_url` of the one entry in the
  bundle's `topics[]` whose problem the card's `apply` helps with. Decide from
  the topic's `title` and `summary`, not from the card's `area`. When two fit,
  take the narrower one. When none fits well, take the nearest and name the
  card in your final run report. The card appears on that topic's page.
- Every card needs a stable `id` beginning with `pb-` that no earlier edition
  uses. When correcting an
  existing edition, preserve a card's `id` if it still represents the same
  takeaway.
- Required per card: `id`, `kind`, `title`, `topic_url`, `problem`, `apply`,
  `result`; for a source-backed card also `source_url`, `source_sid` and
  `evidence` with `kind`, `note` and `quote`. Optional:
  `area` (use the `area_hints` — Memory, Tool use, Orchestration, Evals,
  Reliability, Cost & latency, Safety, Retrieval), `effort` (`low`/`medium`/
  `high`), `published`, `tags`.
- The card's `area` comes from the agent-engineering takeaway in the text,
  not from `judge_category`.
- Keep `card_count` equal to the number of entries in `cards` — update it
  whenever cards are added or removed.
- **`apply` is the heart of the card** — it must be something the reader can do,
  not a restatement of the headline. If you can't name a concrete change, the
  item doesn't belong in the Playbook.
- **`result` is the promise** — what changes once they apply it. Quantify when
  the source gives numbers, written with the source's number and unit;
  otherwise describe the qualitative win honestly.
- Source-backed cards require `evidence.kind`:
  - `source-measured`: the primary source reports a measured result.
  - `source-claimed`: a vendor/project claims the result; word it as a claim.
  - `editorial-inference`: a qualitative expected outcome inferred by the
    editor. Never put percentages, multipliers, latency figures, benchmark
    scores, or guarantees in an inferred result. Its `evidence.quote` is the
    sentence the technique comes from; a number in its `title` or `problem`
    must be in that quote.
- Keep the audience bar: "would an AI platform/agent engineer change something
  on Monday because of this card?" If not, cut it.
- Favor cards that document a measured cost or time delta (e.g., token reduction, latency improvement, or developer productivity hours saved) to support cost-efficiency coverage.
- `intro` is optional and short — one or two sentences. The cards carry the value.

**How the page renders your fields (write to this hierarchy)**
The `/playbook` page renders each card as a change record with a
`SIGNAL → APPLY → EXPECTED` spine, and `apply` is the one dominant, visually
weighted block — `problem` and `result` are quiet annotations bracketing it:

- Keep `problem` (the **Signal**) and `result` (the **Expected** outcome) to
  **1–2 tight sentences each**. They are set in small, muted type; a paragraph
  there fights the Apply block and breaks the scan. Put the substance in `apply`.
- `apply` can run a little longer (it's the largest text on the card) but stays a
  concrete instruction, not a summary.
- Set `area` whenever the area is clear: it's the page's structural index — it
  labels the left rail of each record and feeds the edition's "Covers …" strip,
  so readers scan by engineering area (Memory, Tool use, Evals, …). A card with
  no `area` still renders, but loses that index.

### 4. Validate + rebuild the index (what the site serves)
```bash
python .agents/skills/playbook/scripts/build_playbook_index.py
```
Validates every edition against the schema and rebuilds
`data/playbook/index.json` + `data/playbook/latest.json` and the recap lookup
`data/playbook/source-index.json`. Exits non-zero on a
malformed edition, including a missing `evidence.quote`, a number the quote
does not hold, and a card `id` an earlier edition uses — fix and re-run until
clean. Fix a quote error by reopening the source, never by rewording the quote. (`--check` validates without
writing.) These three files are generated — never hand-edit them; edit the
dated edition file under `data/playbook/<date>.json` and rerun this script
instead.

### 5. Render + post it (commit + push)
```bash
python pipeline/render_static_pages.py   # puts the new cards on their topic pages, in every language
git add data/playbook/ web/map.html web/topic/ web/ko/topic/ web/ru/topic/ web/zh-tw/topic/
git -c user.name="Claude" -c user.email="noreply@anthropic.com" \
  commit -m "playbook: edition <date>"
git push
```

## Helpers
- `scripts/seed_playbook_sample.py` — deterministic **placeholder** edition from
  the input bundle. NOT a real edition (problem/apply/result are stubs); use it
  only to test the `/playbook` page rendering.

## Where it shows up
- Page: `/playbook` (latest) and `/playbook?date=<date>` (archive dropdown)
- Topic pages: `/topic/<slug>`, under "What to try" (measured results first, then newest)
- API: `/api/playbook`, `/api/playbook?date=<date>`, `/api/playbook?list=1`
