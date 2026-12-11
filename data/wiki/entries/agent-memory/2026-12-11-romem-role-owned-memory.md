---
title: "Role-owned memory with shared collaboration traces beats team-level memory by 5.7 points"
date: 2026-12-11
theme: shared-memory
evidence: [ebdd7db296aea20e]
also: [multi-agent]
---
Most multi-agent memory stores one task- or episode-level history for the whole team. **RoMem** keeps each agent's records in an owner-specific pool, links them with a graph of handoffs, feedback and dependencies, and distils recurring patterns into private, pairwise and subteam insights. At retrieval, only the owner reads its raw records; other agents get scoped graph views.

On MARBLE/MultiAgentBench and G-Memory it averages 67.94, 5.69 points above the strongest baseline, and wins eight of nine framework-task settings across AutoGen, DyLAN and MacNet (author-reported).

For builders: scope memory by role, and share the links between records before sharing the records themselves.
