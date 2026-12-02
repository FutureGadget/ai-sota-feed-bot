---
title: "Coding agents with the same pass rate leave very different code slop; a monitor-triggered cleanup cuts it most"
date: 2026-12-02
theme: coding-benchmarks
evidence: [de2c2b3d8e8f2e30]
also: [agent-benchmarks]
---
The study defines **code slop** as code volume, control-flow complexity, and maintainability debt beyond what the task needs, measured as trajectory-induced changes in three static-analysis metrics. Across **2,268 runs** on 42 SWE-EVO tasks, functional utility stayed in a narrow **70-76%** band while code-volume deltas ranged from -14.3 to -79.3 across cleanup policies.

- One final cleanup pass barely reduced slop.
- Periodic in-trajectory cleanup helped but needed a fixed cadence and was costly.
- A **monitor-triggered** cleanup gave the largest reduction on all three metrics at about 25% less cost than the strongest periodic schedule.

The effect was largest for weaker models. For builders: add a maintainability delta next to pass rate when comparing agents, and trigger cleanup from a monitor instead of at the end.
