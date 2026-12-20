---
title: "vLLM tests bit-exact RL rollouts across mixed NVIDIA GPUs"
date: 2026-12-20
theme: engine-architecture
evidence: [c8b0e8da07442fab]
also: [model-drift]
---
An NVIDIA, vLLM, and Inferact engineering report describes bit-exact rollout outputs across Blackwell GB200 and Hopper H200 GPUs for a 552B model, using a unified cross-generation protocol. Same-generation H20-3e and H200 outputs matched only when build, mode, and operator backend were held constant. The tested cross-generation build paid a 68-70% throughput reduction on the two Hopper SKUs. The result is a narrow vendor-reported test, but it shows that pooling different GPU generations for RL needs numerical parity checks and a throughput budget, not just compatible weights.
