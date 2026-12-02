---
title: "Strands Evals tunes prompts, tool descriptions, and settings per workload: tau2 telecom 60% to 99%"
date: 2026-12-02
theme: harness-and-context
evidence: [07bbd68f7fe4dcf8]
also: [agent-evaluation]
---
Strands Evals added **harness optimization**: a rewriter agent proposes text changes to prompts, tool descriptions, and skills, while a Bayesian optimizer tunes settings such as reasoning effort and the compaction threshold. Candidates are ranked on train tasks, finalists rerun on validation, and the winner is compared with the baseline on held-out tasks with a 90% interval. Output is a reviewable diff.

Vendor-reported results for Claude Haiku 5.5:
- tau2-bench telecom: **59.9% to 99.1%** success at 0.84x tokens.
- Terminal-Bench 2.1, cost objective: **0.29x tokens** with success within 5 points.
- AppWorld, reward-only: 70.4% to 87.3%, but at 1.52x tokens.

For builders: state the cost constraint explicitly, or the optimizer buys accuracy with tokens.
