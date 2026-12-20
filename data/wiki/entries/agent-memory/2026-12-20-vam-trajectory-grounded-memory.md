---
title: "VAM ranks stored memories by their contribution to task utility"
date: 2026-12-20
theme: recall-and-curation
evidence: [7708b63371013a2d]
---
Value-aware Memory (VAM) estimates a memory item's value from its marginal contribution to downstream task utility in prior execution trajectories, then selects a top-K set without training another selector or collecting extra rollouts. Its Valuation Reliability Assessment estimates whether the available trajectory evidence is sufficient to trust that ranking. The paper reports a performance-cost trade-off on HotpotQA, ALFWorld, and ToolBench, and transfers valuations from training tasks to structurally matched unseen ALFWorld tasks. Teams can use task outcomes to prioritize memory, provided their stored trajectories represent the work they expect agents to do.
