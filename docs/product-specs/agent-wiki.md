# Product spec: the Agent Engineering Wiki (`/map`, `/topic/<slug>`)

## What it is
A reader-facing **knowledge graph** for AI platform engineers that maps the
**obstacles** to building and operating agents to the **solutions** the field
uses for each — every claim grounded in real source articles already in the
feed. It is the site's **semantic memory**: where the feed answers "what's new
about agent memory today", the wiki answers "what is the current state of the
agent-memory problem, and how do people solve it".

It is built with the **LLM-wiki** pattern (Karpathy): instead of re-retrieving
raw sources on every query, a Claude Code routine **incrementally synthesizes** a
persistent, cross-linked artifact that compounds as new sources arrive.

## Why (positioning fit)
"Memory" is pillar 3 of the product positioning (storylines, recaps, durable
permalinks). The wiki extends that moat from *episodic* memory (storylines: what
happened next) to *semantic* memory (the state of a problem). It is a shareable,
SEO-friendly growth artifact — the kind of page linked into HN/Slack/Reddit —
and it is on-brand: anti-hype, one shared deterministic structure, sources
visible.

## The two surfaces
- **`/map`** — the index. Eleven problem **areas** (evals, security, memory,
  cost, …), each listing its obstacles and its solutions. Every topic has one
  area. The reader's entry point into the graph.
- **`/topic/<slug>`** — a single node (obstacle or solution). In page order: the
  **guide** (one ordered plan; the TL;DR stands in on a topic without one), the
  Playbook techniques, the **findings** (every development as a dated, sourced
  **entry**: the newest five by title, all of them by **theme** in a fold), links
  to related topics, Foundations concepts and storylines, then the overview
  (state of the art, why it matters). See "The guide" below.

## How it's produced (the loop)
```text
data/stories/ (+ storylines)         raw sources (immutable; never edited)
        │  wiki-curator routine (LLM, ingest/lint — OUTSIDE GitHub Actions)
        ▼
data/wiki/{obstacles,solutions}/*.md  topic pages: bounded overview + themes
data/wiki/entries/<slug>/*.md         one dated, sourced entry per development
        │  pipeline/build_wiki.py (deterministic compile + validate)
        ▼
data/wiki/index.json (+ index.md)     served artifact + generated catalog
        │  render_static_pages.py            │ api/topics.js
        ▼                                    ▼
web/map.html + web/topic/*.html        /api/topics, /api/topics?slug=
```
- **Synthesis is offline + agent-driven** (the ranking LLM is disabled in the
  pipeline; the Jev gate is a separate decision model and does not write wiki
  prose), mirroring `storyline-editor`/`daily-summary`. Committing
  `data/wiki/` *is* publishing.
- **Serving is deterministic.** `build_wiki.py` validates the schema invariants
  (`config/wiki_schema.md`) — valid/unique slugs, a known area on every topic, no
  dangling edges, edges symmetrized, and **every evidence sid + storyline slug
  must resolve** — so a broken page fails the build before it can ship.
- **The source is opened before an entry is written.** The curator reads the page
  behind every story it cites, not the feed summary, and files nothing it cannot
  open or that does not support the claim.

## Schema & taxonomy
The areas, page format, the three operations (ingest / lint / query),
and the validation invariants live in **`config/wiki_schema.md`** (the contract).
The maintenance routine is **`.agents/skills/wiki-curator/`**.

Its repository-owned scheduler definition is
`.agents/routines/wiki-curator-daily/harness.yaml`: daily at 11:00
`Asia/Seoul`, in the cloud, against `FutureGadget/ai-sota-feed-bot`. The
scheduler provisions unrestricted push permission for this repository and
injects only `.agents/routines/wiki-curator-daily/prompt.md` into agent context.
The prompt runs a seven-day ingest window plus a full graph lint.

## The guide (2026-12-25)
A reader arrives with a problem ("my agent costs too much"). A page of
techniques, an essay and a log of 100+ entries did not say what to do first. A
topic page can now open with one ordered plan, `## What to do`:

- An optional **This week** box: what to do on day one, by midweek, by the end
  of the week, and later. At most 70 words.
- 3-8 numbered steps, each with **Do**, **Saves** and **Risk**, then *When to
  stop*. At most 650 words.
- `build_wiki.py` refuses a digit without a source link in its sentence, a link
  to an entry or Playbook card that is gone, and a number that the linked entry
  or card does not state. A number behind an `http(s)` link is not checked by
  the build; the curator opens the source.
- `question:` in the front matter is the page's browser title and the guide's
  heading. The topic's own title is the page's H1.
- With a guide, every Playbook technique sits behind one line, "Browse all N
  techniques from the Playbook": the guide links to the ones it uses, and the
  others must not compete with its order.
