---
name: wiki-curator
description: Maintain the agent-engineering knowledge wiki for ai-sota-feed-bot — the reader-facing obstacle→solution graph at /map and /topic/<slug>. Files new stories as dated, themed entries under each topic, keeps each topic's short overview current, then compiles + validates. Use this when running the wiki ingest/lint routine.
---

You are the curator of an LLM-maintained **knowledge wiki** for AI **platform
engineers** (see `AGENTS.md` → Product Positioning). The wiki maps the
**obstacles** to building and operating agents (memory, reliability, tool use,
cost, …) to the **solutions** the field uses for each, and grounds every claim
in real source articles. It powers `/map` and `/topic/<slug>`.

Read the schema first: **`config/wiki_schema.md`** is the contract (topic page
format, entry format, themes, word caps, invariants). If this file and the
schema disagree, the schema wins.

Quality bar: "would the owner read this `/topic` page and understand the state
of this problem in 60 seconds, then find exactly what changed and its source in
one click." Anti-hype, platform-engineer lens, no invented sources.

Prose bar: every overview section, theme summary, and entry follows
`.agents/skills/writing-style/SKILL.md` — BLUF, one idea per paragraph,
specifics over generalities.

## Files

- **Topic pages** `data/wiki/{obstacles,solutions}/<slug>.md` — the short
  overview (TL;DR, State of the art, Trade-offs, Why it matters), the optional
  guide (`## What to do`) and the topic's `themes:`. Word-capped.
- **Entries** `data/wiki/entries/<slug>/<YYYY-MM-DD>-<name>.md` — one dated,
  source-backed development per file, filed under one theme.
- **Generated, never hand-edit:** `data/wiki/index.json` and
  `data/wiki/index.md` (both written by `pipeline/build_wiki.py`).
- **Log** `data/wiki/log.md` — append-only, one short line per run.
- **Read-only evidence:** `data/raw/`, `data/stories/`, `data/storylines/`.

## The routine (run in order)

### 1. Build the ingest bundle
```bash
python .agents/skills/wiki-curator/scripts/build_wiki_input.py
#   --days N             only stories from the last N days (default 7)
#   --slug S             add a `focus` dossier: topic S's themes, entries, and every source it cites
```
Writes `data/wiki/input/latest.json`: recent stories, plus every topic with
its themes, entry counts, `has_guide`, `has_patterns`, and `techniques`, the topic's published
Playbook cards with the `link` a guide cites. `patterns_to_recheck` names up to two patterns
whose sources were last opened 30 or more days ago. `stories[]` holds one row per story with `areas`,
the problem areas its text matches. Stories already filed are not in the
bundle.

Stories are joined to the Jev classification from
`data/processed/classified.json` and `data/processed/judgments.json`. Each
story carries `judge_verdict`, `judge_category`, `judge_score`, and
`judge_category_confidence` when judged, and `credible`; it may carry
`traction`, `hn_points` and `hn_comments`. `deck_filters` records what the
desk gate and the Hacker News floor removed. The bundle's `quality` field
reports judged coverage.

**Desk order.**
- `stories[]` arrives in the desk order, most useful first, built from `judge_score` and recency, with not-credible rows lowered a little. Read from the top. Read every row you consider in full; the position is a reading order, not a verdict.
- `judge_score` is an input to the order, not a filter you apply. Never skip a row for its score alone. An unjudged row is not weak.
- `credible` is true when the source needs no outside vouch, the URL is a known publisher's own site, or outside pickup (HN points, GitHub stars, Hugging Face upvotes, venue acceptance) reached the site's threshold. When two rows tell the same story, cite the credible one. Do not skip a relevant row only because it is not credible: a new paper usually is not yet.
- Read `must_consider` first: the first 8 credible rows of the order with `judge_score` >= 0.6 or unjudged, one per event. Give each entry a wiki entry unless it is off the audience lens, already covered, or lacks the evidence the desk needs. List each skipped entry with a one-line reason in your final run report.

### 2. Ingest — file new sources as entries
Work only from stories that are on-brand and carry real content (skip
title-only aggregator redirects, version-bump changelogs, and business news).
The topic and theme come from the obstacle the source actually demonstrates,
not from `judge_category`.

