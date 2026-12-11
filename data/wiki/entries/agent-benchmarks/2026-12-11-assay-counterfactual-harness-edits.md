---
title: "Testing a harness edit from the exact state where runs diverge beats judging it by rerun outcomes"
date: 2026-12-11
theme: harness-effects
evidence: [52107001f738f1a8]
also: [agent-orchestration]
---
A rerun that passes does not show a harness edit helped: the original harness might have passed too, or the run took a path where the edit never fired. **ASSAY** builds a prefix tree of trajectories to find states where passing and failing runs diverge, branches from the same state, and runs paired rollouts with and without the edit. A sequential test then repeats the pairs on held-out states and keeps the edit only if it still helps.

Across WebShop, ScienceWorld, AppWorld and GAIA2, it had the top test score among harness-evolution methods in all eight settings, 5.6 points above the strongest baseline at the same rollout budget (author-reported).

For builders: A/B a prompt or tool change from a saved state, not from a fresh run.
