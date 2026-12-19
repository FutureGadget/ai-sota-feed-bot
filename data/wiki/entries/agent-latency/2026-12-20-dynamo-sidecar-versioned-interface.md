---
title: "A versioned gRPC sidecar decouples Dynamo from inference-engine releases"
date: 2026-12-20
theme: engine-architecture
evidence: [01e93580bc305207]
---
NVIDIA Dynamo 1.8 adds a Rust sidecar that forwards requests over a public, versioned gRPC interface to an unmodified inference-engine container. Operators can update Dynamo and compatible vLLM, SGLang, or TensorRT-LLM engines independently. NVIDIA reports 20% more tokens at high concurrency on GB200 NVL72, with 2 ms of added request latency in its AgentX test; that result is vendor-reported and workload-specific.
