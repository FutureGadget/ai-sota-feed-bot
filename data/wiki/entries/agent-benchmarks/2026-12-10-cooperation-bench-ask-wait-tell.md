---
title: "Cooperation Bench: the best of 22 models reliably finishes 38.7% of office tasks that need live colleagues"
date: 2026-12-10
theme: domain-suites
evidence: [536750bdbf824d0b]
also: [agent-planning]
---
**Cooperation Bench** (Scale AI) grades what tool benchmarks skip: asking the colleague who knows, waiting for the one who decides, and telling those affected. The agent takes over an absent employee's accounts in a simulated property-management company with 11 services and 287 tools. Colleagues take minutes to reply.

- **Scale:** 75 tasks (25 public), median 217 tool calls per run.
- **Result:** across 22 models and three runs per task, the best solves 38.7% reliably.
- **Failure mix:** not asking is the most common failure in 69 of 75 tasks. The two leading models score alike and fail differently: one mostly does not ask, the other mostly does not tell.

For builders: perfect tool calling does not predict completion once information sits with people. Test ask-or-proceed behavior explicitly.
