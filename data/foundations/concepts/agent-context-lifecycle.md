---
slug: agent-context-lifecycle
title: "Why does adding more context sometimes hurt an agent?"
question: "Why does adding more context sometimes hurt an agent?"
summary: "Most production agent failures trace back to unmanaged context, not weak reasoning. Manage context as a lifecycle and keep the raw history retrievable outside the window: compaction commits to what survives before the agent knows which fact a later step needs."
status: active
cluster: memory
updated: 2026-12-16
audience: "strong-software-engineer"
math_depth: ""
related_topics: [agent-memory, agent-cost, context-compaction]
related_playbook_cards: [pb-context-lifecycle-not-storage]
related_storylines: []
evidence:
  - id: menlo-context-lifecycle-2026
    kind: benchmark-result
    title: "Agentic Context Management: Solving Agent Memory and Cost by Treating Them as Lifecycle and Architecture Problems"
    url: "http://arxiv.org/abs/2607.21503"
    sid: "fae52c3b17c1c504"
    added: 2026-07-24
    note: "Splits context management into five primitives: architecting, ingesting, scoping, anticipating, compacting. Naive accumulation grows session token cost quadratically with turns; plain summarization flattens it to linear but hits an accuracy cliff as facts and provenance drop. Only compaction validated against what must survive avoids both. The reference implementation (Maximem Synap) reports 92% on LongMemEval and 93.2% on LoCoMo; the authors note those benchmarks ignore latency, token efficiency, and context-rot resistance."
  - id: openai-2026-arc-agi-3-retained-reasoning-compaction
    kind: primary-doc
    title: "How enabling two settings tripled our scores on the ARC-AGI-3 benchmark"
    url: "https://openai.com/index/how-two-settings-tripled-our-arc-agi-3-scores"
    sid: "265c6a0134aba9b6"
    added: 2026-07-31
    note: "GPT-5.6 Sol went from 13.3% to 38.3% on the ARC-AGI-3 public set after two harness settings: retained reasoning (chaining previous_response_id so reasoning carries across turns) and compaction (summarizing dialogue state instead of hard-truncating past roughly 175K characters). Output tokens per game fell about 6x. Vendor-reported on OpenAI's own harness, not an independently verified leaderboard entry."
  - id: gaggar-2026-protocol-preserving-context-trimming
    kind: benchmark-result
    title: "Protocol-Preserving Context Trimming for Agentic Workflows: Benefits, Failure Regimes, and Budget Guardrails"
    url: "http://arxiv.org/abs/2609.16461v1"
    sid: "a3b54d5a91acaa5a"
    added: 2026-09-23
    note: "Compares five trimming strategies. Recency, relevance, and summarization saved about 60% of tokens but reached only 66.6-77.3% task success. Protocol-aware trimming reached 92.2%; adaptive budget guardrails reached 96.0% success and 1.0% cascading failure at 56.0% savings. Retained budgets at or below 25% raised failure odds 10.92-fold versus 50% or more (p < 0.001); safe thresholds rose with workflow complexity. Single-author study on its own workflow suite, so treat odds ratios as directional."
  - id: agent-context-lifecycle-editorial-synthesis
    kind: editorial-inference
    title: "Lifecycle framing vs. single-stage fixes"
    added: 2026-07-24
    note: "Editorial synthesis: a summarizer alone addresses only the compacting stage of the five-stage lifecycle. Ingestion and scoping stay unmanaged, which is why teams that bolt on summarization as their only context-cost fix keep hitting the same accuracy cliff."
  - id: langchain-2026-context-engineering-retrieval
    kind: production-field-report
    title: "Context Engineering for AI Agents Starts with Retrieval"
    url: "https://www.langchain.com/blog/context-engineering-starts-with-retrieval"
    sid: "b0133c74d1515b7b"
    added: 2026-10-23
    note: "LangChain's Deep Agents harness gates what enters context: read_file returns 100 lines by default, tool results over about 20,000 tokens are offloaded to a file with a path and preview, and subagents each read one retrieved file and return only key facts and a source URL. Retrieved text is treated as untrusted. Vendor engineering write-up; reports configuration values, not benchmark results."
  - id: chen-2026-catch-trajectory-context
    kind: benchmark-result
    title: "CATCH: Counterfactual Assessment of Trajectory Context Handling for Long-Horizon Agents"
    url: "http://arxiv.org/abs/2612.15367v1"
    sid: "684924110d5a2da3"
    added: 2026-12-16
    note: "AAAI 2027 benchmark in which each of fourteen context-management routes commits what stays accessible before the probe is revealed, over 32K-128K-token trajectories. Pre-probe active-context routes reach 0-26.3% paired compositional success; post-probe retrieval over raw history reaches 81.3-98.8%. On the semantic-hard split, lexical and dense retrieval fall to 13.8-21.3% while one generated-query route reaches 86.3%. Structured-memory routes recover more state-correct pairs than state-and-action-correct pairs."
  - id: sokolov-2026-evidence-retention-compression
    kind: benchmark-result
    title: "Testing Context Compression for Long AI Agent Runs: An Evidence-Retention Benchmark"
    url: "http://arxiv.org/abs/2612.22551v1"
    sid: "26c17901f8c4861f"
    added: 2026-12-16
    note: "Holds every compressor to about the same token savings and scores surviving gold evidence separately from the answer. Retention ran from none to all of the evidence, and the best method depended on where evidence sat: marker filters kept logs and code, record-aware preservation kept structured records, and no method kept more than about two thirds of facts spread through prose. A model-written summary added names the agent records never contained. Single-author preprint; cases and frozen predictions released."
  - id: strands-2026-context-archive
    kind: production-field-report
    title: "Dropped, never forgotten: the context engine behind the Strands harness"
    url: "https://strandsagents.com/blog/jit-context-retrieval"
    sid: "9a3202b3bb155544"
    added: 2026-12-16
    note: "The Strands harness cuts tool results over 1,500 tokens to a 750-token preview, summarizes at 85% window utilization, and keeps a lossless archive the agent retrieves from by pattern or line range. On 642 SWE-bench Pro v2 tasks with GPT-5.6, input tokens fell 46% (553M to 301M) and overflow crashes went from 17 to 0; score excluding errored trials was 90.0% without it and 90.6% with it. Vendor-run benchmark on its own harness."
