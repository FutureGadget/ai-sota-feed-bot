---
title: "A quarter of a web agent's stored memories go stale after UI drift; re-exploring failed ones recovers gains"
date: 2026-12-08
theme: recall-and-curation
evidence: [6725bc972e3828c8]
---
WebArena-Drift changes UI elements and workflow transitions while keeping every task feasible, then measures what happens to memory an agent built before the change. Roughly one quarter of pre-drift memory entries were judged stale afterward, and the performance gain from using memory declined.

MemoryRepair treats a failed execution as the signal. It finds the memory entries implicated in the failure, re-explores their source tasks, and updates them for later tasks. That lowered the stale share and gave larger post-drift success gains than unrepaired memory. The abstract reports directions, not effect sizes.

For builders, procedural memory about a third-party interface needs a validation path, and task failure is a usable trigger for it.
