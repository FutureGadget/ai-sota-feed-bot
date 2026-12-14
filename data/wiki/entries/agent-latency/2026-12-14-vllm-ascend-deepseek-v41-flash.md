---
title: "vLLM Ascend serves DeepSeek-V4.1-Flash at 6,605 tok/s per NPU on 64 Atlas 950 NPUs, with synthetic inputs"
date: 2026-12-14
theme: day-0-support
evidence: [6bfd82d25488aa04]
also: [speculative-decoding]
---
The vLLM team benchmarked DeepSeek-V4.1-Flash decode on a 64-NPU Atlas 950 SuperPoD (project-reported).

- **Throughput:** 6,604.65 output tokens/s per NPU at 32 concurrent requests per NPU, up 93.7% from the 8-NPU expert-parallel setup. Mean decode step fell from 30.13 ms to 15.80 ms.
- **Where it came from:** spreading 384 routed experts over more devices cut MoE time from 18.16 ms to 5.06 ms per step. The rest of the model stayed near 8 ms, so wider groups return less: 32 to 64 NPUs added 10.29%.
- **Host side:** batched KV metadata kernels cut median step latency 20% at 8 requests per rank.

The 128K input uses mock KV and a synthetic draft acceptance of 3.25. Read it as a decode ceiling, not a production number.
