---
title: "BigRabbit sizes the batch to GPU memory left after the expert cache and beats continuous batching"
date: 2026-12-16
theme: concurrent-serving
evidence: [5682476f4c6b745d]
also: [agent-latency]
---
Self-hosted MoE models on consumer GPUs keep only an expert cache on the GPU, and it competes with request state for memory. Decode throughput therefore peaks at an interior batch size that shrinks as contexts grow. Serial execution forfeits up to 6.35x throughput; datacenter-style continuous batching loses up to 1.86x.

BigRabbit predicts expert misses from two workload parameters, tracks the best batch size online, and moves GPU memory between request state and the expert cache without copying. Surplus requests pause to host memory instead of being recomputed.

- **Result:** up to 1.75x the decode throughput of Strata, the fastest open-source baseline, on three consumer GPUs and 35B to 320B models.
- **Multi-agent build:** 1.13x faster than tuned Strata.

On a local MoE model, more concurrency is not always faster.
