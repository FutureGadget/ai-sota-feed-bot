---
title: "More agents repeat shared facts and bury what one agent knows; a fingerprint back-channel fixes it"
date: 2026-12-16
theme: shared-context
evidence: [43b5b9689f33d358]
---
When the facts favouring the right answer are spread across agents and the shared facts point elsewhere, multi-agent systems follow the shared facts. Adding agents makes it worse: each one repeats every shared fact, so shared facts gain weight. The authors call this echo.

Their fix is a back-channel. Agents broadcast 8-byte fingerprints of their facts and relay only what some recipient lacks, so each fact reaches the decision once. It needs no training.

- **Gemma:** accuracy rises from 30.0% to 93.8%, above ten baselines, with fewer tokens.
- **Qwen3.6-Plus:** 20.7% to 96.6%.
- **17 Gemma agents:** above 91%, against 10.2% for the default.

The failure carries over to orchestrator-worker systems. Deduplicate what agents report before a vote or synthesis step counts it.
