---
title: "Position-independent KV reuse speeds prefill but makes reasoning models generate longer, less accurate answers"
date: 2026-12-01
theme: kv-state
evidence: [eb3409f9305f1e0d]
also: [agent-cost]
---
A study of eight position-independent caching methods, which reuse KV chunks regardless of where they sit in the prompt, finds that at 20% recompute or less they lose accuracy on reasoning models. They also generate more tokens than full prefill, so the time saved at the start is spent again in decode. The authors propose a training-free three-step fix.

For builders: measure end-to-end latency and output length, not time to first token, before enabling chunk-reuse caching for RAG or tool results on a reasoning model.