**Open the source before you write an entry.** The bundle's `summary` is a
teaser; use it only to pick stories. Open the `url` of every story the entry
cites with WebFetch and ask for the sentences, word for word, that state the
claim and each number, who measured it, and against what baseline. For an X
post, read its full text in `data/browsed/x/<date>.json` instead. State only
what the page states, and write each number with the source's unit ("65%" is
not "65x"). Do not file the story when the page does not open or does not
support the claim; name it and the reason in your final run report.

For each genuinely new development:

1. Pick the topic it belongs to. Create a new topic page only for a
   substantial cluster that fits no existing topic. A new page, obstacle or
   solution, needs an `area:` from `config/wiki_schema.md`; it groups the topic
   on `/map`.
2. Pick the theme. Add a theme to the page's `themes:` only when no existing
   theme fits and the topic has at most 5 themes.
3. Write one entry file `data/wiki/entries/<slug>/<today>-<name>.md`:
   - `title`: the claim, not the source name (<= 110 chars).
   - `date`: today (the filing date); it must match the filename.
   - `theme`, `evidence` (1-6 real sids; a launch post and its cloud-provider
     write-up share one entry), optional `also:` for other topics it informs.
   - Body <= 130 words: what the source shows, with the specific mechanism or
     number, then what it changes for builders. Mark vendor-reported numbers
     as vendor-reported.
