---
title: "RebaseKV decodes from an inherited cache during agent handoffs, cutting first-token latency 2.95x"
date: 2026-11-30
theme: kv-state
evidence: [6d1ee99f63f1d42a]
also: [multi-agent]
---
Each handoff in a multi-agent pipeline re-prefills the next agent's context. RebaseKV is training-free: the next agent starts decoding from a position-adjusted copy of the previous agent's KV cache while the exact prefill runs concurrently, then aligns to it. The authors report **2.95x** lower first-token latency in a five-agent GSM8K pipeline.

For builders: handoff prefill is a per-hop tax that grows with agent count. The method needs serving-engine access, so it applies to self-hosted stacks; the reported gain is on a short arithmetic benchmark, not long tool-heavy contexts.