- The section is optional. `/topic/agent-cost` has the first one. The
  wiki-curator updates a step when a new entry changes it, and writes or
  refreshes at most one guide per run.

Translation: `question`, the This week box and each step are translated fields, so an edit to one
step sends only that step. When a current translation lacks any guide string,
the page shows the whole guide in English (`lang="en"`). While a translation
lags behind its English page, the page keeps its last text and says at the top
that the English page is newer, with a link.

## The pattern catalog (2026-12-31)
`/topic/agent-orchestration` answers "which agent design pattern should I
use?". Its `## Patterns` section comes right after the TL;DR:

- An opening that says where to start (one agent, then a tool that spawns
  workers, with limits) and what should make a builder change the pattern.
- A jump list, then four groups by **who decides what runs next** (one agent,
  your code, a checker, the agents together) and one by **how long an agent
  lives** (a persistent agent, a persistent lead with short-lived workers, a
  persistent team).
- Each pattern has a drawing made from its `**Flow:**` line, then How, Use when,
  Evidence and Avoid when, and ends with the sites it rests on and the day
  they were last checked.

`build_wiki.py` checks the format and applies the guide's source rules, so a
number without a source, or a link to a removed entry, fails the build. The
wiki-curator updates a pattern in the run that files an entry which changes it.
Only papers and publishers on the owner's lists may back a pattern
(`config/wiki_sources.yaml`, `config/reader_rank.yaml`); the build refuses any
other site. After 30 days without a check, the daily curator opens a pattern's
sources again, at most two patterns a run, and fixes or removes what no longer
holds. A translation that lacks any pattern's text shows the whole catalog in English.
The page's Playbook techniques fold, as on a page with a guide.

## Links to the other sections
A topic page is where the sections about one problem meet
(`pipeline/topic_links.py`, 2026-12-25). No link is stored: each render joins
them from fields the routines already write, so a routine that adds an item
adds its links in the same run.

| Link | Comes from | Shown on |
|---|---|---|
| Topic → Playbook technique | the card's `topic_url` | "What to try" on the topic page: three techniques, the rest folded; all folded on a page with a guide. Measured results first, then the newest |
| Topic → Foundations concept | the concept's `related_topics` | "Understand why" on the topic page |
| Story → topic or concept | the story ids that entries, cards and concepts cite | "Know-how that builds on this" on the story page |
| Recap article → topic | the article's `topic` | "Topic: …" under the story on the recap page and in the email (`topic_links.topic_pages`) |

A missing or broken link is caught in four places:

1. The routine's own build fails: a card without `topic_url`, a concept without
   `related_topics`, a topic without `area`, or the removal of a topic that
   published cards, concepts or recaps link to.
2. The routine renders and stages `web/topic/` in every language with its
   source (`tests/test_routine_staging.py`).
3. `tests/test_topic_links.py` fails when published data has an unlinked item
   or a committed topic page lacks one.
4. The daily ops summary logs `topic_links_unlinked` and
   `topics_without_links`.

The hourly render skips a link it cannot resolve, so a gap never stops the feed.

## Relationship to storylines
Separate graphs, cross-linked. Storylines cluster stories over *time*; the wiki
organizes knowledge over *topic*. Wiki pages **reference** storylines/stories as
evidence; they never re-cluster them. This keeps the shipping `/storylines`
subsystem untouched and gives a clean episodic/semantic split.

## Surface design (redesigned 2026-06-21)
Both surfaces belong to the site's **AI operations instrument** family (shared
cool instrument-paper palette, blue `#2457d6` accent, condensed display titles,
monospace utility labels, hairline rules — no large rounded cards, no pill
navigation). They are rendered by `pipeline/render_static_pages.py` and share
`WIKI_PAGE_CSS`; **`web/map.html` and `web/topic/*.html` are generated — never
hand-edit them.** Each surface spends its one expressive idea differently:

