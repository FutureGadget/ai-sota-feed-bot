---
title: "ToolDerive retrieves the tool that supplies a stalled plan's missing input and solves 70.7% of PlanBench-XL"
date: 2026-12-15
theme: discovery-and-definitions
evidence: [3965eaf2653358fe]
also: [mcp]
---
In large MCP and Skills catalogs, the tool a task needs is often semantically far from the task description. This paper separates which capability to seek from how to phrase the query.

- **The gap:** shown the list of unmet prerequisites, models chose one of them in at most **20%** of decisions. An explicit instruction raised that to 77%.
- **ToolDerive:** when typed execution stalls, it reasons backward from the goal to an unmet input and retrieves a tool that can supply it. No precompiled dependency graph.
- **Results (paper-reported, 20-retrieval cap):** 70.7% of PlanBench-XL tasks, against 17.3% for BRIA and 13.3% for MCP-Zero. On MCP-Atlas, 79.7% mean claim coverage against 54.7% for MCP-Zero.

Drive tool search from execution state. Task-text similarity misses prerequisites.
