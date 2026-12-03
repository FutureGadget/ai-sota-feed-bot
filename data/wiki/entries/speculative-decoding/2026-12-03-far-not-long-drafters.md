---
title: "Drafter acceptance on long inputs collapses with distance to the needed text, not input length"
date: 2026-12-03
theme: agent-context
evidence: [5af3f1d86d073758]
also: [agent-latency]
---
Widely used drafters lose acceptance on long inputs that the target model handles well. This paper finds the drop comes mainly from distance: a drafter keeps its acceptance while the text it needs sits within its effective range, the farthest distance it met in training, and loses much of it once that text lies further back. Total input length lowers acceptance too, but less. The authors observe this proximity law in EAGLE-3.

For builders: agent contexts often reference tool output or instructions far back in the window. Benchmark a drafter on your real context lengths and reference distances before expecting short-prompt speedups to carry over.
