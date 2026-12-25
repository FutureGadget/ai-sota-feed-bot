---
slug: agent-cost
kind: obstacle
title: "Agent token costs are unpredictable and easily run away"
question: "How do I reduce the cost of my AI agent?"
area: cost
status: active
solutions: [cost-controls, context-compaction, agent-orchestration]
obstacles: []
related_storylines: []
evidence: []
updated: 2026-12-25
themes:
  - key: harness-and-context
    title: Harness, environment, and topology drive the per-step bill
    summary: What the harness re-sends, fetches, and repeats each turn sets most of the bill; tool-instruction tuning, environment cleanup, graph-indexed code retrieval, batching, and replaying stable jobs as code beat model swaps.
  - key: trimming-context
    title: Trimming context and reasoning without breaking the task
    summary: Validated compaction and judged token-waste pruning cut 40-50% of tokens, but naive truncation, dropped protocol messages, and shorter outputs can raise total task cost.
  - key: cheaper-models
    title: Downshifting to cheaper models, costed on total tokens
    summary: Contracts and harness tuning let cheaper models take frontier work at 5-8x lower cost, but quantization and hallucinations can claw the discount back in extra tokens.
  - key: routing
    title: Routing each turn to the cheapest model that can handle it
    summary: Vendor tests find most agent turns don't need a frontier model and report 42-74% lower cost, one of them for six points of accuracy; generic routers often fail to beat the single best model.
  - key: caching-and-serving
    title: Caching and serving efficiency set the floor price
    summary: Prompt caching at 90%+ hit rates, KV-cache offload, GPU packing, and pay-for-use runtimes cut fixed cost by large factors before any model choice.
  - key: price-curve
    title: Falling token prices, rising workflow spend
    summary: Frontier and open-weight per-token prices fall together and open weights now win gateway traffic, yet spend per agentic workflow is forecast to keep climbing.
---

## TL;DR
A chatbot turn costs a predictable number of tokens; an agent can loop, re-read
its whole context every step, spawn sub-agents, and call a model to grade its
own work. The bill is a function of *behavior*, not request count, so one
misbehaving run or one topology choice can multiply spend before anyone sees
the invoice.

