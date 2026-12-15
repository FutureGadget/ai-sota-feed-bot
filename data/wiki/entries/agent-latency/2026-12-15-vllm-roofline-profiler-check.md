---
title: "A physical-bound check showed vLLM's 'slow' all-reduce was GPUs waiting on a stalled host"
date: 2026-12-15
theme: engine-architecture
evidence: [e8168087e7b54f50]
---
A TP8 profile of `gpt-oss-120b` on AMD MI355X blamed QuickReduce for nearly half of prefill time. The vLLM team's roofline arithmetic said otherwise: moving 39 MB should take **0.16-0.26 ms**, yet ranks waited **7.81 ms** for each other.

- **Real cause:** incomplete HIP graph capture and CPU contention left GPUs idle for 130-160 ms at a time.
- **Real GPU bottleneck, once fixed:** the W4A8 grouped MoE GEMM.
- **Result (vendor-reported):** up to 63% more throughput on decode-heavy and 48% on prefill-heavy configs versus the earlier published MI355X baseline.

Before rewriting a kernel the trace blames, compute the lower bound for that operation. A span far above its bound is waiting, not working.