- **`/map` — obstacle → solution adjacency map.** Areas group obstacles (the
  failure modes); each obstacle row places the **obstacle** on the left and the
  **solutions that address it** on the right, joined by a `→` edge. It reads as a
  scannable bipartite graph, not a grid of topic cards, and is *not* a canvas
  visualization (it stacks cleanly on mobile and is fully keyboard/screen-reader
  navigable). The page opens with **the 11 problems** in a builder's words
  ("My agent costs too much", the phrases of the home page's row), each a jump
  to its area, whose heading repeats the phrase. A solution has a row in its own area
  too, with the obstacles it addresses on the right (2026-12-25; it replaced a
  trailing "Solutions in this map" list). Entry points:
  `wiki_map_body` (pure, testable) + `render_map_page`.
- **`/topic/<slug>` — problem readout.** (Layout below predates the
  2026-10-06 hub/entry split — see that section for the current page order.)
  A monospace **status line** (kind ·
  area · status · N sources · updated), the **TL;DR pulled out as the lead**, then
  a high **graph-neighborhood cross-link panel** (`→ Solved by` for an obstacle /
  `→ Addresses` for a solution, plus *Tracked in storylines*) so the reader's next
  hop across the graph is immediate. The synthesized sections (State of the art,
  What's new, Trade-offs, Why it matters) render as a **left-rail dossier**
  (mono section label left, prose right) — semantic state foregrounded, **not a
  chronology**. Evidence sids close the page as a source ledger linking to durable
  `/story/<sid>` permalinks. Entry points: `wiki_topic_hero` + `render_topic_body`.

The cross-link `→` language is the shared device tying the two surfaces together:
`/map` is the whole graph; `/topic` is one node's neighborhood. Preserved by the
redesign: all cross-links, evidence sids → `/story`, related storylines →
`/storyline`, canonical URLs, sitemap entries, JSON-LD/breadcrumbs, deterministic
rendering, and the `/api/topics` contract (rendering-only change). Quality floor:
light/dark themes, visible keyboard focus, reduced motion, an empty-graph guard,
and a fix for the Oat `<article>` card box leaking into the adjacency rows.

No `wiki-curator` skill or `config/wiki_schema.md` change was needed: the renderer
adapts to whatever sections exist (TL;DR special-cased as the lead, the rest as
dossier entries), so the agent contract is unchanged. Regression coverage:
`tests/test_wiki_surface.py`.

## Topic pages are hubs, developments are entries (2026-10-06)
Daily ingest used to fold every new source into one "State of the art" section
"in place". By October the biggest pages ran to 9,000 words with 130 sources and
no way to tell which paragraph came from which article or when. The format now
separates the two jobs:

- **Topic page = the minute-long readout.** TL;DR (≤80 words), State of the art
  (≤350), Trade-offs (≤200, solutions), Why it matters (≤150), and 1–6 declared
  **themes**. `build_wiki.py` enforces the caps and rejects any other section,
  including the old hand-written `What's new`.
- **Entry = one development.** `data/wiki/entries/<slug>/<date>-<name>.md`:
  a claim-style title, the filing date, one theme, 1–6 sources, ≤130 words.
  The curator adds a file per new development instead of growing a page, so
  each daily diff is a handful of small new files plus, occasionally, a
  rewritten overview.

Reader surfaces built on that split:

- `/topic/<slug>` (the order changed on 2026-12-25, see "The guide"): status line now counts entries; **Latest updates** (five
  newest entries, dated, deep-linking to `#<entry-id>`); the overview dossier;
  **Developments** — a theme jump nav with counts, then each theme's summary
  and entries newest-first, three visible and the rest behind
  "Show N earlier"; *From related topics* for entries filed elsewhere with
  `also:`; and the full source ledger, collapsed. A tiny inline script opens
  the collapsed group that holds a linked entry.
- `/map`: a **Recently filed** list (ten newest entries across the wiki, each
  labelled with its topic) after the areas, and each obstacle row shows
  its entry count and last update.
- `/updates` and the nav indicators hash `themes` + `entries`, so a new entry
  marks its topic as updated, and the topic's catalog summary is its newest
  entry title.

`data/wiki/index.md` is now generated by `build_wiki.py` (topics → themes →
entry counts) instead of hand-maintained. Migrating the 25 legacy pages turned
~62,000 words of appended prose into bounded overviews plus dated entries;
migrated entries are dated by when their earliest source was first filed
into the wiki, recovered from the legacy pages' git history.

## Status
Seeded end-to-end with the **memory** cluster (`agent-memory` →
`vector-kb`, `context-compaction`) to prove build → render → serve. The next step
is scaling ingestion across the obstacle areas via the `wiki-curator` routine.
See ADR `docs/design-docs/decision-log.md` (2026-06-18).

## Topic pages in search and share previews (2026-12-25)

- The browser title is the topic's question. Without one, an obstacle's title
  opens with the term people search for ("Prompt injection: Untrusted input
  and tools can hijack an agent"). The page keeps one `h1`, its title.
- `datePublished` is the date of the oldest entry and `dateModified` is the
  topic's `updated` date.
- Each topic has a share card, `web/og/topic-<slug>.png`. It names the area, the
  question and the summary, with no count or date, so a new entry does not
  redraw it.
- `web/llms.txt` and `web/llm-guide.txt` list every topic, the problems of
  `home_sections.PROBLEMS` first. `pipeline/llms_txt.py` writes them at each
  render from the templates `ui/templates/llms.txt` and `llm-guide.txt`: edit
  the templates, never the output.
