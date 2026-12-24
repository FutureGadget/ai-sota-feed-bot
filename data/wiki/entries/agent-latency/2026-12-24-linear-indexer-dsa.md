---
title: "Linear Indexer cuts DeepSeek sparse-attention indexer cost 10x at 256K context"
date: 2026-12-24
theme: less-work-per-step
evidence: [1c0f4b0833e686e7]
---
DeepSeek's Lightning Indexer scores every query against all visible keys, and at 256K context it takes **33.3% of prefill GPU busy time** on DeepSeek-V4-Flash. The authors find its head-wise ReLUs can be removed with retrieval largely intact, which lets them fold the 64 weighted query heads into one before the scan.

The method is training-free. On NVIDIA H20 GPUs at 256K, direct mode gives a 10.4x indexer speedup and 1.39x faster end-to-end time to first token (TTFT); on DeepSeek-V3.2 at 128K it gives 1.73x TTFT. Quality stays comparable on LongBench-v2 and RULER. Paper-reported, accepted at ICLR 2027.

For long-context agent serving, prefill time to first token is now partly an indexer problem, not only an attention one.
