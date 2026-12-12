---
title: "GPT-6.3 Astra keeps per-token prices but reports a tenth of Fable 5.2's cost per Terminal-Bench task"
date: 2026-12-12
theme: price-curve
evidence: [c530ccf1893932c2, 4f1ed4e7db7bfd1e]
also: [agent-benchmarks]
---
OpenAI's GPT-6.3 Astra (`gpt-6.3-astra`) keeps GPT-6.2 Astra's API prices: $8 input, $0.40 cached input, $40 output per million tokens. The cost change is in tokens per task (OpenAI-reported):

- **Terminal-Bench 4.1:** 67.3% at $4.40 per task, against 65.8% at $14.30 for Claude Opus 5.5 and $49.98 for Claude Fable 5.2.
- **Vals Code Migration:** 89.6% at $46.77, against 85.8% at $68.68 for Fable 5.2.
- **Serving:** standard and fast API modes are 25% faster.

A new **persistent mode** in Codex and the Responses API lets one request run for hours. Compare models on cost per finished task from your own runs, not on the per-token price sheet.
