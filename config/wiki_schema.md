# Agent Engineering Wiki — Schema

This is the **schema layer** of the LLM-maintained knowledge wiki (Karpathy's
"LLM wiki" pattern: raw sources → wiki → schema). It is the contract the
`wiki-curator` agent routine writes against and that `pipeline/build_wiki.py`
compiles deterministically into the served `data/wiki/index.json` (and the
generated catalog `data/wiki/index.md`).

The wiki is a **reader-facing knowledge graph** for AI **platform engineers**
(see `AGENTS.md` → Product Positioning), organized as *obstacles* (problems you
hit building and operating agents) cross-linked to *solutions* (the approaches
the field uses to address them). It is **semantic** memory — "the state of the
agent-memory problem" — and is deliberately **separate from storylines**, which
are *episodic* memory ("what happened next with X"). Wiki pages **reference**
storylines and stories as evidence; they never re-cluster them.

> The LLM is disabled in the deterministic pipeline (`config/llm.yaml`). All
> synthesis is done by the `wiki-curator` Claude Code routine **outside** GitHub
> Actions, exactly like `storyline-editor` / `daily-summary`. The pipeline only
> compiles and serves what the routine committed.

## The graph

- **Topic** = one markdown page under `data/wiki/{obstacles,solutions}/`, of
  `kind: obstacle | solution`. It holds a short, bounded **overview** and the
  topic's declared **themes**.
- **Entry** = one markdown file under `data/wiki/entries/<topic-slug>/`: a
  single dated, source-backed development (a launch, a paper, a field report),
  filed under exactly one theme of its topic.
- **Edge** = a cross-reference. An obstacle lists the `solutions:` that address
  it; a solution lists the `obstacles:` it addresses. Edges are **bidirectional
  by construction** — `build_wiki.py` reconciles both sides, so you only need to
  declare a link from one end (declare from the obstacle by convention).
- **Evidence** = real story `sid`s that ground an entry (and optionally the
  overview), plus optional `related_storylines` slugs on the topic. Never invent
  these — they must resolve in `data/stories/index.json` / `data/storylines/`.

Why two file kinds: a topic page answers "what is the state of this problem" in
about a minute; entries answer "what exactly happened, when, and where is the
source". New sources become **new entry files**. The overview is **rewritten**
when the synthesis changes — never appended to.

## Problem areas (the spine)

Every topic, obstacle or solution, belongs to exactly one `area`: the problem a
builder is trying to fix when they need the page. `/map` groups topics by it.

| area | label | the problem |
|---|---|---|
| `evaluation` | Evals | hard to measure quality; judges; benchmarks; regressions |
| `security` | Security | prompt injection, exfiltration, sandboxing, permissions |
| `orchestration` | Orchestration and planning | multi-step decomposition, handoffs, coordination, approvals and steering |
| `memory` | Memory and context | forgetting, limited context, memory that doesn't scale |
| `cost` | Cost | token-cost blowups, runaway loops, proving the return |
| `latency` | Latency | latency / throughput / serving |
| `tool-use` | Tools and MCP | fragile tool calling, selection, schemas, interop |
| `reliability` | Reliability and scale | unfaithful output, error recovery, retries, concurrency, durable state |
| `observability` | Observability | "why did it do that"; tracing; debugging |
| `grounding` | Retrieval | weak/stale knowledge, retrieval quality, attribution |
| `drift` | Model changes | model-upgrade regressions, behavior monitoring, version pinning |

Adding an area is a schema change: add the row here and to `AREAS` in
`pipeline/build_wiki.py`, then use it.

## Topic page format

`data/wiki/obstacles/<slug>.md` or `data/wiki/solutions/<slug>.md`:

