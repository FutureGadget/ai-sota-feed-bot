---
title: "Confidential VMs and an append-only log make benchmark scores publicly checkable at 8-32% overhead"
date: 2026-12-08
theme: trusting-the-score
evidence: [b29d49d08655f1d3]
---
BenchCT borrows certificate transparency for benchmark results. A model authority runs the evaluation inside a confidential VM and issues a publicly verifiable certificate, without exposing the model weights or the benchmark.

Two controls target gaming. The authority must pre-register every analysis before a run, and every certificate enters an append-only log, so cherry-picked runs are detectable.

On Qwen2.5-7B, Llama-3.1-8B, and Mistral-7B over MMLU, HumanEval, and SWE-bench Lite, scores were unchanged and runtime overhead was 7.9-32.1%. The authors attribute most of that to CPU-only inference.

It addresses contamination, unreported runs, and unverifiable claims together. It is a prototype on small models, not a service anyone runs today.
