---
title: "Parallel workers that check a shared budget before spending overrun it; reserve the estimate atomically first"
date: 2026-12-03
theme: hard-caps
evidence: [4ebc9184a9cba8e5]
also: [multi-agent]
---
A run has $0.10 left and four workers each estimate their next call at $0.08. All four read the balance before any records a cost, all see $0.10, and all proceed: $0.32 of work against $0.10. Each worker's arithmetic was right. The bug is the classic check-then-act race: reading a balance does not claim it.

The fix is the one inventory and job queues use. Reserve the estimated cost atomically before dispatch, then settle the reservation against the actual cost when the call returns.

For builders: a budget guard that reads a counter is not a cap once subagents run in parallel. Make the cap a reservation, not a check.
