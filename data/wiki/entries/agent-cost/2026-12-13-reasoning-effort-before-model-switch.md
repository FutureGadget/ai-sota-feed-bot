---
title: "Lowest reasoning effort keeps 80% of benchmark score for half the cost or less on four of seven top models"
date: 2026-12-13
theme: trimming-context
evidence: [dd86b7d77dc30664]
---
Vals AI ran the top model from seven labs at lowest, middle and highest reasoning settings on eight benchmarks (summarized by agentique).

- **Effort:** at the lowest setting, four of seven models kept at least **80%** of their score for half the cost or less. Claude Opus 5.5 kept 80% for 16% of the cost. In 22 of 56 model-benchmark pairs a cheaper setting scored as high.
- **Task-dependent:** legal research gained 19 points from more reasoning; three other benchmarks gained under 6.
- **Caching:** caches expire after 5 minutes for Claude and 30 for GPT (per Requesty), so long sessions with pauses can cost much more than expected.

Before switching models, sweep reasoning effort per task type and check the cache hit rate.
