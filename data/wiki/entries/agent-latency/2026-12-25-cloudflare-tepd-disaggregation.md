---
title: "Cloudflare splits tokenization and vision encoding out of prefill, halving p95 TTFT in production"
date: 2026-12-25
theme: engine-architecture
evidence: [cc7e7e3933abac72]
---
Cloudflare's TEPD serving design runs tokenization on CPUs and vision encoding on four single-GPU replicas, separate from prefill and decode, behind a Rust load balancer. Cloudflare-measured, on 512 MP-DocVQA questions against its prefill-decode setup: 2.3x request throughput at 4 concurrent requests, 4.2x at 32, and p90 time to first token (TTFT) down from 3.16 s to 0.49 s.

On Workers AI traffic after cutover, p95 TTFT fell 51.9% (10.31 s to 4.96 s), though traffic mix and fleet size differed between windows. KV cache-aware routing lifted the GPU cache hit rate from 58.2% to 87.3%.

Not free: with million-token prompts, p50 TTFT rose from 1.01 s to 1.43 s with remote tokenization. Multimodal agents gain most; text-only serving gains little.
