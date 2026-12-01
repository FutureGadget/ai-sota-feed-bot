---
title: "vLLM moves suffix decoding onto the GPU and keeps it faster than no speculation at high load"
date: 2026-12-01
theme: draft-methods
evidence: [8f8e5493b6b64a5c]
also: [agent-latency]
---
vLLM v0.34.0 reimplements suffix decoding, a draft-model-free speculator that predicts tokens from repeated text, inside Model Runner V2 on the GPU with async scheduling. It no longer needs the Arctic Inference package. With adaptive verification the project reports **1.05–1.22x** offline throughput over the old version up to 64 concurrent requests and **1.19–1.33x** at 128–256. The old version fell behind plain decoding at high load; the new one stays ahead.

For builders: agent workloads repeat code, JSON, and tool output, which is where suffix decoding pays. It now costs no extra model and no longer loses at high concurrency.
