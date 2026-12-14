---
title: "On revised bookings, frontier models spot the change 74-81% of the time but return the right state in 9-11%"
date: 2026-12-14
theme: deterministic-boundaries
evidence: [fda9c4a131a92162]
also: [agent-memory]
---
SGD-RA holds 1,065 dialogue revisions where a changed value (a trip date) must propagate to every slot that copied it, and revert correctly later. Out of the box, Opus-4.6 and Sonnet-4.5 found the changed value in 74-81% of items and produced the right full state in 9-11%.

The fix splits the work: the model reports the one slot each turn sets, and a symbolic truth-maintenance ledger records why each belief holds, then retracts and restores dependents (paper-reported):

- **Accuracy:** four open models came within 0.021 joint goal accuracy of tuned Opus-4.6 on single revisions.
- **Tokens:** 4-52x fewer output tokens per conversation.

The gains hold only when the schema declares the dependencies. With model-inferred links, accuracy fell to 0.33-0.71.
