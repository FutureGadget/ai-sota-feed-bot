---
title: "A custom Qwen 397B build reports 5.5+ tokens per second on 48 GB"
date: 2026-12-21
theme: engine-architecture
evidence: [a13538b5d58f1420]
---
Dan Woods reports a custom Qwen3.5-397B-A17B build running at 5.5+ tokens per second on a 48 GB M3 Max, despite 209 GB of model weights on disk, or 120 GB quantized. The build streams selected Mixture-of-Experts weights from SSD into memory on demand.

Woods used Apple's 2023 "LLM in a Flash" method and ran 90 autoresearch experiments to produce MLX, Objective-C, and Metal code. This is one custom result for memory-bound local inference, not a general serving benchmark.
