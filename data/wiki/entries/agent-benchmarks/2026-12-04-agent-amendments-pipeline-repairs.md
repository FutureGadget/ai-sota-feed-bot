---
title: "Fixing harness bugs in Agents' Last Exam lifts a 27B open model 8.4 points, level with a frontier model"
date: 2026-12-04
theme: harness-effects
evidence: [ddccf5679e3b25b5]
also: [agent-evaluation]
---
The Agent Amendments audit every component of the Agents' Last Exam (ALE) task pipeline instead of one. The flaws span components: compaction errors that erased context so agents forgot their progress, and tasks that allowed internet access the rules forbade.

Scores rise after the repairs, most for smaller models. Qwen3.8-27B gains 8.4 points to 67.4% on Linux tasks in the ALE-Claw harness, against 67.8% for GPT-6.1 Terra.

For builders: a gap between a small and a frontier model on an agent benchmark can be a harness defect that hurts the weaker model more. Before picking a model from a leaderboard, check how the harness compacts context and whether its sandbox rules are enforced.
