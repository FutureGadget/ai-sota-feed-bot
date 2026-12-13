---
title: "FDABench2: reused procedures cut data-agent tool calls 81%; old knowledge misfires after the data changes"
date: 2026-12-13
theme: measuring-memory
evidence: [9ea35d0f6ee748d5]
also: [agent-benchmarks]
---
FDABench2 scores whether a data agent learns across a workload, not each query alone: 742 queries in 84 workloads over 15 enterprise data spaces, run on thirteen models, six harnesses and four memory mechanisms.

- **Procedural reuse:** cut tool calls by **81%** and cost by **60%** on FDABench2-Full.
- **Relevant experience:** experience holding the needed domain knowledge raised accuracy 15 to 28 points over unrelated experience from the same data space, for twelve of thirteen models.
- **Change:** few agents answered correctly both before and after a data space change. Most failures applied knowledge where it no longer held.

Memory pays on repeated workloads, and invalidation is the unsolved half. Test memory with a before-and-after change case, not only recall.
