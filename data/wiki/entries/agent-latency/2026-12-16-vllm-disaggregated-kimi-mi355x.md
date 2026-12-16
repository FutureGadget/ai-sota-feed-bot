---
title: "Splitting prefill and decode across nodes lifts vLLM tokens per dollar 22-48% on Kimi K3.1 Pro"
date: 2026-12-16
theme: engine-architecture
evidence: [53b38697f225b580]
---
The vLLM team moved Kimi K3.1 Pro on AMD MI355X from one 8-GPU node to multi-node disaggregated inference. Vendor-reported on InferenceX at $1.50 per GPU-hour: **+21.9% to +48.4% tokens per dollar** at matched interactivity, for example 25.75M to 38.01M at about 104 tok/s per user.

- **Ratio follows the target:** one prefill node per one to three decode nodes for interactive traffic, 2:3 at concurrency 264.
- **Evicted KV goes to host DRAM** (about 1.8 TB per node) instead of being recomputed.
- **Cost of the fastest recipe:** 335 tok/s per user, but P90 time to first token rises from 1.81 s to 27.6 s.

Pick the prefill-to-decode ratio per latency target; a single ratio strands GPUs at one end of the curve.
