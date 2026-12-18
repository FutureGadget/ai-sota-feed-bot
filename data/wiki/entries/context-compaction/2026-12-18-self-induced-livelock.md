---
title: "Compaction can evict a file the agent just reread, looping forever; six released harnesses reproduce it"
date: 2026-12-18
theme: compaction-safety
evidence: [5602dec28f6410b1]
also: [agent-planning, agent-cost]
---
A preprint names a harness bug class: the summary's list of completed steps leaves too little room for the next step, so compaction drops a needed file, rereading it triggers another compaction, and the cycle repeats. A scripted "perfect model" gets trapped too, so the fault is the harness.

- **Reproduced in six released harnesses;** one Hermes run sent **132 million input tokens** with no result.
- **Predictable:** a model of request sizes predicted 60 of 62 outcomes.
- **Monitor:** flag turns that add no new tool output or tool-argument combination. It stopped all 48 held-out loops, let all 48 controls finish, and forwarded 86.8-99.8% fewer tokens.

Loop-related issues more than doubled their share of harness bug reports from 2025Q1 to 2026Q3.
