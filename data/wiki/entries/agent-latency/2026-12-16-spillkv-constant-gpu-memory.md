---
title: "SpillKV holds GPU memory constant at any context length by teaching the model to re-read what it dropped"
date: 2026-12-16
theme: kv-state
evidence: [258c179b5029265e]
also: [agent-memory]
---
SpillKV is a four-tier memory for hybrid models: recent tokens, a fixed recurrent summary and learned verbatim passages stay on the GPU, and the full transcript is mirrored as host text. GPU memory and per-step cache reads stay O(1) in context length.

The model is trained to tell what it still holds from what has faded. It answers directly when the fact is in GPU memory, or searches the host transcript and re-reads excerpts without recomputing the prefix.

- **Recall at 4M tokens (Qwen3.5-9B):** 8 of 9 paired tests, against 1 of 9 for 16x YaRN.
- **Agents:** LongMemEval for a 35B-A3B agent rises from 20.5 to 45.3 over a matched sliding window, with a KV about 130x smaller than a 100K full cache.

Research result; no engine ships it.
