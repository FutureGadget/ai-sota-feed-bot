---
title: "Supervisors that remember only that a subagent was wrong misjudge transient and persistent failures"
date: 2026-12-04
theme: oversight-and-safety
evidence: [cc1b16fd28a2ead8]
---
When a supervisor rejects a subagent's recommendation, the cause may be missing context, a failed tool, a misrouted task, or weak reasoning. CausalTrustBench holds the subagent, task, and wrong answer fixed across 800 episodes and varies only the cause.

Supervisors with outcome-only memory over-penalize resolved transient failures and under-react to persistent weakness. Updating trust by the true cause cuts trust-calibration error from 0.068 to 0.024. With LLM-inferred causes only part of the gain survives, mainly because supervisors rarely recognize missing context. Task success barely moves.

For builders: log why a delegation failed (tool error, missing input, wrong specialist) from the harness, where it is known. The payoff is better routing and oversight, not accuracy.
