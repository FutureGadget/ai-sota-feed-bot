---
title: "AI test tools report passes on broken flows; PRISM scores reliability, perception and intent separately"
date: 2026-12-03
theme: merge-gates
evidence: [f7a3ab8aa4410fb9]
also: [agent-evaluation]
---
PRISM scores AI test automation on three axes instead of one pass rate. Reliability is timing, perception is engaging the right control, and intent is whether the verdict matches the actual outcome. In a Q4 2026 comparison of seven systems, all six AI tools met or beat Playwright on reliability, none was perfect on perception, and intent was the weakest axis for every tool.

Two tools with nearly identical overall scores differed where it matters: Kane reported a pass on a broken flow in 9 of 50 scenarios, Momentic in 5.

For builders: if an AI test suite gates releases, track false passes and self-heals that hide real failures as their own metric.
