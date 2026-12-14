---
title: "On Qwen3.8-27B, draft length 7 is fastest for one stream and loses to length 2 at high concurrency"
date: 2026-12-14
theme: draft-methods
evidence: [8efff3d26c6271d6]
also: [agent-latency]
---
Neutree tuned vLLM for FP8 Qwen3.8-27B on one RTX Pro 6000 (vendor-reported, one workload).

- **Single stream:** 79.6 to 137.7 tokens/s, mostly from more accepted tokens per step with less data moved.
- **Concurrency:** capacity at 50 tokens/s per session rose from about 14 to 33-34 requests. Draft length 7 lost to 2, because rejected tokens still cost verification compute.
- **Backend:** Marlin gained 2.9% single-stream and was about 24% slower at concurrency 64.
- **Memory:** a KV block-size mismatch between drafter and target wasted padding. `--block-size 64` raised maximum concurrency from 31 to 95 at draft length 7.

Tune speculation for the concurrency you serve. Some gains needed engine changes, not flags.
