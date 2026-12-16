---
title: "T2-Cache scores a retrieved procedure for downside risk and inserts at most one, or none"
date: 2026-12-16
theme: recall-and-curation
evidence: [c2823fdd8446e84c]
---
A relevant procedural memory can still hurt: a strategy that worked elsewhere misleads the agent on the wrong question. T2-Cache estimates expected gain and downside risk for the top five retrieved procedures, then inserts at most one or abstains.

- **Training:** a small two-head selector per frozen search agent, from 90,000 matched rollouts with and without the memory card. The acting model and memory bank stay frozen.
- **Result:** on four multi-hop benchmarks, Macro EM over no-memory Search-R1 rises from 25.1% to 32.0% (3B) and 32.5% to 38.1% (7B).
- **Harm:** cases where memory made the answer worse fall from 3.0% to 2.4% and 2.8% to 2.1%.

Measure how often an injected memory flips a right answer to wrong, and let retrieval return nothing.
