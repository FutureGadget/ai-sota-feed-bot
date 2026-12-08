---
title: "vLLM sleep now leaves 3 MiB per GPU, so a colocated trainer gets the whole card"
date: 2026-12-08
theme: fleet-density
evidence: [acaf7f17f3ed1766]
also: [agent-latency]
---
vLLM, with NVIDIA and Alibaba Cloud, cut the GPU memory a sleeping server holds from 16,730 MiB to 3 MiB on the busiest GPU (DeepSeek-V4.1-Flash, DP4EP4, one GB300 node). Level-1 sleep already moved weights to host memory; the rest came from dropping CUDA contexts in API servers and checkpointing each worker's remaining GPU state to host RAM with the CUDA driver.

After the first cycle, sleep takes 3-6 s and wake 4-7 s. A restart costs 135-175 s to load weights plus 79-118 s to recapture CUDA graphs.

The trainer gain is modest: fitting micro-batch 2 was worth 6-7% tokens/s, and freeing more added under 1%. Checkpointing with DP+EP still needs patches from a fork and open NCCL PRs.
