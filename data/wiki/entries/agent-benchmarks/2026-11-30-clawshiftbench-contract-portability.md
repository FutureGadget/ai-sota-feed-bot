---
title: "Agent-eval conclusions about models and skill exposure need re-checking under a different execution contract"
date: 2026-11-30
theme: trusting-the-score
evidence: [0e7d1fbcc56bdcd2]
---
ClawShiftBench runs **50** controlled tasks over **12,600** episodes to test portability: a conclusion reached under one execution contract (how tools, skills, and outputs are specified to the agent) is re-checked under another. The question is whether "model A beats model B" or "exposing skills helps" survives the switch from a prompt-visible reference contract to the target one.

For builders: a skills or model decision made on a benchmark's harness conventions may flip in your own harness. Re-run the comparison under your production tool and skill contract before acting on it.
