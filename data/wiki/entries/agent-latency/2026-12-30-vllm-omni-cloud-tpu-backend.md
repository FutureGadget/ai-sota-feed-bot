---
title: "vLLM-Omni runs image and video diffusion on Cloud TPU v7x, with correctness checks but no speed numbers"
date: 2026-12-30
theme: day-0-support
evidence: [06f0c76680369c0b]
---
The vLLM team shipped a Cloud TPU backend for vLLM-Omni as the `vllm-omni-torchtpu` 0.34.0 package. Its pipelines and schedulers run unmodified on TPU v7x (Ironwood), with diffusion stage support for FLUX, Qwen-Image, Wan and LTX-2. Speed comes from Pallas attention kernels, opt-in compilation and parallel execution.

The post gives no throughput, latency or speedup figures and names no baseline. Its only validation is correctness: outputs are checked against reference results from diffusers in per-PR and nightly CI on TPU v7x.

For builders: this is hardware support, not a measured gain. Benchmark your own workload before moving media generation to TPU.
