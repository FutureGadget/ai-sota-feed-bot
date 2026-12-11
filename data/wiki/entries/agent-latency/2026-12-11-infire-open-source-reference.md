---
title: "Cloudflare open-sources Infire, a Rust engine with RDMA prefill/decode handoff, as a reference, not a product"
date: 2026-12-11
theme: engine-architecture
evidence: [a31a550b7fe080ec]
---
Cloudflare released **Infire** as a reference implementation and says it is a generation behind popular engines in model and feature support. What it shows (Cloudflare-reported):

- **Speed:** on Kimi K2.7 Code with 8x H200, up to about 44% faster prefill and 14% faster decode than SGLang 0.5.18 at high concurrency.
- **Disaggregation:** a router sends each request to separate prefill and decode servers. Prefill fills the KV cache and transfers it over RDMA after both sides match token counts and a token-ID digest.
- **Caveat:** the prefill/decode link has no application-layer authentication, so it must stay on a private network.

For builders: read it for the KV-transfer protocol; do not plan production on it.
