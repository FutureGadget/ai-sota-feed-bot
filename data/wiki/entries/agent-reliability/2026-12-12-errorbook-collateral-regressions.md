---
title: "Self-improving agents fix new items but leave 17.8% collateral regressions; a two-ledger gate cuts them"
date: 2026-12-12
theme: merge-gates
evidence: [7f611677124490d7]
also: [model-drift]
---
An audit of HyperAgents (DGM-H) on IMO-GradingBench found the evolved agent better at targeting errors (93.3% vs 29.2%) and at solving new items (16.3% vs 10.5%). It still broke 17.8% of items it had solved, above the 13.0% run-to-run noise, so held-out net change was negative.

ErrorBook-RSI gates each candidate change:

- **Two ledgers:** parent-vs-candidate differences are split into regressions to fix and gains to keep.
- **One repair:** a single surgical fix targets the regressions.
- **Noise gate:** the candidate is accepted only past a threshold calibrated on self-noise.

It beat greedy selection 8-2-0 (+3.6 points). Gate self-modifying agents on regressions against a noise floor, not on net accuracy.
