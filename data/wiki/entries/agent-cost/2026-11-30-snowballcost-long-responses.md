---
title: "SnowballCost measures how million-token responses inflate serving cost and finds threshold lengths"
date: 2026-11-30
theme: caching-and-serving
evidence: [3426c35ef829147f]
also: [agent-latency]
---
SnowballCost measures what ultra-long responses, up to **1M tokens**, do to inference services on vLLM and SGLang, then fits a calibrated cost model that gives threshold lengths for when long outputs start to dominate serving cost.

For builders: long reasoning and runaway agent outputs are a measurable serving cost on self-hosted stacks, not just a per-token line item. Cap `max_tokens` per step at a threshold you have measured, and price long-output traffic separately.
