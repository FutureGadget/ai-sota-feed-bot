---
title: "One set of weights drafts by diffusion and verifies autoregressively in a single forward pass"
date: 2026-12-11
theme: draft-methods
evidence: [5c78dedf260d6ba3]
also: [agent-latency]
---
Zyphra's **ZAYA1.5-8B-Diffusion** (8.8B total, 1.3B active parameters) removes the separate draft model: each forward pass verifies the current draft token by token and drafts the next 7 tokens with a masked-diffusion block. vLLM supports it on day 0 on NVIDIA Blackwell, H200, DGX Spark and AMD MI355X/MI350X.

vLLM-reported, against the same model decoding autoregressively:

- **EnterpriseOps-Gym** (649 multi-step tool-calling tasks): finished 3.1x faster on GB200 at the same score.
- **One GB300:** 2.2x the throughput at 1 request, 1.7x at 128.

Limits: on AMD the mode serves at most 256 requests at a time, and DGX Spark needs fewer than 32 in flight.
