---
title: "Scoring a model on verified teacher trajectories recovers rollout rankings at 30x less compute"
date: 2026-12-08
theme: grading-trajectories
evidence: [5a51563e6d57bac2]
also: [agent-benchmarks]
---
CATS evaluates an agent model without running it. It marks capability spans in verified teacher trajectories, projects them onto the candidate model's tokens, and reads the next-token rank the candidate gives the teacher's action. Scoring only the earliest evidence turns per capability covers about a tenth of turns.

On multi-turn agent tasks it recovered the exact rollout ranking of seven instruction-tuned models across families and matched ten per-capability scores (macro Spearman 0.975), at over 30x less evaluation compute. These are author-reported results.

The practical use is screening: rank checkpoints or candidate models cheaply, then spend rollouts on the finalists. It measures agreement with a teacher, so it cannot credit a correct but different path.
