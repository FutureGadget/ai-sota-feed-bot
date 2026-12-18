---
title: "vLLM Ascend moves hot MoE experts live, layer by layer, without stalling decode"
date: 2026-12-18
theme: engine-architecture
evidence: [9f7b80310d688c7a]
---
Expert-parallel MoE serving runs at the pace of its busiest NPU. vLLM Ascend's EPLB replicates hot experts onto idle devices while serving continues:

- **Async movement:** a background worker copies expert weights one layer at a time; the main thread commits a layer only between forward steps.
- **STAIR placement:** scores ranks with mean plus variance and expert co-activation, splits experts that spike together, and rebalances only when balance drops below 0.95. It rejects layouts that worsen mean or P95 imbalance.
- **Results (vendor-reported, one EP8 node):** **+7.5%** throughput, mean TPOT 105.6 to 97.3 ms, P99 inter-token latency down 17% across 11 live migrations.

It builds on the [co-activation finding](/topic/agent-latency#2026-12-16-cov-eplb-step-spikes): placement must follow per-step spikes, not windowed averages.
