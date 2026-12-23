---
title: "vLLM ships day-0 GLM-5.4, a looped decoder that reuses 28 layers per token"
date: 2026-12-23
theme: day-0-support
evidence: [68ba0a3692ad2de6]
---
vLLM supports Z.ai's GLM-5.4 on release: a multimodal MoE with 754B total and about 32B active parameters and a 1M-token context. Its 28 middle decoder layers run twice, so each token gets 106 layers of compute from 78 stored layers.

vLLM reports, on GB300 with an MXFP8 checkpoint, a P90 of 465 tokens/s per user for one agentic session and 65K tokens/s per GPU at high concurrency on SemiAnalysis's AgentX workload (vendor-reported). Prefill/decode disaggregation presets are in the recipe.

For builders: looped layers raise compute per token without raising weight memory, so capacity plans based on checkpoint size undercount.