```markdown
---
slug: agent-memory            # matches filename; [a-z0-9-], unique across the wiki
kind: obstacle                # obstacle | solution
title: "Agents forget across steps and sessions"
question: "How do I give my agent memory?"   # <= 60 chars; required with a guide: the page's browser title
area: memory                  # required on every page; one of the areas above
status: active                # active | stub  (stub = seeded, not yet synthesized)
solutions: [vector-kb, context-compaction]   # obstacle pages: edges to solutions
obstacles: []                 # solution pages: edges to obstacles
related_storylines: [deep-research]          # storyline slugs (optional)
evidence: []                  # optional: sids backing the overview itself
updated: 2026-10-06           # last edit to this page's overview/themes
themes:                       # 1-6 themes; every theme needs >= 1 entry
  - key: tiered-memory        # [a-z0-9-], unique within the page
    title: Tiered memory stores           # <= 80 chars
    summary: One sentence on the state of this sub-thread.   # <= 45 words
---

## TL;DR
One or two sentences: what this problem/solution is, in plain terms.

## What to do            (optional: the guide)
### This week           (optional)
- **Day one:** ...
- **Midweek:** ...
- **End of week:** ...
- **Later:** ...

### 1. <Step title, no numbers>
**Do:** how to do it, concretely, and how to check it.

**Saves:** what it gains, [with its source](/topic/agent-memory#2026-07-30-entry).

**Risk:** what can get worse, and when to skip the step.

### When to stop
How to tell that the next step is not worth it.

## Patterns              (solution pages only, optional: the pattern catalog)
Which pattern to start with, and when to change it.

### <Group: who decides what runs next>
One or two sentences.

#### <Pattern name>
**Flow:** Lead → Worker + Worker → Lead
**Repeat:** until the check passes      (optional)

**How:** ...

**Use when:** ...

**Evidence:** a measured result, [with its source](/topic/multi-agent#2026-11-22-entry).

**Avoid when:** ...

## State of the art
The current synthesis across all entries: the main approaches, the consensus,
and the open problem. Names patterns, not a list of every source — the entries
carry the specifics. Rewrite in place when the picture changes.

## Trade-offs            (solution pages only)
When this approach helps and where it breaks down.

## Why it matters for platform engineers
The platform-engineer lens — cost, reliability, ops, build-vs-buy — not generic
significance.
```

### Section rules (enforced)

| section | pages | max words |
|---|---|---|
| `TL;DR` (required) | all | 80 |
| `What to do` | all, optional | 650 |
| `Patterns` | solution, optional | 1700 |
| `State of the art` | all | 350 |
| `Trade-offs` | solution | 200 |
| `Why it matters for platform engineers` | all | 150 |

No other `##` sections are allowed. In particular there is **no `What's new`
section**: "what's new" is derived from entry dates and rendered as the page's
*Findings* list.

### The guide: `What to do` (enforced)

The one ordered plan for a builder who has the problem now. It opens the page.

- An optional first block, `### This week`: exactly the four bullets
  `**Day one:**`, `**Midweek:**`, `**End of week:**` and `**Later:**`, in that
  order, at most 70 words. It counts toward the section's 650.
- 3-8 steps, `### 1. <title>`, `### 2. <title>` in order, then
  `### When to stop`. A title holds no digits.
- Each step has a `**Do:**`, a `**Saves:**` and a `**Risk:**` paragraph.
- Every number written in digits sits in the same sentence as a link to its
  source. Text in `code` marks is not checked.
- A source is a wiki entry (`/topic/<its topic>#<entry id>`), a
  published Playbook card (`/topic/<the card's topic>#<card id>`) or an
  `http(s)` page. A link to a topic page (`/topic/<slug>`) or to another
  step (`#step-<n>`) is allowed but is not a source.
- When a sentence links only to entries and cards, one of them must state each
  number in it.
- The guide, `State of the art` and the topic's Playbook cards must not
  contradict each other (the curator checks this).

### The pattern catalog: `Patterns` (enforced)

A builder's list of designs to choose from, drawn on the page. Only
`agent-orchestration` has one.

- It opens with which pattern to start with. Then come `### <group>` headings,
  each with a sentence and its `#### <pattern>` headings.
- `**Flow:**` is the drawing: `→` between steps, `+` between agents that run
  side by side, at least two steps, 1-24 characters a name. `**Repeat:**` is
  the rule that ends a loop, or what wakes the agent again.
- `**Checked:** YYYY-MM-DD` is the day someone last opened every source of the
  pattern and found that it supports the text. The page shows it. Age never
  fails the build; after 30 days the curator's bundle lists the pattern for a
  recheck, and the ops summary counts it (`patterns_to_recheck`).
- Every source is a paper or a publisher's own site: a host in
  `config/wiki_sources.yaml`, or a known publisher in `config/reader_rank.yaml`
  (`score.vouch.publishers`). For an entry or a card, the pages behind it count.
  The owner decides on additions to either list.
- **Evidence:** links to at least one source.
- Each pattern has **How:**, **Use when:**, **Evidence:** and **Avoid when:**,
  at most 110 words in all.
- Numbers and links follow the guide's source rules. A link to another pattern
  is `#pattern-<name>`.
- A pattern's name makes its link, so do not rename one without a reason.

A page without either section is valid. The builder rejects a guide or a catalog whose entry or
card is gone, so whoever removes one also fixes the step.

## Entry format

