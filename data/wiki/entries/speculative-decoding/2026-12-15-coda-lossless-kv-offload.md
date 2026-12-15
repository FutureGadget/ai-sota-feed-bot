---
title: "Coda pairs self-speculative decoding with host-memory KV offload and loads the full cache once per verify pass"
date: 2026-12-15
theme: agent-context
evidence: [a3e899a035c1bc5d]
also: [agent-latency]
---
Offloading the KV cache to host memory is limited by host-GPU link bandwidth, and lossy sparsity or quantization costs quality. Coda keeps a small KV subset on the GPU for sparse-attention drafting and fetches the full cache only once per verification pass, so output stays lossless.

- A log-structured cache packs GPU memory into large page-aligned segments for coalesced transfers.
- A bandwidth-aware scheduler mixes drafting and verifying requests in one forward pass.
- Layer-pipelined prefetch overlaps fetches with compute.

Built inside vLLM. Paper-reported throughput over vLLM: **1.30-2.79x** on PCIe H100 NVL and **2.16-3.44x** on GH200, and 23-48% over the best lossless offloading system.

Here speculation is what makes offloading affordable, a second reason to enable it for long contexts.
