---
title: "Balanced average expert load hides per-step hotspots that stall MoE serving ranks"
date: 2026-12-16
theme: engine-architecture
evidence: [ce451eabc1a769e0]
---
Under expert parallelism, every rank waits for the slowest one at the MoE combine step. The vLLM team shows that standard load balancing, which evens out each expert's mean token count over a window, misses most of the variance.

- **Measured:** rank means ranged from 0.89x to 1.06x of ideal, yet the busiest rank's load in each chunk averaged **1.79x** the mean and peaked at 2.21x. Experts that activate together surge together.
- **Cov-EPLB:** places co-activated experts on different ranks, with no extra replicas. Both techniques are under review in vLLM.
- **Gain (vendor-reported, 8 B200 GPUs):** 3.29% to 5.04% prefill throughput over static placement.

The gain is small. The diagnostic matters more: a windowed average can show balance while ranks take turns running hot.