`data/wiki/entries/<topic-slug>/<YYYY-MM-DD>-<name>.md`:

```markdown
---
title: "LangSmith Align Evals calibrates judges against human labels"   # <= 110 chars
date: 2026-07-30              # date filed; must equal the filename date
theme: trusting-the-judge     # a theme key declared on the topic page
evidence: [1923a6eccdfa6038]  # 1-6 real story sids
also: [agent-evaluation]      # optional: other topics this entry is listed on
---
What the source shows, with the specific mechanism or number, then what it
changes for builders. One or two short paragraphs or a few bullets, no
headings, <= 130 words. Inline markdown: **bold**, *italic*, `code`,
[links](/topic/<slug>).
```

- **One entry per development.** A launch post and its cloud-provider
  write-up of the same launch share one entry; two unrelated papers are two
  entries.
- **Title = the claim, not the source name.** "Encoder classifiers can match
  generative judges for guardrail verdicts", not "Do Encoders Suffice?".
- `<name>` is a short kebab-case handle; the file stem is the entry's anchor on
  the topic page (`/topic/<slug>#<stem>`), so never rename a published entry.
- `also:` lists the entry on other topics' pages under *From related topics*,
  linking back to this one. Prefer it over writing a duplicate entry.
- Entries are not edited after filing except to fix an error. A newer
  development gets its own entry; it may say what it supersedes.

## Themes

A theme is a sub-thread of the topic ("Cheaper judges", "Trusting the judge").
The topic page renders entries grouped by theme, newest first, with older
entries collapsed. Keep 2-5 themes on a mature page (max 6). When a theme grows
past ~15 entries or two themes blur together, re-split or merge them: change
the `themes:` list and update each affected entry's `theme:`.

## Operations (run by `wiki-curator`)

- **ingest** — for each genuinely new on-brand story: write a new entry under
  the right topic and theme (create a theme or topic only when the cluster is
  substantial). If the entry changes the synthesis, rewrite `State of the art`
  and the theme summary within their caps, and bump `updated`. Append one short
  line to `log.md`.
- **lint** — periodic health check: orphan topics (no edges), thin/`stub`
  pages, dangling edges, evidence that no longer resolves, overviews that no
  longer match their newest entries, overgrown or blurred themes, and
  contradictions across pages.
- **query** *(later phase)* — answers worth keeping get filed back as a new page.

## Invariants `build_wiki.py` enforces

1. `slug` matches `^[a-z0-9][a-z0-9-]{0,80}$` and equals the filename stem; unique.
2. `kind ∈ {obstacle, solution}` and matches its directory; `area` is one of
   the known areas on every page.
3. Every edge resolves to an existing node of the opposite kind (no dangling
   links); edges are symmetrized regardless of which side declared them.
4. Every `evidence` sid (page and entry) resolves in `data/stories/index.json`;
   every `related_storylines` slug resolves in `data/storylines/index.json`.
5. Only the allowed sections appear, each within its word cap; `TL;DR` exists.
   A `What to do` section follows the guide rules above, and its page has a
   `question`. A `Patterns` section follows the catalog rules above.
6. 1-6 themes per page, each with a unique key, a title, and a summary within
   caps, and each used by at least one entry.
7. Every entry lives under an existing topic's `entries/<slug>/` directory, is
   named `<YYYY-MM-DD>-<name>.md` with a matching `date`, has a title within
   caps, a declared `theme`, 1-6 resolving evidence sids, a body of at most 130
   words without headings, and `also` slugs that name other existing topics.
8. Every topic a published Playbook card (`topic_url`) or Foundations concept
   (`related_topics`) links to has a page. Those links are authored in
   `data/playbook/` and `data/foundations/`; the wiki does not store them.

`build_wiki.py` reports every violation at once and exits non-zero with
`WIKI_BUILD_FAIL …`; `--slug <slug>` limits the report to one topic.

## Compiled shape (`data/wiki/index.json`)

`{generated_at, areas[], latest_entries[], nodes{slug: node}}`. Each node has
the overview `sections`, the optional `question` and `guide` (the optional
`week` as `{html}`, and `steps[]` of `{n, title, html}`, with `n: null` for
*When to stop*), the optional `patterns` (`{html, groups[]}`, each group
`{title, html, items[]}`, each item `{id, title, flow[], repeat?, html}`), `themes` (with counts), `entries` (newest first, each
with resolved evidence), `cross_entries` (entries from other topics listing this
one in `also`), the symmetrized edges, the de-duplicated `evidence` ledger, and
`updated` = the later of the page's `updated` and its newest entry date.
