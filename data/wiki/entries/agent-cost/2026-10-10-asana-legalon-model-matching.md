---
title: "Two vendor-reported cost cuts: Asana's browser agent ran 76x cheaper, LegalOn spent 65% less on Codex"
date: 2026-10-10
theme: routing
evidence: [9bf93d58cc35db99, 45d6a2b79938283a]
---
Two OpenAI customer stories report large savings. Both figures are **vendor-reported** cost estimates.

- **Asana** made its browser agent **76x cheaper and 5x faster** than the original production setup in tests. Caching the growing history and removing screenshots in batches gave about 29x on the same model; switching to GPT-6.1 Sol added about 2.6x.
- **LegalOn** cut estimated daily Codex costs by about **65%** by matching Luna, Sol, and Astra to task types, restricting Fast mode, and capping budgets.

Asana tested one extraction task, and LegalOn publishes no quality metric, so measure on your own work. Fix caching and context first, then assign tiers per task type, as in [Open SWE's router](/topic/agent-cost#2026-10-02-open-swe-harness-router).
