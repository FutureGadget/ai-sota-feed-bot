---
title: "The best parallelism layout for a 2.78T-parameter MoE changes with load, and KV capacity binds at peak"
date: 2026-12-11
theme: engine-architecture
evidence: [32a12b50a36d6891]
---
vLLM with Dynamo serves **Kimi K3.1 Pro** (2.78T parameters, about 105B active) on NVIDIA Vera Rubin NVL72 at up to 8.08x the per-GPU throughput of GB300 NVL72 at equal interactivity: 103.5K tokens/s per GPU at 238 tokens/s per user (vendor-reported, SemiAnalysis AgentX).

The layout is chosen per load:

- **Low concurrency:** tensor plus context parallelism spreads each prompt over 8 GPUs, because per-step latency decides speed.
- **Mid:** two 8-rank data-parallel groups beat one 16-rank group, which waits on its slowest rank at every MoE layer.
- **Peak:** the 16-rank layout wins because it leaves the most memory for cached session context.

For builders: benchmark layouts at your own concurrency; no single one wins.
