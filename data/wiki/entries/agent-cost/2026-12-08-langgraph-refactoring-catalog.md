---
title: "Orchestration-layer refactorings in LangGraph repos cut median cost 59.8% and latency 43.7%"
date: 2026-12-08
theme: harness-and-context
evidence: [94876c74ea4d6f33]
also: [agent-orchestration]
---
The first empirical study of refactoring in agent systems screened 36,293 candidate changes in 14,585 LangGraph repositories, hand-validated a sample of 800, and confirmed 237 refactorings. From them it derives 18 agent-specific refactoring types in five architectural dimensions. Five types cover 49.1% of instances; maintainability (41.4%) and reliability (38.1%) are the debts most often addressed.

The authors then measured effects with controlled execution and fault injection:

- Median latency fell 43.7% and monetary cost 59.8%.
- 81.8% of reliability refactorings improved behavior under injected faults.
- 72.9% of maintainability refactorings improved their target metric.

The gains depend on workload, model, and deployment preconditions the paper lists. Orchestration code accumulates debt that shows up directly on the bill.
