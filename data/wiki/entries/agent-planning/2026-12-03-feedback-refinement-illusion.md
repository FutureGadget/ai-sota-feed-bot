---
title: "On hard coding problems, best-of-N sampling beats every iterative-feedback loop at equal budget"
date: 2026-12-03
theme: verify-and-replan
evidence: [467013efd973c31e]
also: [agent-cost]
---
A controlled testbed compares six feedback types for coding agents: execution reports, aggregate scores, self-reflection, LLM code review, failures on LLM-generated tests, and expert ground-truth hints. On easy problems almost any feedback reaches full accuracy. On medium ones, ground-truth hints add 40.4% and generated-test failures 24.1%. On hard ones, hints add only 5.3% and generated tests stay best at 20.4%.

Under the same inference budget, best-of-N parallel sampling outperforms every refinement method on hard problems. Refinement gains track the gap between the first answer and the best parallel sample: the loop recovers from a bad start but does not exceed what the agent could sample.

For builders: on hard tasks, spend budget on parallel candidates plus a verifier before longer retry loops.
