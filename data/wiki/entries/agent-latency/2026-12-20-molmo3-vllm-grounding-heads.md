---
title: "Molmo 3's pointing heads need per-request state in vLLM"
date: 2026-12-20
theme: day-0-support
evidence: [26040c66e29ca444]
---
AllenAI's Molmo 3 adds attention-based pointing and segmentation heads to a vision-language model. Its vLLM port carries image features and generated location IDs through prefill, decode, and request replay, using vLLM-Omni's per-request state support. The port defaults to CPU offload and can instead account for grounding state in a GPU KV group. It currently lacks vLLM's full and piecewise compilation modes, prefix caching, pipeline parallelism, speculative decoding, and beam search. New model support can therefore require runtime state plumbing and trade away engine features, even when the core checkpoint loads.