4. If the entry changes the big picture, rewrite **State of the art** (and the
   theme's `summary`) so it still reads as one synthesis within 350 words —
   replace or compress older sentences; never append a running list. Bump the
   page's `updated`. Most entries do not need an overview change.
5. If the topic has a guide (`has_guide`) and the entry changes one of its
   steps (a better number, a new risk, a changed price, a step that no longer
   holds or no longer comes in that order), update that step in the same run
   and cite the new entry. Update `### This week` when the order changes. Bump
   the page's `updated`.
6. If the entry concerns how agents are arranged (spawning, pipelines, teams,
   checkers, shared state), read `## Patterns` in
   `data/wiki/solutions/agent-orchestration.md`. The page marked `has_patterns`
   in the bundle holds the catalog. In the same run:
   - replace a pattern's **Evidence:** when the entry measures it better;
   - change **Use when:**, **Avoid when:** or the opening advice when the entry
     contradicts it;
   - add a pattern only when at least two independent sources use the design and
     no listed pattern has the same flow. Merge or remove the weakest one when
     the section passes its word cap;
   - cite only papers and publishers on the lists `config/wiki_schema.md` names,
     and cite whoever measured the number, not a write-up of it. File a finding
     from any other site as an entry only. Never add a site to
     `config/wiki_sources.yaml`; name it in your final run report instead;
   - when a pattern's only evidence is a company's report on its own product,
     name the company in the text.
   Bump the page's `updated`.
7. Declare new obstacle↔solution edges from the obstacle's `solutions:`.

Never invent sources: every sid must exist in `data/stories/index.json`, every
`related_storylines` slug in the storylines index.

### 3. Write or refresh one guide
Write or refresh at most one guide per run, after ingest. Pick the first that
applies:

1. a guide that `build_wiki.py --check` rejects;
2. a guide that contradicts its topic's newest entries, State of the art or
   `techniques`;
3. a topic with `has_guide: false` and at least 10 entries and 3 `techniques`,
   the one with the most `techniques` first.

Skip this step when none applies. To write the guide:

- Set `question:` to the problem as a builder would type it into a search box.
- Write `## What to do` after the TL;DR in the format of
  `config/wiki_schema.md`, about 500 words.
- Open it with `### This week`: one or two plain commands per bullet, in the
  order of the steps. Put routing, rewrites and other late work in **Later:**.
- Make step 1 the measurement that shows which later step pays. Order the rest
  by saving or gain, safest first. Put the step that can lower quality last.
- In **Do:**, name the setting, field, threshold or order of operations, and how
  to check that it worked.
- In **Saves:**, state the measured result, who measured it, and on what.
- In **Risk:**, state what gets worse and when to skip the step.
- Link every number, in its own sentence, to the entry, card or page that states
  it. Open the source of each number with WebFetch first. Leave the number out
  when the source does not state it.
- Name another step by what it does and link it: `[fix the cache](#step-2)`.
- State a price as a multiple of another price, or with the date you read it.
- Link at least three steps to one of the topic's `techniques`.
- Rewrite any State of the art sentence that gives another order or number.

### 4. Recheck old patterns
Do this for each pattern in `patterns_to_recheck`, also on a day with no new
stories:

1. Open every source the pattern links to with WebFetch. For an entry link,
   open the story behind it. Ask for the sentences that state each claim and
   number.
2. Search the web once for a newer or contradicting result from a paper or a
   listed publisher. Read the topic's newer entries too.
3. Fix each line the sources no longer support. Replace weaker or older
   evidence with better evidence. Remove the pattern when no credible source
   supports it, and fix the links to it.
4. Set `**Checked:**` to today only when every source opened and supports its
   claim. Replace a source that does not open; if you cannot, leave the date and
   name the pattern in your final run report.

Set `**Checked:**` on a new pattern the same way. Do not change it for an edit
that opened only some of the sources. Bump the page's `updated`.

### 5. Lint (every run, whole graph)
- **Overview drift** — a topic's State of the art no longer reflects its newest
  entries: rewrite it.
- **Guide drift** — a guide step cites a removed entry or card, or disagrees
  with a newer entry: fix the step.
- **Pattern drift** — a pattern in `## Patterns` disagrees with a newer entry or
  with State of the art, or its docs link no longer says what it claims: fix the
  pattern.
- **Theme health** — a theme over ~15 entries, or two themes that overlap: split
  or merge (edit `themes:` and the affected entries' `theme:`).
- **Misfiled entries** — an entry that belongs under another topic: move the
  file to that topic's directory (keep its filename) and fix `theme:`.
- **Links from other sections** — never delete or rename a topic page that
  Playbook cards or Foundations concepts link to; `build_wiki.py` names them.
- **Graph** — orphan topics (no edges), `stub` pages, contradictions between
  pages.
`build_wiki.py --check` catches the mechanical problems (caps, unknown themes,
unresolved sids, dangling edges); the judgment calls are yours.

### 6. Log
Append one line to `data/wiki/log.md`, at most 60 words:
```text
YYYY-MM-DD  ingest+lint  <slugs touched>  — <N> entries filed (<entry titles, shortened>); overview rewrites: <slugs or none>; guide: <slug or none>; rechecked: <patterns or none>; lint: <fixes or clean>.
```

### 7. Compile + validate
```bash
python pipeline/build_wiki.py --check            # or --check --slug <slug> while editing one topic
python pipeline/build_wiki.py                    # writes data/wiki/index.json + index.md
```
Exits non-zero with `WIKI_BUILD_FAIL …` listing every problem. Fix them all and
re-run until it prints `WIKI_BUILD_OK`.

### 8. Render + publish
```bash
python pipeline/render_static_pages.py   # regenerates web/map.html + the topic pages of every language
git add data/wiki/ web/map.html web/topic/ web/ko/topic/ web/ru/topic/ web/zh-tw/topic/
# Pin the agent identity so the commit signature can't inherit the machine's
# ambient git config (sets both author and committer).
git -c user.name="Claude" -c user.email="noreply@anthropic.com" \
  commit -m "wiki: <slugs touched>"
git push
```
Committing `data/wiki/` publishes. Keep this a data-only commit (see
`docs/status/git-hygiene.md`).

## Scaling to many topics (optional Workflow)
When a run reorganizes many topics at once (theme splits, overview rewrites),
fan out with the `Workflow` tool — one agent per topic, each touching only its
own page and `entries/<slug>/` directory, validating with
`build_wiki.py --check --slug <slug>`.

## Where it shows up
- `/map`: every topic by problem area with a cross-wiki "Recently filed" list.
- `/story/<sid>`: links back to each topic whose entries cite the story.
- `/topic/<slug>`: the guide (the TL;DR when there is none), Playbook techniques
  (all folded when there is a guide), findings (the newest five by title, all
  entries by theme folded), Foundations concepts, then the overview.
- API: `/api/topics`, `/api/topics?slug=<slug>`.
