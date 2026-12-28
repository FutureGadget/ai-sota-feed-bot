---
title: "vLLM Ascend runs as an out-of-tree plugin instead of a lagging fork"
date: 2026-12-28
theme: day-0-support
evidence: [c4a5622fce681274]
---
The Ascend team reports moving NPU support from a vendor fork to a Python package that vLLM discovers through `entry_points`. The package implements Platform, Worker, ModelRunner, AttentionBackend and Communicator, and maps over 30 core ops to Ascend kernels. Automated interface analysis and dual-baseline CI keep it aligned with vLLM's release cadence. The post says the same plugin model now underpins TPU, Gaudi, Spyre and Tenstorrent backends. Vendor-reported; no benchmark numbers are given.

For builders: a non-NVIDIA backend can track upstream releases without patching vLLM core, so check a backend's plugin and CI story, not only its kernels.
