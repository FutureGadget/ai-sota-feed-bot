---
title: "MISO runs 16 internal-state quality probes inside vLLM for under 4% decode overhead"
date: 2026-12-03
theme: monitoring-limits
evidence: [8bbb2d7583ccaa2c]
also: [llm-as-judge]
---
Activation probes can flag hallucination, unsafe output and prompt injection mid-generation for far less than a text judge. Serving engines replay CUDA graphs over batched requests, so reaching activations has meant breaking graph replay or slowing every step. MISO compiles all active monitors into a per-step capture plan, captures each needed activation once inside the unchanged graph, and shares it across monitors.

On vLLM it adds at most 0.4% median TPOT by default and 1.4-3.8% with 16 monitors, against 8.6-13.4% for in-graph kernels that support only 9 of them. It exports 67x fewer bytes than static capture. A guard built on it cut hijacking propagation in AutoGen from 52% to 8%.

For builders: online quality monitoring can live in the serving engine, not only in post-hoc judges.
