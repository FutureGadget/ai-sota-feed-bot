---
title: "DC-Bench shows agent memory recovers facts but rarely uses them to pick the right next action"
date: 2026-12-03
theme: measuring-memory
evidence: [05d94080313450b7]
also: [agent-benchmarks]
---
DC-Bench builds 800 trajectory pairs across web, desktop, mobile and tool use. Each pair shares a task and current observation but differs in one earlier fact that changes the correct next action. Paired scoring means a default answer that suits only one trajectory earns nothing.

Across 12 existing memory methods, the best reached 57.5% at recovering the fact (L1) and only **27.9%** at acting on it (L2). The authors' training-free DC-Ledger, which picks fields by asking how different values would change the action, reaches 64.6% and 37.5%.

For builders: recall benchmarks overstate memory quality. Test whether stored state changes decisions, not just whether it can be retrieved.