## What to do
### 1. Cap each run, then find the biggest line on the bill
**Do:** Refuse calls [at a hard spend ceiling per run](/topic/cost-controls#pb-hard-budget-caps).
Log task ID, model, fresh input, cache reads, cache writes and output on every
call. Split a week of spend:

- mostly fresh input: steps two and four
- mostly output: step five
- mostly failed runs: fix those first

**Saves:** Shows which step pays. In one benchmark of open-weight models,
[64.5% of spend](/topic/agent-cost#2026-11-17-harness-cost-rank-moves-with-model)
went to failed runs.

**Risk:** A tight cap kills good runs. Set it above your costliest success.

### 2. Make the prompt cache hit
**Do:** Order each request: tools, system prompt, history, then whatever changes.
Append to history, never edit it. A timestamp near the top, a changed tool list,
a model switch and, on some models, a changed effort setting all break the prefix.

- **Price:** Claude charges 1.25x the input price to write a five-minute cache,
  2x for one hour, and 0.1x or less to read
  ([Claude docs, December 25, 2026](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)).
  GPT-5.6 and later charge 1.25x to write for 30 minutes and 0.1x or less to read
  ([OpenAI docs, December 23, 2026](https://developers.openai.com/api/docs/guides/prompt-caching)).
- **Check:** hit rate is cached tokens over all input tokens. Claude:
  `cache_read_input_tokens / (cache_read_input_tokens + cache_creation_input_tokens + input_tokens)`.
  OpenAI: `cached_tokens / input_tokens`.
  [Alert when it stays near zero](/topic/agent-cost#pb-audit-prompt-cache-integration).

**Saves:** Anthropic prices [2.8M input tokens at $11.20 uncached and $1.62 at a 90% hit rate](/topic/agent-cost#2026-09-23-opus-55-task-cost)
(Opus 5.5 list price, input only).

**Risk:** Quality is safe, but [misses raise no error](/topic/agent-cost#2026-10-29-cachelint-silent-misintegration),
and a pause past the cache lifetime pays for a full write again.

### 3. Batch the work nobody waits for
**Do:** Send nightly evals and bulk summaries to a batch API.

**Saves:** [50% on Claude](https://platform.claude.com/docs/en/build-with-claude/batch-processing).

**Risk:** Results can take [up to 24 hours](https://platform.claude.com/docs/en/build-with-claude/batch-processing),
too slow for a live loop.

### 4. Send less: old rules first, then bulky tool output
**Do:** Remove [one old rule, reviewer or forced re-check at a time](/topic/agent-cost#pb-audit-harness-for-stale-scaffolding)
and rerun your evals. Then replace
[tool results over 1,500 tokens with a preview](/topic/context-compaction#pb-truncate-tool-output-keep-archive)
as they arrive, plus a tool that fetches the rest.

**Saves:** A reviewer on every tool call added
[about 89% to cost with no accuracy gain](/topic/agent-cost#2026-12-09-harness-rituals-cost)
(Anthropic's small test). Previews plus history
summaries cut input tokens
[46% over 642 coding tasks](/topic/context-compaction#pb-truncate-tool-output-keep-archive)
(Strands' benchmark).

**Risk:** Shortened output can
[raise the cost of the whole task](/topic/agent-cost#2026-09-05-copilot-shorter-output-costs-more)
when the agent fetches the missing part again. Leave source code whole.

### 5. Lower reasoning effort where it changes nothing
**Do:** Test your tasks at low, medium and high effort. Keep the lowest that
passes per task type, and hold it for the whole conversation.

**Saves:** At the lowest setting, four of seven top models kept
[at least 80% of their score for half the cost or less](/topic/agent-cost#2026-12-13-reasoning-effort-before-model-switch)
(Vals AI).

**Risk:** Hard work suffers. Legal research
[gained 19 points from more reasoning](/topic/agent-cost#2026-12-13-reasoning-effort-before-model-switch).

### 6. Route to a cheaper model last
**Do:** Try one cheaper model for everything. If some tasks fail,
[pick the model once per thread](/topic/agent-cost#pb-route-models-in-harness)
and A/B it on finished tasks.

**Saves:** These vendors measured their own agents:

- LangChain: [only 7% of turns needed a frontier model, and routing cost 74% less for six points of accuracy](/topic/agent-cost#2026-08-12-switchyard-7-percent-frontier).
- LangChain, one choice per thread: [64% lower median cost, no measurable quality change](/topic/agent-cost#2026-10-02-open-swe-harness-router).
- Databricks: [82% of sessions ran on a frontier model, 12% needed the best one](/topic/agent-cost#2026-12-10-databricks-smart-router-usage-gap).

**Risk:** Across 66 models, generic routers
[rarely beat the single best model](/topic/agent-cost#2026-11-27-routeability-audit).
A switch inside a thread [pays for the history again](/topic/agent-cost#2026-12-08-relay-router-cache-aware-handoff).

### When to stop
After each step, compare cost per finished task on the same tasks, not token
price. Undo the step if the pass rate drops. Stop when the next step saves less
than it takes to build. If failed runs lead the bill, work on success: caching
cut one team's cost per pull request about threefold, yet
[45% of spend still bought no merge](/topic/agent-cost#2026-12-07-mergecrew-cache-reads).

## State of the art
**Per-token prices are falling, but per-task spend is not.** Frontier and
open-weight prices drop together, yet Gartner forecasts cost per agentic
workflow rising more than fivefold through 2028, because spend scales with
steps and tool calls. The deliverable is a cost model per task, not a price
list.

Teams pull five levers. The plan above orders them by safety first:

- **Cache the stable prefix.** An agent re-sends its system prompt, tool
  schemas, and history every turn. Production setups report 90-99% cache
  hits, and Anthropic's worked example shows one session at $11.20 uncached
  versus $1.62 cached.
- **Shrink what the agent re-reads.** Fewer standing rules, validated
  compaction, leaner fetched content, and batching independent tasks into
  one verified request attack the per-step bill. Code graphs can replace
  repeated repository scans. Naive truncation backfires: agents re-fetch
  what was cut, so keep the full copy retrievable.
- **Lower reasoning effort per task type.** The cheapest setting often keeps
  most of the score, but hard tasks lose.
- **Route per task.** One benchmark found only 7% of agent turns needed a
  frontier model, and routing cut its cost 74% for six points of accuracy.
  Across 66 LLMs, generic routers rarely beat the single best model.
- **Downshift with guardrails.** Boundary contracts and harness tuning let
  cheap models match frontier runs at several times lower cost.

**Cost every downshift on total tokens, not sticker price.** Quantized
reasoning models emit more tokens, cheaper models hallucinate more, and
truncation triggers retries. Each can erase the discount. Billing data
backs the routing case: a weeks-old frontier model took 3.5% of one vendor's
spend.

**The open problem is accounting at the right unit.** Most reported savings
are vendor-measured, offline, or single-customer. Mid-thread re-routing is
unsolved, and runaway spend remains the default without an enforced cap
(see [cost controls](/topic/cost-controls)). Self-hosters face a parallel
floor: GPU utilization, KV-cache placement, and runtime billing often matter
more than list price.

## Why it matters for platform engineers
This is the obstacle that turns a working demo into an unaffordable product.

Make spend observable per task and per user, and set budgets and caps before
a loop runs away. Then treat architecture as the main cost control: compact
vs. retrieve, single-agent vs. orchestrated, frontier vs. routed or
fine-tuned models. The biggest savings come from *how* the agent is built,
not from shaving the model price.

Cost, latency, and reliability trade against each other, so the deliverable
is a cost model you re-run on each model release, not a one-time
optimization. See [context compaction](/topic/context-compaction) and
[orchestration](/topic/agent-orchestration).
