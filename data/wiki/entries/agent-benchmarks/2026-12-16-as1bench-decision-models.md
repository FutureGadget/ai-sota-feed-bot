---
title: "AS1Bench: decision models score lowest on agent-native checks such as verifying long-trajectory completion"
date: 2026-12-16
theme: long-horizon-and-subsystems
evidence: [e6d29df752ef926c]
also: [llm-as-judge]
---
AS1Bench tests decision models on the local choices an agent makes across its lifecycle: skill selection, memory relevance, rubric grading, response verification, safety checks. It holds 15,696 items across 8 domains and 80 tasks.

- **Range:** 18 open and proprietary decision models score 44.3% to 76.2% aggregate accuracy.
- **Agent-native gap:** 17 of 18 score lower on items drawn from agent trajectories than on items adapted from older benchmarks. The gap concentrates in verifying that a long trajectory completed.
- **Dedicated beats repurposed:** at four matched sizes from 2B to 27B, the best dedicated decision model beats a direct-output Qwen3.5 judge by 6.0 to 8.3 points.

Test a decision model on your own trajectory checks before it gates completion.
