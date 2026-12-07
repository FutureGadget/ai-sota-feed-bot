---
title: "A memory vendor argues SQL search over a raw event log matches specialised memory systems"
date: 2026-12-07
theme: architectures
evidence: [9d0b38f897316284]
also: [vector-kb]
---
Hatchery argues that extraction-based memory loses task-relevant information when it compresses at write time. Its alternative keeps an immutable event log and lets the agent run SQL and search over it, which defers compression to query time. Derived views sit on top of the log in a hierarchy.

The post claims this beats or matches specialised memory systems on the major memory benchmarks and improves with model capability. That is the author's claim, and the author builds such a system.

It also gives a useful split. Open-loop systems (Mem0, Supermemory, Mastra) write on fixed rules. Closed-loop systems let the agent write through tool calls. Claude, Codex, and Letta mix both, with consolidation in idle time.

The trade is storage and query-time tokens for not deciding early what matters.
