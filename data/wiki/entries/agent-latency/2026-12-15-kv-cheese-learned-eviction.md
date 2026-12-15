---
title: "KV-Cheese evicts about 60% of an agent's KV cache without the extra turns that heuristic eviction causes"
date: 2026-12-15
theme: kv-state
evidence: [a6bab3ee5a997a9d]
also: [context-compaction]
---
In long tool-using runs, exploratory reasoning and tool observations hold over two-thirds of resident context. Training-free eviction frees that memory but inflates model turns and tool calls, even when the pass rate looks unchanged.

KV-Cheese pairs a learned controller, which tracks episode history and committed removals in constant-size memory, with a sparse runtime that keeps logical prefix reuse, continues decoding without re-prefill and reclaims freed slots asynchronously.

Paper-reported, on SWE-Bench Pro V2:

- Matches the full-KV pass rate at about **60% eviction**, with modest trajectory overhead.
- About **40%** higher peak throughput than an elastically pooled no-eviction baseline in multi-turn serving.

When you evaluate any eviction scheme, count turns and tool calls as well as pass rate.
