---
title: "DEFECT stores the KV cache at 2.13 bits per element by allocating precision per RoPE pair"
date: 2026-12-15
theme: kv-state
evidence: [b86ca8b0e4c9eeb8]
---
DEFECT quantizes keys in the unit RoPE already couples: each pre-RoPE coordinate pair gets its own two-dimensional codebook. Offline calibration weights reconstruction error by query energy, and a global solver assigns mixed precision across heads under a target budget. Keys are reconstructed inside a fused Triton attention decoder.

Paper-reported:

- **2.13 bits per element**, competitive with baselines at 2.41-4.61 on retrieval and reasoning tasks.
- **7.33x** less measured KV storage than a BF16 cache.
- Up to **1.59x** end-to-end speedup at large batch sizes on one A800.

It needs an offline calibration pass per model. In return, a fixed memory budget holds longer contexts.
