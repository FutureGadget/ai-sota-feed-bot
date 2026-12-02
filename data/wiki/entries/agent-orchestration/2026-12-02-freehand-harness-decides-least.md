---
title: "Freehand: a shell, memory, and a meter beat first-party harnesses on frontier models at 49% lower cost"
date: 2026-12-02
theme: harness-choice
evidence: [2cea53ca21606176]
also: [agent-cost, context-compaction]
---
Microsoft's **Freehand** harness drops most fixed decisions (task prompts, tool suites, timeouts, threshold compaction) and gives the model a shell, its own memory, and a cost meter. Across five domains and three frontier families, it beat each model's first-party harness (Codex, Claude Code, Gemini CLI) in **all 11 settings, by 5.1 points on average at 49% lower cost**. Competing harnesses took 17-62% longer in a side-by-side rerun.

The result flips for lower-tier models, where the first-party harnesses win again.

For builders: harness presets are model-tier dependent. Re-test a prescriptive harness when you move to a stronger model instead of assuming its scaffolding still helps.
