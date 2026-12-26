---
title: "Cloudflare open-sources Infire, a Rust engine with up to 44% faster prefill than SGLang"
date: 2026-12-26
theme: engine-architecture
evidence: [69831b91e52005b6]
---
Cloudflare open-sourced Infire, the Rust LLM inference engine behind Workers AI, aimed at better GPU utilization and lower inference cost without hurting latency. Cloudflare-measured on its internal Workers AI benchmarks, running Kimi K2.7 Code on eight NVIDIA H200 GPUs, Infire reached up to about 44% faster prefill and about 14% faster decode than SGLang 0.5.18.

The write-up gives no GPU-utilization or cost figure and no comparison with vLLM. Infire does not support the latest model architectures, so Cloudflare ships it as a reference implementation, not a drop-in engine. Read it for design ideas; benchmark your own model before switching.
