---
title: "ProtoGuard enforces multi-agent protocols with session types, lifting goal completion from 4.1% to 98.9%"
date: 2026-12-31
theme: oversight-and-safety
evidence: [8792360f29b1c7e8]
---
ProtoGuard has an LLM draft a global interaction protocol, checks and refines it for formal validity (multiparty session types), then enforces it through agent prompts, deterministic monitoring and pre-delivery gating. Paper-reported: macro-averaged goal completion rose from 4.1% (role instructions only) to 98.9%; mean time fell from 249.6 s to 47.6 s; runtime token cost per trial fell 91.5%. Three external workflow baselines reached at most 22.6%.

The authors say runtime enforcement eliminates delivered protocol violations. For builders: a deterministic monitor between agents, not more prompt text, is the lever. Results are self-run, not independently replicated.
