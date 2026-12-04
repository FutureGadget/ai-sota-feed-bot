---
title: "Qwen4-35B-A3B ships Apache-2.0 with a 1M context that needs 8 GiB of KV cache in vLLM"
date: 2026-12-04
theme: day-0-support
evidence: [5eca8860eaebf67e, f75d1290ecc14f50]
also: [agent-cost]
---
Alibaba's Qwen4-35B-A3B is a multimodal MoE with about 3B active parameters per token and a 20B n-gram embedding table. Day-0 support covers transformers, llama.cpp, vLLM, SGLang, and MLX.

The architecture changes the serving math. Thirty of its 40 layers are Gated DeltaNet with a fixed-size state, so only 10 sparse-attention layers keep a KV cache. vLLM reports 8 GiB of NVFP4 cache per 1M-token context against 80 GiB for full BF16 attention, and 514 tokens/s for one request on a B300 with the FP8 checkpoint. It keeps the n-gram table in host memory so a full context fits one GPU.

For builders: 1M-context self-hosting on a single GPU is now a stock recipe. The numbers are vendor-reported; test your own tool-calling workload.
