---
title: "Copilot Fusion routes each turn to a multi-model plan and treats cache stability as a routing constraint"
date: 2026-12-07
theme: routing
evidence: [f58d010746dbdb64]
also: [agent-orchestration]
---
GitHub made Copilot Fusion generally available. Each turn it picks a plan: a workflow pattern plus a model and reasoning effort per role. An effort level (Standard, High, Max) sets a cost weight and the allowed plans, more than 150 at Max.

The hidden cost was the prompt cache. Early telemetry showed about 1 in 10 same-model turns starting with a full cache hit, against nearly 9 in 10 when the model ran alone, because the prefix changed as work moved between roles. Fusion Max now reports a 95% hit rate.

Vendor-reported: first of 17 on the Artificial Analysis Coding Agent Index v2.1 at 67% lower cost per task than Claude Code with Opus 5.5 (max). Re-checking the route mid-session cut user churn 10.5% for 7% more cost.