---

## Builder consequence

When an agent fails on long-running tasks, the fix is usually rearranging what is in its context, not making it reason better. A summarizer alone treats one stage of a five-stage lifecycle. It also decides what survives before the agent knows what a later step will need, so keep the full history retrievable outside the window instead of trusting the summary.

## Short answer

Production agent failures mostly come from unmanaged context, not weak reasoning. Treat context as something you architect, ingest, scope, anticipate, and compact, not a log you truncate when it fills up.

- Naive accumulation grows token cost quadratically with turns.
- Plain summarization makes cost linear but loses facts past a threshold.
- Compaction is a bet placed before the question arrives. In the CATCH benchmark, routes that committed their context first reached 0-26.3% success; retrieval over raw history afterwards reached 81.3-98.8%.

Shrink the window, but keep a lossless archive the agent can query. The window budget is still a reliability parameter: one trimming study found budgets at or below 25% raised failure odds nearly 11-fold.

## Builder model

Treat context as a working set, not a transcript. Five decisions shape it:

1. **Architect** — what structure holds it (flat log vs. structured fact store).
2. **Ingest** — what may enter, and in what form.
3. **Scope** — what is relevant to this step versus the whole session.
4. **Anticipate** — what to prefetch before it is needed.
5. **Compact** — how to shrink it without losing the provenance of kept facts.

Skipping straight to step 5 is the common mistake.

## Mechanism

**Cost grows quadratically.** Each turn re-sends the accumulated history, so total session cost grows with the square of turn count.

**Summarization is lossy with a cliff.** Collapsing history flattens cost to linear, but each pass can drop exact numbers and where a fact came from. Performance holds until too much is gone, then falls sharply.

**The compactor chooses before the question exists.** CATCH makes each context route commit what stays accessible before a late probe is revealed. Active-context routes reached 0-26.3% paired success; retrieval over the raw history after the probe reached 81.3-98.8%. No summary can be validated against a need nobody has stated yet. Raw access is not enough either: on semantically hard probes, lexical and dense retrieval fell to 13.8-21.3% while a generated-query route reached 86.3%.

**Equal savings hide unequal losses.** An evidence-retention benchmark held compressors to about the same token savings, and the share of gold evidence kept ran from none to all. Which method won depended on where the evidence sat; none kept more than about two thirds of facts spread through prose.

**An archive makes the loss recoverable.** Strands replaces bulky tool output with a preview and keeps the full block in storage for the agent to fetch. On 642 SWE-bench Pro v2 tasks, input tokens fell 46% and overflow crashes went from 17 to 0, with accuracy within 0.6 points (vendor-run).

**Harness choices look like capability limits.** OpenAI's ARC-AGI-3 write-up shows a stock harness discarding the model's reasoning after every move. Retaining it and summarizing instead of hard-truncating took GPT-5.6 Sol from 13.3% to 38.3% (vendor-reported).

**Cutting the right tokens beats cutting the most.** In a trimming study, recency, relevance, and summarization strategies saved about 60% of tokens but reached only 66.6-77.3% task success. Protocol-preserving trimming reached 92.2%, and an adaptive budget floor reached 96.0% at 56% savings. The safe floor rises with workflow complexity.

## How to apply

- **Choose the context structure first.** Decide between a session log and a structured fact store before writing a summarizer; that choice determines what is recoverable later.
- **Keep a lossless archive outside the window.** Replace large tool results with a preview plus a reference, and give the agent a tool that fetches the full block by pattern or line range.
- **Match the compressor to the material.** Use marker filters for logs and code and record-aware preservation for structured records. Expect facts spread through prose to lose the most.
- **Score retention separately from the answer.** Name the evidence a later step needs, compact, then count what survived. Reveal the test question only after compaction ran.
- **Test archive retrieval on paraphrased queries.** Keyword and embedding search missed most semantically hard probes in CATCH.
- **Compact on a utilization threshold**, before an overflow error wastes a turn.
- **Carry reasoning across turns.** Prefer response chaining or retained state over replaying raw history.
- **Keep retained budgets at 50% or more.** If you must go lower, use protocol-aware trimming, and set the floor per workflow-complexity class.
- **Measure latency and token cost next to recall.** Watch per-turn token cost: a rising marginal cost is the earliest sign of naive accumulation.

## Failure modes

- Treating "add a summarizer" as the whole fix while ingestion and scoping stay ungoverned.
- Validating a compactor only on questions that were known when it ran.
- Comparing compressors by tokens saved against a task score: equal savings kept anywhere from none to all of the evidence.
- Trusting a model-written summary as a record. In one benchmark it added names the source never contained.
- Storing an archive but giving the agent only keyword search over it.
- Treating quadratic cost growth as a serving problem that caching or batching can fix.
- Discarding reasoning between turns and blaming the resulting cold restarts on the model.
- Citing a self-reported, own-harness score jump as a verified capability gain.
- Using one fixed retained-context floor for workflows of different complexity.

## Related

- [/topic/agent-memory](/topic/agent-memory) — why agents forget across steps and sessions.
- [/topic/agent-cost](/topic/agent-cost) — why token cost tracks agent behavior.
- `context-compaction-safety` — compaction breaking safety constraints instead of recall.
